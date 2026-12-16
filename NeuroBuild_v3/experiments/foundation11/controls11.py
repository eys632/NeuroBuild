"""Human control submissions. Only for offline validation, never packet generation."""
import json
from math import isclose

from grade11 import grade
from truth11 import HAND, ORDER, table


# These manually derived solutions are not the expected-value generator.
DIRECT = {
    (1, "a"): dict(start="W/2-405-K", size="K"),
    (1, "b"): dict(start="W-645-K", size="K"),
    (2, "a"): dict(start="L-270", size=60),
    (2, "b"): dict(start=450, size=60),
    (3, "a"): dict(start="D-330", size="P"),
    (3, "b"): dict(start="3*D/4-240", size="P"),
    (4, "a"): dict(start="D/3-540-B/2", size="B"),
    (4, "b"): dict(start="-390-B/2", size="B"),
    (5, "a"): dict(start="H-340-T", size="T+40"),
    (5, "b"): dict(start="380-T", size="T+40"),
    (6, "a"): dict(start="70+(H-t)/3", size="2*t"),
    (6, "b"): dict(start="70+2*t", size="2*t"),
}

RELATION = {
    (1, "a"): dict(base="W/2-450", align="max", offset=45, size="K"),
    (1, "b"): dict(base="W-450", align="max", offset=-195, size="K"),
    (2, "a"): dict(base="120+L", align="center", offset=-360, size=60),
    (2, "b"): dict(base=120, align="center", offset=360, size=60),
    (3, "a"): dict(base="D-240", align="min", offset=-90, size="P"),
    (3, "b"): dict(base="D-240", align="min", offset="-D/4", size="P"),
    (4, "a"): dict(base=-540, align="center", offset="D/3", size="B"),
    (4, "b"): dict(base=-540, align="center", offset=150, size="B"),
    (5, "a"): dict(base="H-180", align="max", offset=-120, size="T+40"),
    (5, "b"): dict(base=380, align="max", offset=40, size="T+40"),
    (6, "a"): dict(base="70+t", align="min", offset="(H-4*t)/3", size="2*t"),
    (6, "b"): dict(base="70+t", align="min", offset="t", size="2*t"),
}


def _alternates(key):
    start, size = DIRECT[key]["start"], DIRECT[key]["size"]
    # Recover the start via the far end; also allow an algebraic solution in base.
    return (dict(start=f"(({start})+({size}))-({size})", size=size),
            dict(base=start, align="min", offset=0, size=size))


# Explicit independent predictions for mismatches along the edit tree.
X = {"x", "xy", "ux", "yx", "extra1", "extra2", "near"}
Y = {"xy", "y", "yx", "uy", "extra2", "edge", "near"}


def _fixtures():
    for key in DIRECT:
        family, intent = key
        yield "normal", key, DIRECT[key], RELATION[key], set()
        yield "equivalent", key, *_alternates(key), set()
        other = family, ("b" if intent == "a" else "a")
        yield "other_intent", key, DIRECT[other], RELATION[other], (X | Y if family == 6 else X)
        lo, hi = HAND[family][0]
        mismatch = set()
        if intent == "a" or family in (1, 3):
            mismatch.update(X)
        if family != 2:
            mismatch.update(Y)
        # In 2b the web really is constant. A literal is the correct solution.
        yield ("fixed" if mismatch else "constant_valid"), key, dict(start=lo, size=hi-lo), \
            dict(base=lo, offset=0, size=hi-lo, align="min"), mismatch

    yield ("missing_datum", (3, "a"), dict(start="D-90", size="P"),
           dict(RELATION[3, "a"], base="D"), set(ORDER))
    yield ("reverse_offset", (1, "b"), dict(start="W-450+195-K", size="K"),
           dict(RELATION[1, "b"], offset=195), set(ORDER))
    yield ("full_for_half", (4, "a"), dict(start="D/3-540-B", size="B"),
           dict(RELATION[4, "a"], align="max"), set(ORDER))
    yield ("fixed_size", (3, "a"), dict(DIRECT[3, "a"], size=160),
           dict(RELATION[3, "a"], size=160), Y)


def check():
    """A parser failure or unavailable coordinate can never detect a numeric mutation."""
    from input11 import axes
    if axes != dict(enumerate("XXYYZZ", 1)):
        raise ValueError("question axes disagree with physical endpoints")
    truth, results = table(), {}
    for kind, (family, intent), direct, relation, mismatch in _fixtures():
        states = truth[str(family)][intent]
        for arm in "ABCD":
            key = f"{kind}-{family}{intent}-{arm}"
            submission = direct if arm in "AC" else relation
            verdict = grade(json.dumps(submission), arm, axes[family], states)
            if not verdict["format_ok"] or set(verdict["states"]) != set(ORDER):
                raise ValueError(("incomplete control", key, verdict))
            if verdict["initial"] != ("start" not in mismatch) or verdict["final"] != (not mismatch):
                raise ValueError(("unexpected verdict", key, verdict))
            wrong = []
            for name in ORDER:
                observed = verdict["states"][name]
                match = all(isclose(observed[k], states[name][k], rel_tol=0, abs_tol=1e-9)
                            for k in ("lo", "hi"))
                if match != observed["ok"] or match != (name not in mismatch):
                    raise ValueError(("unexpected control endpoints", key, name, observed))
                if not match:
                    wrong.append(name)
            results[key] = wrong
    return dict(cases=len(results), comparisons=len(results)*len(ORDER),
                accepted=sum(not wrong for wrong in results.values()), mismatches=results)
