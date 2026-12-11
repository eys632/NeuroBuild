"""Bounded operator-only evaluation on frozen fixtures and regression of the real VM."""
import argparse
import json
import os
import re
from pathlib import Path
import subprocess
import sys
import time
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from backend import autonomous_agent as agent, agent_evaluation, agent_tools
from backend.code_agent import LocalModel, digest, preflight, save, utc
from backend import semantic_checks


def isolate():
    folder = ROOT / "runtime/sandbox"
    marker = agent.DATA / "isolation.json"
    marker.unlink(missing_ok=True)
    before = set(folder.glob("phase1-smoke-*.json"))
    preflight()
    subprocess.run([sys.executable, "-B", "scripts/sandbox/verify_phase1.py"], cwd=ROOT,
                   check=True, timeout=240)
    report, = set(folder.glob("phase1-smoke-*.json")) - before
    data = report.read_bytes()
    if json.loads(data)["allPassed"] is not True:
        raise RuntimeError("Isolation checks failed")
    save(marker, {"time":time.time(),"file":report.name,"sha256":digest(data)})
    agent.check_isolation()


def freeze(path):
    hashes = {}
    for source in [Path(__file__), *sorted((ROOT/"backend").rglob("*.py"))]:
        rel = source.relative_to(ROOT)
        copy = path / "source" / rel
        copy.parent.mkdir(exist_ok=True,parents=True)
        data = source.read_bytes()
        copy.write_bytes(data)
        hashes[rel.as_posix()] = digest(data)
    return hashes


