"""Freeze or check a local general workbench candidate. No inference or VM jobs."""
import argparse
import ast
from datetime import datetime, timezone
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import time


ROOT = Path(__file__).resolve().parents[2]
SCOPE = ("backend", "frontend", "scripts", "tests", ".gitattributes", ".gitignore", ".env.example")
UI = ROOT / "runtime/generalization/ui-v2"
LAUNCH = ROOT / "scripts/agent/studio-general.cmd"
MODEL = "qwen3-coder:30b"
sys.dont_write_bytecode = True
if __name__ == "__main__":
    sys.path.insert(0, str(ROOT))


def check(ok, message):
    if not ok:
        raise ValueError(message)


def git(*args):
    result = subprocess.run(["git", "--no-optional-locks", *args], cwd=ROOT, stdout=subprocess.PIPE,
                            check=True, timeout=20)
    return result.stdout.decode("utf8")


def digest(data):
    return sha256(data).hexdigest()


def read(path):
    check(path.is_file() and path.resolve() == path and path.is_relative_to(ROOT), f"Unsafe path {path}")
    return path.read_bytes()


def sources():
    dirty = git("status", "--porcelain=v1", "--untracked-files=all", "--", *SCOPE)
    check(not dirty, "Commit source changes first:\n" + dirty[:1200])
    paths = git("ls-files", "-z", "--", *SCOPE).split("\0")
    result = {p: digest(read(ROOT / p)) for p in paths if p}
    for name in ("backend/open_agent.py", "backend/open_intent.py", "backend/open_delta.py",
                 "backend/quality_probes/open_delta.py", "backend/agent_probes/bimkit.py",
                 "scripts/sandbox/guest/broker.py", "scripts/sandbox/guest/verify_ifc.py",
                 "scripts/agent/assess_general.py", "scripts/agent/verify_general.mjs",
                 "scripts/agent/freeze_general.py", "scripts/agent/studio-general.cmd"):
        check(name in result, "Required file missing from Git: " + name)
    return result


def assets():
    files = {p.relative_to(UI).as_posix(): digest(read(p)) for p in sorted(UI.rglob("*")) if p.is_file()}
    html = read(UI / "index.html").decode("utf8")
    refs = re.findall(r'(?:src|href)="/?(assets/[^"]+)"', html)
    check(all(p in files for p in refs) and all(any(p.endswith(s) for p in refs) for s in (".js", ".css")),
          "Incomplete UI bundle")
    return files


def model():
    from backend.model_gateway import gateway
    launcher = read(LAUNCH).decode("utf8")
    for name, value in (("GENERAL_BUILD", "1"), ("DESIGN_MODEL", MODEL), ("REVIEW_MODEL", MODEL)):
        check(re.findall(r'(?im)^set "NEUROBUILD_' + name + r'=([^"]+)"', launcher) == [value],
              "Unexpected launcher profile")
    check(gateway.url() == "http://127.0.0.1:11434", "Unexpected Ollama endpoint")

    def get(path):
        with gateway.request(path, 5) as response:
            raw = response.read(2_000_001)
        check(len(raw) <= 2_000_000, "Oversized Ollama response")
        return json.loads(raw)

    tag, = (t for t in get("/api/tags")["models"] if t["name"] == MODEL)
    version = get("/api/version")["version"]
    check(re.fullmatch("[0-9a-f]{64}", tag["digest"]) and version, "Invalid Ollama metadata")
    return dict(endpoint=gateway.url(), version=version, design=MODEL, review=MODEL,
                digest=tag["digest"], bytes=tag["size"], quantization=tag["details"]["quantization_level"],
                parameters=tag["details"]["parameter_size"])


def isolation():
    from backend import code_agent, sandbox_runner as runner
    root = runner.SANDBOX_ROOT
    vm = read(root / "vm-id.txt").decode("utf-8-sig").strip().lower()
    check(vm == code_agent.VM_ID and os.getenv(runner.VM_ID_VARIABLE, "").strip().lower() in ("", vm),
          "VM identity changed")
    dev = root / "dev-ssh"
    check(not (dev / "network-state.json").exists() and not any((dev / "identity").iterdir()),
          "Development access state present")
    audit = max(dev.glob("network-audit-*.jsonl"))
    event = json.loads(read(audit).decode("utf-8-sig").splitlines()[-1])
    check((event["vm"], event["mode"], event["outcome"]) ==
          ("NeuroBuild-Sandbox", "Remove", "removed; zero VM network adapters verified"), "Teardown not verified")
    evidence = json.loads(read(ROOT / "runtime/autonomous/isolation.json"))
    check(re.fullmatch(r"phase1-smoke-[0-9a-f-]+\.json", evidence["file"]), "Bad isolation file")
    raw = read(root / evidence["file"])
    proof = json.loads(raw)
    check(digest(raw) == evidence["sha256"] and proof["allPassed"] is True
          and proof["transport"] == "real Hyper-V socket" and proof["readiness"]["status"] == "ready"
          and 0 <= time.time() - evidence["time"] < 86400, "Missing, invalid or stale isolation evidence")
    return dict(vm_id=vm, service_guid=str(runner.SERVICE_GUID), protocol=runner.VERSION,
                teardown=event, audit=audit.name, audit_sha256=digest(read(audit)), isolation=evidence,
                observed_utc=proof["startedUTC"], transport=proof["transport"], limits=runner.RunLimits().request(),
                ceilings={k: v for k, v in vars(runner).items() if k.startswith("MAX_")})


