"""Linux-only offline host regressions on private copies. No VM, service or port."""
import ctypes as ct
import errno
import hashlib
from importlib import metadata
import json
import os
from pathlib import Path
import resource
import site
import subprocess
import sys
import unittest
from uuid import uuid4

HERE = Path(__file__).absolute()
ROOT = HERE.parents[2]
LAB = ROOT / "runtime/foundations/09/regression"
URL = "http://127.0.0.1:11506"
BACKEND = """
__init__ agent_api_knowledge agent_diagnostics agent_evaluation agent_guest_inspect
agent_probes/bimkit agent_probes/requirements agent_probes/room_fixture agent_tools
autonomous_agent autonomous_web bim bim_knowledge code_agent contract_validation ifc
main model_gateway monitoring open_agent open_delta open_evidence open_intent open_survey
operation_guide placement_guard quality_probes/constraints quality_probes/control
quality_probes/measure quality_probes/open_delta quality_probes/site sandbox_diagnostics
sandbox_runner semantic_checks store web_contract workflows
""".split()
TESTS = """
agent_diagnostics agent_tools assess_general autonomous_agent autonomous_web bim
code_agent contract_validation open_binding open_delta open_evidence open_inputs operations
placement_guard sandbox_diagnostics sandbox_runner semantic_checks storey_guard web_geometry_plan
""".split()
FILES = ([f"backend/{name}.py" for name in BACKEND] + [f"tests/test_{name}.py" for name in TESTS]
         + ["backend/agent_prompt.md", "backend/requirements.txt", "scripts/agent/assess_general.py",
            "scripts/sandbox/guest/verify_ifc.py"])


def restrict():
    """Deny networking and new executables. Allow local socketpair for ASGI event loops."""
    if os.uname().machine != "x86_64":
        raise RuntimeError("x86_64 required")
    libc = ct.CDLL(None, use_errno=True)

    def check(rc):
        if rc < 0:
            raise OSError(ct.get_errno(), "Linux regression restrictions failed")
        return rc

    check(libc.prctl(38, 1, 0, 0, 0))  # PR_SET_NO_NEW_PRIVS
    abi = check(libc.syscall(444, 0, 0, 1))
    if abi < 3:
        raise RuntimeError("Landlock ABI 3 required")
    writes = ct.c_uint64((1 << 15) - 1 - (1 | 4 | 8))  # all except exec, read file/dir
    rules = check(libc.syscall(444, ct.byref(writes), 8, 0))
    cwd = os.open(".", os.O_PATH)
    try:
        entry = (ct.c_uint32 * 3)(writes.value, 0, cwd)
        check(libc.syscall(445, rules, 1, ct.byref(entry), 0))
        check(libc.syscall(446, rules, 0))
    finally:
        os.close(cwd)
        os.close(rules)
    lib = ct.CDLL("libseccomp.so.2")
    lib.seccomp_init.restype = ct.c_void_p
    ctx = ct.c_void_p(lib.seccomp_init(0x7fff0000))
    if not ctx:
        raise RuntimeError("cannot initialize seccomp")
    try:
        for syscall in ("socket connect bind listen accept accept4 execve execveat "
                        "io_uring_setup io_uring_enter io_uring_register").split():
            nr = check(lib.seccomp_syscall_resolve_name(syscall.encode()))
            check(lib.seccomp_rule_add(ctx, 0x50000 | errno.EPERM, nr, 0))
        check(lib.seccomp_load(ctx))
    finally:
        lib.seccomp_release(ctx)
    return abi


def enter_context(case, manager):
    # Same public enter/cleanup behavior as Python 3.11 TestCase.enterContext.
    cls = type(manager)
    result = cls.__enter__(manager)
    case.addCleanup(cls.__exit__, manager, None, None, None)
    return result


def diagnose_import():
    """Record the import status the preview test does not assert. Never fake a VM."""
    from test_bim import BimRevisionTests

    case = BimRevisionTests("test_exterior_window_change_rejects_imported_floor_geometry")
    try:
        case.setUp()
        before = case.get_project()["revision"]
        imported = case.client.post("/api/projects/demo/import", content=case.download("demo", 1))
        after = case.get_project()["revision"]
        preview = case.client.post("/api/projects/demo/preview",
                                   json={"base_revision": 2, "command": {"type": "add_exterior_windows"}})
        return dict(before=before, imported=imported.status_code, after=after,
                    detail=imported.json().get("detail"), preview=preview.status_code)
    finally:
        case.doCleanups()


