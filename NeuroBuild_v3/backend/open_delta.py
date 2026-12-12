"""Paired guest evidence for immutable, revision-bound, mixed IFC changes.

The host never interprets IFC text. Each side gets its own Phase 1 job. Only
an aggregate protected-graph hash, visible identities and the targeted rigid
frames cross from the baseline probe to the second guest. This keeps large
revisions out of the 64 KiB program field without increasing any VM limit.
"""
from base64 import b64encode
import json
from pathlib import Path
import re
from uuid import UUID
import zlib

from . import contract_validation as cv, placement_guard, sandbox_runner as sandbox
from .semantic_checks import sha


PROBE = Path(__file__).with_name("quality_probes") / "open_delta.py"
HASH = re.compile(r"[0-9a-f]{64}")
REFS = {"cover", "support"}


def checker_source():
    return cv.EXTENSION.read_bytes() + b"\n\n" + PROBE.read_bytes()


def checker_digest():
    return sha(checker_source() + b"\n" + Path(__file__).read_bytes() + b"\n" + Path(cv.__file__).read_bytes())


def _placement_digest():
    return sha(Path(placement_guard.__file__).read_bytes())


def _digest(value):
    return sha(json.dumps(value, allow_nan=False, ensure_ascii=False, sort_keys=True,
                          separators=(",", ":")).encode())


def rule_digest(rule, selected):
    return cv.rule_digest(rule, selected)


def _guid(value):
    return isinstance(value, str) and cv.GUID.fullmatch(value) is not None


def _name(value):
    return isinstance(value, str) and 0 < len(value) <= 60 and bool(value.strip()) and value.isprintable()


def _moving(item):
    return bool(any(item["delta"]) or item["rotation_deg"] % 360)


def _addition(spec):
    required = {"op", "ifc_class", "storey", "min", "size", "shape", "name"}
    if (not required <= set(spec) <= required | REFS | {"profile"} or not _name(spec["name"])
            or not _guid(spec["storey"]) or not all(_guid(spec[k]) for k in REFS & spec.keys())):
        return False
    if spec["shape"] == "open":
        return ("profile" not in spec and cv._vector(spec["min"])
                and cv._vector(spec["size"], low=0.001, high=10000))
    return cv._product({k: v for k, v in spec.items() if k not in REFS | {"op", "storey"}})


def valid_rule(rule, selected):
    if (not isinstance(rule, dict) or set(rule) != {"action", "items"} or rule["action"] != "changes"
            or not isinstance(rule["items"], (list, tuple)) or not 1 <= len(rule["items"]) <= 16
            or not isinstance(selected, (list, tuple)) or len(selected) > 16
            or not all(map(_guid, selected)) or len(set(selected)) != len(selected)):
        return False
    targets, refs = set(), set()
    for s in rule["items"]:
        if not isinstance(s, dict) or not cv._class(s.get("ifc_class")):
            return False
        if s.get("op") == "add":
            if not _addition(s):
                return False
            refs.update(s[k] for k in REFS & s.keys())
            continue
        if not _guid(s.get("guid")) or s["guid"] in targets:
            return False
        targets.add(s["guid"])
        keys = {"op", "guid", "ifc_class"}
        if s.get("op") == "delete":
            if set(s) != keys:
                return False
        elif s.get("op") == "edit":
            keys.update(("delta", "rotation_deg"))
            if (set(s) not in (keys, keys | {"name"}) or not cv._vector(s["delta"])
                    or not cv._number(s["rotation_deg"], -360, 360)
                    or ("name" in s and not _name(s["name"])) or ("name" not in s and not _moving(s))):
                return False
        else:
            return False
    return not (refs & targets)


def required_checks(rule):
    checks = {"changed_bytes", "schema_preserved", "units_preserved", "protected_graph",
              "exact_new_element_count", "one_to_one_additions", "free_placement_has_clear_world_bounds"}
    for i, spec in enumerate(rule["items"]):
        names = {"class"}
        if spec["op"] == "add":
            names |= {"storey", "size", "min", "volume", "name"} | (REFS & spec.keys())
            if spec["shape"] != "open":
                names |= {"prism", "centroid"}
        elif spec["op"] == "edit":
            names |= {"translation", "orientation", "vertices"} | ({"name"} & spec.keys())
        else:
            names.add("removed")
        checks.update(f"item_{i}_{name}" for name in names)
    return checks


