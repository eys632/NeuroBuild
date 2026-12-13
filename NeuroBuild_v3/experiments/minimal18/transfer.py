"""New sealed stimuli, preflight examples and counterexamples. Evaluator only."""
import argparse
from experiments.minimal14.transfer import once, require, run
from experiments.minimal17 import transfer as prior
from .evaluate_guest import measure, evaluator
from .evaluate import summarize
from .transfer_cases import POLICY, CASES, TABLE, BENCH, PANEL, truth
from .protocol import LAB, OLD, HERE, ROOT, read, write, ready, digest, core

T = LAB/"transfer"
S = OLD/"transfer"
TYPE = prior.TYPE + tuple(CASES)
DEFECTS = ("names_held", "relative_vector", "shift", "offset", "support_or_gap", "profile")


def h(p):
    return digest(p.read_bytes())


def policy():
    require(h(LAB/"policy.json") == POLICY, "policy stamp")
    frozen = read(LAB/"policy.json")
    require(frozen["commit"].startswith("03c9f7a"), "policy commit")
    for name,sha in frozen["sources"].items():
        require(h(ROOT/name) == sha, "policy drift "+name)
    require(h(S/"frozen.json") == (S/"frozen.sha256").read_text().strip(), "17 transfer stamp")
    for name,sha in read(S/"frozen.json")["files"].items():
        require(h(ROOT/name) == sha, "17 transfer drift "+name)


def synthesize(key, source, folder, defect=False):
    prefix = (ROOT/"backend/agent_probes/bimkit.py").read_text("utf8")
    code = prefix + "\nTABLE,BENCH,PANEL,key,defect=" + repr((TABLE,BENCH,PANEL,key,defect)) + "\n" + \
        (HERE/"transfer_guest.py").read_text("utf8")
    link = dict(key=key, defect=defect, input_sha256=digest(source), program_sha256=digest(code.encode()))
    saved = folder/"construction.json"
    if not saved.exists():
        ready()
        job, raw, render = run(code,source)
        once(folder/"candidate.ifc",raw)
        once(folder/"scene.json",render)
        write(saved,dict(link, sha256=digest(raw),scene_sha256=digest(render),
                         job_id=job["job_id"],duration_ms=job["duration_ms"]))
    record=read(saved)
    require(all(record[k]==v for k,v in link.items()) and record["sha256"]==h(folder/"candidate.ifc")
            and record["scene_sha256"]==h(folder/"scene.json"), "fixture binding")
    return (folder/"candidate.ifc").read_bytes()


def controls(key, raw, baseline, selected):
    sides={}
    for defect in (False,True):
        side = "negative" if defect else "positive"
        folder = T/"examples"/key/side
        candidate = synthesize(key,raw,folder,defect)
        measured = measure(key,candidate,baseline["roots"],folder)
        judged = evaluator(key,baseline,measured,selected,candidate,folder)
        sides[side] = summarize(key,measured,judged)
    tag = DEFECTS[(int(key[1:])-1)//2]
    pos,neg=sides["positive"],sides["negative"]
    require(pos["audited_met"] and not pos["misses"], key+" positive "+str(pos["misses"]))
    require(not neg["audited_met"] and neg["misses"]==["required."+tag],
            key+" isolated defect "+str(neg["misses"]))
    return dict(defect=tag, **sides)


def prepare():
    policy()
    require(not (LAB/"frozen.json").exists() and not (T/"frozen.json").exists(), "already sealed")
    ready()
    for p in sorted([*S.glob("scene-*.ifc"), *(S/"baseline").rglob("*")]):
        if p.is_file():
            once(T/p.relative_to(S),p.read_bytes())
    jobs=read(S/"inputs.json")["jobs"]
    fixed=read(S/"truth.json")
    tests={}
    for label,src in (("a","scene-m.ifc"),("b","scene-mm.ifc")):
        model=synthesize(label,(S/src).read_bytes(),T/"layouts"/label)
        once(T/f"scene-{label}.ifc",model)
    for key,(label,selected,request) in CASES.items():
        filename=f"scene-{label}.ifc"
        raw=(T/filename).read_bytes()
        b=measure(key,raw,{},T/"baseline"/key)
        require(not b["warnings"] and all(k in b["items"] for k in selected), "layout admission")
        jobs.append(dict(key=key,request=request,selected_ids=selected,filename=filename,
                         revision="transfer@"+digest(raw)[:16],sha256=digest(raw)))
        fixed[key]=truth(key,b["items"].keys())
        tests[key]=controls(key,raw,b,selected)
        print(key,"positive and isolated negative",flush=True)
    write(T/"inputs.json",dict(jobs=jobs))
    write(T/"truth.json",fixed)
    write(T/"controls.json",tests)


def register():
    policy()
    files=[LAB/"policy.json",OLD/"transfer/frozen.json",S/"inputs.json",S/"truth.json",
           HERE/"evaluation.md",HERE/"transfer.md",HERE/"purpose.py",HERE/"test_evaluation.py",
           *sorted(HERE.glob("transfer*.py")), *sorted(HERE.glob("evaluate*.py")),
           ROOT/"backend/agent_probes/bimkit.py", ROOT/"backend/quality_probes/open_delta.py",
           ROOT/"backend/sandbox_runner.py", ROOT/"experiments/minimal12/adjudicate.py",
           ROOT/"experiments/minimal12/rubric.py",ROOT/"experiments/root_cause_11/geometry.vm.py",
           ROOT/"runtime/generalization/experiment12/inputs.json",
           *(ROOT/f"experiments/minimal{i}/transfer.py" for i in range(14,18))]
    files += sorted(p for p in T.rglob("*") if p.is_file() and p.name not in ("frozen.json","frozen.sha256"))
    return dict(files={p.relative_to(ROOT).as_posix():h(p) for p in files},policy=POLICY,
                seeds={"fresh":808,"unseen":707,"transfer":606,"new":404},budget=core.LIMITS,options=core.OPTIONS)


def freeze():
    require(not (LAB/"frozen.json").exists(),"study already frozen")
    jobs=read(T/"inputs.json")["jobs"]
    require(jobs[:len(prior.TYPE)]==read(S/"inputs.json")["jobs"] and tuple(j["key"] for j in jobs)==TYPE,"stimuli drift")
    for j in jobs:
        require(h(T/j["filename"])==j["sha256"]==h(T/"baseline"/j["key"]/"candidate.ifc"),"source drift")
    require(set(read(T/"controls.json"))==set(CASES),"missing controls")
    write(T/"frozen.json",register())
    once(T/"frozen.sha256",h(T/"frozen.json").encode())
    print("Transfer frozen",h(T/"frozen.json"))


def check():
    require(h(T/"frozen.json")== (T/"frozen.sha256").read_text("ascii") and
            read(T/"frozen.json")==register(),"transfer drift")
    return read(T/"inputs.json")["jobs"]


if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("action",choices=("prepare","freeze","check"))
    action=parser.parse_args().action
    if action=="prepare":
        prepare()
    elif action=="freeze":
        freeze()
    else:
        print("Verified",len(check()),"transfer records")
