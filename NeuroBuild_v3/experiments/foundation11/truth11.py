"""Expected intervals from study 10 material cells, isolated from response parsing."""
from math import isclose

import paths11  # registers the pinned study 10 modules
from briefs10 import states
from oracle10 import legal, occupancy


ORDER = ("start", "x", "xy", "ux", "home1", "y", "yx", "uy", "home2",
         "extra1", "extra2", "edge", "near")

# Independent hand calculation in mm, from the two requests in each family.
# Columns are the common initial interval, x for a, and x for b.
HAND = {
    1: ((-265, -165), (-229, -129), (-193, -93)),
    2: ((450, 510), (533, 593), (450, 510)),
    3: ((30, 190), (81, 241), (68.25, 228.25)),
    4: ((-435, -345), (-414, -324), (-435, -345)),
    5: ((230, 420), (303, 493), (230, 420)),
    6: ((190, 310), (641/3, 1001/3), (190, 310)),
}


def _ends(family, cells):
    if family == 1:
        panel, = cells["j"]
        return panel[0], panel[3]
    if family == 2:
        # Material *between* the two voids in the central band.
        front, rear, left, web, right = cells["o"]
        if not left[3] < web[0] < web[3] < right[0]:
            raise ValueError("expected two separate vents")
        return web[0], web[3]
    if family == 3:
        support, awning = cells["o"]
        return awning[1], awning[4]
    if family == 4:
        # Void between the banks, measured above the channel floor.
        floor, low_bank, high_bank = cells["o"]
        return low_bank[4], high_bank[1]
    if family == 5:
        # The central vertical line is empty from the sill up to the lintel.
        # The change of opening width is an interior line, not an endpoint.
        sill, lintel, *sides = cells["o"]
        if any(side[0] <= 0 <= side[3] for side in sides):
            raise ValueError("blocked centre line of opening")
        return sill[5], lintel[2]
    if family == 6:
        board, = cells["j"]
        return board[2], board[5]
    raise ValueError("unknown family")


def _verify(family, intent, rows):
    if tuple(rows) != ORDER or len({tuple(r["inputs"].items()) for r in rows.values()}) != 8:
        raise ValueError(("valid edit tree changed", family, intent))
    for name, other in (("ux", "x"), ("uy", "y"), ("yx", "xy"),
                        ("home1", "start"), ("home2", "start")):
        if rows[name] != rows[other]:
            raise ValueError(("same inputs gave different interval", family, intent, name))
    initial, xa, xb = HAND[family]
    for name, wanted in (("start", initial), ("x", xa if intent == "a" else xb)):
        actual = rows[name]
        if not (xa != xb and all(isclose(actual[k], n, rel_tol=0, abs_tol=1e-9)
                                for k, n in zip(("lo", "hi"), wanted, strict=True))):
            raise ValueError(("independent hand check", family, intent, name))


def table():
    """Keep path labels and repeated inputs for replay without counting them as trials."""
    result = {}
    for family in range(1, 7):
        pair = result[str(family)] = {}
        for intent in ("a", "b"):
            rows = pair[intent] = {}
            for name, node in states(family).items():
                p = node["inputs"]
                if legal(family, p) != (node["role"] != "invalid"):
                    raise ValueError(("validity disagreement", family, name))
                if node["role"] == "invalid":
                    continue
                lo, hi = _ends(family, occupancy(family, intent, p))
                if not lo < hi:
                    raise ValueError(("empty interval", family, intent, name))
                rows[name] = dict(inputs=p, lo=lo, hi=hi)
            _verify(family, intent, rows)
    return result
