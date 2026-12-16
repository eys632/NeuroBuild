"""Score intervals only. The expected boundaries never enter the expression compiler."""
import json
import math

import paths11  # pin the study 10 source before importing its scalar compiler
import axis10
from axis10 import Problem, number, require

TOLERANCE = 1e-9


def close(a, b):
    return math.isclose(a, b, rel_tol=0, abs_tol=TOLERANCE)


def _decode(text, relation):
    require(type(text) is str and len(text) <= axis10.shapes.LIMIT, "response limit")
    try:
        require(len(text.encode()) <= axis10.shapes.LIMIT, "response limit")
        obj = json.loads(text, object_pairs_hook=axis10.lang.unique,
                         parse_constant=lambda _: require(False, "nonfinite literal", "range"))
    except Problem:
        raise
    except (ValueError, RecursionError, OverflowError):
        raise Problem("syntax", "invalid JSON") from None
    fields = ("base", "offset", "size") if relation else ("start", "size")
    keys = {*fields, "align"} if relation else set(fields)
    require(type(obj) is dict and set(obj) == keys, "expected " + ", ".join(sorted(keys)))
    if relation:
        require(obj["align"] in axis10.ALIGN, "alignment")
    for field in fields:
        value = obj[field]
        if type(value) is str:
            require(0 < len(value) <= 200, "expression length")
            try:
                value.encode()
            except UnicodeError:
                raise Problem("syntax", "invalid scalar encoding") from None
        else:
            require(type(value) in (int, float), "scalar required", "types")
            number(value)
    return obj


def _compile(obj, axis, inputs):
    # Bind each submitted scalar once as data, using +0 to name its result.
    # No submitted name may address an alias. The historical compiler also
    # reserves all source identifiers before generating internal temporaries.
    rows, refs = [], {}
    strings = [v for v in obj.values() if type(v) is str]

    def bind(field, value):
        serial = 0
        alias = "slot" + field
        while alias in inputs or any(alias in s for s in strings):
            serial += 1
            alias = f"slot{field}{serial}"
        rows.append(dict(id=alias, op="+", left=value, right=0))
        refs[field] = "@" + alias

    if "align" in obj:
        # The 16-operation limit applies equally to each submitted expression.
        # The place expansion then consumes three already-bound references.
        for field in axis10.FIELDS:
            bind(field, obj[field])
        bind("start", dict(op="place", axis=axis, align=obj["align"], **refs))
    else:
        bind("start", obj["start"])
        bind("size", obj["size"])
    trace = {}
    program = axis10.compile_axis(json.dumps(rows, allow_nan=False), inputs, [], trace)
    return program, trace, {k: v[1:] for k, v in refs.items()}


def _error(exc):
    return (exc.stage + ": " + str(exc)).encode(errors="backslashreplace").decode()


def _invalid(reason):
    return dict(lo=None, hi=None, size=None, base=None, align=None, offset=None,
                lo_ok=None, hi_ok=None, size_ok=None, ok=False, reason=reason)


def _measure(compiled, obj, state):
    program, trace, names = compiled
    try:
        values = axis10.inspect_edit(program, trace, state["inputs"])["numbers"]
        lo, size = values[names["start"]], values[names["size"]]
        require(size > 0, "nonpositive size", "range")
        hi = number(lo + size)
    except Problem as exc:
        return _invalid(_error(exc))
    lo_ok, hi_ok = close(lo, state["lo"]), close(hi, state["hi"])
    size_ok = close(size, state["hi"] - state["lo"])
    ok = lo_ok and hi_ok
    reason = None if ok else ("hi" if lo_ok else "lo" if hi_ok else "lo+hi")
    return dict(lo=lo, hi=hi, size=size, base=values.get(names.get("base")),
                align=obj.get("align"), offset=values.get(names.get("offset")),
                lo_ok=lo_ok, hi_ok=hi_ok, size_ok=size_ok, ok=ok, reason=reason)


def grade(text, arm, axis, states):
    """Compile once and independently substitute the inputs of each valid edit."""
    if arm not in ("A", "B", "C", "D") or axis not in axis10.AXES or not states:
        raise ValueError("invalid assignment")
    start = "start" if "start" in states else next(iter(states))
    obj = None
    try:
        obj = _decode(text, arm in ("B", "D"))
        compiled = _compile(obj, axis, states[start]["inputs"])
    except Problem as exc:
        results = {key: _invalid(_error(exc)) for key in states}
        valid = False
    else:
        results = {key: _measure(compiled, obj, row) for key, row in states.items()}
        valid = True
    initial = results[start]["ok"]
    first = next((k for k, row in results.items() if not row["ok"]), None) if initial else start
    return dict(format_ok=valid, initial=initial, final=first is None, first=first,
                reason=results[first]["reason"] if first is not None else None,
                expression=obj, states=results)
