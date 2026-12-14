"""Use the same independent physical observations for every study 9 arm.

The only CAD entry point is linux09.job. A diagnostic changes one independent
G input at a time and has no role in the design verdict.
"""
from collections import Counter
import json
import math
from pathlib import Path
import re
import time

import linux09 as linux
from compat09 import digest, encode, fresh_bench, interface, lang


def _require(ok, detail):
    if not ok:
        raise ValueError("CAD evidence: " + detail)


def _fingerprint(obj):
    return digest(json.dumps(obj, ensure_ascii=False, allow_nan=False, sort_keys=True,
                             separators=(",", ":")).encode())


def _save(path, value):
    linux._publish(path, encode(value))


def _folder(root):
    path = Path(root).absolute()
    _require(path != linux.LAB, "supply a dedicated subfolder")
    return linux._directory(path)


def _engine():
    from oracle09 import TASKS, sequence, allowed, boundaries
    engine = fresh_bench()
    engine.TASKS, engine.sequence = TASKS, sequence
    engine.allowed, engine.boundaries = allowed, boundaries
    engine.job, engine.save, engine.read = linux.job, _save, linux._read_json
    return engine


def _job(root, key, script, inputs, outputs):
    """Re-read evidence after the whole sequence, including earlier valid files."""
    _require(re.fullmatch("[0-9a-f]{32}", key), "job ID")
    wd = root / "work" / key
    _require(wd.resolve(strict=True) == wd, "linked job directory")
    meta = linux._read_json(wd / "job.json")
    _require(meta["script"] == script and meta["code"] == 0 and not meta.get("error")
             and meta["access_ok"] and meta["job"] and meta["unchanged"], f"{script} failed")
    limits = linux._read_json(wd / "limits.json")
    _require(limits == meta["limits"] and limits["pid"] == meta["pid"] > 0
             and limits["seccomp"] and limits["landlock"] >= 3
             and limits["cap_mib"] == meta["cap_mib"] == 2560
             and limits["cpu_seconds"] == meta["timeout"] == 25
             and limits["file_bytes"] == linux.MAX_FILE, "limits")
    _require(meta["bootstrap_sha256"] == digest(linux._read(linux.HERE / "worker09.py")), "bootstrap")
    events = linux._read_json(wd / "access.json")
    _require([script, "read", True] in events and all(x[2] is True for x in events), "file access")
    given = {**inputs, **linux._sources(script, inputs)}
    expected = {k: digest(v if type(v) is bytes else encode(v)) for k, v in given.items()}
    _require(expected == meta["files"] and set(outputs) == set(meta["outputs"]), "job contract")
    for name, sha in {**expected, **meta["outputs"]}.items():
        _require(digest(linux._read(wd / name)) == sha, "modified " + name)
    record = "engine-log.json" if script == "worker.py" else "observation.json"
    log = linux._read_json(wd / record)
    pid = log.pop("pid")
    _require(pid == meta["pid"], "job PID")
    return wd, pid, log, meta


def _protected(obj):
    """Check the reopened solid without importing a Windows BREP hash."""
    bounds = [-3000, -1600, 0, -2800, -1450, 300]
    _require(obj["valid"] and obj["solids"] == 1 and abs(obj["volume"] - 9e6) <= 900
             and max(abs(x - y) for x, y in zip(obj["bounds"], bounds, strict=True)) <= .05,
             "protected body")


