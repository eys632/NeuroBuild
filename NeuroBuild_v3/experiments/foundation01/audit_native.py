"""Read only our own FCStd archives. Inspect saved fields separately from the shape probes."""
import hashlib
import json
from pathlib import Path
import sys
import xml.etree.ElementTree as ET
from zipfile import ZipFile

LAB = Path(__file__).resolve().parents[2] / "runtime/foundations/01"


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def native(path):
    with ZipFile(path) as archive:
        assert archive.testzip() is None
        doc = ET.fromstring(archive.read("Document.xml"))
        objects = {o.attrib["name"]: o for o in doc.findall("./ObjectData/Object")}

        def prop(name, key):
            return objects[name].find(f"./Properties/Property[@name='{key}']")[0]

        wall = "Wall" in objects
        target = "Cutter" if wall else "Sign"
        expr = [e.attrib for e in prop(target, "ExpressionEngine").findall("Expression")]
        mode = path.name.split("_")[1]
        assert len(expr) == (0 if "numeric" in path.name else 1)
        if expr:
            assert expr[0]["path"].lstrip(".") == "Placement.Base.x"
            text = expr[0]["expression"]
            if wall:
                assert text == ("3000 mm - Length / 2" if mode == "A" else "(Wall.Length - Length) / 2")
            else:
                assert "Column1.Placement.Base.x" in text and "Column1.Length" in text
                assert ("Column2." in text) == (mode == "B")
        data = dict(expression=expr, sha256=digest(path),
                    stored_x_mm=float(prop(target, "Placement").attrib["Px"]))
        if wall:
            data["cut"] = [prop("Result", k).attrib["value"] for k in ("Base", "Tool")]
            assert data["cut"] == ["Wall", "Cutter"]
            data["wall_mm"] = float(prop("Wall", "Length").attrib["value"])
        names = ["Wall", "Cutter", "Result"] if wall else ["Column1", "Column2", "Sign"]
        shapes = [prop(name, "Shape").attrib["file"] for name in names]
        assert all(archive.getinfo(file).file_size > 0 for file in shapes)
        data["stored_shapes"] = shapes
        return data


def audit(cad, sign):
    rows = {}
    for folder, prefix, count in [(cad, "cad-", 16), (sign, "sign-control-", 6)]:
        assert folder.parent == LAB.resolve() and folder.name.startswith(prefix)
        manifest = json.loads((folder / "hashes.json").read_bytes())
        for name, sha in manifest.items():
            assert Path(name).name == name and digest(folder / name) == sha
        docs = {p.name: native(p) for p in sorted(folder.glob("*.FCStd"))}
        assert len(docs) == count
        rows[folder.name] = docs
    results = json.loads((sign / "results.json").read_bytes())
    assert results["source"] == cad.name and results["passed"]
    for row in results["rows"]:
        entry = rows[sign.name][row["file"]]
        assert abs(entry["stored_x_mm"] - row["measured"]["Sign"]["x_mm"][0]) <= .1
    for mode in "AB":
        name = f"Sign_{mode}_0_8m.FCStd"
        assert rows[sign.name][name] == rows[cad.name][name]
    return rows


if __name__ == "__main__":
    cad, sign = [Path(s).resolve(strict=True) for s in sys.argv[1:]]
    print(json.dumps(audit(cad, sign), indent=2))
