"""Read-only spot checks of eight historical examples for the Study 10 report.

Only small saved tables, compiled documents and their score/observation records
are opened. This file is independent of the proposed operation and all graders.
The hand calculations below are comparisons, never new experimental outcomes.
"""
import csv
from hashlib import sha256
import io
import json
import os
from pathlib import Path
import re
import stat


LAB = Path(__file__).absolute().parents[2] / "runtime/foundations"
CASES = {
    **{f"slot-{seed}-Bb": ("slotland", "initial") for seed in (101, 202, 303)},
    "sleeve-101-Aa": ("sleevewall", "initial"),
    "pad-101-Bb": ("padcross", "pass"),
    "wings-101-Ba": ("wingtop", "initial"),
    "wings-202-Ba": ("wingtop", "cad"),
    "corner-202-Bb": ("cornerlegs", "edit"),
}


def require(ok, what):
    if not ok:
        raise ValueError("example mismatch: " + what)


def stable(obj):
    raw = json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False)
    return sha256(raw.encode()).hexdigest()


def source(path, stamps, expected=None):
    require(path.is_relative_to(LAB) and path.resolve(strict=True) == path, "source path")
    st = path.lstat()
    require(stat.S_ISREG(st.st_mode) and st.st_nlink == 1 and st.st_size <= 128 * 1024, "source type/size")
    with os.fdopen(os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK), "rb") as stream:
        require(os.path.samestat(st, os.fstat(stream.fileno())), "source changed")
        raw = stream.read(st.st_size + 1)
    digest = sha256(raw).hexdigest()
    require(len(raw) == st.st_size and (expected is None or digest == expected), "source digest")
    stamps[str(path.relative_to(LAB))] = digest
    return raw


def linked(info, group, seed):
    """Follow only the actual output path. Some unused profiles have similar names."""
    nodes = {"@" + n["id"]: n for n in json.loads(info["doc"])}
    rows = dict(info["rows"])

    def branch(name, op):
        node = nodes[name]
        require(node["op"] == op, "operation")
        return node

    def profile(name):
        extrusion = branch(name, "extrude")
        return nodes[extrusion["profile"]], extrusion["vector"]

    def tree(value, level=0):
        require(level <= 16, "expression depth")
        if value not in nodes:
            return value
        node = nodes[value]
        require(node["op"] in ("+", "-", "*", "/"), "arithmetic")
        return [node["op"], tree(node["left"], level + 1), tree(node["right"], level + 1)]

    formulas = info["trees"]
    require(not info["errors"] and info["use"] == {k: "solid" for k in formulas}
            and {k: tree(info["aliases"]["@" + k]) for k in formulas} == formulas, "formula binding")
    out = branch("@o", "union" if group in ("wings", "pad") else "cut")
    if group == "slot":
        p, _ = profile(out["tool"])
        require(formulas == {"d": 200} and p["width"] == "@w" and
                rows[p["origin"][0][1:]] == ["-", "@d", "@w"] and
                tree(p["origin"][0]) == ["-", 200, "@w"], "right edge as absolute X")
    elif group == "sleeve":
        require(not formulas, "direct arm")
        for field, radius in (("base", "@R"), ("tool", ["-", "@R", 40])):
            p, v = profile(out[field])
            require(p["center"] == [-80, 0, 160] and p["normal"] == [0, 1, 0] and v == [0, "@L", 0]
                    and tree(p["radius"]) == radius, "cylinder start")
    elif group == "pad":
        p, _ = profile(out["right"])
        require(formulas == {"d": ["/", ["*", "@D", 2], 5], "e": ["/", ["*", "@W", 5], 16]}
                and [p["width"], p["depth"]] == [120, 80] and
                [tree(v) for v in p["origin"]] == [["-", formulas["d"], 60], ["-", formulas["e"], 40], 60],
                "pad half spans")
    elif group == "wings":
        left = branch(out["left"], "union")
        require(formulas == {"d": ["*", "@H", .5], "e": ["*", "@H", .75]}, "wing tops")
        spans = [[-380, -60], [60, 380]] if seed == 101 else [[-380, -180], [40, 360]]
        column, _ = profile(left["left"])
        require(column["origin"] == [-60, 0, 0] and column["width"] == 120, "column")
        for ref, name, (lo, hi) in zip((left["right"], out["right"]), "de", spans, strict=True):
            p, v = profile(ref)
            require(p["origin"] == [lo, 0, 0] and p["width"] == hi-lo
                    and [tree(n) for n in v] == [0, 0, formulas[name]], "top used as height")
        return spans
    elif group == "corner":
        p, _ = profile(out["tool"])
        require(formulas == {"d": ["/", ["*", "@L", 2], 3], "e": ["-", "@B", 240]}
                and [tree(n) for n in p["origin"]] == [formulas["d"], formulas["e"], 0]
                and tree(p["depth"]) == formulas["e"]
                and tree(p["width"]) == ["-", "@L", ["*", ["/", 2, 3], "@L"]], "cut origin and size")