def _rows_valid(rule, data):
    items = rule["items"]
    added, changed = data["new_objects"], data["changes"]
    if (not isinstance(added, list) or not isinstance(changed, list)
            or type(data["new_element_count"]) is not int or data["new_element_count"] != len(added)
            or data["overlapping_bounds_m"] != [] or len(added) + len(changed) != len(items)):
        return False
    seen, ids = set(), set()
    for row in added + changed:
        i, guid = row["product_index"], row["guid"]
        if type(i) is not int or not 0 <= i < len(items) or i in seen or not _guid(guid) or guid in ids:
            return False
        seen.add(i)
        ids.add(guid)
        spec = items[i]
        if (row["ifc_class"] != spec["ifc_class"]
                or "name" in spec and row["name"] != spec["name"]):
            return False
        if spec["op"] == "add":
            if (row not in added or row["storey"] != spec["storey"]
                    or not cv._number(row["volume_m3"], 1e-12, 1e16)
                    or not cv._vector(row["centroid_m"])
                    or not all(cv._vector(row[key + "_m"]) for key in ("size", "min"))):
                return False
            for j, size in enumerate(spec["size"]):
                if any(abs(row[key + "_m"][j] - spec[key][j]) > min(0.001, size * 0.01) + 1e-8
                       for key in ("min", "size")):
                    return False
            if any(row[k] != spec[k] for k in REFS & spec.keys()):
                return False
            if "support" in spec and (abs(row["gap_m"]) > 0.0001 or row["xy_contact_m2"] <= 0):
                return False
        else:
            if row not in changed or row["op"] != spec["op"] or guid != spec["guid"]:
                return False
            if spec["op"] == "edit" and (not cv._vector(row["translation_m"])
                    or not isinstance(row["orientation"], list) or len(row["orientation"]) != 3
                    or not all(cv._vector(axis) for axis in row["orientation"])
                    or any(abs(a-b) > 0.00010001 for a, b in zip(row["translation_m"], spec["delta"]))):
                return False
    return True


def evidence_valid(rule, selected, verdict):
    """Validate the quantitative evidence for both approved and draft-only work.

    The caller still verifies the original request, selected revision and byte
    hashes, all mandatory clauses, the review, and whether publication is allowed.
    """
    try:
        values = verdict["measurements"]
        checks = verdict["checks"]
        identifiers = (verdict["baseline_job_id"], verdict["checker_job_id"])
        return (valid_rule(rule, selected) and len(set(identifiers)) == 2
                and all(str(UUID(k)) == k for k in identifiers)
                and not verdict.get("evaluation_error") and verdict["checker_sha256"] == checker_digest()
                and verdict["placement_sha256"] == _placement_digest()
                and verdict["rule_sha256"] == rule_digest(rule, selected)
                and bool(HASH.fullmatch(values["protected_sha256"]))
                and values["protected_sha256"] == values["baseline_protected_sha256"]
                and isinstance(checks, dict) and required_checks(rule) <= checks.keys()
                and all(v is True for v in checks.values()) and _rows_valid(rule, values)
                and _matches_guest_records(rule, verdict)
                and (not any(s.get("shape") == "open" for s in rule["items"])
                     or verdict["passed"] is False and bool(verdict["unverified"])))
    except (KeyError, TypeError, ValueError, AttributeError, OverflowError, OSError, IndexError, RecursionError,
            sandbox.SandboxError):
        return False


def _observations(rule, old, new, scene, changed):
    """Derive the same evidence at execution, publication and approval."""
    if (not isinstance(new["measurements"], dict) or not isinstance(new["checks"], dict)
            or not 1 <= len(new["checks"]) <= 256 or not all(type(x) is bool for x in new["checks"].values())):
        raise ValueError("Invalid guest evidence")
    values, facts = dict(new["measurements"]), dict(new["checks"])
    facts.update(changed_bytes=changed, schema_preserved=old["schema"] == new["schema"],
                 units_preserved=old["unit"] == new["unit"], protected_graph=old["protected"] == new["protected"])
    values.update(length_unit_to_m=new["unit"], protected_sha256=new["protected"],
                  baseline_protected_sha256=old["protected"])
    if scene["warnings"]:
        raise ValueError("Incomplete independent scene")
    moved = {item["guid"] for item in rule["items"] if item["op"] == "edit" and _moving(item)}
    targets = moved | {r["guid"] for r in values["new_objects"]}
    conflicts = placement_guard.overlaps(scene["objects"], targets)
    values["overlapping_bounds_m"] = conflicts
    facts["free_placement_has_clear_world_bounds"] = not conflicts
    return facts, values


def _matches_guest_records(rule, verdict):
    previous = None
    for stage, key in (("baseline", "input_sha256"), ("checker", "candidate_sha256")):
        job_id = verdict[stage + "_job_id"]
        job = sandbox.get_job(job_id)
        report = json.loads(job["stdout"])
        if (job["status"] != "succeeded" or job["verification"]["status"] != "passed" or job["warnings"]
                or report["ifc_sha256"] != verdict[key] or report["rule_sha256"] != verdict["rule_sha256"]
                or sha(sandbox.read_artifact(job_id, "candidate.ifc")) != verdict[key]
                or report["previous_sha256"] != _digest(previous)):
            return False
        if stage == "baseline":
            previous = report
    scene = json.loads(sandbox.read_artifact(verdict["checker_job_id"], "scene.json"))
    facts, values = _observations(rule, previous, report, scene, verdict["candidate_sha256"] != verdict["input_sha256"])
    # The calling application may also add its own language-level checks.
    return (all(verdict["checks"].get(k) is v for k, v in facts.items())
            and all(k in verdict["measurements"] and _digest(verdict["measurements"][k]) == _digest(v)
                    for k, v in values.items()))