def stage_limits():
    """Extract the real per-call caps before context and total budget clipping."""
    files = ("backend/open_agent.py", "backend/open_survey.py")
    trees = [ast.parse(read(ROOT / path)) for path in files]
    definition, = (n for n in ast.walk(trees[0]) if isinstance(n, ast.FunctionDef) and n.name == "structured_call")
    default = ast.literal_eval(definition.args.defaults[0])
    limits = {}
    for tree in trees:
        for call in ast.walk(tree):
            if not isinstance(call, ast.Call) or not isinstance(call.func, ast.Attribute):
                continue
            if call.func.attr == "structured_call":
                limits[ast.literal_eval(call.args[0])] = ast.literal_eval(call.args[4]) if len(call.args)>4 else default
            elif call.func.attr == "ask":
                stage = call.args[1]
                if isinstance(stage, ast.Name):  # forwarding structured_call above
                    continue
                for name in ((stage.body, stage.orelse) if isinstance(stage, ast.IfExp) else (stage,)):
                    limits[ast.literal_eval(name)] = ast.literal_eval(call.args[4])
    check({"submit", "repair", "review", "intent", "audit", "investigate"} <= limits.keys(),
          "Incomplete model call budget")
    return limits


def settings():
    from backend import autonomous_agent as core, open_agent, open_intent, open_survey, open_delta, bim_knowledge
    # Read call-site constants too: defaults on the generic CLI differ from the web route.
    module = ast.parse(read(ROOT / "backend/autonomous_agent.py"))
    web, = (n for n in module.body if isinstance(n, ast.FunctionDef) and n.name == "run_web_job")
    job, = (n for n in ast.walk(web) if isinstance(n, ast.Call) and isinstance(n.func, ast.Name)
            and n.func.id == "OpenJob")
    kwargs = {k.arg: ast.literal_eval(k.value) for k in job.keywords if k.arg in ("library", "attempts")}
    ask, = (n for n in ast.walk(module) if isinstance(n, ast.FunctionDef) and n.name == "ask")
    body, = (n.value for n in ast.walk(ask) if isinstance(n, ast.Assign) and isinstance(n.targets[0], ast.Name)
             and n.targets[0].id == "body")
    http = {k.value: ast.literal_eval(v) for k, v in zip(body.keys, body.values)
            if k.value in ("keep_alive", "stream")}
    prompts = {name: digest(getattr(mod, name).encode()) for mod, names in (
        (open_agent, ("IMPLEMENT", "RETHINK", "POSITION")), (open_intent, ("READ_INTENT", "PLAN_CHANGE", "CHECK", "JUDGE", "PROPORTIONS")),
        (open_survey, ("EXPLORE", "SOLVE"))) for name in names}
    return dict(agent=open_agent.VERSION, contract=open_intent.VERSION, budget=core.LIMITS,
                options=dict(core.OPTIONS, seed=ast.literal_eval(job.args[3])), web=kwargs,
                inference_http=http, token_caps=stage_limits(),
                prompts_sha256=prompts, library_sha256=bim_knowledge.LIBRARY_HASH,
                checker_sha256=open_delta.checker_digest())


def capture(previous=None):
    head = git("rev-parse", "HEAD").strip()
    tracked = sources()
    if previous is not None:
        origin = previous["git_head"]
        check(re.fullmatch("[0-9a-f]{40}", origin), "Invalid recorded HEAD")
        git("merge-base", "--is-ancestor", origin, head)
        check(not git("diff", "--name-only", origin, head, "--", *SCOPE), "Source commit differs")
        check(tracked == previous["sources_sha256"], "Source hashes differ")
    snapshot = dict(format=1, git_head=head, created_utc=datetime.now(timezone.utc).isoformat(),
                    sources_sha256=tracked, ui_v2_sha256=assets(), ollama=model(),
                    execution=settings(), sandbox=isolation())
    check(head == git("rev-parse", "HEAD").strip() and tracked == sources()
          and snapshot["ui_v2_sha256"] == assets(), "Files changed while freezing")
    return snapshot


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--out", type=Path)
    mode.add_argument("--verify", type=Path)
    args = parser.parse_args()
    rel = args.out or args.verify
    path = ROOT / rel
    check(not rel.anchor and ":" not in str(rel) and path.resolve() == path and path.is_relative_to(ROOT)
          and not path.is_relative_to(ROOT / ".git") and not path.is_relative_to(UI)
          and not any(path.is_relative_to(ROOT / k) for k in SCOPE)
          and path.suffix == ".json" and path.parent.is_dir(), "Use a project-relative JSON filename")
    if args.out:
        data = capture()
        with path.open("x", encoding="utf8", newline="\n") as file:
            json.dump(data, file, sort_keys=True, ensure_ascii=False, indent=2, allow_nan=False)
            file.write("\n")
    else:
        original = json.loads(read(path))
        data = capture(original)
        data.update(git_head=original["git_head"], created_utc=original["created_utc"])
        diff = [k for k in data.keys() | original.keys() if k not in data or k not in original
                or json.dumps(data[k], sort_keys=True) != json.dumps(original[k], sort_keys=True)]
        check(not diff, "Candidate differs: " + ", ".join(sorted(diff)))
    print("verified" if args.verify else "frozen", data["git_head"], digest(read(path)), rel)


if __name__ == "__main__":
    try:
        main()
    except (ValueError, KeyError, OSError, TypeError, RuntimeError, subprocess.SubprocessError) as exc:
        sys.exit(f"Freeze failed: {exc}")
