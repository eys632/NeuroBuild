"""Offline counterfactuals on the original study 5 C histories. No sampling."""
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import re
import sys
import time

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "foundation05"))
from core import LAB, read, save, digest, encode, lang, string, wire
import assess
import cad
import checks
import collect
import seal

PREFIX = LAB.parent / "06" / "prefix"
BATCH = LAB / "batch"
FROZEN = "fc05c52631d638a3a1a7a34f34c985b859cb808fb2f6d4fb3f5768a004be72a5"
PRIOR = "1c5ce234afad7facca2bc9f11b9925d9cd0c3770c95237cafa462767a8e957b9"
SCORES = ("cad", "initial", "valid", "success")


def offline(*args, **kwargs):
    raise RuntimeError("networked model calls forbidden during replay")


def _old():
    """Reconstruct all original records. Restrict new timing analysis to C."""
    wire.api = wire.invoke = offline
    assert seal.sha(BATCH / "frozen.json") == FROZEN
    frozen = seal.confirm(BATCH)
    initial = read(BATCH / "checks.json")["initial"]
    hashes = collect.process(BATCH, frozen["plan"], seal.TASKS, offline=True)
    assert hashes == read(BATCH / "records.json")
    for key, item in initial.items():
        assert seal.sha(BATCH / "calls" / key / "00/1/request.json") == item["payload"]
        assert seal.sha(BATCH / "calls" / key / "record.json") == hashes[key]
    assert set(hashes) == set(initial)
    primary, replay = LAB / "primary", LAB / "replay"
    assert seal.sha(primary / "summary.json") == seal.sha(replay / "summary.json") == PRIOR
    assess.compare(primary, replay)
    summary = read(primary / "summary.json")["rows"]
    rows = {}
    for key, allocation in frozen["plan"].items():
        if allocation.get("group") != "C":
            continue
        task = seal.TASKS[allocation["case"]]
        folder = BATCH / "calls" / key
        record = read(folder / "record.json")
        original = summary[key]
        commands = record["commands"]
        selected = [h for h in record["history"] if h["outcome"] == "accepted"]
        assert [h["step"] for h in selected] == list(range(len(commands)))
        assert len(commands) <= 64 and record["generated"] <= 2048
        assert all(h["normal"] == digest(encode(dict(sorted(c.items()))))
                   for h,c in zip(selected, commands, strict=True))
        assert original["source"] == hashes[key] and original["adopted"] == len(commands)
        assert original["normalized"] == (assess.normalize(commands) if commands else None)
        assert original["calls"] == assess.calls(folder, record, "C", task)
        assert original["cost"] == assess.cost(record)
        prior = primary / "rows" / key
        past = read(prior / "result.json")
        assert read(prior / "stable.json") == cad.reduced(prior, past)
        assert original["stages"] == dict(assess.funnel("C", task, record),
                                          **{k: past.get(k, False) for k in SCORES})
        assert all(original[k] == past[k] for k in ("stage", "first", "reason"))
        rows[key] = (allocation, record, original, read(prior / "links.json")["nodes"])
    assert len(rows) == 54
    seal_data = dict(frozen=FROZEN, decision=PRIOR, records=seal.sha(BATCH / "records.json"),
                     first_payloads=len(initial), records_replayed=len(hashes),
                     script=seal.sha(Path(__file__)), protocol=seal.sha(HERE/"prefixes.md"),
                     assess=seal.sha(Path(assess.__file__)))
    return rows, seal_data


def _flow(task, commands, nodes):
    """Output references point only backwards. Record consumers separately."""
    rows = lang.parse("F2", string(commands)) if commands else []
    lang.bind(rows, task["inputs"], [])
    defined = {name: None for name in task["outputs"]}
    first = None
    trail, reaches = [], {}
    for index, (name,(op,*args)) in enumerate(rows, 1):
        node = nodes[name]
        assert node["kind"] == lang.SPECS[op][0] and node["op"] == op
        actual = [v[1:] for a in args for v in (a if type(a) is list else [a]) if type(v) is str]
        assert actual == list(node["refs"].values())
        reaches[name] = set().union(*(reaches.get(x, set()) for x in actual))
        if name in defined and node["kind"] == "s":
            defined[name] = index
            reaches[name].add(name)
        if first is None and all(defined.values()):
            first = index
        if first is not None and index > first:
            trail.append(dict(at=index, id=name, op=op, kind=node["kind"], refs=node["refs"],
                              outputs=node["outputs"], guards=node["guards"],
                              consumes_outputs=sorted(reaches[name])))
    ancestors = {name: set() for name in nodes}
    for name in reversed(list(nodes)):
        if defined.get(name):
            ancestors[name].add(name)
        for parent in nodes[name]["refs"].values():
            if parent in ancestors:
                ancestors[parent].update(ancestors[name])
    assert all(sorted(ancestors[name]) == node["outputs"] for name,node in nodes.items())
    assert not any(t["outputs"] for t in trail)
    return first, defined, trail


