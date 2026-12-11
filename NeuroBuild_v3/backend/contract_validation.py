"""Check a trusted, revision-bound spatial contract in a new restricted VM job.

The caller owns user consent and interpretation. This module accepts only the
closed vocabulary of constraints, never a program or an evaluator from a model.
The host only authenticates opaque IFC bytes, validated rules and guest evidence.
"""
import base64
import json
import math
import re
import zlib

from . import sandbox_runner as sandbox, semantic_checks as semantic
from .semantic_checks import sha


EXTENSION = semantic.PROBES / "constraints.py"
GUID = re.compile(r"[0-3][0-9A-Za-z_$]{21}")
CLASS = re.compile(r"Ifc[A-Z][a-zA-Z0-9]{0,99}")
REFERENCES = {"footprint", "above", "inside"}


def checker_source():
    return semantic.checker_source() + b"\n\n" + EXTENSION.read_bytes()


def checker_digest():
    return sha(checker_source())


def _number(x, low, high):
    return type(x) in (float, int) and low <= x <= high and math.isfinite(x)


def _vector(x, n=3, low=-1000000, high=1000000):
    return isinstance(x, (list, tuple)) and len(x) == n and all(_number(v, low, high) for v in x)


def _class(x):
    return isinstance(x, str) and CLASS.fullmatch(x) is not None


def _product(item):
    if not isinstance(item, dict) or not _class(item.get("ifc_class")):
        return False
    if set(item) - {"ifc_class", "shape", "size", "min", "name", "profile"} - REFERENCES:
        return False
    if "name" in item and not (isinstance(item["name"], str) and item["name"].strip()
                               and len(item["name"]) <= 60 and item["name"].isprintable()):
        return False
    if any(not _class(item[k]) for k in REFERENCES.intersection(item)):
        return False
    if not _vector(item.get("size"), low=0.001, high=10000) or not _vector(item.get("min")):
        return False
    shape = item.get("shape")
    if shape in ("box", "circle"):
        return "profile" not in item and (shape == "box" or abs(item["size"][0] - item["size"][1]) < 1e-9)
    if shape not in ("triangle", "polygon"):
        return False
    points = item.get("profile")
    if not isinstance(points, (list, tuple)) or not 3 <= len(points) <= 65:
        return False
    if not all(_vector(p, 2, 0, 1) for p in points):
        return False
    vertices = [tuple(p) for p in points]
    if vertices[0] == vertices[-1]:
        vertices.pop()
    return (3 <= len(vertices) <= (3 if shape == "triangle" else 64) and len(set(vertices)) == len(vertices)
            and all(min(axis) == 0 and max(axis) == 1 for axis in zip(*vertices)))


def valid_rule(rule, selected_ids):
    if not isinstance(rule, dict) or not isinstance(selected_ids, (list, tuple)) or len(selected_ids) > 16:
        return False
    if any(not isinstance(x, str) or not GUID.fullmatch(x) for x in selected_ids):
        return False
    if len(set(selected_ids)) != len(selected_ids):
        return False
    if rule.get("action") == "add":
        products = rule.get("products")
        return (set(rule) == {"action", "products"} and isinstance(products, (list, tuple))
                and 1 <= len(products) <= 16 and all(_product(p) for p in products))
    return (rule.get("action") == "transform" and len(selected_ids) == 1
            and set(rule) == {"action", "ifc_class", "delta", "rotation_deg"}
            and _class(rule["ifc_class"]) and _vector(rule["delta"])
            and _number(rule["rotation_deg"], -360, 360)
            and (any(rule["delta"]) or rule["rotation_deg"] % 360 != 0))


def _spec(rule, selected_ids):
    return json.dumps({"selected": selected_ids, "rule": rule}, ensure_ascii=True,
                      sort_keys=True, separators=(",", ":"), allow_nan=False)


def rule_digest(rule, selected_ids):
    return sha(_spec(rule, selected_ids).encode())


def required_checks(rule):
    required = {"changed_bytes", "schema_preserved", "units_preserved"}
    if rule["action"] == "transform":
        return required | {"same_all_identifiers", "selection", "selected_0_class", "selected_0_world_translation",
                           "selected_0_world_orientation", "selected_0_world_vertices",
                           "attributes_and_other_objects_preserved"}
    required |= {"exact_new_element_count", "assigned_to_requested_storey",
                 "all_prior_rooted_objects_preserved", "new_rooted_entities_are_in_scope",
                 "one_to_one_class_dimension_shape_position_match", "new_envelopes_do_not_overlap"}
    for i, item in enumerate(rule["products"]):
        fields = {"class", "size", "min", "centroid", "volume", "prism"}
        fields |= (REFERENCES | {"name"}).intersection(item)
        if {"footprint", "above"} <= fields:
            fields.add("support_bounds")
        required.update(f"product_{i}_{field}" for field in fields)
    return required


