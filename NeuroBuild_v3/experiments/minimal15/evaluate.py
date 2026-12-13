"""Independent, post-seal evaluation. Never import this from a model or controller.

The original observer and primary rubric are bound to a private lab. No model code
is evaluated here. --check-archive reads only experiment 14, without invoking a guest.
"""
from __future__ import annotations

import argparse
import json
import re
from collections import Counter

from experiments.minimal13.evaluate import once
from experiments.minimal14 import evaluate as previous
from experiments.minimal14.evaluate import hash_file, read, require
from .protocol import LAB, OLD, ROOT, core, digest, vm


def expected():
    main = {(a, n, s, "main") for a in "ABC" for s in (101, 202, 303)
            for n in range(1, 4 if a == "C" else 6)}
    return main | {("B", f"T{i}", 101, "transfer") for i in range(1, 6)} | {
        (a, f"N{i}", 404, "new") for a in "AB" for i in range(1, 9)
    } | {("B", "R1", 101, "resume")}


def schedule(order):
    require(len(order) == len(expected()) == len({r["job_id"] for r in order}), "missing/duplicate trial")
    require({(r["arm"], r["case"], r["seed"], r["subset"]) for r in order} == expected(),
            "unexpected contrast")
    for r in order:
        require(r["key"] == f'{r["arm"]}-{r["case"]}-{r["seed"]}'
                and re.fullmatch("[a-f0-9]{32}", r["job_id"]), "invalid trial identifier")


def sealed(folder, study):
    manifest = read(folder / "sealed.json")
    require(manifest["freeze"] == hash_file(folder / "frozen.json"), "study changed after sealing")
    paths = manifest["jobs"]
    artifacts = manifest.get("artifacts")
    if folder == LAB and study.get("sources"):
        require(isinstance(artifacts, dict), "missing sealed views")
    for item in study["order"]:
        prefix = f'jobs/{item["job_id"]}/'
        require(all(prefix+k in paths for k in ("selection.json", "result.json")),
                f'{item["key"]} selection is not sealed')
        log = read(folder / prefix / "result.json")
        require(all(prefix+f"call-{i}.json" in paths for i in range(1, 1+len(log["calls"]))),
                f'{item["key"]} model inputs not sealed')
        if artifacts is not None:
            bound = read(folder/prefix/"bound.json")
            require(bound == {"selection": paths[prefix+"selection.json"], "job": paths[prefix+"result.json"]},
                    "pre-seal decision mismatch")
            for t in log["attempts"]:
                if t.get("candidate_sha256"):
                    view = f'views/{item["key"]}-{t["attempt"]}/'
                    require(artifacts[view+"candidate.ifc"] == t["candidate_sha256"] and view+"scene.json" in artifacts,
                            "missing sealed pair")
    for name, digest in list(paths.items()) + list((artifacts or {}).items()):
        path = folder / name
        require(path.resolve().is_relative_to(folder) and hash_file(path) == digest, f"seal drift: {name}")


def protocol(archive=False, *, base_only=False):
    folder = OLD if archive else LAB
    old = previous.protocol(OLD)
    if archive:
        sealed(OLD, old)
        return old
    for path in ("experiments/minimal14/evaluate.py", "experiments/minimal14/aggregate.py"):
        require(hash_file(ROOT/path) == old["sources"][path], "changed experiment 14 evaluator")
    frozen = previous.frozen_at(folder)
    schedule(frozen["order"])
    for relative, stamp in frozen["sources"].items():
        if relative.startswith(("experiments/minimal15/", "experiments/minimal14/", "experiments/minimal13/")):
            require(hash_file(ROOT/relative) == stamp, f"frozen code drift: {relative}")
    require(frozen["inputs"] == old["inputs"] == read(folder/"inputs.json")
            and hash_file(folder/"base.ifc") == frozen["inputs"]["sha256"], "baseline changed")
    require(all(frozen["arms"][a][k] == old["arms"]["D"][k] for a in "ABC" for k in ("model", "digest"))
            and all(frozen["settings"][k] == old["settings"][k] for k in ("options", "budget")),
            "model, sampling or budget changed")
    if not base_only:
        sealed(folder, frozen)
    return frozen


