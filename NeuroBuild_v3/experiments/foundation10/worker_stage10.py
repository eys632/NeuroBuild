"""Independent world-coordinate probes. No command graph or candidate inputs.

The Linux bootstrap runs this file as observe.py in a fresh reader. Importing
the interval routines for offline checks does not load any CAD libraries.
"""

from hashlib import sha256
from itertools import product
import json
import math
import os
from pathlib import Path
import sys


EPS = 1e-7
PROTECTED = [-3000, -1600, 0, -2800, -1450, 300]
MAX_RAYS = 512


def merged(intervals):
    spans = []
    for lo, hi in sorted(intervals):
        if not math.isfinite(lo) or not math.isfinite(hi) or hi < lo:
            raise ValueError("invalid section")
        if hi-lo <= EPS:
            continue
        if spans and lo <= spans[-1][1]+EPS:
            spans[-1][1] = max(spans[-1][1], hi)
        else:
            spans.append([lo, hi])
    return spans


def difference(first, second):
    """Set difference of two lists of merged material intervals."""
    result = []
    for lo, hi in first:
        for a, b in second:
            if hi <= a:
                break
            if b <= lo:
                continue
            if a > lo+EPS:
                result.append([lo, a])
            lo = max(lo, b)
            if lo >= hi:
                break
        if hi > lo+EPS:
            result.append([lo, hi])
    return result


def envelope(boxes):
    return ([min(b[d] for b in boxes) for d in range(3)]
            + [max(b[d] for b in boxes) for d in range(3, 6)])


def _transverse(boxes, axis):
    other = [d for d in range(3) if d != axis]
    cuts = [sorted({b[i] for b in boxes for i in (d, d+3)}) for d in other]
    cells = [[(a, b) for a, b in zip(v, v[1:]) if b-a > EPS] for v in cuts]
    for cell in product(*cells):
        origin = [0, 0, 0]
        for d, (lo, hi) in zip(other, cell):
            origin[d] = (lo+hi)/2
        expected = merged((b[axis], b[axis+3]) for b in boxes
                          if all(b[d] < origin[d] < b[d+3] for d in other))
        yield origin, expected
        # Sample the edges of a through opening away from the exterior faces.
        if not expected:
            for sides in product((0, 1), repeat=2):
                p = list(origin)
                for d, (lo, hi), side in zip(other, cell, sides):
                    inset = min(1., (hi-lo)/4)
                    p[d] = hi-inset if side else lo+inset
                yield p, expected


def probes(boxes):
    """Each axis gets every transverse cell, including empty portions of the envelope."""
    count = 0
    for axis in range(3):
        for origin, expected in _transverse(boxes, axis):
            count += 1
            if count > MAX_RAYS:
                raise ValueError("independent section budget exceeded")
            yield axis, origin, expected


def ray(axis, origin, expected, actual, bounds):
    actual = merged(actual)
    missing, extra = difference(expected, actual), difference(actual, expected)
    endpoints = None
    if len(actual) == len(expected):
        endpoints = max((abs(v-w) for ab, cd in zip(actual, expected)
                         for v, w in zip(ab, cd)), default=0.)
    lo, hi = bounds[axis], bounds[axis+3]
    residual = sum(max(0., min(hi, b)-max(lo, a)) for a, b in extra)
    return dict(axis=axis, origin=origin, expected=expected, actual=actual,
                through=not expected, endpoint_error=endpoints, missing=missing, extra=extra,
                residual=residual, gap=max((b-a for a, b in missing), default=0.))


def _bounds(shape):
    box = shape.optimalBoundingBox(False, False)
    return [box.XMin, box.YMin, box.ZMin, box.XMax, box.YMax, box.ZMax]


def _intersection(shape, other):
    shared = shape.common(other)
    if shared.isNull():
        return 0.
    if not shared.isValid():
        raise ValueError("invalid Boolean intersection")
    volumes = [solid.Volume for solid in shared.Solids]
    if any(v < 0 or not math.isfinite(v) for v in volumes):
        raise ValueError("invalid shared volume")
    return math.fsum(volumes)


def _faces(shape):
    """Record axis, sign and deviation of sampled normals, including sloped faces."""
    for face in shape.Faces:
        u0, u1, v0, v1 = face.ParameterRange
        normals = []
        for a, b in product((.2, .5, .8), repeat=2):
            normal = list(face.normalAt(u0+a*(u1-u0), v0+b*(v1-v0)))
            norm = math.hypot(*normal)
            if not math.isfinite(norm) or norm <= EPS:
                raise ValueError("no face normal")
            axis = max(range(3), key=lambda i: abs(normal[i]))
            angle = math.degrees(math.acos(min(1., abs(normal[axis])/norm)))
            normals.append(dict(axis=axis, sign=1 if normal[axis] > 0 else -1,
                                angle=angle, normal=normal))
        yield dict(bbox=_bounds(face), center=list(face.CenterOfMass), area=face.Area,
                   normals=normals, angle=max(n["angle"] for n in normals))


