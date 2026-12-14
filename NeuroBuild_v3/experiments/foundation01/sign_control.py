"""Run with the verified portable bin/python.exe -I -B sign_control.py <cad-trial>."""
import datetime as dt
import hashlib
import json
import os
from pathlib import Path
import shutil
import sys
import zipfile


HERE = Path(__file__).resolve().parent
PROJECT = HERE.parents[1]
LAB = PROJECT / "runtime/foundations/01"
AXES = ((0, 8000), (1000, 8000), (1000, 9000))
EXPECTED = {"A": (3000, 4000, 4000), "B": (4000, 4500, 5000)}


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def check_native(path):
    with zipfile.ZipFile(path) as archive:
        if archive.testzip() is not None or "Document.xml" not in archive.namelist():
            raise ValueError(f"Invalid FCStd archive {path.name}")


def measure(shape):
    """Only final solid geometry enters this measurement, never a placement expression."""
    if not shape.isValid() or len(shape.Solids) != 1:
        raise ValueError("Expected a single valid solid")
    box = shape.BoundBox
    return dict(x_mm=[box.XMin, box.XMax], center_mm=(box.XMin + box.XMax) / 2,
                width_mm=box.XMax - box.XMin, y_mm=[box.YMin, box.YMax],
                z_mm=[box.ZMin, box.ZMax], volume_m3=shape.Volume / 1e9)


def close_mm(actual, target):
    return len(actual) == len(target) and all(abs(x-y) <= 0.1 for x, y in zip(actual, target))


def observe(doc, mode, index, stage, path, first):
    objects = (doc.Column1, doc.Column2, doc.Sign)
    obs = {obj.Name: measure(obj.Shape) for obj in objects}
    expr = [[str(prop), str(text)] for prop, text in doc.Sign.ExpressionEngine]
    # Each column supplies both Placement.Base.x and Length. Preserve the raw links.
    links = sorted(o.Name for o in doc.Sign.OutList)
    refs = sorted(set(links))
    rotations = {o.Name: list(o.Placement.Rotation.Q) for o in objects}
    goal = EXPECTED[mode][index]
    checks = dict(
        states=all("Invalid" not in obj.State for obj in objects),
        axes=close_mm([obs[obj.Name]["center_mm"] for obj in objects[:2]], AXES[index]),
        sign_center=close_mm([obs["Sign"]["center_mm"]], [goal]),
        expression=bool(expr) and (first is None or first["expression"] == expr),
        references=refs == (["Column1"] if mode == "A" else ["Column1", "Column2"]),
        links_preserved=first is None or first["raw_links"] == links,
        rotations=first is None or first["rotation_xyzw"] == rotations,
    )
    for name, m in obs.items():
        width, depth, bottom, top = (600, 40, 1800, 2000) if name == "Sign" else (200, 200, 0, 3000)
        checks[name] = (
            close_mm([m["width_mm"], *m["y_mm"], *m["z_mm"]],
                     [width, -depth/2, depth/2, bottom, top])
            and abs(m["volume_m3"] - width * depth * (top-bottom) / 1e9) <= 0.000001
        )
    return dict(mode=mode, stage=stage, file=path.name, expected_axes_mm=AXES[index],
                expected_center_mm=goal, measured=obs, expression=expr, references=refs, raw_links=links,
                rotation_xyzw=rotations, checks=checks)


def trial(app, output, mode, rows):
    path = output / f"Sign_{mode}_0_8m.FCStd"
    doc = app.openDocument(str(path))
    try:
        first = observe(doc, mode, 0, "copy_opened", path, None)
        rows.append(first)
        for index, column in ((1, "Column1"), (2, "Column2")):
            # Only the moving column receives an assignment. Its origin is a corner.
            obj = doc.getObject(column)
            axis = AXES[index][index - 1]
            p = obj.Placement
            p.Base = app.Vector(axis - obj.Length.Value / 2, p.Base.y, p.Base.z)
            obj.Placement = p
            doc.recompute()
            a, b = AXES[index]
            path = output / f"Sign_{mode}_{a//1000}_{b//1000}m.FCStd"
            rows.append(observe(doc, mode, index, "edited_" + column, path, first))
            doc.saveAs(str(path))
            app.closeDocument(doc.Name)
            doc = None
            check_native(path)
            doc = app.openDocument(str(path))
            rows.append(observe(doc, mode, index, "reopened", path, first))
    finally:
        if doc is not None:
            app.closeDocument(doc.Name)