def subject(folder, item, study):
    if item.get("subset", "main") == "main":
        return previous.subject(folder, item, study)
    case, key = item["case"], item["key"]
    spec, = (q for q in read(folder/"transfer/inputs.json")["jobs"] if q["key"] == case)
    path = folder/"jobs"/item["job_id"]
    log, choice = read(path/"result.json"), read(path/"selection.json")
    arm = study["arms"][item["arm"]]
    require(log.get("finished_at") and log["status"] != "running"
            and log["job_id"] == item["job_id"] and log["seed"] == item["seed"]
            and log["model"]["name"] == arm["model"] and log["model"]["digest"] == arm["digest"]
            and log["input_sha256"] == spec["sha256"] == hash_file(folder/"transfer"/spec["filename"])
            and all(log[k] == spec[k] for k in ("revision", "request", "selected_ids"))
            and not any(d.get("verified_for_approval") for d in (log, choice))
            and log["limits"] == study["settings"]["budget"]
            and log["attempt_limit"] == log["limits"]["attempts"], f"{key} trial changed")
    options = dict(study["settings"]["options"], seed=item["seed"])
    for i, call in enumerate(log["calls"], 1):
        inp = read(path/f"call-{i}.json")
        text = inp["messages"][1]["content"]
        require(inp["model"] == arm["model"] == call["name"] and call["digest"] == arm["digest"]
                and not inp.get("think") and all(inp["options"].get(k) == v for k, v in options.items())
                and (spec["request"] in text or json.dumps(spec["request"], ensure_ascii=False) in text),
                f"{key} input or model drift in call {i}")
    designs = [c for c in log["calls"] if c["stage"] in ("submit", "repair")]
    require(len(log["attempts"]) <= len(designs) <= len(log["attempts"])+1, "missing submission")
    candidates = {}
    for n, t in enumerate(log["attempts"], 1):
        require(t["attempt"] == n and t["input_sha256"] == spec["sha256"]
                and digest(core.public_code(designs[n-1]["public_response"]).encode()) ==
                    t["code_sha256"] == hash_file(path/f"code-{n}.py"), f"{key} code changed")
        if t.get("runner"):
            require(t["executed_sha256"] == hash_file(path/f"executed-{n}.py"), f"{key} executed source")
        if t.get("candidate_sha256"):
            sha = t["candidate_sha256"]
            require(t["runner"]["verification"]["status"] == "passed"
                    and not t["runner"]["resource_violation"]
                    and sha == hash_file(folder/"views"/f"{key}-{n}/candidate.ifc"), f"{key} invalid IFC")
            if t.get("measurement"):
                m = t["measurement"]
                require(m["input_sha256"] == spec["sha256"] and m["candidate_sha256"] == sha,
                        f"{key} observation drift")
            candidates[n] = sha
    require(len(candidates) == len(choice["candidates"]) == len({x["attempt"] for x in choice["candidates"]})
            and all(not t.get("ready_for_approval")
            and candidates[t["attempt"]] == t["id"] for t in choice["candidates"]), f"{key} ledger")
    chosen = choice["selected"]
    require((chosen is None and not choice["normal"]) or
            (type(chosen) is int and candidates[chosen] == choice["candidate_id"]), f"{key} foreign selection")
    if choice["normal"]:
        review = log["attempts"][chosen-1]["self_observations"][-1]
        require(log["status"] == "candidate_only" and review.get("effective", review["action"]) == "finish"
                and any(c["stage"] == "observe" and c["attempt"] == chosen for c in log["calls"]),
                "missing normal review")
    return path, log, choice


def supplemental(record, log):
    sid = (log.get("scene") or {}).get("job_id")
    if sid:
        task = vm.get_job(sid)
        require(task["job_id"] == sid and sid not in record["vm"], "scene VM duplicate")
        record["vm"][sid] = dict(kind="scene", ms=task["duration_ms"], status=task["status"],
                                 limits=task["resource_violation"])


