"""Single Windows W2 collection, standalone replay and offline checks."""
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parent))

import argparse
import os
import subprocess
import time
import core
import device
import journal
from core import (BASE, BUDGET, HERE, LAB, LIVE, ROOT, STUDY, W1, create, data, decode, digest,
                  dw, encode, exclusive, file_hash, get, git, packets, prior, private,
                  profile, put, read, require, sources, unused, verify_inputs)
from prepare_win import verify


def code():
    return {p.name:file_hash(p) for p in HERE.iterdir() if p.suffix in (".md",".py")}


def precheck():
    unused()
    target=create(LAB/f"offline-{time.time_ns()}")
    initial=code()
    old=verify_inputs()
    delta=prior()
    packets()
    cfg=profile()
    with exclusive(cfg):
        require((W1/"gpu.lock").exists() and (LAB/"gpu.lock").exists(), "lock visibility")
        try:
            with core.shared_lock(W1/"gpu.lock"):
                raise AssertionError("simultaneous collection")
        except FileExistsError:
            pass
    require(not (W1/"gpu.lock").exists(), "shared lock not released")
    require(data(LAB/"regression/exits.json")["exits"] ==
            dict(backend=0,W1=0,probe=0,frontend=0), "failed regression")
    sums=LAB/"regression/evidence.sha256"
    require(file_hash(sums)=="d266c0a26cc511a440872c7e1b9b360242c5d8c0f86240ddda7b981fcf95eaf5",
            "different regression evidence")
    cmd=[sys.executable,"-I","-B","-X","utf8","-m","unittest","discover",
         "-s",str(HERE),"-p","test_*.py","-v"]
    with (target/"tests.log").open("xb") as log:
        result=subprocess.run(cmd,cwd=ROOT,stdout=log,stderr=subprocess.STDOUT)
    log=get(target/"tests.log")
    print(target.name, log.decode("utf8")[-900:],flush=True)
    require(result.returncode==0 and log.strip().endswith(b"OK") and
            b"test_complete_mock_and_independent_score" in log and
            b"test_sample_failed_while_connecting" in log and
            b"test_shared_lock_and_w1_conflict" in log and
            code()==initial and verify_inputs()==old,"offline tests or file drift")
    put(target/"passed.json",dict(files=initial,report=digest(log),science=old,
                                 delta=delta,regression=file_hash(sums)))


def baseline(commit):
    require(git("rev-parse","HEAD").decode()==commit and
            git("rev-parse",commit+"^").decode()==BASE and
            git("branch","--show-current")==b"main" and
            git("remote","get-url","origin").rstrip(b"/") in
            (b"https://github.com/eys632/NeuroBuild",b"https://github.com/eys632/NeuroBuild.git"),
            "not the frozen checkout")
    pins=sources(commit)
    cfg=profile()
    require(cfg["driver"]=="621.47","unexpected driver")
    require(encode(verify())==read(W1/"image.json"), "prepared distribution drift")
    return pins,cfg


def check_freeze(seal):
    raw=get(LAB/"freeze.json")
    f=decode(raw)
    require(digest(raw)==seal and f["science"]==verify_inputs() and f["study"]==STUDY
            and f["budget"]==BUDGET and f["sources"]==sources(f["commit"])
            and data(LAB/"dispatch.json")==dict(seal=seal,budget=BUDGET,study=STUDY),
            "frozen state mismatch")
    review=LAB/f["review"]
    require(file_hash(private(review/"roster.json"))==f["roster"]
            and file_hash(private(review/"survey.json"))==f["survey"], "different device inventory")
    require(digest(get(LAB/"approval.json"))==f["approval"], "approval changed")
    return f


