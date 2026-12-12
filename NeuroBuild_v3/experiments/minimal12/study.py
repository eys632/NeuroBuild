"""One immutable lab batch. No public endpoint, storage of project changes, or publication."""
from pathlib import Path
from uuid import uuid4
import argparse
import json
import os
import subprocess
import sys
from hashlib import sha256

HERE=Path(__file__).resolve().parent
ROOT=HERE.parents[1]
sys.path.insert(0,str(ROOT))
LAB=ROOT/"runtime/generalization/experiment12"
OLD=ROOT/"experiments/root_cause_11"
SNAP=LAB/"baseline"
from backend import autonomous_agent as core, sandbox_runner as vm
from backend.code_agent import LocalModel, digest, save, utc
from experiments.minimal12 import agent

def read(p):
    return json.loads(p.read_bytes())

def once(p,data):
    with p.open("x",encoding="utf8",newline="\n") as f:
        json.dump(data,f,indent=2,ensure_ascii=False,allow_nan=False)

def hashlist():
    paths=[*HERE.glob("*.py"),HERE/"criteria.md",LAB/"inputs.json",SNAP/"base.ifc",
           SNAP/"release.json",SNAP/"criteria.md",OLD/"minimal.py",OLD/"geometry.vm.py"]
    return {p.relative_to(ROOT).as_posix():digest(p.read_bytes()) for p in sorted(paths)}

def validate():
    e=read(SNAP/"release.json")
    if digest((SNAP/"release.json").read_bytes())!=read(SNAP/"protocol.json")["release"]:
        raise RuntimeError("Original manifest changed")
    for k,h in e["sources_sha256"].items():
        if digest((ROOT/k).read_bytes())!=h:raise RuntimeError(k)
    if read(SNAP/"protocol.json")["criteria"]!=digest((SNAP/"criteria.md").read_bytes()):
        raise RuntimeError("Rubric changed")
    if core.LIMITS!=e["execution"]["budget"] or dict(core.OPTIONS,seed=101)!=e["execution"]["options"]:
        raise RuntimeError("Budget drift")
    inputs=read(LAB/"inputs.json")
    if digest((SNAP/"base.ifc").read_bytes())!=inputs["sha256"] or len(inputs["jobs"])!=5:
        raise RuntimeError("Invalid inputs")
    for prior,current in zip(read(SNAP/"protocol.json")["cases"],inputs["jobs"]):
        if not (prior["input_sha256"]==inputs["sha256"] and prior["revision"]==inputs["revision"]
                and not prior["previous"] and all(prior[k]==v for k,v in current.items())):
            raise RuntimeError("Original cases do not match")
    return core.check_isolation()

def freeze():
    release=read(SNAP/"release.json")
    baseline=release["ollama"]
    other=read(LAB/"start.json")["27b"]
    conf={"A":"A","B":"B","C":"C","D":"C"}
    arms={name:dict(environment=version,model=baseline["design"] if name!="D" else "qwen3.5:27b",
                    digest=baseline["digest"] if name!="D" else other["digest"]) for name,version in conf.items()}
    once(LAB/"frozen.json",dict(safety=validate(),reference=release["git_head"],
        base_commit=subprocess.check_output(["git","rev-parse","HEAD"],cwd=ROOT,text=True).strip(),
        batch="minimal-12",sources=hashlist(),arms=arms,settings=release["execution"],
        ollama=baseline["version"],trials_per_case=1,started=utc()))

def confirm():
    fixed=read(LAB/"frozen.json")
    if fixed["sources"]!=hashlist():raise RuntimeError("Frozen experiment drift")
    validate()
    return fixed

def archive_result(arm,i,rec):
    if not rec.get("candidate_sha256"):return
    r=rec["runner"]
    if r["verification"]["status"]!="passed":raise RuntimeError("Missing verified artifact")
    out=LAB/"views"/f'{arm}-{i}-{rec["attempt"]}'
    out.mkdir(parents=True)
    for filename in ["candidate.ifc","scene.json"]:
        data=vm.read_artifact(r["job_id"],filename)
        if filename=="candidate.ifc" and digest(data)!=rec["candidate_sha256"]:
            raise RuntimeError("Candidate digest mismatch")
        (out/filename).write_bytes(data)

def launch(arm):
    fixed=confirm()
    params=fixed["arms"][arm]
    model=LocalModel(params["model"])
    tag=model.identity
    if tag["digest"]!=params["digest"] or tag["ollama_version"]!=fixed["ollama"]:
        raise RuntimeError("Model identity changed")
    folder=LAB/arm
    folder.mkdir()
    os.environ["NEUROBUILD_RUNTIME_DIR"]=str(folder)
    meta=dict(start=utc(),frozen=digest((LAB/"frozen.json").read_bytes()),model=tag["name"],digest=tag["digest"],
              capabilities=tag["capabilities"],quantization=tag["quantization"],cases={})
    inputs=read(LAB/"inputs.json")
    for i,subject in enumerate(inputs["jobs"],1):
        uid=uuid4().hex
        meta["cases"][str(i)]=uid
        save(folder/"run.json",meta)
        print(utc(),arm,i,uid,"start",flush=True)
        confirm()
        raw=(SNAP/"base.ifc").read_bytes()
        case=dict(subject,input_ifc=raw,revision=inputs["revision"],previous=[])
        result=agent.run(params["environment"],case,folder/"jobs",uid,tag["name"])
        if (result["model"]["digest"]!=tag["digest"] or result["input_sha256"]!=inputs["sha256"] or
                any(c["digest"]!=tag["digest"] for c in result["calls"])):
            raise RuntimeError("Run identity mismatch")
        for rec in result["attempts"]:
            archive_result(arm,i,rec)
        print(utc(),arm,i,result["status"],len(result["calls"]),[a["status"] for a in result["attempts"]],flush=True)
    meta["end"]=utc()
    save(folder/"run.json",meta)

if __name__=="__main__":
    cmd=argparse.ArgumentParser()
    cmd.add_argument("action",choices=["freeze","check","ABC","D"])
    opt=cmd.parse_args()
    if opt.action=="freeze":freeze()
    elif opt.action=="check":print(confirm()["started"])
    else:
        for arm in opt.action:launch(arm)
