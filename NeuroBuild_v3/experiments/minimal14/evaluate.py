"""Post-run scoring of the experiment-14 factorial, never imported in design.
The verified experiment-13 evaluator runs with a private output directory.
--check-archive uses archived observations and never starts a guest program.
"""
from __future__ import annotations

import argparse
from hashlib import sha256
from importlib.util import module_from_spec, spec_from_file_location
import json
from pathlib import Path
import re
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
LAB = ROOT / "runtime/generalization/experiment14"
OLD = LAB.parent / "experiment13"


def require(ok, message):
    if not ok:
        raise ValueError(message)


def read(path):
    return json.loads(path.read_bytes())


def hash_file(path):
    return sha256(path.read_bytes()).hexdigest()


def frozen_at(root):
    h = (root / "frozen.sha256").read_text("utf8").split()[0]
    require(h == hash_file(root / "frozen.json"), f"{root.name} freeze hash changed")
    return read(root / "frozen.json")


def source_guard():
    prior = frozen_at(OLD)["sources"]
    for p in ("experiments/minimal13/evaluate.py", "experiments/minimal13/aggregate.py",
              "experiments/minimal12/adjudicate.py", "experiments/minimal12/rubric.py",
              "experiments/root_cause_11/geometry.vm.py", "backend/quality_probes/open_delta.py"):
        require(hash_file(ROOT/p) == prior[p], f"frozen measurement source changed: {p}")


def scorer():
    """Bind a fresh module instance to the new output directory.
    Never import code from the jobs directory or modify the original module.
    """
    source_guard()
    spec = spec_from_file_location("_isolated_scoring14", ROOT/"experiments/minimal13/evaluate.py")
    module = module_from_spec(spec)
    spec.loader.exec_module(module)
    require(module.LAB == OLD and module.OLD.name == "experiment12", "unexpected evaluator paths")
    module.LAB = LAB
    return module


def subject(folder, item, study):
    """Bind each recorded call, code, measurement and selection to its own run."""
    key = item["key"]
    name = f'{item["arm"]}-{item["case"]}-{item["seed"]}'
    require(key == name and re.fullmatch("[A-E]-[1-5]-(101|202|303)", name)
            and re.fullmatch("[0-9a-f]{32}", item["job_id"]), "trial index mismatch")
    expected = study["arms"][item["arm"]]
    spec = study["inputs"]
    case = spec["jobs"][item["case"]-1]
    job = folder / "jobs" / item["job_id"]
    log, choice = read(job/"result.json"), read(job/"selection.json")
    require(log.get("finished_at") and log["status"] != "running", f"{key} is not sealed")
    require(not log.get("verified_for_approval") and not choice.get("verified_for_approval"),
            f"{key} has publication privileges")
    require(log["job_id"] == item["job_id"] and log["seed"] == item["seed"]
            and log["model"]["digest"] == expected["digest"] and log["model"]["name"] == expected["model"]
            and log["input_sha256"] == spec["sha256"] and log["revision"] == spec["revision"]
            and log["request"] == case["request"] and log["selected_ids"] == case["selected_ids"],
            f"{key} trial identity mismatch")
    options = dict(study["settings"]["options"], seed=item["seed"])
    require(log["limits"] == study["settings"]["budget"] and log["attempt_limit"]==log["limits"]["attempts"],
            f"{key} budget change")
    for i, call in enumerate(log["calls"], 1):
        req = read(job/f"call-{i}.json")
        require(call["digest"] == expected["digest"] and req["model"] == expected["model"]
                and all(req["options"].get(k) == v for k,v in options.items())
                and not req.get("think") and call["name"] == req["model"], f"{key} model drift at call {i}")
        require(log["request"] in req["messages"][1]["content"], f"{key} dropped request at call {i}")
    for j, probe in enumerate(log.get("investigations", []), 1):
        require(probe.get("trusted") is False and
                hash_file(job/f"investigate-{j}.py") == probe["code_sha256"] and
                hash_file(job/f"probe-{j}.py") == probe["executed_sha256"], f"{key} investigation mismatch")
    ids = {}
    for attempt in log["attempts"]:
        n = attempt["attempt"]
        require(attempt.get("input_sha256")==spec["sha256"], f"{key} unexpected design input")
        require(hash_file(job/f"code-{n}.py") == attempt["code_sha256"], f"{key} design source mismatch")
        if attempt.get("runner"):
            require(hash_file(job/f"executed-{n}.py") == attempt["executed_sha256"], f"{key} linked code")
        candidate = attempt.get("candidate_sha256")
        if candidate:
            require(n not in ids and attempt["runner"]["verification"]["status"] == "passed"
                    and not attempt["runner"]["resource_violation"], f"{key} invalid candidate")
            ids[n] = candidate
            view = folder/"views"/f"{key}-{n}"
            require(hash_file(view/"candidate.ifc") == candidate, f"{key} foreign IFC")
            m = attempt.get("measurement")
            if m:
                require(m["candidate_sha256"] == candidate and m["input_sha256"] == spec["sha256"],
                        f"{key} foreign online measurements")
    require(all(not c.get("ready_for_approval") for c in choice["candidates"]), f"{key} review scope")
    require({c["attempt"]:c["id"] for c in choice["candidates"]} == ids
            and len(choice["candidates"]) == len(ids), f"{key} incomplete candidate ledger")
    pick = choice["selected"]
    require((pick is None and not choice["normal"]) or
            (type(pick) is int and pick in ids and ids[pick] == choice["candidate_id"]), f"{key} foreign choice")
    if choice["normal"]:
        decisions=log["attempts"][pick-1].get("self_observations", [])
        require(log["status"]=="candidate_only" and decisions
                and decisions[-1].get("effective",decisions[-1]["action"])=="finish"
                and any(c["stage"]=="observe" and c["attempt"]==pick for c in log["calls"]),
                f"{key} unfinished or unreviewed candidate was labeled normal")
    return job, log, choice