def collect():
    unused()
    grant=data(LAB/"approval.json")
    commit=grant["commit"]
    pins,cfg=baseline(commit)
    plan=packets()
    delta=prior()
    require(grant["study"]==STUDY and grant["budget"]==BUDGET and grant["approved"] is True
            and grant["w1"]==core.SEAL and not (LAB/"service").exists(), "not a fresh approval")
    offline=LAB/grant["offline"]
    passed=data(offline/"passed.json")
    require(digest(get(offline/"passed.json"))==grant["proof"] and passed["files"]==code()
            and passed["report"]==digest(get(offline/"tests.log")) and passed["delta"]==delta
            and passed["science"]==verify_inputs() and passed["regression"]==
            file_hash(LAB/"regression/evidence.sha256"), "offline gate changed")
    review=grant["review"]
    with exclusive(cfg):
        unused()
        known=device.roster(review,grant["roster"],grant["signatures"])
        require(dw.listener(cfg["port"]) is None and profile()==cfg and sources(commit)==pins,
                "port or frozen state changed")
        freeze=dict(study=STUDY,budget=BUDGET,commit=commit,sources=pins,science=passed["science"],
                    survey=file_hash(private(LAB/review/"survey.json")),review=review,
                    roster=grant["roster"],offline=grant["proof"],approval=digest(get(LAB/"approval.json")),
                    prior=core.EVIDENCE,delta=delta,python=sys.version,time_ns=time.time_ns())
        seal=put(LAB/"freeze.json",freeze)
        put(LAB/"dispatch.json",dict(seal=seal,budget=BUDGET,study=STUDY))
        check_freeze(seal)
        print("host seal",seal,flush=True)
        folder=create(LAB/"service")
        service=device.Device(folder,cfg,known,delta)
        s=journal.Session(LIVE,plan,seal,service,mock=False)
        try:
            with device.model_view(folder):
                s.collect()
        except BaseException as exc:
            s.interrupt(exc)
            raise
    try:
        with exclusive(cfg):
            require(dw.listener(cfg["port"]) is None, "listener not returned")
        require(not (W1/"gpu.lock").exists() and not (LAB/"gpu.lock").exists()
                and not os.path.lexists(folder/"models/blobs"), "residual lock or view")
        require(baseline(commit)==(pins,cfg), "postflight mismatch")
        check_freeze(seal)
        put(LAB/"postflight.json",dict(locks=True,port=True,image=True,sources=True,detached=True))
        _,_,evidence=journal.finish(LIVE,plan,seal,mock=False,write=True)
        print("complete",len(evidence["telemetry"]["requests"]), "requests",flush=True)
    except BaseException as exc:
        s.interrupt(exc)
        raise


def score(recheck,partial):
    import analysis_w2
    seal=data(LAB/"dispatch.json")["seal"]
    check_freeze(seal)
    plan=packets()
    if partial:
        require(not (LIVE/"completed.json").exists(), "use full replay")
        replies,times,_,_=journal.recover(LIVE,plan,seal,mock=False,partial=True)
        require(replies,"no confirmed trials to describe")
        analyze=analysis_w2.describe_partial
    else:
        replies,times,_=journal.finish(LIVE,plan,seal,mock=False)
        analyze=analysis_w2.analyze
    dest=LAB/(("partial-" if partial else "")+("replayed" if recheck else "analysis"))
    hashes=analyze(replies,times,dest)
    index=LAB/("partial.sha256" if partial else "analysis.sha256")
    if recheck:
        require(hashes==data(index),"replay drift")
        prior_folder=LAB/("partial-analysis" if partial else "analysis")
        require(all(get(prior_folder/k)==get(dest/k) for k in hashes),"export bytes differ")
    else:
        put(index,hashes)
    print(dest.name,len(replies),len(hashes),digest(encode(hashes)))


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("precheck","survey","collect","score","replay",
                                           "partial","partial-replay"))
    action=parser.parse_args().action
    if action=="precheck":
        precheck()
    elif action=="survey":
        unused()
        device.survey()
    elif action=="collect":
        collect()
    else:
        score("replay" in action,"partial" in action)
