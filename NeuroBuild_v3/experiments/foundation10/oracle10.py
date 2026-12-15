"""Independent measurements expressed as non-overlapping material cells.

No model, place, F2 or reference builder is imported. A cell lists two
opposite corners, with material on the positive side of the first corner.
"""
from itertools import product
from math import prod


def legal(family, p):
    return {
        1: lambda: p["W"] >= 3*p["K"],
        2: lambda: (p["L"]-200)/4 > p["w"],
        3: lambda: p["P"] <= p["D"]/2,
        4: lambda: p["B"] < p["D"]/4,
        5: lambda: (p["H"]-120)/3 >= p["T"],
        6: lambda: p["t"] < p["H"]/6,
    }[family]()


def occupancy(family, intent, p):
    """Return physical material only. Coordinates also exist for invalid inputs."""
    if intent not in ("a", "b"):
        raise ValueError("intent")
    first = intent == "a"
    if family == 1:
        right = p["W"]-450
        j_end = (right-450)/2+45 if first else right-195
        return {"o": [[-450, -130, 0, right, -50, 160]],
                "j": [[j_end-p["K"], 25, 40, j_end, 95, 240]]}
    if family == 2:
        x = p["L"]+120
        m = x-360 if first else 480
        w = p["w"]
        # Front and back strips + left, web and right in the opening band.
        return {"o": [[120, -150, 15, x, -110, 75], [120, 110, 15, x, 150, 75],
                      [120, -110, 15, m-30-w, 110, 75], [m-30, -110, 15, m+30, 110, 75],
                      [m+30+w, -110, 15, x, 110, 75]]}
    if family == 3:
        back = p["D"]-240
        contact = 90 if first else p["D"]/4
        front = back-contact
        return {"o": [[-90, -240, -60, 150, back, 0],
                      [-40, front, 0, 90, front+p["P"], p["P"]/2]]}
    if family == 4:
        end = p["D"]-540
        center = (end-1080)/3 if first else -390
        r = p["B"]/2
        return {"o": [[-100, -540, 0, 180, end, 100-r],
                      [-100, -540, 100-r, 180, center-r, 100],
                      [-100, center+r, 100-r, 180, end, 100]]}
    if family == 5:
        roof = p["H"]-180
        joint = roof-160 if first else 380
        bands = [(joint-p["T"], joint, 80), (joint, joint+40, 140)]
        sides = [[a, 40, lo, b, 120, hi] for lo, hi, half in bands
                 for a, b in ((-300, -half), (half, 300))]
        return {"o": [[-300, 40, -180, 300, 120, joint-p["T"]],
                      [ -300, 40, joint+40, 300, 120, roof], *sides]}
    if family == 6:
        t, top = p["t"], 70+p["H"]
        free = p["H"]-4*t
        above = 2*free/3 if first else free-t
        high = top-t-above
        return {"o": [[-200, -80, 70, 200, 150, 70+t]],
                "j": [[-160, -80, high-2*t, 160, 150, high]],
                "k": [[-120, -80, top-t, 120, 150, top]]}
    raise ValueError("family")


def intersection(a, b):
    return prod(max(0, min(a[i+3], b[i+3])-max(a[i], b[i])) for i in range(3))


def differences(a, b):
    common = sum(intersection(c, d) for c, d in product(a, b))
    return sum(intersection(c, c) for c in a)-common, sum(intersection(d, d) for d in b)-common


# Independent hand checks: first moving feature at start, x, xy, y.
# 1 right end, 2 web midpoint, 3 leading edge, 4 groove lower Y edge,
# 5 lower Z of aperture, 6 middle board lower Z.
HAND = {
    1: ((-165, -129, -129, -165), (-165, -93, -93, -165)),
    2: ((480, 563, 563, 480), (480, 480, 480, 480)),
    3: ((30, 81, 81, 30), (30, 68.25, 68.25, 30)),
    4: ((-435, -414, -418.5, -439.5), (-435, -435, -439.5, -439.5)),
    5: ((230, 303, 276, 203), (230, 230, 203, 203)),
    6: ((190, 641/3, 646/3, 575/3), (190, 190, 180, 180)),
}


def witness(family, target):
    o = target["o"]
    return {1: lambda: target["j"][0][3], 2: lambda: (o[3][0]+o[3][3])/2,
            3: lambda: o[1][1], 4: lambda: o[1][4], 5: lambda: o[0][5],
            6: lambda: target["j"][0][2]}[family]()
