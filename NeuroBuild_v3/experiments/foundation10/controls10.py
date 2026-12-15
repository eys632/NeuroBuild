"""Researcher controls only. Never used to construct a request or expected solid."""
from briefs10 import FAULTS
from forms10 import encode


def box(x, y, z, width, depth, height):
    profile = dict(op="rect", origin=[x, y, z], width=width, depth=depth)
    return dict(op="extrude", profile=profile, vector=[0, 0, height])


def combine(a, b):
    return dict(op="union", left=a, right=b)


def cut(a, b):
    return dict(op="cut", base=a, tool=b)


def relation(axis, align, base, offset, size):
    return dict(op="place", axis=axis, align=align, base=base, offset=offset, size=size)


def answer(family, intent, version="reference"):
    """G2 only for reference and faults. Alternatives use the additional scalar."""
    a = intent == "a"
    alt = version == "alternative"
    condition, left, right = {
        1: (">=", "@W", "3*K"), 2: (">", "@L", "4*w+200"),
        3: (">=", "@D", "2*P"), 4: (">", "@D", "4*B"),
        5: (">=", "@H", "120+T*3"), 6: (">", "@H", "6*t"),
    }[family]
    guard = dict(id="gate", op={"strict": ">", "loose": ">="}.get(version, condition),
                 left=left, right=right)
    if family == 1:
        start = "W/2-405-K" if a else "W-645-K"
        if alt:
            start = relation("X", "max", "-450+W/2" if a else "W-450", 45 if a else -195, "@K")
        elif version == "fixed":
            start = "-165-K"
        elif version == "reverse":
            start = "W-450+195-K"
        obj = dict(o=box(-450, -130, 0, "@W", 80, 160), j=box(start, 25, 40, "@K", 70, 200))
    elif family == 2:
        slab = box(120, -150, 15, "@L", 300, 60)
        x1, x2 = ("L-270-w", "L-210") if a else ("450-w", 510)
        if alt:
            mid = "120+L-360" if a else "120+360"
            x1 = relation("X", "max", mid, -30, "@w")
            x2 = relation("X", "min", mid, 30, "@w")
        if version == "half":
            x2 = 480
        l, r = [box(x, -110, 10, "@w", 220, 70) for x in (x1, x2)]
        obj = dict(o=cut(cut(slab, r), l) if alt else cut(cut(slab, l), r))
    elif family == 3:
        base = box(-90, -240, -60, 240, "@D", 60)
        y = "D-330" if a else "3*D/4-240"
        if alt:
            y = relation("Y", "min", "D-240", -90 if a else "-D/4", "@P")
        shade = box(-40, y, 0, 130, "@P", "P/2")
        solid = combine(shade, base) if alt else combine(base, shade)
        if version == "bridge":
            solid = combine(solid, box(-10, "D-230", -50, 40, 20, 50))
        obj = dict(o=solid)
    elif family == 4:
        body = box(-100, -540, 0, 280, "@D", 100)
        floor = "100-B/3" if version == "size" else "100-B/2"
        y = "D/3-540-B/2" if a else "-390-B/2"
        if alt:
            y = relation("Y", "center", -540, "D/3" if a else 150, "@B")
        obj = dict(o=cut(body, box(-110, y, floor, 300, "@B", 100)))
    elif family == 5:
        outer = box(-300, 40, -180, 600, 80, "@H")
        z1, z2 = ("H-340-T", "H-340") if a else ("380-T", 380)
        if alt:
            z1 = relation("Z", "max", "H-180" if a else 380, -160 if a else 0, "@T")
            z2 = relation("Z", "max", "H-180" if a else 380, -120 if a else 40, 40)
        depth = 85 if version == "blind" else 100
        low = box(-80, 30, z1, 160, depth, "@T")
        high = box(-140, 30, z2, 280, depth, 40)
        obj = dict(o=cut(outer, combine(low, high)) if alt else cut(cut(outer, high), low))
    elif family == 6:
        gap = "(H-t*4)/3" if a else "t"
        if version == "ratio":
            gap = "(H-t*4)*2/3"
        mid = relation("Z", "min", "t+70", gap, "2*t") if alt else "70+t+"+gap
        end = relation("Z", "max", 70, "@H", "@t") if alt else "H+70-t"
        obj = dict(o=box(-200, -80, 70, 400, 230, "@t"), j=box(-160, -80, mid, 320, 230, "t*2"),
                   k=box(-120, -80, end, 240, 230, "@t"))
    else:
        raise ValueError("family")
    names = reversed(obj) if alt else obj
    return encode([guard]+[dict(id=k, **obj[k]) for k in names]).decode()


def calibration():
    for f in range(1, 7):
        for i in "ab":
            for kind in ("reference", "alternative"):
                yield f, i, kind, None
    for f, i, kind, step, _ in FAULTS:
        yield f, i, kind, step