def _intervals(shape, axis, origin, lo, hi, app, part):
    start, end = list(origin), list(origin)
    start[axis], end[axis] = lo-1., hi+1.
    section = shape.common(part.makeLine(app.Vector(*start), app.Vector(*end)))
    if section.isNull():
        return []
    result = []
    for edge in section.Edges:
        coords = [list(v.Point)[axis] for v in edge.Vertexes]
        if not coords:
            raise ValueError("empty section edge")
        result.append([min(coords), max(coords)])
    return result


def _observe(shape, boxes, app, part):
    """Measure occupancy by BREP intersections. Sections do not assume planar inputs."""
    bounds, goal = _bounds(shape), envelope(boxes)
    pieces = []
    for b in boxes:
        dims = [b[i+3]-b[i] for i in range(3)]
        piece = part.makeBox(*dims, app.Vector(*b[:3]))
        pieces.append(_intersection(shape, piece))
    common = math.fsum(pieces)
    target_volume = math.fsum(math.prod(b[i+3]-b[i] for i in range(3)) for b in boxes)
    # The caller has verified disjoint interiors. Shared boundary faces add no volume.
    if common > min(shape.Volume, target_volume)+max(1e-6, target_volume*1.e-9):
        raise ValueError("inconsistent Boolean volume")
    rays = []
    for axis, origin, expected in probes(boxes):
        lo = min(bounds[axis], goal[axis])
        hi = max(bounds[axis+3], goal[axis+3])
        spans = _intervals(shape, axis, origin, lo, hi, app, part)
        rays.append(ray(axis, origin, expected, spans, goal))
    faces = list(_faces(shape))
    return dict(bbox=bounds, centroid=list(shape.Solids[0].CenterOfMass),
                volume=shape.Volume, common=common, missing=max(0., target_volume-common),
                extra=max(0., shape.Volume-common), rays=rays, faces=faces,
                angle=max(f["angle"] for f in faces), gap=max(r["gap"] for r in rays),
                residual=max(r["residual"] for r in rays), overlap={}, separation={})


def read_shapes(expected, app, part):
    if set(expected) != {"targets"} or not set(expected["targets"]) <= {"o", "j", "k"}:
        raise ValueError("unexpected reader specification")
    shapes, data = {}, {}
    for name, boxes in sorted({**expected["targets"], "u": [PROTECTED]}.items()):
        path = Path(name+".brep")
        signature = sha256(path.read_bytes()).hexdigest()
        shape = part.read(str(path))
        if sha256(path.read_bytes()).hexdigest() != signature:
            raise ValueError("readback file changed")
        solids = 0 if shape.isNull() else len(shape.Solids)
        closed = solids == 1 and shape.Solids[0].isClosed()
        valid = (closed and shape.isValid() and shape.Volume > 0
                 and all(len(getattr(shape, k)) == len(getattr(shape.Solids[0], k))
                         for k in ("Shells", "Faces", "Wires", "Edges", "Vertexes")))
        result = dict(sha256=signature, valid=valid, solids=solids, closed=closed)
        if valid:
            result.update(_observe(shape, boxes, app, part))
            shapes[name] = shape
        data[name] = result
    for a, first in shapes.items():
        for b, second in shapes.items():
            if b <= a or "u" in (a, b):
                continue
            overlap = _intersection(first, second)
            distance = first.distToShape(second)[0]
            for k, other in ((a, b), (b, a)):
                data[k]["overlap"][other] = overlap
                data[k]["separation"][other] = distance
    return data


if __name__ == "__main__":
    # Only the study 9 sandbox can furnish these preloaded modules and reservations.
    if "study_bootstrap" not in sys.modules:
        raise SystemExit("isolated reader only")
    app, part = sys.modules["FreeCAD"], sys.modules["Part"]
    expected = json.loads(Path("expected.json").read_bytes())
    result = dict(pid=os.getpid(), version=[app.Version()[:3], part.OCC_VERSION],
                  objects=read_shapes(expected, app, part))
    with Path("observation.json").open("x", encoding="utf-8") as out:
        json.dump(result, out, allow_nan=False, ensure_ascii=False, separators=(",", ":"))
