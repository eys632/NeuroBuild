"""Trusted, deterministic tests for the Part workbench. Never load arbitrary documents.
Use only the bundled Python and the new directory created by run_cad.py.
"""
import json
import os
import sys
from pathlib import Path

import FreeCAD as App
import Part

V = App.Vector
root = Path(os.environ["NB_CAD_TRIAL"])
step = sys.argv[-1]
assert (root / "protocol.md").is_file() and step in ("kernel", "create", "reopen")
tol = .1
eps = .00001


def log(row):
    with (root / (step + ".jsonl")).open("a", encoding="utf8") as f:
        f.write(json.dumps(row, ensure_ascii=False, allow_nan=False) + "\n")


def eq(a, b):
    return len(a) == len(b) and all(abs(u - v) <= tol for u, v in zip(a, b))


def voids(shape, p, q, axis):
    """Intersect a finite line with the actual solid. Report gaps between solid intervals."""
    part = shape.common(Part.makeLine(V(*p), V(*q)))
    material = []
    segments = []
    for edge in part.Edges:
        v = [t.Point[axis] for t in edge.Vertexes]
        if v and max(v) - min(v) > eps:
            segments.append([min(v), max(v)])
    for a, b in sorted(segments):
        if material and material[-1][1] + eps >= a:
            material[-1][1] = max(b, material[-1][1])
        else:
            material.append([a, b])
    if not material:
        raise ValueError("Line misses the wall")
    return [[a[1], b[0]] for a, b in zip(material, material[1:])]


def section(world, angle):
    """No access to wall length input, cutter, its expression, or expected center."""
    assert world.isValid() and len(world.Solids) == 1
    b = world.BoundBox
    bounds = [b.XMin, b.XMax, b.YMin, b.YMax, b.ZMin, b.ZMax]
    local = world.copy()
    if angle:
        local.rotate(V(0, 0, 0), V(0, 0, 1), -angle)
    d = local.BoundBox
    length = d.XLength
    assert eq(bounds, [-200, 0, 0, length, 0, 3000] if angle else [0, length, 0, 200, 0, 3000])
    plane = Part.makePlane(length + 400, 600, V(-200, -200, 1400))
    cross = local.common(plane)
    cuts = [voids(local, (-100, y, 1400), (length + 100, y, 1400), 0)
            for y in (0, 100, 200)]
    single = all(len(g) == 1 for g in cuts)
    gap = cuts[1][0] if len(cuts[1]) == 1 else None
    center = sum(gap) / 2 if gap else None
    width = gap[1] - gap[0] if gap else None
    levels = voids(local, (center, 100, -100), (center, 100, 3100), 2) if gap else []
    through = (single and all(eq(g[0], gap) for g in cuts) and len(cross.Faces) == 2
               and abs(cross.Area - (length - width) * d.YLength) < .01)
    return dict(world_bounds=bounds, length=length, section_area_mm2=cross.Area,
                faces=len(cross.Faces), measured_intervals=cuts, center=center, width=width,
                through=through, z_open=levels, removed_m3=(d.XLength*d.YLength*d.ZLength-local.Volume)/1e9)


def grade(m, length, center):
    interval = [center - 500, center + 500]
    return dict(target=bool(m["center"] is not None and eq([m["length"], m["center"], m["width"]],
                                                          [length, center, 1000])),
                section=m["through"], single_expected=all(len(g)==1 and eq(g[0], interval)
                                                        for g in m["measured_intervals"]),
                levels=len(m["z_open"]) == 1 and eq(m["z_open"][0], [900, 1900]),
                volume=abs(m["removed_m3"] - .2) <= .000001)


def measure(shape, angle, length, center, **row):
    obs = section(shape, angle)
    flags = grade(obs, length, center)
    log(dict(row, angle=angle, measured=obs, expected=[length, center], checks=flags))
    assert all(flags.values()), (obs, flags)


def kernel():
    def tool(x, dy=240):
        return Part.makeBox(1000, dy, 1000, V(x, -20, 900))

    start = tool(2500)
    for name, inputs in (("A", [(6000, 2500), (10000, 2500), (8000, 2500)]),
                         ("B", [(6000, 2500), (10000, 4500), (8000, 3500)])):
        for L, x in inputs:
            w = Part.makeBox(L, 200, 3000)
            result = w.cut(tool(x))
            measure(result, 0, L, x + 500, mode=name, provided={"length": L, "tool_min_x": x})
    w = Part.makeBox(10000, 200, 3000)
    measure(w.cut(start), 0, 10000, 3000, mode="reused_tool", provided={"length": 10000})
    for label, result in (("wrong_position", w.cut(start)), ("blind", w.cut(tool(4500, 180))),
                          ("stale", w.cut(start).cut(tool(4500)))):
        obs = section(result, 0)
        checks = grade(obs, 10000, 5000)
        log(dict(negative=label, measured=obs, expected=[10000,5000], checks=checks))
        assert not all(checks.values())
        if label == "wrong_position":
            assert checks["volume"] and checks["section"] and not checks["target"]
        elif label == "blind":
            assert not checks["section"]
        else:
            assert len(obs["measured_intervals"][1]) == 2


def new_box(doc, name, dx, dy, dz, x, y, z):
    obj = doc.addObject("Part::Box", name)
    obj.Length, obj.Width, obj.Height = dx, dy, dz
    obj.Placement = App.Placement(V(x,y,z), App.Rotation())
    return obj


