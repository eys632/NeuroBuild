"""Offline relation diagnostics. No repair, new request, scoring, or inference.

Rows for C also identify the D assignment that reused the identical R response.
Only C is compared with the corresponding frozen researcher measurements.
"""
import json
import math
import re

from compat09 import LAB, ROOT, Problem, digest, encode, interface, lang
from contract09 import AXES, WORDS, decode_b


def _need(ok, reason):
    if not ok:
        raise ValueError("relation review: " + reason)


def _reject_constant(value):
    raise ValueError("nonfinite literal")


def _strict(text):
    return json.loads(text, object_pairs_hook=lang.unique, parse_constant=_reject_constant)


def _inspect_fields(spec, outputs):
    """Record every lexical/structural issue independently of the first contract error.

    Review flags are mechanical pointers only. They never change acceptance.
    """
    issues, outside, flags = [], set(), []
    allowed = set(WORDS).union(outputs)
    if type(spec) is not dict or set(spec) not in ({"d"}, {"d", "e"}):
        issues.append("definition_keys")
    if type(spec) is not dict:
        return issues, [], flags
    if "d" in spec and spec["d"] == spec.get("e") and "e" in spec:
        flags.append("duplicate_dimensions")
    for symbol in ("d", "e"):
        if symbol not in spec:
            continue
        item = spec[symbol]
        if type(item) is not dict:
            issues.append(symbol + ".not_object")
            continue
        if set(item) != {"from", "to", "axis", "unit"}:
            issues.append(symbol + ".fields")
        axis = item.get("axis")
        if axis not in AXES:
            issues.append(symbol + ".axis")
        if item.get("unit") not in ("mm", "도"):
            issues.append(symbol + ".unit")
        for label in ("from", "to"):
            field, text = symbol + "." + label, item.get(label)
            if type(text) is not str:
                issues.append(field + ".type")
                continue
            tokens = text.split(" ")
            if not 0 < len(text) <= 48:
                issues.append(field + ".length")
            if not 1 <= len(tokens) <= 6:
                issues.append(field + ".count")
            if "" in tokens or text != " ".join(text.split()):
                issues.append(field + ".spacing")
            unknown = set(tokens) - allowed - {""}
            if unknown:
                issues.append(field + ".oov")
                outside.update(unknown)
            if re.search(r"[0-9=+*/@()−-]", text):
                issues.append(field + ".numeric_or_operator")
            if any(t in lang.SPECS for t in re.findall("[a-z]+", text.lower())):
                issues.append(field + ".operation_word")
        start, end = item.get("from"), item.get("to")
        if not isinstance(start, str) or not isinstance(end, str):
            continue
        if start == end:
            flags.append(symbol + ".same_endpoints")
        if end in ("부재", "물체", "부분", "면", "끝", "경계", "표면", "위치", "좌표"):
            flags.append(symbol + ".generic_target")
        mention = {w[0] for w in end.split() if w in ("X", "Y", "Z", "X축", "Y축", "Z축")}
        if mention and axis in AXES and (axis == "무방향" or mention != {axis[-1]}):
            flags.append(symbol + ".check_axis")
        qualifiers = set(outputs) | set("왼쪽 오른쪽 위 아래 상부 하부 첫째 둘째 좌측 우측".split())
        if len(outputs) > 1 and not qualifiers.intersection((start + " " + end).split()):
            flags.append(symbol + ".check_object")
    return issues, sorted(outside), flags


def _parse(text, task, dims):
    try:
        return interface.relation(text, task, dims), "ok", None
    except (ValueError, RecursionError, OverflowError) as exc:
        return None, getattr(exc, "stage", "syntax"), str(exc)[:180]


def _b(row, text, task):
    """Use decode_b for the decision. Inspect the untouched expression field separately."""
    try:
        dims, trees, stage = decode_b(text, task)
        row.update(definition_ok=True, declared=dims, r0_stage=stage)
    except Problem as exc:
        trees = None
        row.update(definition_ok=False, definition_error=str(exc))
    if type(text) is not str or len(text) > 4096:
        row["definition_issues"].append("object_size_or_type")
        return trees
    try:
        obj = _strict(text)
    except (ValueError, OverflowError, RecursionError):
        row["definition_issues"].append("json_or_duplicate")
        return trees
    if type(obj) is not dict:
        row["definition_issues"].append("not_object")
        return trees
    if "definitions" not in obj or set(obj) - {"definitions", "expressions"}:
        row["definition_issues"].append("object_fields")
    spec = obj.get("definitions")
    issues, outside, flags = _inspect_fields(spec, task["outputs"])
    row["definition_issues"].extend(issues)
    row.update(oov=outside, review_flags=flags)
    _need(row["definition_ok"] == (not row["definition_issues"]), "field audit and frozen gate disagree")
    # A failed definition must not be replaced by the researcher's keys or values.
    if type(spec) is not dict or set(spec) not in ({"d"}, {"d", "e"}):
        return trees
    if "expressions" not in obj:
        row["r0_error"] = "missing expressions"
        return trees
    try:
        raw = encode(obj["expressions"]).decode()
    except (ValueError, OverflowError, RecursionError):
        row.update(isolated_r0_stage="syntax", r0_error="non-serializable expressions")
        return trees
    _, status, error = _parse(raw, task, spec)
    row.update(isolated_r0_stage=status, r0_error=error)
    if row["definition_ok"]:
        _need(row["r0_stage"] == status, "R0 parser drift")
    return trees


def _valid_targets(targets, size, dims):
    return (isinstance(targets, list) and len(targets) == size and size > 0 and
            all("mm" in label for label in dims.values()) and
            all(type(item) is dict and item.keys() == dims.keys()
                and all(type(n) in (int, float) and math.isfinite(n) for n in item.values())
                for item in targets))