def provenance(path, log):
    """Seal every model request body alongside the immutable result and selection."""
    return {f"call-{i}.json":hash_file(path/f"call-{i}.json") for i in range(1,len(log["calls"])+1)}


def audit_attempts(folder, result, item, attachment, baseline):
    """Recompute every score from the separate, bound observations. No host-side IFC parsing."""
    from experiments.minimal12.rubric import measure_checks
    job, log, choice = attachment
    key = item["key"]
    require(all(result[k] == v for k,v in item.items()) and result["frozen_sha256"] == hash_file(folder/"frozen.json")
            and result["result_sha256"] == hash_file(job/"result.json")
            and result["selection_sha256"] == hash_file(job/"selection.json"), f"{key} post-run binding changed")
    require(result["selected"] == choice["selected"] and result["normal"] == choice["normal"]
            and result["selection_status"] == choice["status"]
            and result["request"] == log["request"] and result["selected_ids"] == log["selected_ids"]
            and result["status"] == log["status"], f"{key} decision changed")
    if folder!=OLD:
        require(result["requests_sha256"] == provenance(job,log), f"{key} model request changed")
    records = result["attempts"]
    require(len(records) == sum(c["stage"] in ("submit","repair") for c in log["calls"]),
            f"{key} missing submissions")
    for n, scored in enumerate(records, 1):
        t = log["attempts"][n-1] if n <= len(log["attempts"]) else {}
        if t:
            require(t["attempt"]==n and t["status"]==scored["status"]
                    and t["code_sha256"]==scored["code_sha256"]
                    and t.get("executed_sha256")==scored.get("executed_sha256"), f"{key} submission changed")
        require(scored["attempt"] == n and scored.get("ifc") == t.get("candidate_sha256")
                and scored["self_review"] == t.get("self_observations", []), f"{key} candidate mismatch")
        if not scored["view"]:
            require(scored["outcome"] == "failed" and not scored.get("ifc"), f"{key} missing IFC")
            continue
        require(scored["view"] == f"{key}-{n}", f"{key} candidate reference")
        view = folder/"views"/scored["view"]
        m = read(view/"measured.json")
        require(scored["measurement_sha256"] == hash_file(view/"measured.json")
                and scored["ifc"] == m["sha256"] == hash_file(view/"candidate.ifc")
                and m["scene_sha256"] == hash_file(view/"scene.json")
                and m["input_sha256"] == baseline["sha256"], f"{key} invalid measured scene")
        if scored["outcome"] == "unverified":
            require("error" in scored and not scored.get("checks"), f"{key} unjustified missing score")
        else:
            checks = measure_checks(item["case"], baseline, m, log["selected_ids"])
            require(checks == scored["checks"] and checks["verdict"] == scored["outcome"], f"{key} score drift")
    last = records[-1]["outcome"] if records else "failed"
    picked = records[choice["selected"]-1]["outcome"] if choice["selected"] else (
        "unverified" if choice["status"] in ("review", "ask") else "failed")
    require(last == result["verdict"] and picked == result["selected_verdict"]
            and result["normal_met"] == (result["normal"] and picked == "met"), f"{key} score columns")