def make_wall(doc, mode, angle):
    if angle:
        parent = doc.addObject("App::Part", "Frame")
        parent.Placement = App.Placement(V(0,0,0), App.Rotation(V(0,0,1), angle))
    w = new_box(doc, "Wall", 6000, 200, 3000, 0, 0, 0)
    c = new_box(doc, "Cutter", 1000, 240, 1000, 0, -20, 900)
    expr = "3000 mm - Length / 2" if mode == "A" else f"({w.Name}.Length - Length) / 2"
    c.setExpression("Placement.Base.x", expr)
    cut = doc.addObject("Part::Cut", "Result")
    if angle:
        for x in (w, c, cut):
            parent.addObject(x)
    cut.Base, cut.Tool = w, c
    w.Visibility = c.Visibility = False
    cut.Visibility = True
    doc.recompute()


def read_wall(doc, angle, stage, L, goal, mode):
    w,c,cut = doc.Wall,doc.Cutter,doc.Result
    assert cut.Base.Name==w.Name and cut.Tool.Name==c.Name
    assert all("Invalid" not in obj.State for obj in (w,c,cut))
    assert eq([w.Width.Value,w.Height.Value,c.Length.Value,c.Width.Value,c.Height.Value,
               c.Placement.Base.y,c.Placement.Base.z], [200,3000,1000,240,1000,-20,900])
    assert (mode=="numeric") == (not c.ExpressionEngine)
    world = cut.Shape.copy()
    world.Placement = cut.getGlobalPlacement()
    measure(world, angle, L, goal, doc=doc.Label, mode=mode, stage=stage, expression=c.ExpressionEngine,
            inputs=[cut.Base.Name,cut.Tool.Name], references=[o.Name for o in c.OutList],
            source_length=w.Length.Value, computed_cutter_min_x=c.Placement.Base.x)


def make_sign(doc, mode):
    a = new_box(doc,"Column1",200,200,3000,-100,-100,0)
    b = new_box(doc,"Column2",200,200,3000,5900,-100,0)
    s = new_box(doc,"Sign",600,40,200,0,-20,1800)
    u = f"({a.Name}.Placement.Base.x + {a.Name}.Length / 2)"
    v = f"({b.Name}.Placement.Base.x + {b.Name}.Length / 2)"
    center = f"{u} + 3000 mm" if mode=="A" else f"({u} + {v}) / 2"
    s.setExpression("Placement.Base.x", center + " - Length / 2")
    doc.recompute()


def read_sign(doc, stage, L, goal, mode):
    obs = []
    for obj in (doc.Column1,doc.Column2,doc.Sign):
        assert "Invalid" not in obj.State and obj.Shape.isValid()
        box = obj.Shape.BoundBox
        obs.append([box.XMin, box.XMax, (box.XMin+box.XMax)/2])
    log(dict(doc=doc.Label, mode=mode, stage=stage, expected=[L,goal], expression=doc.Sign.ExpressionEngine,
             extents_and_centers=obs, references=[o.Name for o in doc.Sign.OutList]))
    assert eq([k[2] for k in obs], [0,L,goal]) and eq([obs[2][1]-obs[2][0]], [600])


def edit(doc, wall, L):
    if wall:
        doc.Wall.Length = L
    else:
        # Column2 has a corner origin. Only this object's X coordinate changes.
        p = doc.Column2.Placement
        p.Base = V(L - doc.Column2.Length.Value / 2, p.Base.y, p.Base.z)
        doc.Column2.Placement = p
    doc.recompute()


def trial(kind, mode, angle):
    wall = kind == "Wall"
    key = f"{kind}_{mode}_{angle}"
    path = root / (key + ".FCStd")
    def read(stage, L, goal, name=mode):
        if wall:
            read_wall(doc,angle,stage,L,goal,name)
        else:
            read_sign(doc,stage,L,goal,name)
    if step=="create":
        doc=App.newDocument(key)
        if wall:
            make_wall(doc,mode,angle)
        else:
            make_sign(doc,mode)
        read("initial",6000,3000)
        edit(doc,wall,10000)
        read("edit",10000,3000 if mode=="A" else 5000)
        doc.saveAs(str(path))
        App.closeDocument(doc.Name)
    else:
        doc=App.openDocument(str(path))
        read("reopened",10000,3000 if mode=="A" else 5000)
        edit(doc,wall,8000)
        read("reedit",8000,3000 if mode=="A" else 4000)
        doc.saveAs(str(root/(key+"_8m.FCStd")))
        App.closeDocument(doc.Name)
        if wall and mode=="B":
            doc=App.openDocument(str(path))
            x = doc.Cutter.Placement.Base.x
            doc.Cutter.setExpression("Placement.Base.x",None)
            doc.recompute()
            assert abs(doc.Cutter.Placement.Base.x-x) < eps
            read("unlinked",10000,5000,"numeric")
            numeric=root/(key+"_numeric.FCStd")
            doc.saveAs(str(numeric))
            App.closeDocument(doc.Name)
            doc=App.openDocument(str(numeric))
            assert not doc.Cutter.ExpressionEngine and abs(doc.Cutter.Placement.Base.x-x)<eps
            edit(doc,True,12000)
            read("unlinked_edit",12000,5000,"numeric")
            doc.saveAs(str(root/(key+"_numeric_12m.FCStd")))
            App.closeDocument(doc.Name)


def main():
    log(dict(phase=step, pid=os.getpid(), version=App.Version(), occt=Part.OCC_VERSION))
    if step=="kernel":
        kernel()
    else:
        for mode in ("A","B"):
            for angle in (0,90):
                trial("Wall",mode,angle)
            trial("Sign",mode,0)
    log({"complete":step})


if __name__=="__main__":
    main()
