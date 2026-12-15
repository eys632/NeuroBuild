"""Independent, numeric comparison of measured BREP evidence with material boxes.

synthetic() is an offline rectangular observation double. judge() never calls it,
the command interpreter, or the reference-design builder.
"""

from hashlib import sha256
from itertools import combinations, product
import json
import math
import re

if __package__:
    from .cad10 import ToolError, _targets, reader
else:
    from cad10 import ToolError, _targets, reader


LENGTH, ANGLE, FRACTION, THROUGH = .05, .01, .0001, .01
EPS = 1.e-7


def need(ok, detail):
    if not ok:
        raise ToolError("measurement integrity: " + detail)


def numeric(value):
    return type(value) in (int, float) and math.isfinite(value)


def near(x, y):
    return numeric(x) and numeric(y) and math.isclose(x, y, rel_tol=1.e-10, abs_tol=EPS)


def array(values, n):
    return type(values) in (tuple, list) and len(values) == n and all(map(numeric, values))


def vector_equal(a, b):
    return len(a) == len(b) and all(near(v, w) for v, w in zip(a, b))


def _target(targets):
    data = json.loads(json.dumps(targets, allow_nan=False))
    _targets(data)
    return data


def _volume(b):
    return math.prod(b[d+3]-b[d] for d in range(3))


def _measure(cells):
    volume = math.fsum(map(_volume, cells))
    center = [math.fsum(_volume(b)*(b[d]+b[d+3])/2 for b in cells)/volume for d in range(3)]
    bbox = [min(b[d] for b in cells) for d in range(3)]
    bbox += [max(b[d] for b in cells) for d in range(3, 6)]
    return volume, center, bbox


def _shared(a, b):
    return math.fsum(math.prod(max(0., min(x[d+3], y[d+3])-max(x[d], y[d])) for d in range(3))
                     for x, y in product(a, b))


def _separation(a, b):
    return min(math.hypot(*(max(0., x[d]-y[d+3], y[d]-x[d+3]) for d in range(3)))
               for x, y in product(a, b))


def _partition(boxes):
    """Cover a union with occupied cells of the common coordinate grid.

    Internal seams have no exposed face. A joint must share positive area.
    """
    need(0 < len(boxes) <= 512, "box count")
    for box in boxes:
        need(array(box, 6) and all(box[d+3]-box[d] > EPS for d in range(3)), "box extent")
    planes = [sorted({b[k] for b in boxes for k in (d, d+3)}) for d in range(3)]
    need(math.prod(len(p)-1 for p in planes) <= 8192, "synthetic grid budget")
    index = [{v: i for i, v in enumerate(p)} for p in planes]
    occupied = set()
    for b in boxes:
        occupied.update(product(*(range(index[d][b[d]], index[d][b[d+3]]) for d in range(3))))

    def shifted(cell, axis, sign):
        key = list(cell)
        key[axis] += sign
        return tuple(key)

    cells, faces = [], []
    for cell in sorted(occupied):
        box = [planes[d][cell[d]+end] for end in (0, 1) for d in range(3)]
        cells.append(box)
        for axis, sign in product(range(3), (-1, 1)):
            if shifted(cell, axis, sign) not in occupied:
                face = box[:]
                level = box[axis+(3 if sign > 0 else 0)]
                face[axis] = face[axis+3] = level
                faces.append((axis, sign, face))

    components = 0
    while occupied:
        components += 1
        stack = [occupied.pop()]
        while stack:
            cell = stack.pop()
            for axis, sign in product(range(3), (-1, 1)):
                adjacent = shifted(cell, axis, sign)
                if adjacent in occupied:
                    occupied.remove(adjacent)
                    stack.append(adjacent)
    return cells, faces, components


def _line(boxes, axis, origin):
    """Independent analytic intersection, with abutting intervals combined."""
    ordered = sorted((b[axis], b[axis+3]) for b in boxes
                     if all(b[d]-EPS <= origin[d] <= b[d+3]+EPS for d in range(3) if d != axis))
    result = []
    for a, b in ordered:
        if result and result[-1][1]+EPS >= a:
            result[-1][1] = max(result[-1][1], b)
        else:
            result.append([a, b])
    return result


def _synthetic_face(axis, sign, face):
    direction = [0., 0., 0.]
    direction[axis] = sign
    return dict(bbox=face, center=[(face[d]+face[d+3])/2 for d in range(3)],
                area=math.prod(face[d+3]-face[d] for d in range(3) if d != axis), angle=0.,
                normals=[dict(axis=axis, sign=sign, normal=direction[:], angle=0.) for _ in range(9)])