def _series(row, task, edits, trees, targets):
    compare = row["arm"] == "C" and _valid_targets(targets, len(edits), row["declared"])
    states = row["states"]
    for index, (step, parent, delta) in enumerate(edits):
        _need(step not in states and (parent in states if states else step == "start" and parent is None),
              "step order")
        p = dict(states[parent]["inputs"] if parent else task["inputs"], **delta)
        data = states[step] = dict(inputs=p, values=None, match=None)
        try:
            data["values"] = interface.calculate(trees, p)
        except ArithmeticError as exc:
            data["calculation_error"] = type(exc).__name__
        if compare:
            target = data["target"] = targets[index]
            if data["values"] is not None:
                errors = {k: abs(data["values"][k] - v) for k, v in target.items()}
                data.update(abs_error_mm=errors, match=all(v <= .05 for v in errors.values()))
    row["calculation_errors"] = [s for s, x in states.items() if "calculation_error" in x]
    if not compare:
        row["comparison"] = "model_defined" if row["arm"] == "B" else "no_reference"
        return
    row.update(initial_match=states["start"]["match"],
               compared=sum(x["match"] is not None for x in states.values()),
               all_match=all(x["match"] is True for x in states.values()),
               mismatches=[s for s, x in states.items() if x["match"] is False])
    row["comparison"] = ("calculation_error" if row["calculation_errors"] else
                         "matched" if row["all_match"] else "different")


def inspect(arm, record, task, edits, *, dims=None, targets=None):
    """One B or C relation. Rejected definitions never proceed to arithmetic."""
    _need(arm in ("B", "C"), "arm")
    if arm == "B":
        _need(dims is None and targets is None, "B forbids researcher definitions and targets")
    else:
        _need(isinstance(dims, dict) and dims, "C definitions required")
    row = dict(arm=arm, response_stage=record["stage"], definition_ok=None, definition_error=None,
               definition_issues=[], oov=[], review_flags=[], declared={}, r0_stage="not_reached",
               isolated_r0_stage="not_reached", r0_error=None, states={}, calculation_errors=[],
               comparison="not_reached", initial_match=None, all_match=None, compared=0, mismatches=[])
    if record["stage"] != "ok":
        return row
    if arm == "B":
        trees = _b(row, record["text"], task)
    else:
        trees, status, reason = _parse(record["text"], task, dims)
        row.update(declared=dims, r0_stage=status, r0_error=reason)
    if trees:
        _series(row, task, edits, trees, targets)
    return row


def review(frozen, ledger):
    """Read a complete collector under its shared lock. Never invoke call/skip."""
    from plan09 import plan
    tasks, manifest = frozen["tasks"], frozen["messages"]
    _need(not ledger.summary()["remaining"], "incomplete collector")
    _need(plan() == manifest["plan"], "changed plan")
    results = {}
    for b in manifest["plan"]:
        g = b["group"]
        prefix = b["key"] + "-"
        for i, (side, case) in enumerate(zip("ab", tasks["pairs"][g], strict=True)):
            for arm in "BC":
                request = prefix + arm + "R" + side
                key = prefix + arm + side
                _need(digest(ledger.request(request)) == manifest["packets"][request], "request hash")
                rec = ledger.result(request)
                _need(rec["key"] == request, "receipt key")
                options = {}
                if arm == "C":
                    refs = tasks.get("targets", {}).get(g, [])
                    options = dict(dims=tasks["dimensions"][g], targets=refs[i] if len(refs) == 2 else None)
                row = inspect(arm, rec, tasks["public"][case], tasks["edits"][case], **options)
                row.update(case=case, group=g, cohort=b["cohort"], seed=b["seed"], side=side,
                           r_key=request, shared_with=prefix + "D" + side if arm == "C" else None)
                if arm == "B":
                    row["g_stage"] = ledger.result(prefix + "BG" + side)["stage"]
                    _need((row["g_stage"] != "skipped") == (row["definition_ok"] is True), "B reach")
                results[key] = row
    _need(len(results) == 144, "assignment count")
    return results


def main():
    from collector09 import Collector
    from linux09 import _directory, _publish, _read
    from plan09 import keys
    from seal09 import FILE
    _need(FILE.resolve(strict=True) == FILE, "linked freeze")
    raw = _read(FILE)
    _need(digest(raw) == _read(FILE.with_suffix(".sha256")).decode().strip(), "seal checksum")
    frozen = json.loads(raw)
    fp = frozen["fingerprints"]
    for section in ("tasks", "messages", "source", "grammar"):
        _need(digest(encode(frozen[section])) == fp[section], section)
    # Only fixed public source files are inspected. No environment probes.
    for folder, files in ((4, ("language",)), (6, ("interface", "transport")),
                          (9, ("contract09", "collector09", "compat09", "plan09"))):
        for filename in files:
            rel = f"experiments/foundation{folder:02}/{filename}.py"
            path = ROOT / rel
            _need(path.resolve(strict=True) == path and digest(_read(path)) == frozen["source"][rel], rel)
    with Collector(frozen["id"], fp, keys()) as ledger:
        results = review(frozen, ledger)
    path = _directory(LAB / "review") / "relations.json"
    # ASCII escaping preserves even unpaired surrogate escapes in an invalid field.
    data = json.dumps(results, ensure_ascii=True, allow_nan=False, separators=(",", ":")).encode()
    if path.exists():
        _need(_read(path) == data, "previous report differs")
    else:
        _publish(path, data)
    print(len(results), "B and C rows", digest(data))


if __name__ == "__main__":
    main()