def validate(case, candidate):
    original = case["input_ifc"]
    source = checker_source()
    result = dict(passed=False, checks={}, measurements={}, unverified=[], checker_job_id=None,
                  checker_duration_ms=0, checker_sha256=sha(source), input_sha256=None, candidate_sha256=None)
    if any(type(data) is not bytes or not 0 < len(data) <= sandbox.MAX_IFC for data in (original, candidate)):
        return {**result, "evaluation_error": "IFC size outside the Phase 1 contract"}
    result.update(input_sha256=sha(original), candidate_sha256=sha(candidate))
    if result["input_sha256"] != case.get("input_sha256"):
        return {**result, "evaluation_error": "Source revision hash mismatch"}
    if case.get("checker_sha256", result["checker_sha256"]) != result["checker_sha256"]:
        return {**result, "evaluation_error": "Independent checker version mismatch"}
    selected = case.get("selected_ids", [])
    contract = case.get("contract")
    rule = contract.get("rule") if isinstance(contract, dict) else None
    if not valid_rule(rule, selected):
        return {**result, "unverified": ["객체, 선택, 치수, 좌표 또는 기준면 조건을 독립 검사할 수 없습니다."]}
    try:
        result["contract_sha256"] = sha(json.dumps(contract, ensure_ascii=False, sort_keys=True,
                                                  separators=(",", ":"), allow_nan=False).encode())
    except (ValueError, TypeError, RecursionError, OverflowError):
        return {**result, "evaluation_error": "Invalid contract encoding"}
    if (result["contract_sha256"] != case.get("contract_sha256")
            or contract.get("input_sha256", result["input_sha256"]) != result["input_sha256"]
            or contract.get("selected_ids", list(selected)) != list(selected)
            or contract.get("request", case.get("request")) != case.get("request")):
        return {**result, "evaluation_error": "Contract binding mismatch"}
    spec = _spec(rule, selected)
    result["rule_sha256"] = sha(spec.encode())
    encoded = base64.b64encode(zlib.compress(original)).decode("ascii")
    script = (source.decode("utf8") + "\n_spec = " + repr(spec) + "\n_data = " + repr(encoded)
              + "\nverify_contract(_spec, _data)\n")
    if len(script.encode()) > sandbox.MAX_CODE:
        return {**result, "unverified": ["원본과 검사 명세가 격리 비교 프로그램의 크기 제한을 초과했습니다."]}
    job = sandbox.run_code(script, candidate)
    result.update(checker_job_id=job["job_id"], checker_duration_ms=job["duration_ms"])
    if job["status"] != "succeeded" or job["verification"]["status"] != "passed":
        return {**result, "evaluation_error": "Independent guest measurement or IFC verification failed"}
    if job.get("warnings"):
        return {**result, "unverified": ["전체 표시 형상을 검증할 수 없습니다."]}
    try:
        report = json.loads(job["stdout"])
        facts, values, unknown = report["checks"], report["measurements"], report["unverified"]
        if (not isinstance(facts, dict) or not 1 <= len(facts) <= 256
                or not all(type(value) is bool for value in facts.values())
                or not isinstance(values, dict) or not isinstance(unknown, list)
                or not all(isinstance(v, str) and 0 < len(v) < 256 for v in unknown)
                or any(report[k] != result[k] for k in ("input_sha256", "candidate_sha256", "rule_sha256"))
                or sandbox.read_artifact(job["job_id"], "candidate.ifc") != candidate):
            raise ValueError("Inconsistent checker evidence")
        json.dumps(report, allow_nan=False)
        passed = not unknown and all(facts.values())
        if passed:
            if not required_checks(rule) <= facts.keys():
                raise ValueError("Missing checks")
            if rule["action"] == "add":
                n = len(rule["products"])
                objects = values["new_objects"]
                if (len(objects) != n or values["new_element_count"] != n
                        or {obj["product_index"] for obj in objects} != set(range(n))
                        or len({obj["guid"] for obj in objects if GUID.fullmatch(obj["guid"])}) != n):
                    raise ValueError("Unexpected object count")
            elif [v["guid"] for v in values["changes"]] != list(selected):
                raise ValueError("Unexpected target")
    except (KeyError, ValueError, TypeError, OSError, RecursionError, OverflowError):
        return {**result, "evaluation_error": "Invalid comparison evidence"}
    return {**result, "passed": passed, "checks": facts, "measurements": values, "unverified": unknown}
