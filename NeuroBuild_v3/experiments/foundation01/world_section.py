"""Check saved wall solids in world coordinates with FreeCAD 26.3's contextual placement."""
import datetime
import hashlib
import json
import os
from pathlib import Path
import runpy
import sys

ROOT = Path(__file__).resolve().parents[2]
LAB = ROOT / "runtime/foundations/01"


def digest(file):
    return hashlib.sha256(file.read_bytes()).hexdigest()


def main():
    cad = Path(sys.argv[1]).resolve(strict=True)
    exe = Path(sys.executable).resolve()
    assert cad.parent == LAB.resolve() and cad.name.startswith("cad-")
    assert exe.is_relative_to(ROOT / ".tools/FreeCAD-26.3")
    folder = LAB / ("world-" + datetime.datetime.now().strftime("%Y%m%d-%H%M%S-%f"))
    folder.mkdir()
    os.chdir(folder)
    for key in ("APPDATA", "LOCALAPPDATA", "FREECAD_USER_HOME", "TEMP", "TMP"):
        os.environ[key] = str(folder)
    os.environ["PATH"] = str(exe.parent) + os.pathsep + os.environ["PATH"]
    sys.path.insert(0, str(exe.parent))
    dll = os.add_dll_directory(str(exe.parent))
    import FreeCAD as app
    import Part

    assert [list(app.Version()), Part.OCC_VERSION] == json.loads((cad / "version.json").read_bytes())
    manifest = json.loads((cad / "hashes.json").read_bytes())
    plane = Part.makePlane(13000, 13000, app.Vector(-500, -500, 1400))
    rows = {}
    for file in sorted(cad.glob("Wall_*.FCStd")):
        assert digest(file) == manifest[file.name]
        doc = app.openDocument(str(file))
        try:
            result = doc.Result
            shape = result.Shape.copy()
            frame = doc.getObject("Frame")
            shape.Placement = result.getGlobalPlacementOf(
                result, frame or result, "Result." if frame else "")
            pieces = shape.common(plane).Faces
            assert len(pieces) == 2
            axis = "Y" if frame else "X"
            ranges = sorted([[getattr(f.BoundBox, axis + end) for end in ("Min", "Max")]
                             for f in pieces])
            start, left = ranges[0]
            right, end = ranges[1]
            length = 12000 if "_12m" in file.name else 8000 if "_8m" in file.name else 10000
            center = 3000 if "_A_" in file.name else 5000 if "_numeric" in file.name else length / 2
            assert axis == ("Y" if "_90" in file.name else "X")
            assert all(abs(x-y) <= .1 for x, y in zip(
                [start, left, right, end], [0, center-500, center+500, length]))
            rows[file.name] = dict(axis=axis, material_mm=ranges, gap_mm=[left, right],
                                   center_mm=(left+right)/2)
        finally:
            app.closeDocument(doc.Name)
        assert digest(file) == manifest[file.name]
    assert len(rows) == 12
    output = folder / "sections.json"
    output.write_text(json.dumps(dict(source=cad.name, script_sha=digest(Path(__file__)),
                                      rows=rows), indent=2), encoding="utf8")
    print(output)
    dll.close()


if __name__ == "__main__":
    runpy.run_path(str(Path(__file__).resolve()), run_name="world_section")["main"]()
