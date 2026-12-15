"""Synthetic occupancy for already parsed, axis-aligned F2 controls.

Each output is a separate set of boxes with disjoint interiors. Shared faces
have zero volume. Nothing here determines whether an edit is admissible, a
solid is connected, or a CAD kernel can construct or reopen it.
"""
from math import cos, isfinite, radians, sin
from operator import add, mul, sub, truediv


MATH = {"+": add, "-": sub, "*": mul, "/": truediv}


def _subtract(box, tool):
    """Peel off the six possible slabs outside the intersection, once each."""
    low = [max(a, b) for a, b in zip(box[:3], tool[:3])]
    high = [min(a, b) for a, b in zip(box[3:], tool[3:])]
    if any(a >= b for a, b in zip(low, high)):
        yield box
        return
    core = list(box)
    for i in range(3):
        if core[i] < low[i]:
            piece = core.copy()
            piece[i+3] = low[i]
            yield tuple(piece)
            core[i] = low[i]
        if core[i+3] > high[i]:
            piece = core.copy()
            piece[i] = high[i]
            yield tuple(piece)
            core[i+3] = high[i]


def _cut(base, tools):
    for tool in tools:
        base = [piece for box in base for piece in _subtract(box, tool)]
    return base


def _number(value):
    if type(value) not in (int, float) or not isfinite(value):
        raise ValueError("finite scalar required")
    return value


def cells(rows, inputs, outputs):
    """Evaluate numeric references and rectangular set operations only. Ignore guards."""
    values = {k: _number(v) for k, v in inputs.items()}
    profiles, solids, names = {}, {}, set(values)

    def ref(table, arg):
        if type(arg) is not str or not arg.startswith("@") or arg[1:] not in table:
            raise ValueError("wrong or unresolved reference")
        return table[arg[1:]]

    def scalar(x):
        return ref(values, x) if type(x) is str else _number(x)

    def vector(v):
        x, y, z = v
        return scalar(x), scalar(y), scalar(z)

    for key, (op, *args) in rows:
        if key in names:
            raise ValueError("duplicate binding")
        names.add(key)
        if op in (">", "<", ">=", "<="):
            continue
        if op in MATH:
            a, b = args
            values[key] = _number(MATH[op](scalar(a), scalar(b)))
        elif op in ("sin", "cos"):
            angle, = args
            values[key] = (sin if op == "sin" else cos)(radians(scalar(angle)))
        elif op == "rect":
            origin, width, depth = args
            x, y, z = vector(origin)
            w, d = scalar(width), scalar(depth)
            if w <= 0 or d <= 0:
                raise ValueError("nonpositive profile")
            profiles[key] = x, y, z, w, d
        elif op == "extrude":
            profile, direction = args
            x, y, z, w, d = ref(profiles, profile)
            dx, dy, dz = vector(direction)
            if dx or dy or not dz:
                raise ValueError("only nonzero Z sweeps")
            solids[key] = [(x, y, min(z, z+dz), x+w, y+d, max(z, z+dz))]
        elif op == "translate":
            source, delta = args
            shift = vector(delta) * 2
            solids[key] = [tuple(a+b for a, b in zip(box, shift)) for box in ref(solids, source)]
        elif op in ("union", "cut"):
            left, right = args
            a, b = ref(solids, left), ref(solids, right)
            # Keep the entire left operand and only the new material on the right.
            solids[key] = a + _cut(b, a) if op == "union" else _cut(a, b)
        else:
            raise ValueError("operation outside the rectangular simulator")
        for box in solids.get(key, ()):
            if not all(isfinite(x) for x in box) or any(box[i] >= box[i+3] for i in range(3)):
                raise ValueError("degenerate cell")
    if any(name not in solids for name in outputs):
        raise ValueError("missing solid output")
    return {name: [list(box) for box in sorted(solids[name])] for name in outputs}
