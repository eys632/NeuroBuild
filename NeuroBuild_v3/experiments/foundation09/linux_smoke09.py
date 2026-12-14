"""Short, local FreeCAD preflight on one fixed study 8 reference. No inference."""
from __future__ import annotations
import uuid

from compat09 import fresh_bench, interface, lang, oracle8, pairs8
import linux09 as runner


def smoke():
    case, family = "balance", "crossbar"
    task, dims = oracle8.TASKS[case], pairs8.DIMS[family]
    r = interface.relation(oracle8.ref_r(case), task, dims)
    g = interface.geometry(oracle8.ref_g(family), task, dims)
    text, _ = interface.compose(task, r, g)
    rows = lang.bind(lang.parse("F2", text), task["inputs"], task["outputs"])
    bench = fresh_bench()
    bench.job = runner.job
    root = runner._directory(runner.LAB / "linux-tests" / ("cad-" + uuid.uuid4().hex))
    print("Linux FreeCAD evidence:", root, flush=True)
    source = root / "document.json"
    bench.save(source, dict(inputs=task["inputs"], commands=rows, outputs=task["outputs"]))
    steps = {}
    summary = {}
    for name, parent, edit, z in [
        ("initial", None, {}, 200), ("edited", "initial", {"H": 520}, 160),
        ("restored", "edited", {"H": 600}, 200), ("near", "restored", {"r": 149}, 151),
        ("invalid", "near", {"r": 150}, None),
    ]:
        origin = source if parent is None else root / "work" / steps[parent]["worker"] / "next.json"
        params = dict(task["inputs"] if parent is None else steps[parent]["p"], **edit)
        state = steps[name] = bench.state(root, case, origin, edit, params, parent is None)
        bench.save(root / (name + ".json"), state)
        assert state["preserved"], state
        if z is None:
            flags = [k for k, f in state["flags"].items() if not f["ok"] and steps[parent]["flags"][k]["ok"]]
            assert state["status"] == "guard" and flags and "files" not in state, state
            summary[name] = dict(p=params, status=state["status"], flipped=flags, preserved=True)
            continue
        assert state["ok"], state
        worker = root / "work" / state["worker"]
        reader = root / "work" / state["observer"]
        log = bench.read(worker / "engine-log.json")
        measured = bench.read(reader / "observation.json")
        assert log["pid"] != measured["pid"] and log["version"] == measured["version"]
        assert measured["pass"] and measured["objects"]["u"]["valid"]
        low, high = measured["objects"]["o"]["bounds"][2::3]
        assert abs(low - z) <= .05 and abs(high + z - params["H"]) <= .05
        summary[name] = dict(p=params, status=state["status"], low=low, high=high, pid=log["pid"],
                             reader=measured["pid"], version=measured["version"])
    assert steps["initial"]["files"] == steps["restored"]["files"]
    assert len({s["files"]["u.brep"] for s in steps.values() if "files" in s}) == 1
    bench.save(root / "summary.json", summary)
    return summary


if __name__ == "__main__":
    print(smoke())