def _evaluate(engine, base, key, case, name, commands):
    slot = dict(at=len(commands) or None, path=None, stage="missing", reason="해당 시점 없음",
                cad=False, initial=False, valid=False, success=False, invalid_ok=None,
                document_sha=None, stable=None, observations=0, guards=[], first=None,
                invalid={}, reopened=False, jobs={}, measured_states={}, failed_metrics=[])
    if not commands:
        return slot
    text = string(commands)
    path = base / "rows" / key / name
    save(path / "prefix.json", commands)
    assert (path / "prefix.json").read_bytes() == text.encode("utf8")
    result = engine.design(path, case, "F2", text)
    save(path / "result.json", result)
    stable = cad.reduced(path, result)
    save(path / "stable.json", stable)
    slot.update(path=path.relative_to(base).as_posix(), document_sha=seal.sha(path / "prefix.json"),
                stage=result["stage"] if result["types"] else "missing",
                reason=result["reason"], stable=assess.normalize(stable), first=result["first"],
                guards=[c["id"] for c in commands if c["op"] in lang.GUARD],
                invalid_ok=result["invalid_ok"], **{k:result[k] for k in SCORES})
    if not result["types"]:
        assert not result["steps"] and result["reason"].startswith("output solid required")
        return slot
    assert result["canonical"] == seal.sha(path / "document.json")
    counters = Counter()
    for step, state in stable["states"].items():
        for role in ("worker","observer"):
            if role in state:
                counters[role] += 1
                code, access, unchanged = state[role][:3]
                if code or not access or not unchanged:
                    counters["job_error"] += 1
        if state.get("files"):
            assert state["preserved"]
        if "observer" in state and "verdict" not in state:
            folder = path / "work" / result["steps"][step]["observer"]
            if not (folder / "observation.json").is_file():
                continue
            obs = read(folder / "observation.json")
            slot["observations"] += 1
            slot["measured_states"][step] = {k:v["sha256"] for k,v in obs["objects"].items()}
            if step == "start":
                slot["reopened"] = all(v["valid"] for v in obs["objects"].values())
                slot["failed_metrics"] = [v for v in obs["metrics"] if not v["ok"]]
    slot["jobs"] = dict(counters)
    slot["invalid"] = dict(Counter(x["verdict"] for x in result["invalid"]))
    return slot


def _one(engine, dest, key, evidence):
    allocation, record, old, nodes = evidence
    case, commands = allocation["case"], record["commands"]
    task = seal.TASKS[case]
    first_at, outputs, tail = _flow(task, commands, nodes)
    ready = record["stage"] == "ready"
    if ready:
        assert first_at and record["finished"] and record["document"] == string(commands)
    cohort = "ready" if ready else "unfinished" if first_at else "missing"
    if cohort == "unfinished":
        assert not record["finished"]
    first = _evaluate(engine, dest, key, case, "first", commands[:first_at] if first_at else [])
    shared = bool(first_at and first_at == len(commands))
    last = first if shared else _evaluate(engine, dest, key, case, "last", commands)
    both = sorted(set(first["measured_states"]) & set(last["measured_states"]))
    different = [s for s in both if first["measured_states"][s] != last["measured_states"][s]]
    original = dict(stage=old["stage"], reason=old["reason"], finished=record["finished"],
                    record_stage=record["stage"], record_reason=record["reason"], **old["stages"])
    row = dict(**allocation, source=old["source"], original=original, cohort=cohort,
               accepted=len(commands), calls=len(record["history"]), outputs=outputs,
               tail=tail, shared=shared, first=first, last=last,
               invalid_required=sum(len(bad) for *_,bad in checks.boundaries(case)),
               common_states=both, unequal_brep=different,
               same_original=last["stable"] == old["stable"] if ready else None)
    save(dest / "rows" / key / "flow.json", row)
    return row


