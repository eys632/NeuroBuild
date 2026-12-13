"""Independent experiment 16 scoring. Never import into the agent or use to choose a result."""
from __future__ import annotations

import argparse
import json
import re

from experiments.minimal13.evaluate import once
from experiments.minimal14 import evaluate as previous
from experiments.minimal14.evaluate import hash_file, read, require
from experiments.minimal15 import evaluate as prior
from experiments.minimal15.evaluate import audit, sealed, transfer_ledger
from .protocol import LAB, ROOT, core, digest, ready


def expected():
    return {(a,n,s,"main") for a in "BV" for n in range(1,6) for s in (101,202,303)} | {
        (a,f"N{n}",404,"new") for a in "BV" for n in range(1,9)
    } | {(a,f"D{n}",606,"transfer") for a in "BV" for n in range(1,7)}


def schedule(order):
    require(len(order)==len(expected())==len({r["job_id"] for r in order}), "missing/duplicate trial")
    require({(r["arm"], r["case"], r["seed"], r["subset"]) for r in order} == expected(),
            "unexpected contrast")
    for i,r in enumerate(order):
        require(r["key"]==f'{r["arm"]}-{r["case"]}-{r["seed"]}' and
                re.fullmatch("[a-f0-9]{32}",r["job_id"]), "invalid trial identifier")
        if i%2:
            require(all(order[i-1][k]==r[k] for k in ("case","seed","subset")) and
                    r["arm"]!=order[i-1]["arm"], "mismatched order")
        elif i:
            require(order[i-2]["arm"]!=r["arm"],"arm order did not alternate")


def protocol(*,base_only=False):
    old=prior.protocol()
    frozen=previous.frozen_at(LAB)
    schedule(frozen["order"])
    require(not {r["job_id"] for r in old["order"]}.intersection(r["job_id"] for r in frozen["order"]),
            "an archival trial was reused")
    register=(LAB/"transfer/frozen.json").relative_to(ROOT).as_posix()
    require(register in frozen["sources"],"missing independent study registration")
    for relative,stamp in frozen["sources"].items():
        if relative.startswith(("experiments/","backend/")) or relative==register:
            require(hash_file(ROOT/relative)==stamp,f"frozen code drift {relative}")
    require(frozen["inputs"]==old["inputs"]==read(LAB/"inputs.json") and
            hash_file(LAB/"base.ifc")==frozen["inputs"]["sha256"],"original changed")
    require(all(frozen["arms"][a][k]==old["arms"]["B"][k] for a in "BV" for k in ("model","digest"))
            and all(frozen["settings"][k]==old["settings"][k] for k in ("options","budget")),
            "model, sampling or budget changed")
    from . import transfer
    transfer.check()
    if not base_only:
        require(isinstance(read(LAB/"sealed.json").get("artifacts"),dict),"missing sealed views")
        sealed(LAB,frozen)
    return frozen


def check_delivery(log,choice):
    """A scored success requires a real finish by the model and a finish after control."""
    if not choice["normal"]:
        return
    chosen=choice["selected"]
    decision=log["attempts"][chosen-1]["self_observations"][-1]
    last=log["calls"][-1]
    witness=decision["binding"]
    require(log["status"]=="candidate_only" and chosen==len(log["attempts"])
            and last["stage"]=="observe" and last["attempt"]==chosen
            and witness["base"]==log["input_sha256"] and witness["candidate"]==choice["candidate_id"]
            and not witness["warnings"] and not witness["violations"] and witness.get("passed",True)
            and json.loads(last["public_response"])["action"]==decision["action"]
            ==witness["effective"]==decision["effective"]=="finish",
            "missing model finish or effective finish")


def subject(folder,item,study):
    key,case=item["key"],item["case"]
    if item["subset"]=="main":
        source_file=folder/"base.ifc"
        source=study["inputs"]
        spec=dict(source["jobs"][case-1],revision=source["revision"],sha256=source["sha256"])
    else:
        spec,=(q for q in read(folder/"transfer/inputs.json")["jobs"] if q["key"]==case)
        source_file=folder/"transfer"/spec["filename"]
    path = folder/"jobs"/item["job_id"]
    log, choice = read(path/"result.json"), read(path/"selection.json")
    arm = study["arms"][item["arm"]]
    require(log.get("finished_at") and log["status"] != "running"
            and log["job_id"] == item["job_id"] and log["seed"] == item["seed"]
            and log["model"]["name"] == arm["model"] and log["model"]["digest"] == arm["digest"]
            and log["input_sha256"] == spec["sha256"] == hash_file(source_file)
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
    require(not log.get("scene"),"additional spatial map supplied")
    check_delivery(log,choice)
    return path,log,choice


def process(base_only=False):
    study = protocol(base_only=base_only)
    old = previous.scorer()
    old.LAB = LAB
    require(core.DATA == LAB == old.LAB, "wrong execution lab")
    ready()
    if base_only:
        print("Primary baseline", old.base_record(study["inputs"])["sha256"])
        return
    # No trial is evaluated until every run and decision is sealed.
    for item in study["order"]:
        subject(LAB, item, study)
    from . import transfer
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
            previous.audit_attempts(LAB, result, item, attachment, base)
            once(target, result)
        result = audit(LAB, study, item, base, attachment)
        print(key, result["verdict"], result["selected_verdict"], result["normal_met"], flush=True)
    sealed(LAB, study)


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base-only",action="store_true")
    process(parser.parse_args().base_only)