def selected(group, p, ob):
    """Report calculations separately from the saved independent measurements."""
    def metric(label, target):
        items = [m for m in ob["metrics"] if m["label"] == label]
        require(items and all(abs(m["actual"]-target) < 1e-6 for m in items), label)
        return items[0]["actual"]

    def section(label, point):
        item, = [l for l in ob["lines"] if l["label"] == label and l["start"] == point]
        interval, = item["intervals"]
        return interval

    if group == "slot":
        W, w = p["W"], p["w"]
        material = section("구멍 좌우 경계 35", [0, 151, 35])
        require(material == [200, W] and ob["targets"][0] == [0, W-200-w, W-200, W], "slot section")
        return dict(tool_x=[200-w, 200], target_x=[W-200-w, W-200], material_x=material,
                    residual_z=metric("관통 잔류 두께", 70))
    if group == "sleeve":
        bounds = ob["objects"]["o"]["bounds"][1::3]
        require(bounds == [0, p["L"]], "cylinder Y")
        return dict(actual_y=bounds, target_y=[-100, p["L"]-100], wall=metric("관 벽 두께", 40),
                    bounds_error=metric("원통 외곽", 100), centroid_error=metric("질량 중심", 100))
    if group == "pad":
        d, e = p["D"]*2/5, p["W"]*5/16
        return dict(dimensions=dict(d=d, e=e), origin_xy=[d-60, e-40],
                    measured_xy=[metric("윗부재 중심 X", d), metric("윗부재 중심 Y", e)])
    if group == "wings":
        d, e, t = p["H"]/2, p["H"]*.75, p["t"]
        actual = None
        if ob:
            actual = [section("날개 높이", [x, 90, 0]) for x in (-61, 61)]
            require(actual == [[0, d], [0, e]] and ob["objects"]["o"]["bounds"][::3] == [-380, 380]
                    and ob["targets"][0] == [-260, -60, 60, 380], "wing sections")
        return dict(dimensions=dict(d=d, e=e), target_z=[[d-t, d], [e-t, e]], measured_z=actual)
    if group == "corner":
        L, B = p["L"], p["B"]
        d, e = L*2/3, B-240
        observed = section("오른쪽 남은 깊이", [L-1, 0, 47])
        require(observed == [0, e] and ob["targets"][1] == [0, 240, B], "cut material")
        samples = [m["actual"] for m in ob["metrics"] if m["label"] == "절단부 잔류"]
        require(sorted(samples) == ([0] * 6 + [95] * 3 if e > 240 else [0] * 9), "cut residuals")
        return dict(dimensions=dict(d=d, e=e), tool_y=[e, 2*e], target_y=[240, B], material_y=observed,
                    depth_error=metric("오른쪽 남은 깊이", abs(e-240)), residual_z_samples=samples)


