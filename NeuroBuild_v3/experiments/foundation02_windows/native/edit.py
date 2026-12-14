"""New process. Edit one stored driver only and save a second document."""
import json
import os
from pathlib import Path
import time

import FreeCAD as App
import Part

CHANGES = {
    "length": ("Plate", "Length", 2400, 3600),
    "section": ("Profile", "Radius", 300, 450),
    "path": ("Result", "Radius1", 1200, 1800),
    "opening": ("Bore", "Radius", 250, 400),
}


def links(doc):
    return {o.Name: dict(type=o.TypeId, expressions=list(o.ExpressionEngine),
                         refs=sorted(set(x.Name for x in o.OutList))) for o in doc.Objects}


def main():
    assert Path("version.json").is_file() and not list(Path.cwd().glob("*_edited.FCStd"))
    report = dict(pid=os.getpid(), freecad=App.Version(), occt=Part.OCC_VERSION, documents={})
    for case, (target, prop, initial, new) in CHANGES.items():
        for static in (False, True):
            name = case + ("_static" if static else "")
            start = time.perf_counter()
            doc = App.openDocument(str(Path.cwd() / (name + ".FCStd")))
            opened = time.perf_counter()
            relations = links(doc)
            element, key = ("Result", "RequestedValue") if static else (target, prop)
            obj = doc.getObject(element)
            before = getattr(obj, key).Value
            assert before == initial
            mark = time.perf_counter()
            setattr(obj, key, new)
            doc.recompute()
            updated = time.perf_counter()
            after = getattr(obj, key).Value
            assert after == new and relations == links(doc)
            assert all("Invalid" not in o.State for o in doc.Objects)
            doc.saveAs(str(Path.cwd() / (name + "_edited.FCStd")))
            App.closeDocument(doc.Name)
            report["documents"][name] = dict(target=element + "." + key, old=before, new=after,
                                             links=relations, open_ms=(opened - start) * 1000,
                                             edit_ms=(updated - mark) * 1000,
                                             save_close_ms=(time.perf_counter() - updated) * 1000)
    Path("edit.json").write_text(json.dumps(report, indent=2), encoding="utf8")


if __name__ == "__main__":
    main()
