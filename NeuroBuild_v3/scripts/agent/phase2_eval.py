"""Run first-submission experiments against synthetic fixtures. Local operator CLI only."""

import argparse
from pathlib import Path
import subprocess
import sys
from uuid import uuid4
import json

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from backend import agent_evaluation, agent_tools, code_agent


def freeze_sources():
    backend = ROOT / "backend"
    paths = [Path(__file__), backend / "code_agent.py", backend / "agent_prompt.md",
             backend / "agent_evaluation.py", backend / "agent_tools.py", backend / "agent_api_knowledge.py",
             backend / "agent_guest_inspect.py", backend / "sandbox_runner.py",
             *sorted((backend / "agent_probes").glob("*.py"))]
    return {p.relative_to(ROOT).as_posix(): code_agent.digest(p.read_bytes()) for p in paths}


def smoke():
    directory = ROOT / "runtime" / "sandbox"
    before = set(directory.glob("phase1-smoke-*.json"))
    subprocess.run([sys.executable, "-B", str(ROOT / "scripts/sandbox/verify_phase1.py")],
                   cwd=ROOT, timeout=240, check=True)
    created = set(directory.glob("phase1-smoke-*.json")) - before
    if len(created) != 1:
        raise RuntimeError("Could not identify the fresh isolation report.")
    path = created.pop()
    evidence = json.loads(path.read_bytes())
    if evidence.get("allPassed") is not True or evidence.get("transport") != "real Hyper-V socket":
        raise RuntimeError("The real Phase 1 isolation test did not pass.")
    return {"path": path.relative_to(ROOT).as_posix(), "sha256": code_agent.digest(path.read_bytes())}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--synthetic-experiment", action="store_true", required=True)
    parser.add_argument("--model", default="qwen3:4b")
    parser.add_argument("--repeats", type=int, choices=(1, 2, 3), default=3)
    parser.add_argument("--cases", nargs="+", choices=list("ABCDE"), default=list("ABCDE"))
    parser.add_argument("--request", help="Custom request on one named synthetic fixture; no architectural success verdict.")
    args = parser.parse_args()
    if len(set(args.cases)) != len(args.cases):
        parser.error("Select each fixture once.")
    if args.request is not None and (len(args.cases) != 1 or args.repeats != 1 or not 0 < len(args.request.strip()) <= 2400):
        parser.error("For a custom request select one --cases fixture, --repeats 1 and a bounded nonempty request.")
    batch_id = str(uuid4())
    directory = ROOT / "runtime" / "phase2" / "batches" / batch_id
    directory.mkdir(parents=True)
    batch = {"id": batch_id, "status": "preparing", "created_at": code_agent.utc(), "results": [],
             "cases": args.cases, "repeats": args.repeats, "seeds": [101, 202, 303][:args.repeats],
             "custom_request": args.request, "sources_sha256": freeze_sources(), "evidence": {}}
    save = lambda: code_agent.save(directory / "batch.json", batch)
    save()
    print(f"Batch {batch_id}", flush=True)
    try:
        batch["evidence"]["broker"] = code_agent.preflight()
        batch["evidence"]["smoke"] = smoke()
        model = code_agent.LocalModel(args.model)
        batch["model"] = model.identity
        batch["knowledge_sha256"] = agent_tools.knowledge_digest()
        cases = agent_evaluation.prepare_cases()
        batch["fixtures"] = {}
        for key in args.cases:
            case = cases[key]
            name = f"fixture-{key}.ifc"
            (directory / name).write_bytes(case["input_ifc"])
            batch["fixtures"][key] = {"file": name, "input_sha256": code_agent.digest(case["input_ifc"]),
                **{field: case[field] for field in ("revision", "selected_ids", "conditions", "request", "criteria", "checker_sha256")}}
        if freeze_sources() != batch["sources_sha256"]:
            raise RuntimeError("Frozen source changed during preflight.")
        for name, sha in batch["sources_sha256"].items():
            data = (ROOT / name).read_bytes()
            if code_agent.digest(data) != sha:
                raise RuntimeError("Source changed while archiving the experiment.")
            dest = directory / "frozen-sources" / name
            dest.parent.mkdir(exist_ok=True, parents=True)
            dest.write_bytes(data)
        batch["status"] = "running"
        batch["frozen_at"] = code_agent.utc()
        save()
        for repeat, seed in enumerate(batch["seeds"], 1):
            for key in args.cases:
                if freeze_sources() != batch["sources_sha256"]:
                    raise RuntimeError("Frozen source changed; start a separately recorded batch.")
                case = cases[key]
                if args.request:
                    case = {**case, "request": args.request, "custom_request": True,
                            "conditions": {"fixture": key, "note": "Use the actual model summary, geometry and selection."}}
                trial = code_agent.Trial(model, key, case, repeat, batch_id, seed)
                result = trial.run(None if args.request else agent_evaluation.validate_case)
                batch["results"].append({k: result[k] for k in
                    ("case_id","repeat","job_id","attempt_id","status","code_sha256","candidate_sha256","model_ms","execution_ms")})
                save()
                print(f"{key}{repeat} {result['status']} {result['job_id']}", flush=True)
        batch["status"] = "finished"
    except Exception as exc:
        batch.update({"status": "interrupted", "error": str(exc)})
        raise
    finally:
        batch["finished_at"] = code_agent.utc()
        save()


if __name__ == "__main__":
    main()