def check():
    stamps, cases = {}, {}

    def table(path):
        return list(csv.DictReader(io.StringIO(source(path, stamps).decode("utf-8-sig"))))

    def record(path, expected=None):
        return json.loads(source(path, stamps, expected))

    from history10 import PREP
    ident = record(LAB / "09/freeze/prepared.json", PREP)["id"]
    require(re.fullmatch(r"s09-[0-9]{8}-p[0-9]+", ident), "run ID")
    original = LAB / "09/runs" / ident
    supplement = LAB / "09b" / ident.replace("s09-", "s09b-") / "phase2"
    sides = table(supplement / "comparison/sides.csv")
    dims = table(supplement / "dimensions.csv")
    original_dims = table(LAB / "09/review/dimensions.csv")
    edits = table(supplement / "edits.csv")
    for key, (case, stage) in CASES.items():
        group, seed, role = key.split("-")
        arm, side = role
        pair, = [r for r in sides if r["key"] == f"{group}-{seed}-{side}"]
        fresh = arm == "B" and group != "slot"
        column = "A" if arm == "A" else "B_prime"
        require(pair["case"] == case and pair[column + "_stage"] == stage and
                pair[column] == str(stage == "pass"), key)
        if arm == "B":
            require(pair["fresh"] == str(fresh) and pair["new_slots"] == str(int(fresh)) and
                    pair["decision"] == ("new" if fresh else "retained") and
                    pair["B_stage"] == ("definition" if fresh else stage), "B reuse")
        folder = (supplement if fresh else original) / "primary" / key
        info, verdict = record(folder / "compiled.json"), record(folder / "verdict.json")
        index = record(folder / "design-index.json")
        require(index["folder"] == "design", "design folder")
        design = folder / "design"
        result = record(design / "result.json", index["hash"])
        decision = {k: result[k] for k in ("syntax", "types", "cad", "initial", "valid", "invalid_ok",
                                           "success", "stage", "first", "reason")}
        require(verdict["key"] == key and verdict["case"] == result["case"] == case and
                verdict["stage"] == result["stage"] == stage and
                verdict["success"] == result["success"] == (stage == "pass") and
                stable([case, info["doc"], decision, result["evidence"]]) == verdict["proof"] == result["stable"],
                "compiled document and verdict")
        spans = linked(info, group, int(seed))
        definitions = {r["name" if fresh else "dim"]: r["definition" if fresh else "meaning"]
                       for r in (dims if fresh else original_dims) if r["key"] == key}
        require(definitions == info["dims"], "declared dimensions")
        formulas = {r["name"]: r["expression"] for r in dims if r["key"] == key} if fresh else info["trees"]
        if fresh:
            expected = {"pad": ["D*2/5", "W*5/16"], "wings": ["H*0.5", "H*0.75"], "corner": ["L*2/3", "B-240"]}
            require([formulas["d"], formulas["e"]] == expected[group], "first expression")
        states = {}
        for name in ("start", "xy"):
            step = result["steps"][name]
            evidence = result["evidence"]["states"][name]
            require(all(step[k] == evidence[k] for k in ("p", "status", "ok")), "state proof")
            ob = None
            if "observer" in step:
                require(re.fullmatch("[a-f0-9]{32}", step["observer"]), "observation name")
                ob = record(design / "work" / step["observer"] / "observation.json")
                ob.pop("pid")
                require(stable(ob) == evidence["observation"] and ob["pass"] == step["ok"] and
                        ob["objects"]["o"]["sha256"] == evidence["files"]["o.brep"], "measurement proof")
            else:
                require(stage == "cad" and step["status"] == ("cad" if name == "start" else "blocked")
                        and "observation" not in evidence, "unobserved stage")
            values = selected(group, step["p"], ob)
            if fresh:
                edit, = [r for r in edits if (r["key"], r["step"]) == (key, name)]
                require(edit["status"] == step["status"] and edit["passed"] == str(step["ok"]) and
                        json.loads(edit["inputs"]) == step["p"] and json.loads(edit["dimensions"]) == values["dimensions"]
                        and int(edit["measurements"]) == (len(ob["metrics"]) if ob else 0), "edit table")
            states[name] = dict(inputs=step["p"], status=step["status"], measured=ob is not None, **values)
        cases[key] = dict(origin="09b" if fresh else "09", shared_B=arm == "B" and not fresh,
                          stage=stage, first=result["first"], definitions=definitions, formulas=formulas,
                          steps=states)
        if spans:
            cases[key]["command_wing_x"] = spans
    return dict(source_sha256=stamps, cases=cases)
