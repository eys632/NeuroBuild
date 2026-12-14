"""Open persisted solids separately. Section measurements use only final B-Rep geometry."""
import json
from math import cos, pi, radians, sin
import os
from pathlib import Path
import time

import FreeCAD as App
import Part

V = App.Vector
X, Y, Z = V(1, 0, 0), V(0, 1, 0), V(0, 0, 1)
EPS = 1e-5


def intervals(shape, origin, axis):
    hit = shape.common(Part.makeLine(origin - axis * 5000, origin + axis * 5000))
    spans = []
    for edge in hit.Edges:
        values = [(v.Point - origin).dot(axis) for v in edge.Vertexes]
        if max(values) - min(values) > EPS:
            spans.append([min(values), max(values)])
    merged = []
    for a, b in sorted(spans):
        if merged and a <= merged[-1][1] + EPS:
            merged[-1][1] = max(b, merged[-1][1])
        else:
            merged.append([a, b])
    return merged


def plane(shape, point, a, b):
    p = [point + a * u + b * v for u, v in
         [(-5000, -5000), (5000, -5000), (5000, 5000), (-5000, 5000)]]
    return shape.common(Part.Face(Part.makePolygon(p + p[:1])))


def measure(shape, category):
    bbox = shape.optimalBoundingBox(False, False)
    data = dict(valid=shape.isValid() and len(shape.Solids) == 1 and shape.Solids[0].isClosed()
                and shape.Volume > 0, faces=len(shape.Faces), volume=shape.Volume,
                bounds=[bbox.XMin, bbox.XMax, bbox.YMin, bbox.YMax, bbox.ZMin, bbox.ZMax])
    if category in ("length", "opening"):
        y = (bbox.YMin + bbox.YMax) / 2
        # A horizontal ray at the mid-height intersects both pre-registered bores.
        sample_z = (bbox.ZMin + bbox.ZMax) / 2
        coarse = intervals(shape, V(0, y, sample_z), X)
        data.update(area=plane(shape, V(0, y, 0), X, Z).Area, rough=coarse)
        if len(coarse) == 2:
            x = (coarse[0][1] + coarse[1][0]) / 2
            vertical = intervals(shape, V(x, y, 0), Z)
            if len(vertical) == 2:
                z = (vertical[0][1] + vertical[1][0]) / 2
                cuts = [intervals(shape, V(0, d, z), X) for d in (bbox.YMin, y, bbox.YMax)]
                data.update(center=[x, z], sections=cuts, vertical=vertical,
                            remaining=intervals(shape, V(x, 0, z), Y))
    elif category == "section":
        data["rings"] = [dict(z=z, area=plane(shape, Z * z, X, Y).Area,
                              x=intervals(shape, Z * z, X), y=intervals(shape, Z * z, Y))
                         for z in (300, 900, 1500)]
    elif category == "path":
        data["radial"] = []
        for angle in (22.5, 45, 67.5):
            direction = V(cos(radians(angle)), sin(radians(angle)), 0)
            cross = plane(shape, V(), direction, Z)
            data["radial"].append(dict(angle=angle, area=cross.Area,
                                       center=list(cross.CenterOfMass) if cross.Faces else [],
                                       span=intervals(shape, V(), direction)))
    else:
        raise ValueError(category)
    return data


def close(actual, target):
    if isinstance(target, list):
        return (isinstance(actual, list) and len(actual) == len(target)
                and all(close(x, y) for x, y in zip(actual, target)))
    return abs(actual - target) <= .1


def grade(data, category, changed):
    checks = {"valid": data["valid"]}
    if category in ("length", "opening"):
        if category == "length":
            x, z, r, length, h = (3300 if changed else 2100), 300, 60, (3600 if changed else 2400), 600
        else:
            x, z, r, length, h = 1200, 1100, (400 if changed else 250), 2400, 2100
        bounds = [0, length, 0, 200, 0, h]
        area = length * h - pi * r**2
        volume = area * 200
        checks.update(center=close(data.get("center"), [x, z]),
                      area=abs(data["area"] - area) <= 1,
                      horizontal=close(data.get("sections"), [[[0, x-r], [x+r, length]]] * 3),
                      vertical=close(data.get("vertical"), [[0, z-r], [z+r, h]]),
                      clear=data.get("remaining") == [])
    elif category == "section":
        r, inner = (450, 410) if changed else (300, 260)
        bounds = [-r, r, -r, r, 0, 1800]
        area = pi * (r**2 - inner**2)
        volume = area * 1800
        checks.update(area=all(abs(s["area"] - area) <= 1 for s in data["rings"]),
                      section=all(close(s[axis], [[-r, -inner], [inner, r]])
                                  for s in data["rings"] for axis in ("x", "y")))
    else:
        radius = 1800 if changed else 1200
        bounds = [0, radius + 140, 0, radius + 140, -140, 140]
        area = pi * 140**2
        volume = area * pi * radius / 2
        checks.update(area=all(abs(s["area"] - area) <= 1 for s in data["radial"]),
                      center=all(close(s["center"], [radius * cos(radians(s["angle"])),
                                                     radius * sin(radians(s["angle"])), 0])
                                 for s in data["radial"]),
                      radial=all(close(s["span"], [[radius-140, radius+140]])
                                 for s in data["radial"]))
    checks.update(bounds=close(data["bounds"], bounds), volume=abs(data["volume"] - volume) <= 1000)
    return dict(checks=checks, target_volume=volume, target_area=area, target_bounds=bounds,
                passed=all(checks.values()))


def main():
    data = dict(pid=os.getpid(), freecad=App.Version(), occt=Part.OCC_VERSION, documents={})
    counts = dict(originals=0, edited=0, static_rejected_unchanged=0, counterexamples_rejected=0)
    for file in sorted(Path.cwd().glob("*.FCStd")):
        start = time.perf_counter()
        doc = App.openDocument(str(file))
        name = file.stem
        case = {"wrong_x": "length", "film": "opening"}.get(name, name.split("_")[0])
        obs = measure(doc.Result.Shape, case)
        App.closeDocument(doc.Name)
        first, second = grade(obs, case, False), grade(obs, case, True)
        data["documents"][name] = dict(observed=obs, initial=first, edited=second,
                                       load_measure_close_ms=1000 * (time.perf_counter() - start))
        if name in ("wrong_x", "film"):
            bad = second["checks"]
            defect = bad["volume"] and not bad["center"] if name == "wrong_x" else not bad["clear"]
            counts["counterexamples_rejected"] += int(not second["passed"] and defect and obs["valid"])
        elif name.endswith("_static_edited"):
            counts["static_rejected_unchanged"] += int(first["passed"] and not second["passed"])
        elif name.endswith("_edited"):
            counts["edited"] += int(second["passed"] and not first["passed"])
        else:
            counts["originals"] += int(first["passed"] and not second["passed"])
    data["summary"] = counts
    data["expected_outcomes"] = counts == dict(originals=8, edited=4, static_rejected_unchanged=4,
                                                counterexamples_rejected=2)
    Path("readback.json").write_text(json.dumps(data, indent=2, allow_nan=False), encoding="utf8")


if __name__ == "__main__":
    main()
