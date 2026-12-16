"""Offline one-field counterfactuals for already scored, calculable wrong answers.

The model's expression is never repaired here. Enumerate the same fixed choices
for every eligible row. Only the grader and the independent check see targets.
"""
import json
from math import isclose

import paths12b
import grade11
from grade12 import ANCHORS, MOVED, ORDER, PRIMARY, TOLERANCE, grade

ALIGN = ("min", "center", "max")


def _outcomes(states):
    final = all(states[k]["ok"] for k in PRIMARY)
    moved = all(states[k]["ok"] for k in MOVED)
    return dict(initial=states["start"]["ok"], final=final, moved=moved, all17=final and moved)


def _negated(row, targets):
    """Negate the whole evaluated offset, even when the submitted expression
    already exhausts the arithmetic limit. Use the actual global base for all
    arms, so the relative base translation is not applied a second time.
    """
    fields = dict(base="@reference", align=row["expression"]["align"],
                  offset="@distance", size="@extent")
    samples = {}
    for k in ORDER:
        old = row["states"][k]
        inputs = dict(reference=old["base"], distance=(-1)*old["offset"], extent=old["size"])
        samples[k] = dict(targets[k], inputs=inputs)
    program = grade11._compile(fields, row["axis"], samples["start"]["inputs"])
    return {k: grade11._measure(program, fields, sample) for k, sample in samples.items()}


def _point_check(original, targets, align, proposed):
    """Compare the unchanged target point and width directly to physical bounds.

    This test never calls place and never chooses a different alignment per state.
    Endpoint and point/width tolerances can diverge near the boundary. Record any
    discrepancy without replacing either verdict.
    """
    checks, differences = {}, []
    for k in ORDER:
        before, target = original[k], targets[k]
        lo, hi = target["lo"], target["hi"]
        expected = {"min": lo, "center": (lo+hi)/2, "max": hi}[align]
        point, size = before["base"] + before["offset"], before["size"]
        point_ok = isclose(point, expected, rel_tol=0, abs_tol=TOLERANCE)
        size_ok = isclose(size, hi-lo, rel_tol=0, abs_tol=TOLERANCE)
        ok = point_ok and size_ok
        checks[k] = dict(point=point, expected=expected, error=point-expected, point_ok=point_ok,
                         size=size, expected_size=hi-lo, size_error=size-(hi-lo), size_ok=size_ok, ok=ok)
        other = proposed[k]
        if other["ok"] != ok:
            if other["lo"] is None:
                differences.append(dict(state=k, reason="unavailable", detail=other["reason"]))
            else:
                differences.append(dict(state=k, reason="endpoint_vs_point_size",
                                        lo_error=other["lo"]-lo, hi_error=other["hi"]-hi))
    return dict(align=align, states=checks, **_outcomes(checks),
                agrees=not differences, differences=differences)


def _alternative(row, targets, kind, value):
    original = row["states"]
    if kind == "sign":
        states = _negated(row, targets)
        unchanged = all(original[k]["offset"] == 0 for k in ORDER)
    else:
        obj = dict(row["expression"])
        obj[kind] = value
        text = json.dumps(obj, ensure_ascii=False, allow_nan=False, separators=(",", ":"))
        result = grade(text, row["arm"], row["axis"], targets)
        if not result["format_ok"]:
            raise ValueError("well-formed one-field alternative did not compile")
        states = result["states"]
        unchanged = all(states[k][kind] == original[k][kind] for k in ORDER)
    for k, obs in states.items():
        if obs["lo"] is None:
            continue
        before = original[k]
        if (obs["size"] != before["size"]
                or obs["offset"] != (-before["offset"] if kind == "sign" else before["offset"])
                or obs["align"] != (value if kind == "align" else before["align"])
                or (kind != "base" and obs["base"] != before["base"])):
            raise ValueError("other operand changed")
    out = dict(kind=kind, value=value, states=states, unchanged=unchanged, **_outcomes(states),
               available17=all(v["lo"] is not None for v in states.values()))
    if kind == "align":
        out["point_check"] = _point_check(original, targets, value, states)
    return out


def enumerate_one(row, targets):
    """Two other alignments, one sign reversal and only for C three other anchors."""
    if not row["available17"] or row["all17"]:
        return []
    obj = row["expression"]
    if (row["arm"] not in ("A", "B", "C") or not row["format_ok"] or obj["align"] not in ALIGN
            or set(targets) != set(ORDER) or set(row["states"]) != set(ORDER)
            or any(s["lo"] is None for s in row["states"].values())):
        raise ValueError("inconsistent input to one-field analysis")
    choices = [("align", a) for a in ALIGN if a != obj["align"]]
    choices.append(("sign", "negate"))
    if row["arm"] == "C":
        if obj["base"] not in ANCHORS:
            raise ValueError("unrecognized anchor")
        choices.extend(("base", a) for a in ANCHORS if a != obj["base"])
    return [_alternative(row, targets, kind, value) for kind, value in choices]