def _probe(source, data, spec, previous, result, stage):
    payload = b64encode(zlib.compress(json.dumps([spec, previous], allow_nan=False,
                                                  separators=(",", ":")).encode())).decode()
    script = (source.decode("utf8") + "\nimport zlib,base64\nprobe(*json.loads(zlib.decompress("
              "base64.b64decode(" + repr(payload) + "))))\n")
    if len(script.encode()) > sandbox.MAX_CODE:
        raise ValueError("검사 프로그램과 대상 색인이 VM 크기 한도를 넘었습니다.")
    job = sandbox.run_code(script, data)
    result[stage + "_job_id"] = job["job_id"]
    result["checker_duration_ms"] += job["duration_ms"]
    if (job["status"] != "succeeded" or job["verification"]["status"] != "passed"
            or job["warnings"] or sandbox.read_artifact(job["job_id"], "candidate.ifc") != data):
        raise ValueError(f"{stage} 격리 검사 또는 전체 표시 형상 확인에 실패했습니다.")
    record = json.loads(job["stdout"])
    json.dumps(record, allow_nan=False)
    if (record["ifc_sha256"] != sha(data) or record["rule_sha256"] != result["rule_sha256"]
            or record["previous_sha256"] != _digest(previous)):
        raise ValueError("게스트 검사 증거가 원본, 명세 또는 후보와 다릅니다.")
    if "diagnostic" in record:
        raise ValueError(f"{stage} IFC 측정 실패 · " + str(record["diagnostic"])[:220])
    if not HASH.fullmatch(record["protected"]) or not cv._number(record["unit"], 1e-18, 1e18):
        raise ValueError("객체 보존 지문 또는 단위를 확인할 수 없습니다.")
    return record


def validate(case, candidate):
    original = case["input_ifc"]
    result = dict(passed=False, checks={}, measurements={}, unverified=[], baseline_job_id=None,
                  checker_job_id=None, checker_duration_ms=0, checker_sha256=checker_digest(),
                  placement_sha256=_placement_digest(), input_sha256=None, candidate_sha256=None)
    if any(type(data) is not bytes or not 0 < len(data) <= sandbox.MAX_IFC for data in (original, candidate)):
        return dict(result, evaluation_error="IFC size outside sandbox contract")
    result.update(input_sha256=sha(original), candidate_sha256=sha(candidate))
    selected, contract = case.get("selected_ids", []), case.get("contract")
    rule = contract.get("rule") if isinstance(contract, dict) else None
    try:
        if not valid_rule(rule, selected):
            return dict(result, evaluation_error="독립 검사 명세가 유효하지 않습니다.")
        result.update(contract_sha256=_digest(contract), rule_sha256=rule_digest(rule, selected))
        if (result["contract_sha256"] != case.get("contract_sha256")
                or result["input_sha256"] != case.get("input_sha256")
                or result["input_sha256"] != contract.get("input_sha256")
                or list(selected) != contract.get("selected_ids")
                or contract.get("request") != case.get("request")
                or case.get("checker_sha256", result["checker_sha256"]) != result["checker_sha256"]):
            return dict(result, evaluation_error="요청, 선택 객체, 기준 IFC, 검사 명세 또는 검사기 버전이 다릅니다.")
        source = checker_source()
        spec = cv._spec(rule, selected)
        old = _probe(source, original, spec, None, result, "baseline")
        if (not isinstance(old["visible"], list) or len(old["visible"]) > sandbox.MAX_OBJECTS
                or not all(map(_guid, old["visible"])) or not isinstance(old["targets"], dict)):
            raise ValueError("Invalid baseline index")
        new = _probe(source, candidate, spec, old, result, "checker")
        scene = json.loads(sandbox.read_artifact(result["checker_job_id"], "scene.json"))
        facts, values = _observations(rule, old, new, scene, original != candidate)
        result.update(checks=facts, measurements=values)
        if not all(facts.values()):
            return result
        for i, item in enumerate(rule["items"]):
            if item.get("shape") == "open":
                result["unverified"].append(f"{i + 1}번 객체의 폐합·체적·경계는 실측했지만 상세 형상은 미검증입니다.")
        if not evidence_valid(rule, selected, result):
            raise ValueError("Independent comparison evidence is incomplete")
        result["passed"] = not result["unverified"]
        return result
    except (ValueError, KeyError, TypeError, OSError, AttributeError, OverflowError, IndexError,
            RecursionError, sandbox.SandboxError) as exc:
        return dict(result, passed=False, evaluation_error=f"{type(exc).__name__} {str(exc)[:300]}")