def synthetic(targets, actual=None):
    """Use independent occupied-cell arithmetic, never a CAD job or a model response."""
    targets = _target(targets)
    actual = targets if actual is None else actual
    need(actual.keys() == targets.keys(), "synthetic object set")
    out, partitions = {}, {}
    for name, boxes in targets.items():
        cells, surfaces, n = _partition(actual[name])
        partitions[name] = cells
        volume, center, bbox = _measure(cells)
        shared = _shared(boxes, cells)
        target_volume, _, extent = _measure(boxes)
        rays = [reader.ray(axis, p, _line(boxes, axis, p), _line(cells, axis, p), extent)
                for axis, p, _ in reader.probes(boxes)]
        signature = sha256(json.dumps(cells, allow_nan=False).encode()).hexdigest()
        out[name] = dict(synthetic=True, sha256="synthetic:"+signature, valid=n == 1,
                         closed=True, solids=n, volume=volume, centroid=center, bbox=bbox,
                         common=shared, missing=max(0., target_volume-shared), extra=max(0., volume-shared),
                         angle=0., faces=[_synthetic_face(*s) for s in surfaces], rays=rays,
                         residual=max(r["residual"] for r in rays), gap=max(r["gap"] for r in rays),
                         overlap={}, separation={})
    for a, b in combinations(out, 2):
        shared, separation = _shared(partitions[a], partitions[b]), _separation(partitions[a], partitions[b])
        for name, other in ((a, b), (b, a)):
            out[name]["overlap"][other] = shared
            out[name]["separation"][other] = separation
    return out


def _surface_metrics(o, patches, check):
    # Plane coverage in both directions. A split coplanar face has the same
    # signed plane, so no identity, face count or vertex-order test is used.
    goal = {(d, sign, b[d]) for d, sign, b in patches}
    planes, angles = set(), []
    need(type(o["faces"]) is list and o["faces"], "missing faces")
    for f in o["faces"]:
        bounds, center = f["bbox"], f["center"]
        need(array(bounds, 6) and array(center, 3) and numeric(f["area"]) and f["area"] > 0,
             "face geometry")
        for d in range(3):
            need(bounds[d]-EPS <= center[d] <= bounds[d+3]+EPS, "face center")
        samples = f["normals"]
        need(len(samples) == 9, "normal samples")
        values = []
        for point in samples:
            v = point["normal"]
            need(array(v, 3) and near(math.hypot(*v), 1), "unit normal")
            d = max(range(3), key=lambda i: abs(v[i]))
            sign = 1 if v[d] > 0 else -1
            angle = math.degrees(math.atan2(math.hypot(*(v[i] for i in range(3) if i != d)), abs(v[d])))
            need(point["axis"] == d and point["sign"] == sign and
                 math.isclose(point["angle"], angle, rel_tol=0, abs_tol=2.e-6), "normal direction")
            values.append(point["angle"])
            planes.update((d, sign, z) for z in (bounds[d], bounds[d+3]))
        need(near(f["angle"], max(values)), "face angle")
        angles.append(f["angle"])
    need(near(o["angle"], max(angles)), "maximum face angle")
    check("직교축 이탈", o["angle"], 0, "°", ANGLE)
    for label, left, right in (("실측 면", planes, goal), ("기대 면", goal, planes)):
        for d, sign in product(range(3), (-1, 1)):
            lhs = [z for i, s, z in left if i == d and s == sign]
            rhs = [z for i, s, z in right if i == d and s == sign]
            if not lhs:
                continue
            text = f"{label} {'+' if sign > 0 else '-'}{'XYZ'[d]}"
            if not rhs:
                check(text+" 대응", 0, 1, "개", 0)
            else:
                check(text+" 위치 오차", max(min(abs(x-y) for y in rhs) for x in lhs), 0)


def _spans(rows):
    need(type(rows) is list and all(array(r, 2) and r[0] < r[1] for r in rows), "interval")
    need(all(a[1] < b[0] for a, b in zip(rows, rows[1:])), "non-merged intervals")


def _same_intervals(a, b):
    return len(a) == len(b) and all(vector_equal(s, t) for s, t in zip(a, b))


def _subtract(first, second):
    # Independent check of measured interval differences via sorted breakpoints.
    result = []
    for lo, hi in first:
        cuts = sorted({lo, hi, *(x for segment in second for x in segment if lo < x < hi)})
        for a, b in zip(cuts, cuts[1:]):
            if b-a > EPS and not any(x <= (a+b)/2 <= y for x, y in second):
                result.append([a, b])
    return result