def main():
    source = Path(sys.argv[1]).resolve(strict=True)
    python = Path(sys.executable).resolve()
    if source.parent != LAB.resolve() or not source.name.startswith("cad-"):
        raise ValueError("Supply a completed local run_cad.py trial")
    if not python.is_relative_to(PROJECT / ".tools") or python.name.lower() != "python.exe":
        raise ValueError("Use the project-local FreeCAD Python")
    manifest = json.loads((source / "hashes.json").read_text("utf8"))
    names = [f"Sign_{mode}_0_8m.FCStd" for mode in EXPECTED]
    for name in ["cad_probe.py", "version.json", *names]:
        if digest(source / name) != manifest[name]:
            raise ValueError(f"CAD trial hash mismatch for {name}")
    if manifest["cad_probe.py"] != digest(HERE / "cad_probe.py"):
        raise ValueError("Input was made using a different CAD probe")

    output = LAB / ("sign-control-" + dt.datetime.now().strftime("%Y%m%d-%H%M%S-%f"))
    output.mkdir()
    print(output, flush=True)
    shutil.copyfile(__file__, output / "sign_control.py")
    for name in names:
        shutil.copyfile(source / name, output / name)
        if digest(output / name) != manifest[name]:
            raise ValueError(f"Copy mismatch for {name}")
        check_native(output / name)

    os.chdir(output)
    for key in ("APPDATA", "LOCALAPPDATA", "FREECAD_USER_HOME", "TEMP", "TMP"):
        folder = output / "private" / key
        folder.mkdir(parents=True)
        os.environ[key] = str(folder)
    for key in ("PYTHONHOME", "PYTHONPATH", "FREECAD_LIB", "FREECAD_USER_LIB"):
        os.environ.pop(key, None)
    os.environ["PATH"] = str(python.parent) + os.pathsep + os.environ["PATH"]
    sys.path.insert(0, str(python.parent))
    dll = os.add_dll_directory(str(python.parent))
    # FreeCAD initializes its interactive __main__ namespace on first import.
    # Load this file as a module below so trial state stays independent.
    import FreeCAD as app
    import Part

    version = [list(app.Version()), Part.OCC_VERSION]
    if version != json.loads((source / "version.json").read_text("utf8")):
        raise ValueError("Version differs from the source trial")
    data = dict(source=source.name, version=version, source_sha256={n: manifest[n] for n in names},
                script_sha256=digest(output / "sign_control.py"), rows=[], complete=False)
    result = output / "results.json"

    def write():
        result.write_text(json.dumps(data, indent=2, allow_nan=False), encoding="utf8")

    write()
    try:
        for mode in EXPECTED:
            trial(app, output, mode, data["rows"])
        data["complete"] = True
    finally:
        data["originals_and_copies_unchanged"] = all(
            digest(source / n) == digest(output / n) == manifest[n] for n in names)
        data["passed"] = (data["complete"] and data["originals_and_copies_unchanged"]
                          and len(data["rows"]) == 10 and all(all(r["checks"].values()) for r in data["rows"]))
        write()
        hashes = {p.name: digest(p) for p in sorted(output.iterdir()) if p.is_file()}
        (output / "hashes.json").write_text(json.dumps(hashes, indent=2), encoding="utf8")
        dll.close()
    if not data["passed"]:
        raise ValueError(f"Review observations in {result}")
    print(result, flush=True)


if __name__ == "__main__":
    import runpy
    runpy.run_path(str(Path(__file__).resolve()), run_name="sign_trial")["main"]()
