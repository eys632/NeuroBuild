"""Independent integration of the actual radial section boundaries, with calibration."""
import json
from math import cos, fsum, pi, radians, sin
import os
from pathlib import Path
import runpy

import FreeCAD as App
import Part

V = App.Vector
probes = runpy.run_path("readback.py")


def polygon_area(wire, axis, n):
    points = wire.discretize(Number=n + 1)
    assert len(points) == n + 1 and (points[0] - points[-1]).Length < 1e-5
    xy = [(p.dot(axis), p.z) for p in points]
    return abs(fsum(a*d - b*c for (a,b), (c,d) in zip(xy, xy[1:]))) / 2


def integral(face, axis):
    assert len(face.Wires) == 1 and face.OuterWire.isClosed()
    areas = [polygon_area(face.OuterWire, axis, n) for n in (2048, 4096, 8192)]
    converges = abs(areas[2] - areas[1]) <= .1 and abs(areas[2] - areas[1]) < abs(areas[1] - areas[0])
    return dict(areas=areas, converges=converges, occt_area=face.Area)


def main():
    baseline = json.loads(Path("readback.json").read_bytes())
    data = dict(pid=os.getpid(), freecad=App.Version(), occt=Part.OCC_VERSION, calibration=[], documents={})
    assert data["freecad"] == baseline["freecad"] and data["occt"] == baseline["occt"]
    for radius in (140., 140.01):
        face = Part.Face(Part.Wire([Part.makeCircle(radius, V(), V(0, 1, 0))]))
        trial = integral(face, V(1, 0, 0))
        measured = trial["areas"][-1]
        assert trial["converges"] and abs(measured-pi*radius**2) <= .1
        assert (abs(measured-pi*140**2) <= 1) == (radius == 140)
        data["calibration"].append(dict(radius=radius, **trial))

    counts = dict(originals=0, edited=0, static_rejected_unchanged=0, counterexamples_rejected=0)
    for name, original in baseline["documents"].items():
        file = Path.cwd() / (name + ".FCStd")
        doc = App.openDocument(str(file))
        case = {"wrong_x": "length", "film": "opening"}.get(name, name.split("_")[0])
        shape = doc.Result.Shape
        obs = probes["measure"](shape, case)
        grade = probes["grade"]
        for key in ("initial", "edited"):
            assert grade(obs, case, key == "edited")["checks"] == original[key]["checks"]
        if case == "path":
            for section in obs["radial"]:
                theta = radians(section["angle"])
                axis = V(cos(theta), sin(theta), 0)
                cross = probes["plane"](shape, V(), axis, V(0, 0, 1))
                assert len(cross.Faces) == 1
                section["quadrature"] = integral(cross.Faces[0], axis)
                assert section["quadrature"]["converges"]
                section["area"] = section["quadrature"]["areas"][-1]
        App.closeDocument(doc.Name)
        first, second = grade(obs, case, False), grade(obs, case, True)
        data["documents"][name] = dict(observed=obs, initial=first, edited=second)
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
    Path("recheck.json").write_text(json.dumps(data, indent=2, allow_nan=False), encoding="utf8")


if __name__ == "__main__":
    main()
