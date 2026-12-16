"""Independent one-axis geometry and hand checks. No compiler or submission inputs."""
from math import isclose

import paths12
from briefs10 import BRIEFS
import truth11

ORIGINS = {1: -450, 2: 120, 3: -240, 4: -540, 5: -180, 6: 70}
PRIMARY = truth11.ORDER
SHIFTS = {"start_m17": ("start", -17), "start_p29": ("start", 29),
          "x_m17": ("x", -17), "x_p29": ("x", 29)}
MOVED = tuple(SHIFTS)
ORDER = PRIMARY + MOVED

# Separate hand table in mm, columns in MOVED order.
HAND = {
    "1a": ((-282, -182), (-236, -136), (-246, -146), (-200, -100)),
    "1b": ((-282, -182), (-236, -136), (-210, -110), (-164, -64)),
    "2a": ((433, 493), (479, 539), (516, 576), (562, 622)),
    "2b": ((433, 493), (479, 539), (433, 493), (479, 539)),
    "3a": ((13, 173), (59, 219), (64, 224), (110, 270)),
    "3b": ((13, 173), (59, 219), (51.25, 211.25), (97.25, 257.25)),
    "4a": ((-452, -362), (-406, -316), (-431, -341), (-385, -295)),
    "4b": ((-452, -362), (-406, -316), (-452, -362), (-406, -316)),
    "5a": ((213, 403), (259, 449), (286, 476), (332, 522)),
    "5b": ((230, 420), (230, 420), (230, 420), (230, 420)),
    "6a": ((173, 293), (219, 339), (590/3, 950/3), (728/3, 1088/3)),
    "6b": ((173, 293), (219, 339), (173, 293), (219, 339)),
}


def _physical(family, intent, p):
    """Solve from the material and void constraints, testing feasibility on each state."""
    brief = BRIEFS[family]
    if any(not lo <= p[k] <= hi for k, (lo, hi) in zip(brief.names, brief.limits, strict=True)):
        raise ValueError("input outside brief")
    left = p["S"]
    length, v = (p[k] for k in brief.names)
    right, a = left + length, intent == "a"
    if family == 1:
        # The short panel is separated in Y. Its right edge is specified in X.
        hi = (left+right)/2 + 45 if a else right - 195
        lo = hi - v
        feasible = length >= 3*v and left < lo < hi < right
    elif family == 2:
        # Material between two open cuts, each of width w.
        middle = right - 360 if a else left + 360
        lo, hi = middle - 30, middle + 30
        feasible = length > 4*v+200 and left < lo-v < lo < hi < hi+v < right
    elif family == 3:
        # The awning rests on the last section of the support and overhangs it.
        lo = right - 90 if a else (left+3*right)/4
        hi = lo + v
        feasible = length >= 2*v and left < lo < right < hi
    elif family == 4:
        # Outer banks and the floor under the open trench must remain.
        middle = (2*left+right)/3 if a else left + 150
        lo, hi = middle-v/2, middle+v/2
        feasible = length > 4*v and left < lo < hi < right and 0 < v/2 < 100
    elif family == 5:
        # The shoulder of the T in b is measured from the fixed world floor.
        joint = right - 120 - 40 if a else 380
        lo, hi = joint-v, joint+40
        feasible = length >= 3*v+120 and left < lo < joint < hi < right
    else:
        # Subtract the boards before distributing the air gaps.
        gap = (length - 4*v)/3 if a else v
        lo = left + v + gap
        hi = lo + 2*v
        feasible = length > 6*v and left+v < lo < hi < right-v
    if not feasible:
        raise ValueError(("invalid physical interval", family, intent, p))
    return lo, hi


def _same(a, b):
    return all(isclose(x, y, rel_tol=0, abs_tol=1e-9) for x, y in zip(a, b, strict=True))


def table():
    result = truth11.table()
    for f, pair in result.items():
        family = int(f)
        origin = ORIGINS[family]
        for intent, rows in pair.items():
            for name in PRIMARY:
                state = rows[name]
                state["inputs"]["S"] = origin
                if not _same(_physical(family, intent, state["inputs"]), (state["lo"], state["hi"])):
                    raise ValueError(("study 11 cell mismatch", f, intent, name))

            for name, hand in zip(MOVED, HAND[f+intent], strict=True):
                parent, delta = SHIFTS[name]
                before = rows[parent]
                p = dict(before["inputs"], S=origin+delta)
                lo, hi = _physical(family, intent, p)
                if not _same((lo, hi), hand):
                    raise ValueError(("hand check", f, intent, name))
                travel = 0 if f+intent == "5b" else delta
                if not _same((lo-before["lo"], hi-before["hi"]), (travel, travel)):
                    raise ValueError(("physical motion", f, intent, name))
                rows[name] = dict(inputs=p, lo=lo, hi=hi)
            if tuple(rows) != ORDER or len({tuple(s["inputs"].items()) for s in rows.values()}) != 12:
                raise ValueError("edit tree")
        if pair["a"]["start"] != pair["b"]["start"] or pair["a"]["x"] == pair["b"]["x"]:
            raise ValueError(("intent separation", f))
    return result