def _line_metrics(o, boxes, extent, check):
    rays = o["rays"]
    samples = list(reader.probes(boxes))
    need(len(rays) == len(samples) > 0, "section coverage")
    residuals, gaps = [], []
    for i, (ray, (axis, origin, _)) in enumerate(zip(rays, samples)):
        label = f"{'XYZ'[axis]} 측선 {i+1}"
        expected, actual = _line(boxes, axis, origin), ray["actual"]
        for field in ("actual", "expected", "extra", "missing"):
            _spans(ray[field])
        need(axis == ray["axis"] and vector_equal(origin, ray["origin"])
             and _same_intervals(expected, ray["expected"])
             and ray["through"] is (not expected), "section target")
        missing, extra = _subtract(expected, actual), _subtract(actual, expected)
        need(_same_intervals(missing, ray["missing"]) and _same_intervals(extra, ray["extra"]),
             "section subtraction")
        gap = max((b-a for a, b in missing), default=0.)
        lo, hi = extent[axis], extent[axis+3]
        residual = math.fsum(max(0., min(b, hi)-max(a, lo)) for a, b in extra)
        need(near(ray["residual"], residual) and near(ray["gap"], gap), "section lengths")
        residuals.append(residual)
        gaps.append(gap)
        if len(expected) == len(actual):
            err = max((abs(x-y) for s, t in zip(actual, expected) for x, y in zip(s, t)), default=0.)
            need(near(ray["endpoint_error"], err), "endpoint summary")
            check(label+" 끝점 오차", err, 0)
            for j, (s, t) in enumerate(zip(actual, expected)):
                check(f"{label} 재료 길이 {j+1}", s[1]-s[0], t[1]-t[0])
                if j:
                    check(f"{label} 빈 길이 {j}", s[0]-actual[j-1][1], t[0]-expected[j-1][1])
        else:
            need(ray["endpoint_error"] is None, "unmatched interval endpoints")
            if expected:
                check(label+" 재료 구간 수", len(actual), len(expected), "개", 0)
        if not expected:
            check(label+" 관통부 잔류", residual, 0, "mm", THROUGH)
    need(near(max(gaps), o["gap"]) and near(max(residuals), o["residual"]), "section maxima")


def _check_objects(targets, observations):
    need(observations.keys() == targets.keys(), "object set")
    need(len({r.get("synthetic", False) for r in observations.values()}) == 1, "mixed evidence")
    errors = []
    for name, boxes in targets.items():
        o = observations[name]

        def check(label, actual, target, unit="mm", tol=LENGTH):
            need(numeric(actual) and numeric(target), "non-finite measurement")
            if abs(actual-target) > tol+1.e-10:
                errors.append(dict(object=name, label=label, actual=actual, target=target,
                                   unit=unit, tolerance=tol))

        prefix = "synthetic:" if o.get("synthetic") else ""
        need(re.fullmatch(prefix+r"[0-9a-f]{64}", o["sha256"]), "object signature")
        need(type(o["valid"]) is bool and type(o["closed"]) is bool
             and type(o["solids"]) is int and o["solids"] >= 0, "solid status")
        check("유효성", int(o["valid"]), 1, "", 0)
        check("닫힘", int(o["closed"]), 1, "", 0)
        check("입체 수", o["solids"], 1, "개", 0)
        if not o["valid"] or not o["closed"] or o["solids"] != 1:
            continue
        _, patches, components = _partition(boxes)
        need(components == 1, "disconnected expectation")
        volume, center, bbox = _measure(boxes)
        need(array(o["bbox"], 6) and array(o["centroid"], 3), "observed bounds or centroid")
        for d, axis in enumerate("XYZ"):
            lo, hi = o["bbox"][d], o["bbox"][d+3]
            need(lo < hi and lo-EPS <= o["centroid"][d] <= hi+EPS, "object bounds")
            check(axis+" 최소", lo, bbox[d])
            check(axis+" 최대", hi, bbox[d+3])
            check(axis+" 길이", hi-lo, bbox[d+3]-bbox[d])
            check(axis+" 질량 중심", o["centroid"][d], center[d])
        need(all(numeric(o[k]) and o[k] >= 0 for k in ("volume", "common", "missing", "extra"))
             and o["volume"] > 0 and near(o["common"]+o["extra"], o["volume"])
             and near(o["common"]+o["missing"], volume), "Boolean volume balance")
        for label, field, target in (("재료 체적", "volume", volume),
                                     ("누락 체적", "missing", 0), ("잉여 체적", "extra", 0)):
            check(label, o[field], target, "mm³", volume*FRACTION)
        _surface_metrics(o, patches, check)
        _line_metrics(o, boxes, bbox, check)
        others = set(targets) - {name}
        need(o["overlap"].keys() == o["separation"].keys() == others, "object pair coverage")
        for other in sorted(others):
            if other <= name:
                continue
            gap = _separation(boxes, targets[other])
            need(gap > 0, "separated outputs required")
            for field in ("separation", "overlap"):
                val = o[field][other]
                need(near(val, observations[other][field][name]) and val >= 0, "asymmetric pair")
            check(other+"와 최단 거리", o["separation"][other], gap)
            check(other+"와 중첩 체적", o["overlap"][other], 0, "mm³", 0)
            check(other+"와 분리", int(o["separation"][other] > 0), 1, "", 0)
    return errors


def judge(targets, observation):
    """Return physical discrepancies. Incomplete or inconsistent evidence is a ToolError."""
    try:
        return _check_objects(_target(targets), observation)
    except ToolError:
        raise
    except (TypeError, KeyError, AttributeError, ValueError, IndexError, ArithmeticError) as exc:
        raise ToolError("malformed measurement data") from exc