class Evidence:
    def __init__(self, root):
        self.root = root
        self.version = None
        self.protected = None
        self.counts = Counter()
        self.issues = []
        self.stable = {}

    def summary(self):
        return dict(counts=dict(self.counts), version=self.version, protected=self.protected,
                    states=self.stable)

    def inspect(self, label, state, origin, case):
        """Return the observation and retain hashes with PID, path and time omitted."""
        row = {k: v for k, v in state.items() if k not in ("worker", "observer")}
        self.stable[label] = row
        if state["status"] == "blocked":
            self.counts["blocked"] += 1
            return
        if state["status"] in ("infrastructure", "observer"):
            self.issues.append(dict(step=label, stage=state["status"], reason=state["reason"]))
            return
        raw = linux._read(origin)
        _require(state["preserved"] and state["input_hash"] == digest(raw), "previous document")
        document = json.loads(raw)
        document["inputs"].update(state["edit"])
        _require(document["inputs"] == state["p"], "edit inputs")
        expected_files = {k + ".brep" for k in document["outputs"]} | {"u.brep", "next.json"}
        files = state.get("files", {})
        if files:
            _require(files.keys() == expected_files, "outputs")
        wd, pid, log, meta = _job(
            self.root, state["worker"], "worker.py", {"document.json": raw, "edit.json": state["edit"]},
            {"engine-log.json", *files})
        self.counts["worker"] += 1
        self.version = self.version or log["version"]
        _require(self.version == log["version"] and log["flags"] == state["flags"], "worker evidence")
        row["worker_log"] = _fingerprint(log)
        if not files:
            _require(log["status"] == state["status"] != "ok" and not state["ok"], "failed worker")
            return
        _require(log["status"] == "ok" and linux._read_json(wd / "next.json") == document
                 and all(meta["outputs"][k] == h for k, h in files.items()), "saved outputs")
        shapes = {k: linux._read(wd / k) for k in files if k.endswith(".brep")}
        _, reader, ob, _ = _job(
            self.root, state["observer"], "observe.py",
            {**shapes, "expected.json": dict(case=case, p=state["p"])}, {"observation.json"})
        self.counts["observer"] += 1
        self.counts["metrics"] += len(ob["metrics"])
        _require(pid != reader and ob["pass"] == state["ok"], "independent readback")
        _require({k + ".brep": v["sha256"] for k, v in ob["objects"].items()}
                 == {k: files[k] for k in shapes}, "readback inputs")
        if not isinstance(case, dict):
            _require(self.version == ob["version"] and ob["metrics"]
                     and ob["pass"] == all(m["ok"] for m in ob["metrics"]), "observer verdict")
        _protected(ob["objects"]["u"])
        self.protected = self.protected or files["u.brep"]
        _require(self.protected == files["u.brep"], "protected body changed")
        row["observation"] = _fingerprint(ob)
        return ob


