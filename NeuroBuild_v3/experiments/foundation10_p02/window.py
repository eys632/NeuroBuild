"""Host checks for an explicitly authorized p02 window only."""
from contextlib import contextmanager
from datetime import datetime, timedelta
import importlib.util
import json
from pathlib import Path
import signal
import sys

import p02_paths as paths
import device
import guard10
import live_gpu
import local
import release10
from session10 import ZONE
from stage10 import require, sha, source


def authorization(args, now):
    require(args.execute and args.exclusive_now, "fresh execution and exclusive use required")
    deadline = args.until_kst
    if deadline is not None:
        require(deadline.utcoffset() == timedelta(hours=9) and deadline > now, "expired or non-KST window")
    else:
        require(args.exclusive_through_release, "missing duration of authorization")


@contextmanager
def cancellation(deadline):
    cancelled = False

    def interrupt(*_):
        nonlocal cancelled
        cancelled = True

    def allowed():
        return not cancelled and (deadline is None or datetime.now(ZONE) < deadline)

    old = {sig: signal.signal(sig, interrupt) for sig in (signal.SIGINT, signal.SIGTERM)}
    try:
        yield allowed
    finally:
        for sig, handler in old.items():
            signal.signal(sig, handler)


def inventory_module():
    path = paths.HOST / "session_host.py"
    pin = json.loads(source(paths.P01 / "phase2/final.json"))["environment"]["inventory"]["sha256"]
    require(sha(source(path)) == pin, "changed p01 host inventory")
    spec = importlib.util.spec_from_file_location("p02_host_inventory", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def hardware(cfg):
    # Query the approved board/driver once. Live.begin additionally checks NVML,
    # service ports, binary digests and the sealed local model file identities.
    raw = source(guard10.BASE / "freeze/prepared.json")
    require(sha(raw) == guard10.FROZEN, "installation changed")
    doc = json.loads(raw)
    env = doc["environment"]
    base = paths.FROZEN.parent / "foundation09"
    for name in ("live09.py", "compat09.py", "contract09.py", "collector09.py", "linux09.py"):
        path = base / name
        require(sha(source(path)) == doc["source"][path.relative_to(paths.ROOT).as_posix()],
                "environment reader changed")
    sys.path.insert(0, str(base))
    try:
        import live09
    finally:
        del sys.path[0]
    require(Path(live09.__file__) == base / "live09.py" and live09.config() == env["service"]
            and cfg["gpu_uuid"] == env["hardware"]["uuid"] == env["service"]["CUDA_VISIBLE_DEVICES"]
            and cfg["models"] == live09.MODELS and cfg["tools"] == live09.TOOLS
            and cfg["version"] == live09.VERSION and cfg["digest"] == guard10.DIGEST
            and (local.HOST, local.PORT) == (live09.HOST, live09.PORT)
            and cfg["ollama_sha256"] == env["tools"]["tools/ollama/bin/ollama"]
            and cfg["runner_sha256"] == env["tools"]["tools/ollama/lib/ollama/llama-server"],
            "dedicated device or tools changed")
    gpu = live09.device()
    require(all(gpu[k] == v for k, v in env["hardware"].items() if k != "index"),
            "unapproved hardware or driver")
    return gpu


def snapshot(folder, cfg, host):
    folder.mkdir(mode=0o700)
    uid = cfg["gpu_uuid"]
    inventory = live_gpu._ExclusiveInventory(device.Inventory(), folder)
    try:
        devices = inventory.read(uid)
    finally:
        inventory.close()
    require(set(devices) == {uid, cfg["peer_uuid"]}, "unexpected device set")
    return dict(uid=uid, devices=devices, host=release10._host(), cad_free=release10._slots(guard10),
                processes=host.inventory(guard10), listener=local.listener())


def before(folder, cfg, host):
    start = release10._kst()
    board = hardware(cfg)
    sample = snapshot(folder / "before", cfg, host)
    guard10.check_devices(sample["devices"], sample["uid"])
    require(release10._quiet(sample) and board["index"] == sample["devices"][sample["uid"]]["index"],
            "busy host or changed index")
    return dict(kst=start, board=board, **sample)


def finish(folder, cfg, host, initial):
    try:
        final = snapshot(folder / "after", cfg, host)
        final["kst"] = release10._kst()
        services = []
        # p02 owns exactly one service directory. v1 allowed multiple attempts.
        service = folder.parent / "service"
        if service.exists():
            doc = json.loads(source(service / "released.json"))
            require(all(type(pid) is int and pid > 1 for pid in doc["pids"]), "invalid PID")
            services.append(dict(returned=doc["returned"], monitor_ok=doc["monitor_ok"],
                                 samples=doc["samples"], pending=doc["pending"],
                                 remaining=[pid for pid in doc["pids"] if Path("/proc", str(pid)).exists()]))
        return release10._summary(initial, final, services)
    except Exception as exc:
        return dict(returned=False, monitor_ok=False, error=type(exc).__name__, end_kst=release10._kst(),
                    handoff="구현 자원 반환 증거가 부족합니다. 다음 작업을 보류해 주세요.")