def protocol(folder):
    source_guard()
    study = frozen_at(folder)
    require(study["inputs"] == read(OLD / "inputs.json") == read(folder/"inputs.json") and
            study["inputs"]["sha256"] == hash_file(folder/"base.ifc"), "different study input")
    order = study["order"]
    require(len({i["key"] for i in order}) == len({i["job_id"] for i in order}) == len(order), "duplicate trial")
    return study


def bound_base(folder):
    view = folder/"views/base"
    before = read(view/"measured.json")
    require(before["sha256"] == hash_file(view/"candidate.ifc") == hash_file(folder/"base.ifc")
            and before["scene_sha256"] == hash_file(view/"scene.json"), "unbound baseline")
    return before


def archive_control():
    old = protocol(OLD)
    before = bound_base(OLD)
    total = 0
    for item in old["order"]:
        result = read(OLD / "evaluation" / (item["key"] + ".json"))
        attachment = subject(OLD, item, old)
        audit_attempts(OLD, result, item, attachment, before)
        total += sum(bool(t["view"]) for t in result["attempts"])
    require(len(old["order"]) == 75 and total == 110, "incomplete archive")
    print("Read-only archive check: 75 jobs, 110 verified scene/IFC pairs and scores reproduced")


def process(arms, base_only=False):
    require(arms and set(arms) <= set("ABCDE"), "invalid arms")
    old = scorer()
    study = protocol(LAB)
    base = old.base_record(study["inputs"])
    if base_only:
        print("Experiment 14 baseline", base["sha256"])
        return
    # Do not create any scores for the requested arm set before every selection is closed.
    order = [i for i in study["order"] if i["arm"] in arms]
    require(len(order)==15*len(set(arms)) and
            all((LAB/"jobs"/i["job_id"]/"selection.json").exists() for i in order),
            "requested trials are not all sealed; finish generation first")
    for item in order:
        subject(LAB,item,study)
    for item in order:
        target = LAB/"evaluation"/(item["key"]+".json")
        attachment = subject(LAB, item, study)
        if target.exists():
            result = read(target)
        else:
            result = old.adjudicate_job(study["inputs"], base, item, study, *attachment)
            result["requests_sha256"] = provenance(*attachment[:2])
        audit_attempts(LAB, result, item, attachment, base)
        old.once(target, result)
        print(item["key"], result["verdict"], result["selected_verdict"], result["normal_met"], flush=True)
    print("Adjudicated", len(order), "trials")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--arms", default="ABCD")
    parser.add_argument("--check-archive", action="store_true")
    parser.add_argument("--base-only", action="store_true")
    args = parser.parse_args()
    if args.check_archive:
        archive_control()
    else:
        process(args.arms, args.base_only)
