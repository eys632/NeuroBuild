"""Local comparison only. Run once per arm. No web route or revision writes."""
from pathlib import Path
from uuid import uuid4
import json
import os
import sys

HERE=Path(__file__).resolve().parent
ROOT=HERE.parents[1]
sys.path.insert(0,str(ROOT))
from backend import autonomous_agent as core, sandbox_runner as vm
from backend.code_agent import digest, save, utc, LocalModel

LAB=ROOT/"runtime/generalization/experiment11"
SNAP=LAB/"snapshot"
MODEL="qwen3-coder:30b"
PROTOCOL=json.loads((LAB/"protocol.json").read_bytes())

def preflight():
    assert digest((HERE/"criteria.md").read_bytes())==PROTOCOL["criteria"]
    assert digest((SNAP/"release.json").read_bytes())==PROTOCOL["release"]
    release=json.loads((SNAP/"release.json").read_bytes())
    for name,sha in release["sources_sha256"].items():
        assert digest((ROOT/name).read_bytes())==sha, name
    m=LocalModel(MODEL)
    assert m.identity["digest"]==release["ollama"]["digest"]
    assert m.identity["ollama_version"]==release["ollama"]["version"]
    assert core.LIMITS==release["execution"]["budget"]
    assert dict(core.OPTIONS,seed=101)==release["execution"]["options"]
    return core.check_isolation()

def inputs():
    for i,row in enumerate(PROTOCOL["cases"],1):
        log=json.loads((SNAP/"web-jobs"/row["job_id"]/"result.json").read_bytes())
        assert all(row[k]==log[k] for k in row)
        case={k:row[k] for k in ("request","revision","selected_ids","previous")}
        raw=(SNAP/"base.ifc").read_bytes()
        assert digest(raw)==row["input_sha256"] and not case["previous"]
        yield i, dict(case,input_ifc=raw)

def export(key,rec):
    job=rec.get("runner",{})
    if job.get("status")!="succeeded":return
    assert job["verification"]["status"]=="passed"
    out=LAB/"views"/key
    out.mkdir(parents=True)
    for n in ("candidate.ifc","scene.json"):
        data=vm.read_artifact(job["job_id"],n)
        if n=="candidate.ifc":assert digest(data)==rec["candidate_sha256"]
        (out/n).write_bytes(data)

def run(arm):
    lab=LAB/arm
    readiness=preflight()
    lab.mkdir()
    os.environ.update(NEUROBUILD_DESIGN_MODEL=MODEL,NEUROBUILD_REVIEW_MODEL=MODEL,
                      NEUROBUILD_GENERAL_BUILD="1",NEUROBUILD_RUNTIME_DIR=str(lab))
    scripts=[Path(__file__)]
    if arm=="B":
        import minimal
        scripts.append(Path(minimal.__file__))
    meta=dict(time=utc(),preflight=readiness,sources={f.name:digest(f.read_bytes()) for f in scripts},
              protocol=digest((LAB/"protocol.json").read_bytes()),jobs={})
    save(lab/"run.json",meta)
    for i,case in inputs():
        uid=uuid4().hex
        meta["jobs"][str(i)]=uid
        save(lab/"run.json",meta)
        print(utc(),arm,i,uid,"start",flush=True)
        if arm=="A":
            result=core.run_web_job(job_id=uid,**case,cancelled=lambda:False,emit=None)
        elif arm=="B":
            result=minimal.solve(case,lab/"web-jobs",uid,MODEL)
        assert result["input_sha256"]==digest(case["input_ifc"])
        for rec in result["attempts"]:
            export(f'{arm}-{i}-{rec["attempt"]}',rec)
        print(utc(),arm,i,result["status"],len(result["calls"]),len(result["attempts"]),flush=True)
    meta.update(finished=utc())
    save(lab/"run.json",meta)

if __name__=="__main__":
    if sys.argv[1:] not in (["A"],["B"]):raise SystemExit("Choose A or B")
    run(sys.argv[1])
