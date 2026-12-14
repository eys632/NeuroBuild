"""Create initial feature graphs, unlinked shape controls and two geometric counterexamples."""
import json
import os
from pathlib import Path
import time

import FreeCAD as App
import Part

V = App.Vector


def cut(doc, base, tool):
    result = doc.addObject("Part::Cut", "Result")
    result.Base, result.Tool = base, tool
    base.Visibility = tool.Visibility = False


def panel(doc, case):
    length_edit = case in ("length", "wrong_x")
    plate = doc.addObject("Part::Box", "Plate")
    plate.Length = 3600 if case == "wrong_x" else 2400
    plate.Width, plate.Height = 200, 600 if length_edit else 2100
    bore = doc.addObject("Part::Cylinder", "Bore")
    bore.Radius = 60 if length_edit else 400 if case == "film" else 250
    bore.Height = 219.5 if case == "film" else 240
    origin = V(2100 if length_edit else 1200, -20, 300 if length_edit else 1100)
    bore.Placement = App.Placement(origin, App.Rotation(V(1, 0, 0), -90))
    if case == "length":
        bore.setExpression("Placement.Base.x", "Plate.Length - 300 mm")
    cut(doc, plate, bore)


def pipe(doc):
    profile = doc.addObject("Part::Circle", "Profile")
    profile.Radius = 300
    outer = doc.addObject("Part::Extrusion", "Outer")
    outer.Base = profile
    outer.Dir = V(0, 0, 1800)
    outer.Solid = True
    profile.Visibility = False
    bore = doc.addObject("Part::Cylinder", "Bore")
    bore.setExpression("Radius", "Profile.Radius - 40 mm")
    bore.Height = 1840
    bore.Placement = App.Placement(V(0, 0, -20), App.Rotation())
    cut(doc, outer, bore)


def bend(doc):
    torus = doc.addObject("Part::Torus", "Result")
    torus.Radius1, torus.Radius2, torus.Angle3 = 1200, 140, 90


def save(doc, name):
    doc.recompute()
    doc.Result.Visibility = True
    assert not doc.Result.Shape.isNull() and all("Invalid" not in o.State for o in doc.Objects)
    doc.saveAs(str(Path.cwd() / (name + ".FCStd")))
    App.closeDocument(doc.Name)


def main():
    assert Path("inputs.json").exists() and not list(Path.cwd().glob("*.FCStd"))
    metadata = dict(pid=os.getpid(), freecad=App.Version(), occt=Part.OCC_VERSION)
    assert metadata["freecad"][:2] == ["26", "3"]
    Path("version.json").write_text(json.dumps(metadata, indent=2), encoding="utf8")
    for case, number in [("length", 2400), ("section", 300), ("path", 1200), ("opening", 250),
                         ("wrong_x", None), ("film", None)]:
        start = time.perf_counter()
        doc = App.newDocument("Original")
        if case == "section":
            pipe(doc)
        elif case == "path":
            bend(doc)
        else:
            panel(doc, case)
        doc.recompute()
        if number is not None:
            control = App.newDocument("Control")
            feature = control.addObject("Part::Feature", "Result")
            feature.Shape = doc.Result.Shape.copy()
            feature.addProperty("App::PropertyLength", "RequestedValue", "Control")
            feature.RequestedValue = number
            save(control, case + "_static")
        save(doc, case)
        print(case, "create with controls and save ms", (time.perf_counter() - start) * 1000)


if __name__ == "__main__":
    main()