def release(model):
    running = agent.residents(model)
    for row in running:
        if row["name"] != model.identity["name"]:
            model.request("/api/generate", {"model":row["name"],"keep_alive":0,"stream":False})
    return {"before":running,"after":agent.residents(model)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--isolation", action="store_true")
    parser.add_argument("--model")
    parser.add_argument("--label", default="comparison")
    parser.add_argument("--seeds", type=int,nargs="+",default=[101,202,303])
    parser.add_argument("--cases", nargs="+")
    parser.add_argument("--suite",choices=("baseline","development","holdout","negative","blind-v2","blind-v3","blind-v4"),default="baseline")
    parser.add_argument("--library", action="store_true")
    parser.add_argument("--structured", action="store_true")
    parser.add_argument("--attempts",type=int,choices=(1,2,3),default=1)
    parser.add_argument("--reviewer")
    parser.add_argument("--replay",help="Phase 2 archived job UUID for an isolated replay")
    args = parser.parse_args()
    agent.DATA.mkdir(parents=True, exist_ok=True)
    if args.isolation:
        isolate()
    if not args.model:
        return
    if len(args.seeds)>3 or len(set(args.seeds))!=len(args.seeds):
        parser.error("One to three unique seeds required")
    batch_id = str(uuid4())
    path = agent.DATA / batch_id
    path.mkdir()
    batch = dict(id=batch_id,label=args.label,started=utc(),pid=os.getpid(),command=sys.argv,
                 status="starting",results=[],limits=agent.LIMITS,options=agent.OPTIONS,seeds=args.seeds)
    def log(message):
        print(message,flush=True)
        with (path/"progress.log").open("a",encoding="utf-8") as stream:
            print(utc(),message,file=stream)
        save(path/"batch.json",batch)
        doc = ROOT / "docs/autonomous/STATUS.md"
        if doc.exists():
            previous = doc.read_text(encoding="utf-8")
            body = re.sub(r"\n<!-- evaluation -->.*?<!-- end evaluation -->", "", previous, flags=re.S).rstrip()
            active = batch.get("active",{})
            phase = re.sub(r"[^a-zA-Z0-9_-]", "",args.label)
            line = f"{utc()} UTC · {phase} · {batch['status']} · {len(batch['results'])}건 기록"
            command = subprocess.list2cmdline([r".\.venv\Scripts\python.exe","-B",*sys.argv])
            msg = f"\n<!-- evaluation -->\n## 최신 실험\n\n{line}\n\n실행 명령 `{command}`\n\n"
            msg += f"[배치](../../runtime/autonomous/{batch_id}/batch.json) · [로그](../../runtime/autonomous/{batch_id}/progress.log)"
            if batch["status"] in ("starting","running"):
                msg += f" · PID {os.getpid()} · {active.get('job_id','준비 중')} · 중단은 로그 폴더에 빈 `cancel` 파일 생성"
            doc.write_text(body+msg+"\n<!-- end evaluation -->\n",encoding="utf-8")
    log(f"Batch {batch_id} PID {os.getpid()}")
    try:
        batch["preflight"] = agent.check_isolation()
        batch["isolation"] = json.loads((agent.DATA/"isolation.json").read_bytes())
        model = LocalModel(args.model)
        model.identity["options"] = agent.OPTIONS
        batch["model"] = model.identity
        batch["release"] = release(model)
        reviewer = None
        if args.reviewer:
            reviewer = LocalModel(args.reviewer)
            reviewer.identity["options"] = agent.OPTIONS
            batch["reviewer"] = reviewer.identity
        if args.suite=="baseline":
            cases = agent_evaluation.prepare_cases()
        elif args.suite=="negative":
            from scripts.agent import negative_checks
            cases = negative_checks.prepare_cases()
        elif args.suite=="blind-v2":
            from scripts.agent import blind_v2
            frozen = agent.DATA / "quality/blind-v2/manifest.json"
            batch["blind_manifest_sha256"] = digest(frozen.read_bytes())
            if batch["blind_manifest_sha256"] != "59c94b8de548f17d94d180de611b9123def23fb81ee695994cac1f58e8aa1282":
                raise ValueError("Frozen blind-v2 manifest changed")
            cases = blind_v2.prepare_cases()
        elif args.suite=="blind-v3":
            from scripts.agent import blind_v3
            frozen = agent.DATA / "quality/blind-v3/manifest.json"
            batch["blind_manifest_sha256"] = digest(frozen.read_bytes())
            if batch["blind_manifest_sha256"] != "e3cd2d4c9008f560568cdd19325109c06d4fddf5aed026fdfde99ac0c16cadc1":
                raise ValueError("Frozen blind-v3 manifest changed")
            cases = blind_v3.prepare_cases()
        elif args.suite=="blind-v4":
            from scripts.agent import blind_v4
            frozen = agent.DATA / "quality/blind-v4/manifest.json"
            batch["blind_manifest_sha256"] = digest(frozen.read_bytes())
            if batch["blind_manifest_sha256"] != "cdd3562468be0ce3cfbc35c3373c7555877a6de50481f937b4e2c8addbb5615d":
                raise ValueError("Frozen blind-v4 manifest changed")
            cases = blind_v4.prepare_cases()
        else:
            from scripts.agent import holdout
            cases = holdout.development_cases() if args.suite=="development" else holdout.prepare_cases()
        keys = args.cases or list(cases)
        initial = None
        if args.replay:
            from uuid import UUID
            if args.library or len(args.seeds)!=1 or len(keys)!=1 or args.suite!="baseline":
                parser.error("Select one seed, one baseline case and original library environment")
            original = ROOT/"runtime/agent-experiments"/str(UUID(args.replay))
            archived = json.loads((original/"attempt.json").read_bytes())
            content = (original/"code.py").read_bytes()
            if (archived["job_id"]!=args.replay or archived["case_id"]!=keys[0]
                    or digest(content)!=archived["code_sha256"] or archived["code"].encode()!=content
                    or archived["input_sha256"]!=cases[keys[0]]["input_sha256"]):
                raise ValueError("Unbound archived source")
            initial = {"job_id":args.replay,"code":archived["code"]}
            batch["replay_source"]=args.replay
        if not set(keys)<=cases.keys() or len(keys)!=len(set(keys)):
            parser.error("Invalid case selection")
        batch["knowledge"] = agent_tools.knowledge_digest()
        batch["sources"] = freeze(path)
        batch["fixtures"] = {}
        for key in keys:
            case = cases[key]
            batch["fixtures"][key] = {k:v for k,v in case.items() if k!="input_ifc"}
            (path/f"{key}.ifc").write_bytes(case["input_ifc"])
        batch.update(status="running",frozen_at=utc())
        log("Frozen")
        def cancelled():
            return (path/"cancel").exists()
        for seed in args.seeds:
            for key in keys:
                if cancelled():
                    batch["status"]="cancelled"
                    return
                task = agent.Job(cases[key],path,model,seed,cancelled=cancelled,library=args.library,
                                 structured=args.structured,attempts=args.attempts,reviewer=reviewer)
                batch["active"] = dict(job_id=task.job_id,case=key,seed=seed)
                log(f"{key} {seed} {task.job_id}")
                def validate(case,data):
                    if args.suite == "baseline":
                        return agent_evaluation.validate_case(key,case,data)
                    return semantic_checks.validate(case,data)
                result = task.run(validate,initial)
                row = {**batch.pop("active"),"status":result["status"],"duration_ms":result["duration_ms"]}
                batch["results"].append(row)
                log(f"{key} {seed} {row['status']} {row['duration_ms']}ms")
                if row["status"] in ("infrastructure_failed","model_failed","validation_failed"):
                    raise RuntimeError(result["error"])
        batch["status"]="finished"
    except BaseException as exc:
        batch.update(status="interrupted",error=str(exc)[:1000])
        raise
    finally:
        batch["finished"]=utc()
        log(batch["status"])


if __name__=="__main__":
    main()