def transfer_ledger(path, log, result_file):
    """Bind VM accounting separately. The only transfer judgments are in transfer/evaluation."""
    tasks = {}

    def add(kind, uid):
        task = vm.get_job(uid)
        require(task["job_id"] == uid and uid not in tasks, "invalid VM id")
        tasks[uid] = dict(kind=kind, ms=task["duration_ms"], status=task["status"],
                          limits=task["resource_violation"])

    for uid in (log.get("survey") or {}).get("probes", []):
        add("survey", uid)
    if log.get("catalog"):
        add("catalog", log["catalog"]["job_id"])
    for test in log.get("static", []):
        add("diagnostic", test["job_id"])
    for n, probe in enumerate(log.get("investigations", []), 1):
        require(hash_file(path/f"investigate-{n}.py") == probe["code_sha256"]
                and hash_file(path/f"probe-{n}.py") == probe["executed_sha256"], "changed investigation")
        add("investigate_" + probe["scope"], probe["job_id"])
    for attempt in log["attempts"]:
        if attempt.get("runner"):
            add("design", attempt["runner"]["job_id"])
        if attempt.get("result_probe"):
            add("candidate_survey", attempt["result_probe"])
        for uid in (attempt.get("measurement") or {}).get("job_ids", []):
            add("paired_measurement", uid)
    return dict(vm=tasks, result_sha256=hash_file(path/"result.json"),
                selection_sha256=hash_file(path/"selection.json"), score_sha256=hash_file(result_file))


def audit(folder, study, item, before, attachment):
    score = read(folder/"evaluation"/(item["key"]+".json"))
    previous.audit_attempts(folder, score, item, attachment, before)
    sid = (attachment[1].get("scene") or {}).get("job_id")
    require({uid for uid, x in score["vm"].items() if x["kind"] == "scene"} ==
            ({sid} if sid else set()), "unaccounted scene observation")
    return score


def archive_control():
    old = protocol(True)
    before = previous.bound_base(OLD)
    counts = Counter()
    for item in old["order"]:
        result = audit(OLD, old, item, before, subject(OLD, item, old))
        counts.update(jobs=1, ifcs=sum(bool(t["view"]) for t in result["attempts"]),
                      ever=any(t["outcome"] == "met" for t in result["attempts"]),
                      selected=result["selected_verdict"] == "met", delivered=result["normal_met"])
    print("Historical scores reproduced (14 only)", dict(counts))


def process(base_only=False):
    study = protocol(base_only=base_only)
    old = previous.scorer()
    old.LAB = LAB
    if base_only:
        print("Primary baseline", old.base_record(study["inputs"])["sha256"])
        return
    # No trial is evaluated until every run and decision is sealed, including the continuation.
    for item in study["order"]:
        subject(LAB, item, study)
    from . import transfer
    transfer.check()
    base = old.base_record(study["inputs"])
    for item in study["order"]:
        key = item["key"]
        attachment = subject(LAB, item, study)
        path, log, choice = attachment
        if item["subset"] != "main":
            result = transfer.adjudicate(item, log, choice)
            require(result == read(LAB/"transfer/evaluation"/f"{key}.json"), f"{key} transfer result")
            once(LAB/"evaluation"/f"{key}-ledger.json", transfer_ledger(
                path, log, LAB/"transfer/evaluation"/f"{key}.json"))
            print(key, "transfer evaluated", flush=True)
            continue
        target = LAB/"evaluation"/f"{key}.json"
        if not target.exists():
            result = old.adjudicate_job(study["inputs"], base, item, study, *attachment)
            result["requests_sha256"] = previous.provenance(path, log)
            supplemental(result, log)
            previous.audit_attempts(LAB, result, item, attachment, base)
            once(target, result)
        result = audit(LAB, study, item, base, attachment)
        print(key, result["verdict"], result["selected_verdict"], result["normal_met"], flush=True)
    sealed(LAB, study)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    action = parser.add_mutually_exclusive_group()
    action.add_argument("--check-archive", action="store_true")
    action.add_argument("--base-only", action="store_true")
    args = parser.parse_args()
    if args.check_archive:
        archive_control()
    else:
        process(args.base_only)
