"""Independent experiment 17 scoring. Never import into the agent or use to choose a result."""
from __future__ import annotations

import argparse
import re

from experiments.minimal13.evaluate import once
from experiments.minimal14 import evaluate as previous
from experiments.minimal14.evaluate import hash_file, read, require
from experiments.minimal16 import evaluate as prior
from experiments.minimal15.evaluate import audit, sealed, transfer_ledger
from .protocol import LAB, ROOT, core, digest, ready


def expected():
    return {(a,n,s,"main") for a in "VW" for n in range(1,6) for s in (101,202,303)} | {
        (a,f"N{n}",404,"new") for a in "VW" for n in range(1,9)
    } | {(a,f"D{n}",606,"transfer") for a in "VW" for n in range(1,7)} | {
        (a,f"E{n}",707,"unseen") for a in "VW" for n in range(1,7)}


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
    require(all(frozen["arms"][a][k]==old["arms"]["V"][k] for a in "VW" for k in ("model","digest"))
            and all(frozen["settings"][k]==old["settings"][k] for k in ("options","budget")),
            "model, sampling or budget changed")
    from . import transfer
    transfer.check()
    if not base_only:
        require(isinstance(read(LAB/"sealed.json").get("artifacts"),dict),"missing sealed views")
        sealed(LAB,frozen)
    return frozen


def subject(folder,item,study):
    # Reuse the exact source/selection/response/finish binding in experiment 16.
    path,log,choice=prior.subject(folder,item,study)
    limits=log["limits"]
    require(len(log["attempts"])<=limits["attempts"] and len(log["calls"])<=limits["model_calls"],
            f'{item["key"]} excess trial attempts or calls')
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