def _audit(root, case, doc, result, engine):
    task = engine.TASKS[case]
    steps, invalid = result["steps"], result["invalid"]
    evidence = Evidence(root)
    limits = list(engine.boundaries(case))
    evidence.counts.update(invalid_assigned=sum(len(values) for *_, values in limits),
                           near_assigned=len(limits))
    if steps:
        saved = root / "document.json"
        _require(linux._read_json(saved) == dict(inputs=task["inputs"], outputs=task["outputs"],
                                                  commands=lang.parse("F2", doc)), "submission")
        def inspect(label, state, parent, edit):
            _require(state["edit"] == edit, "edit schedule")
            if state["status"] == "blocked":
                _require(parent is not None and "files" not in steps[parent], "missing valid parent")
                origin = None
            else:
                _require(state["parent"] == parent, "parent")
                origin = saved if parent is None else root / "work" / steps[parent]["worker"] / "next.json"
            evidence.inspect(label, state, origin, case)

        seq = list(engine.sequence(case, task["inputs"]))
        _require(list(steps) == [s for s, _, _ in seq], "incomplete edits")
        for label, parent, edit in seq:
            inspect(label, steps[label], parent, edit)
        for near, *_ in limits:
            status = steps[near]["status"]
            evidence.counts["near_reached"] += status not in ("blocked", "infrastructure")
            evidence.counts["near_guard_rejection"] += status == "guard"
        bad = [(s, parent, k, val) for s, parent, k, _, values in limits for val in values]
        for i, (state, (near, parent, key, value)) in enumerate(zip(invalid, bad, strict=True)):
            inspect(f"invalid{i}", state, parent, {key: value})
            flips = [k for k, flag in state["flags"].items()
                     if not flag["ok"] and steps[near]["flags"].get(k, {}).get("ok")]
            correct = state["status"] == "guard" and bool(flips) and state["preserved"]
            if state["status"] not in ("blocked", "infrastructure"):
                evidence.counts["invalid_reached"] += 1
                outcome = "rejected" if correct else "accepted" if "files" in state else "other"
                evidence.counts["invalid_" + outcome] += 1
            _require(state["near"] == near and state["flips"] == flips and
                     state["correct"] == correct, "rejection")
        _require(result["valid"] == all(x["ok"] for x in steps.values()) and
                 result["success"] == (result["valid"] and all(x["correct"] for x in invalid)), "score")
        if result["valid"]:
            _require(steps["xy"]["files"] == steps["yx"]["files"] and
                     steps["start"]["files"] == steps["xy_back"]["files"] == steps["yx_back"]["files"],
                     "same-design order or restoration")
    else:
        _require(not result["success"] and not result["types"] and not invalid, "unreached result")
    for prefix in ("near", "invalid"):
        evidence.counts[prefix + "_unreached"] = (evidence.counts[prefix + "_assigned"] -
                                                   evidence.counts[prefix + "_reached"])
    decision = {k: result[k] for k in ("syntax", "types", "cad", "initial", "valid", "invalid_ok",
                                       "success", "stage", "first", "reason")}
    proof = evidence.summary()
    stable = _fingerprint([case, doc, decision, proof])
    return dict(environment=bool(evidence.issues), issues=evidence.issues, evidence=proof, stable=stable)


def verify_grade(root):
    """Verify an existing successful or failed evaluation without running a worker."""
    root = Path(root).absolute()
    _require(root != linux.LAB and root.is_relative_to(linux.LAB) and root.resolve(strict=True) == root,
             "grade path")
    result = linux._read_json(root / "result.json")
    _require(not result["environment"], "incomplete evaluation requires separate investigation")
    doc = linux._read_json(root / "submission.json")
    checked = _audit(root, result["case"], doc, result, _engine())
    _require(all(result[k] == value for k, value in checked.items()), "saved verdict")
    return result


def grade(root, case, doc):
    """Evaluate one checked F2 document in a dedicated, non-overwriting folder."""
    engine = _engine()
    _require(case in engine.TASKS and type(doc) is str, "case or document")
    root = _folder(root)
    if (root / "result.json").exists():
        result = verify_grade(root)
        _require(result["case"] == case and linux._read_json(root / "submission.json") == doc, "reuse")
        return result
    start = time.monotonic()
    _save(root / "submission.json", doc)
    result = dict(steps={}, invalid=[], valid=False, initial=False, success=False, stage="infrastructure")
    try:
        result = engine.design(root, case, "F2", doc)
        result.update(_audit(root, case, doc, result, engine))
    except Exception as exc:
        # Metadata failures and runner exceptions cannot be credited to the model.
        reason = f"{type(exc).__name__}: {str(exc)[:300]}"
        result.update(success=False, stage="infrastructure", reason=reason, environment=True,
                      issues=[dict(stage="integrity", reason=reason)], stable=None, evidence={})
    result.update(case=case, elapsed=time.monotonic() - start)
    _save(root / "result.json", result)
    return result


def _difference(before, after):
    """A changed file alone does not establish a change to a physical measurement."""
    if before is None or after is None:
        return "uninterpretable"
    hashes_equal = True
    for key, a in before.items():
        b = after[key]
        hashes_equal &= a["sha256"] == b["sha256"]
        if (abs(a["volume"] - b["volume"]) > 1e-4 * a["volume"]
                or max(abs(x - y) for x, y in zip(a["geometry"], b["geometry"], strict=True)) > .05):
            return "changed"
    return "unchanged" if hashes_equal else "uninterpretable"