def _totals(rows):
    report = {}
    for group in ("ready","unfinished","missing","all"):
        sample = {k:v for k,v in rows.items() if group in (v["cohort"],"all")}
        block = report[group] = dict(n=len(sample), shared=sum(x["shared"] for x in sample.values()))
        for name in ("first","last"):
            slots = [x[name] for x in sample.values()]
            block[name] = dict(exists=sum(s["at"] is not None for s in slots),
                               **{k:sum(s[k] for s in slots) for k in (*SCORES,"reopened")},
                               wrong_initial=sum(s["reopened"] and not s["initial"] for s in slots),
                               stages=dict(Counter(s["stage"] for s in slots)),
                               applicable=sum(x["invalid_required"] for x in sample.values()),
                               invalid=dict(sum((Counter(s["invalid"]) for s in slots),Counter())),
                               required_no_guard=[k for k,v in sample.items() if
                                                  v["invalid_required"] and v[name]["at"] and not v[name]["guards"]],
                               passed=[k for k,v in sample.items() if v[name]["success"]])
        block["lost_if_early"] = [k for k,v in sample.items() if v["last"]["success"] and not v["first"]["success"]]
        block["first_only"] = [k for k,v in sample.items() if v["first"]["success"] and not v["last"]["success"]]
        block["unseen_comparisons"] = {k:[a["id"] for a in v["tail"] if a["kind"]=="b"]
                                       for k,v in sample.items() if any(a["kind"]=="b" for a in v["tail"])}
        block["after_geometry"] = [k for k,v in sample.items() if any(a["kind"] in "sw" for a in v["tail"])]
        block["tail_counts"] = dict(Counter(a["kind"] for v in sample.values() for a in v["tail"]))
        block["mismatched_files"] = [k for k,v in sample.items() if v["unequal_brep"]]
        block["both_measured"] = sum(bool(v["common_states"]) for v in sample.values())
    return report


def _destination(label):
    assert re.fullmatch(r"[A-Za-z0-9_-]{1,40}", label)
    dest = (PREFIX / label).resolve()
    assert dest.parent == PREFIX
    return dest


def run(label, threads=8):
    start = time.perf_counter()
    dest = _destination(label)
    assert not dest.exists() and 1 <= threads <= 10
    trials, prior = _old()
    # Restrict the original launcher's data root to this single fresh run.
    cad.LAB = dest
    engine = cad.adapted(dest)
    save(dest / "prior.json", prior)
    with ThreadPoolExecutor(threads) as pool:
        jobs = {k:pool.submit(_one, engine, dest, k, v) for k,v in trials.items()}
        rows = {k:j.result() for k,j in jobs.items()}
    unique = {r[n]["path"]:r[n] for r in rows.values() for n in ("first","last") if r[n]["path"]}
    jobs = dict(sum((Counter(s["jobs"]) for s in unique.values()),Counter()))
    counters = _totals(rows)
    result = dict(prior=prior, rows=rows, counts=counters, jobs=jobs, documents=len(unique),
                  prior_changes=[k for k,v in rows.items() if v["same_original"] is False])
    save(dest / "summary.json", result)
    save(dest / "time.json", dict(seconds=time.perf_counter()-start, threads=threads,
                                  summary=seal.sha(dest / "summary.json")))
    print(label, read(dest / "time.json"), jobs, "prior changes", result["prior_changes"], flush=True)
    for group, data in counters.items():
        print(group, data["n"], [[data[s][k] for k in SCORES] for s in ("first","last")], flush=True)


def _check(label):
    root = _destination(label)
    source = root / "summary.json"
    assert read(root / "time.json")["summary"] == seal.sha(source)
    data = read(source)
    assert read(root / "prior.json") == data["prior"] and _totals(data["rows"]) == data["counts"]
    for key,row in data["rows"].items():
        assert read(root / "rows" / key / "flow.json") == row
        for s in (row["first"], row["last"]):
            if not s["path"]:
                continue
            path = root / s["path"]
            assert seal.sha(path / "prefix.json") == s["document_sha"]
            result = read(path / "result.json")
            saved = read(path / "stable.json")
            assert saved == cad.reduced(path, result) and assess.normalize(saved) == s["stable"]
    return seal.sha(source)


def compare(a, b):
    assert _destination(a) != _destination(b)
    x,y = _check(a),_check(b)
    print("prefix summaries", x, y)
    assert x == y


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("checks required")
    if sys.argv[1] == "run":
        run(sys.argv[2], int(sys.argv[3]) if len(sys.argv) > 3 else 8)
    elif sys.argv[1] == "compare":
        compare(sys.argv[2],sys.argv[3])
    else:
        raise SystemExit("run NAME [THREADS] | compare NAME NAME")
