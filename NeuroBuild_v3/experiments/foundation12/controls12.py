"""Hand-written responses and predicted error states for the offline seal only."""
import json
from math import isclose

import paths12
from grade12 import grade
from truth12 import MOVED, ORDER, ORIGINS, PRIMARY, table


# One reference frame, relation and equivalent expression for the lower end.
# These expressions are neither a scoring rubric nor an input to the model.
CASES = {
    "1a": ("frame.center", "max", 45, "K", "S+W/2+45-K"),
    "1b": ("frame.max", "max", -195, "K", "S+W-195-K"),
    "2a": ("frame.max", "center", -360, 60, "S+L-390"),
    "2b": ("frame.min", "center", 360, 60, "S+330"),
    "3a": ("frame.max", "min", -90, "P", "S+D-90"),
    "3b": ("frame.max", "min", "-D/4", "P", "S+3*D/4"),
    "4a": ("frame.min", "center", "D/3", "B", "S+D/3-B/2"),
    "4b": ("frame.min", "center", 150, "B", "S+150-B/2"),
    "5a": ("frame.max", "max", -120, "T+40", "S+H-160-T"),
    "5b": ("world.zero", "max", 420, "T+40", "380-T"),
    "6a": ("frame.min", "min", "t+(H-4*t)/3", "2*t", "S+(H-t)/3"),
    "6b": ("frame.min", "min", "t+t", "2*t", "S+2*t"),
}
AXES = dict(enumerate("XXYYZZ", 1))
LENGTHS = dict(enumerate("WLDDHH", 1))
INITIAL_SIZES = (100, 60, 160, 90, 190, 120)
CHANGED_LENGTH = {"x", "xy", "ux", "yx", "extra1", "extra2", "near", "x_m17", "x_p29"}
CHANGED_SECOND = {"xy", "y", "yx", "uy", "extra2", "edge", "near"}


def _anchor(anchor, arm, length):
    if arm == "A":
        return {"world.zero": 0, "frame.min": "S", "frame.center": f"S+{length}/2",
                "frame.max": f"S+{length}"}[anchor]
    if arm == "B":
        return {"world.zero": "-S", "frame.min": 0, "frame.center": length+"/2",
                "frame.max": length}[anchor]
    return anchor


def normal(key, arm):
    anchor, align, offset, size, _ = CASES[key]
    base = _anchor(anchor, arm, LENGTHS[int(key[0])])
    return dict(base=base, align=align, offset=offset, size=size)


def _fixtures(key, arm):
    family, intent = int(key[0]), key[1]
    item = normal(key, arm)
    anchor, align, offset, size, direct = CASES[key]
    length = LENGTHS[family]
    yield "normal", item, set()
    # Valid even if the frame contribution is cancelled in offset.
    alternate = "frame.min" if key == "5b" else "world.zero"
    distance = direct+"-S" if key == "5b" else direct
    yield "alternative", dict(base=_anchor(alternate, arm, length), align="min",
                              offset=distance, size=size), set()

    errors = CHANGED_LENGTH.copy()
    if family == 6:
        errors.update(CHANGED_SECOND)
    if family == 5:
        errors.update(MOVED)
    other = key[0] + ("b" if intent == "a" else "a")
    yield "other_intent", normal(other, arm), errors

    all_states = set(ORDER)
    # Net loss or duplication of exactly one translation, including the
    # term that would cancel the translation for the world-anchored case.
    yield "missing_S", dict(item, offset=f"({offset})-S"), all_states
    yield "extra_S", dict(item, offset=f"({offset})+S"), all_states
    opposite = "frame.min" if anchor == "frame.max" else "frame.max"
    yield "wrong_end", dict(item, base=_anchor(opposite, arm, length)), all_states
    yield "reverse", dict(item, offset=f"-({offset})"), all_states
    yield "align", dict(item, align="max" if align == "min" else "min"), all_states

    # The web is truly 60 mm. Freezing it at 60 is not an error.
    yield "fixed_size", dict(item, size=INITIAL_SIZES[family-1]), (
        set() if family == 2 else CHANGED_SECOND)
    origin = ORIGINS[family]
    if key == "5b":
        yield "follow_wall", dict(item, offset=f"({offset})+S-({origin})"), set(MOVED)
    else:
        yield "ignore_motion", dict(item, offset=f"({offset})-S+({origin})"), set(MOVED)


def check():
    from input12 import axes, lengths
    if axes != AXES or lengths != LENGTHS:
        raise ValueError("wrong axis or frame length")
    truth, results = table(), {}
    for key in CASES:
        states = truth[key[0]][key[1]]
        for arm in "ABC":
            for kind, submission, wrong in _fixtures(key, arm):
                label = f"{kind}-{key}-{arm}"
                r = grade(json.dumps(submission), arm, AXES[int(key[0])], states)
                if not r["format_ok"] or tuple(r["states"]) != ORDER:
                    raise ValueError(("incomplete control", label, r["reason"]))
                expected = dict(initial="start" not in wrong, final=wrong.isdisjoint(PRIMARY),
                                moved=wrong.isdisjoint(MOVED), all17=not wrong)
                if any(r[k] != v for k, v in expected.items()):
                    raise ValueError(("control summary", label, expected, r["reason"]))
                failures = []
                for name, observed in r["states"].items():
                    # Invalid output cannot count as successful numeric fault detection.
                    if any(observed[k] is None for k in ("lo", "hi")):
                        raise ValueError(("control did not compute", label, name))
                    match = all(isclose(observed[k], states[name][k], rel_tol=0, abs_tol=1e-9)
                                for k in ("lo", "hi"))
                    if match != observed["ok"] or match != (name not in wrong):
                        raise ValueError(("control endpoints", label, name))
                    if not match:
                        failures.append(name)
                results[label] = failures
    return dict(cases=len(results), comparisons=len(results)*len(ORDER),
                accepted=sum(not x for x in results.values()), mismatches=results)