def child(mode, packages, expected_index):
    folder = Path.cwd()
    if (folder.parent.parent != LAB or mode != folder.name or mode not in ("native", "compat")
            or os.getenv("NEUROBUILD_OLLAMA_URL") != URL or os.getenv("NEUROBUILD_GPU_INDEX") != expected_index):
        raise ValueError("incorrect regression root or backend environment")
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
    abi = restrict()
    attempts = []

    def audit(event, args):
        if event in {"http.client.connect", "socket.connect", "socket.bind", "urllib.Request"}:
            attempts.append(event)
            raise PermissionError("network disabled")

    sys.addaudithook(audit)
    sys.path.insert(0, str(folder))
    sys.path.extend([packages, "/usr/local/lib/python3.10/dist-packages", "/usr/lib/python3/dist-packages"])
    shim = mode == "compat" and not hasattr(unittest.TestCase, "enterContext")
    if shim:
        unittest.TestCase.enterContext = enter_context
    pins = dict(line.split("==") for line in Path("backend/requirements.txt").read_text().splitlines() if line)
    versions = {k: metadata.version(k) for k in pins}
    suite = unittest.defaultTestLoader.discover("tests", pattern="test_*.py")
    result = unittest.TextTestRunner(verbosity=2).run(suite)
    report = dict(python=sys.version, pins=pins, versions=versions, shim=shim, landlock=abi,
                  seccomp=True, network_attempts=attempts, tests=result.testsRun,
                  errors={case.id(): text.rstrip().splitlines()[-1] for case, text in result.errors},
                  failures=[case.id() for case, _ in result.failures],
                  skipped=[case.id() for case, _ in result.skipped], passed=result.wasSuccessful())
    if any(key.endswith(".test_exterior_window_change_rejects_imported_floor_geometry")
           for key in report["failures"]):
        report["import_diagnostic"] = diagnose_import()
    Path("result.json").write_text(json.dumps(report, indent=2, ensure_ascii=False))
    return int(not result.wasSuccessful() or bool(attempts))


def run():
    if sys.version_info[:2] != (3, 10) or Path(sys.executable) != Path("/usr/bin/python3"):
        raise RuntimeError("run using /usr/bin/python3 -I -B")
    os.umask(0o077)
    if HERE.resolve() != HERE or LAB.resolve() != LAB or not LAB.parent.is_dir():
        raise ValueError("redirected study root")
    LAB.mkdir(mode=0o700, exist_ok=True)
    batch = LAB / uuid4().hex
    gpu_list = subprocess.check_output(['/usr/bin/nvidia-smi','--query-gpu=index,uuid',
                                       '--format=csv,noheader,nounits'], text=True)
    assignment = LAB.parent/'device.json'
    if hashlib.sha256(assignment.read_bytes()).hexdigest() != (LAB.parent/'device.sha256').read_text().strip():
        raise ValueError("GPU assignment drift")
    selected = json.loads(assignment.read_bytes())['uuid']
    index, = [line.split(',')[0].strip() for line in gpu_list.splitlines() if line.split(',')[1].strip()==selected]
    batch.mkdir()
    print(batch, flush=True)
    for mode in ("native", "compat"):
        folder = batch / mode
        folder.mkdir()
        manifest = {}
        for name in FILES:
            source = ROOT / name
            if source.resolve(strict=True) != source or not source.is_file():
                raise ValueError("redirected source")
            raw = source.read_bytes()
            data = raw
            if name == "tests/test_operations.py":
                # This fixture sets its own URL, overriding the outer process.
                legacy = b"http://127.0.0.1:11434"
                if raw.count(legacy) != 1:
                    raise ValueError("fixture changed")
                data = raw.replace(legacy, URL.encode())
            dest = folder / name
            dest.parent.mkdir(parents=True, exist_ok=True)
            with dest.open("xb") as f:
                f.write(data)
            manifest[name] = {"source": hashlib.sha256(raw).hexdigest(),
                              "copy": hashlib.sha256(data).hexdigest()}
        (folder / "manifest.json").write_text(json.dumps(manifest, indent=2))
        for part in ("home", "tmp", "runtime"):
            (folder / part).mkdir()
        env = dict.fromkeys(("TMP", "TEMP", "TMPDIR", "SQLITE_TMPDIR"), str(folder / "tmp"))
        env.update(HOME=str(folder / "home"), PATH="/usr/bin:/bin", LANG="C.UTF-8",
                   NEUROBUILD_OLLAMA_URL=URL, NEUROBUILD_GPU_INDEX=index, NEUROBUILD_RUNTIME_DIR="runtime",
                   PYTHONDONTWRITEBYTECODE="1", CUDA_VISIBLE_DEVICES="", OPENBLAS_NUM_THREADS="1")
        with (folder / "unittest.log").open("xb") as output:
            status = subprocess.run([sys.executable, "-I", "-S", "-B", str(HERE), mode,
                                     site.getusersitepackages(), index], env=env, cwd=folder, timeout=300,
                                    stdin=subprocess.DEVNULL, stdout=output, stderr=subprocess.STDOUT)
        for name, values in manifest.items():
            if hashlib.sha256((ROOT / name).read_bytes()).hexdigest() != values["source"]:
                raise ValueError("source drift")
        report = json.loads((folder / "result.json").read_bytes())
        print(mode, report["tests"], "tests", len(report["failures"]), "failures",
              len(report["errors"]), "errors", len(report["skipped"]), "skips",
              len(report["network_attempts"]), "network attempts", flush=True)
        if not status.returncode:
            return 0
        if mode == "native" and any("enterContext" not in v for v in report["errors"].values()):
            print("Additional native environment errors. See unittest.log.", flush=True)
    return 1


if __name__ == "__main__":
    raise SystemExit(run() if len(sys.argv) == 1 else child(*sys.argv[1:]))