def _signature(ob, outputs):
    if not ob or not ob["pass"]:
        return None
    result = {}
    for key in outputs:
        item = ob["objects"][key]
        center = [ob["values"][key + axis] for axis in "xyz"]
        result[key] = dict(sha256=item["sha256"], volume=item["volume"],
                           geometry=item["bounds"] + center)
    return result


def _tuple_tree(value):
    # JSON replay converts the original R0 expression tuples to arrays.
    return tuple(map(_tuple_tree, value)) if isinstance(value, (tuple, list)) else value


def diagnose(root, case, assembled):
    """Reopen saved G with public inputs fixed. No oracle dimension substitution.

    Probe amounts use study 8's -31/+46 in the declared input unit. The
    solids must pass numeric bounds, explicit guards, CAD validation and an
    independent read. Perturbation validity beyond these tests is unknown.
    """
    engine = _engine()
    task = engine.TASKS[case]
    root = _folder(root)
    start = time.monotonic()
    evidence = Evidence(root)
    dims = assembled.get("dims", {})
    trees = assembled.get("trees")
    rows = assembled.get("rows")
    record = dict(case=case, uses=assembled.get("use", {}), states={}, reason="")
    _save(root / "probe-input.json", dict(case=case, dims=dims, trees=trees, rows=rows))
    try:
        if not dims or not trees or not rows or set(dims) != set(trees):
            record["reason"] = "missing readable G or computed R"
        else:
            _require(set(dims) in ({"d"}, {"d", "e"}) and not set(dims).intersection(task["inputs"]),
                     "independent dimensions")
            trees = {k: _tuple_tree(tree) for k, tree in trees.items()}
            baseline = interface.calculate(trees, task["inputs"])
            sensors = {key + axis: ["center", key, i] for key in task["outputs"]
                       for i, axis in enumerate("xyz")}
            initial = None
            trials = [("base", {})] + [(key + suffix, {key: v + change})
                                       for key, v in baseline.items()
                                       for suffix, change in (("_minus", -31), ("_plus", 46))]
            for label, delta in trials:
                p = {**task["inputs"], **baseline, **delta}
                entry = record["states"][label] = dict(inputs=p, effect="uninterpretable", valid=False)
                if any(not math.isfinite(v) or abs(v) > 1e6 for v in p.values()):
                    entry["status"] = "range"
                    continue
                try:
                    lang.bind(rows, p, task["outputs"])
                    flags = lang.inspect_values(rows, p)
                    if any(not x["ok"] for x in flags.values()):
                        entry.update(status="guard", flags=flags)
                        continue
                except (ValueError, ArithmeticError) as exc:
                    entry.update(status="invalid", reason=str(exc)[:180])
                    continue
                origin = root / (label + ".json")
                _save(origin, dict(inputs=p, outputs=task["outputs"], commands=rows))
                state = engine.state(root, sensors, origin, {}, p, True)
                entry.update(status=state["status"], state=state)
                ob = evidence.inspect(label, state, origin, sensors)
                signature = _signature(ob, task["outputs"])
                entry.update(valid=signature is not None, measured=signature)
                if label == "base":
                    initial = signature
                    if initial:
                        entry["effect"] = "baseline"
                else:
                    entry["effect"] = _difference(initial, signature)
    except ArithmeticError as exc:
        record["reason"] = f"undefined model expression: {str(exc)[:160]}"
    except Exception as exc:
        evidence.issues.append(dict(stage="diagnostic", reason=f"{type(exc).__name__}: {str(exc)[:200]}"))
    light = {k: {f: value for f, value in entry.items() if f != "state"}
             for k, entry in record["states"].items()}
    summary = evidence.summary()
    record.update(environment=bool(evidence.issues), issues=evidence.issues, evidence=summary,
                  stable=_fingerprint([case, rows, dims, trees, record["uses"], record["reason"], light, summary]),
                  elapsed=time.monotonic() - start)
    _save(root / "diagnostic.json", record)
    return record
