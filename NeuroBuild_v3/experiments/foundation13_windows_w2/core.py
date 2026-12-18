"""Frozen input and storage boundary for the one Windows W2 experiment."""
from contextlib import contextmanager
import ctypes as c
import os
from pathlib import Path
import subprocess
import sys

HERE = Path(__file__).resolve().parent
OLD = HERE.parent/"foundation13_windows"
PROBE = HERE.parent/"foundation13_windows_probe"
sys.path[:0] = [str(HERE), str(OLD), str(PROBE)]
from storage import ROOT, LAB as W1, digest, encode, decode, safe, read, MODEL, PIN
from observe import NS, now, profile, file_hash, dw, require, LAB as TECH
from integrity import verify_inputs, SEAL, ORDER
import journal_win as original

LAB = W1.with_name("13_windows_w2")
LIVE = LAB/"live"
BASE = "85401c3ac725bcd90dde0c68d54155069348d59f"
TRIALS = "5c1f998924277ee206684fe29c50a67c4e3d6156c2c1ddb041c44b2e334cee04"
EVIDENCE = "6868355c297117740b71383dd2ed2b0d94dc5e7a7b5158578cbe958441121d5b"
STUDY = "foundation13-windows-independent-w2"
BUDGET = dict(load=1, pilot=1, main=288, posts=290, generations=289)


def private(path):
    require(path.is_relative_to(LAB), "outside W2")
    return safe(path, inside=False)


def create(path):
    private(path).mkdir(parents=True)
    return private(path)


def put(path, value):
    raw = value if type(value) is bytes else encode(value)
    with private(path).open("xb") as f:
        require(f.write(raw) == len(raw), "incomplete write")
        f.flush()
        os.fsync(f.fileno())
    return digest(raw)


def get(path):
    return private(path).read_bytes()


def data(path):
    return decode(get(path))


def git(*args):
    return subprocess.check_output(["git", "--no-optional-locks", "--no-replace-objects",
                                    *args], cwd=ROOT).strip()


def sources(commit):
    dirs = [p.relative_to(ROOT).as_posix() for p in (PROBE, HERE)]
    blobs = {}
    for item in git("ls-tree", "-rz", commit, "--", *dirs).rstrip(b"\0").split(b"\0"):
        meta, name = item.split(b"\t", 1)
        path = ROOT/name.decode()
        if path.parent in (PROBE, HERE):
            require(meta.split()[1] == b"blob", "unexpected source type")
            blobs[path] = meta.split()[-1]
    import hashlib
    result = {}
    for root in (PROBE, HERE):
        for p in sorted(root.iterdir()):
            if p.suffix not in (".py",".md"):
                continue
            raw = safe(p, inside=False).read_bytes()
            require(hashlib.sha1(b"blob %d\0"%len(raw)+raw).hexdigest().encode() == blobs.pop(p),
                    "uncommitted controller dependency")
            result[p.relative_to(ROOT).as_posix()] = digest(raw)
    require(not blobs and "experiments/foundation13_windows_w2/protocol.md" in result,
            "incomplete controller freeze")
    return result


def packets():
    pins = verify_inputs()
    require(pins["seal"] == SEAL and pins["trial_order"] == TRIALS and pins["order"] == ORDER,
            "incorrect W1 fingerprint")
    order = decode(read(W1/"frozen/manifest.json"))["order"]
    plan = {k:read(W1/f"frozen/{i:03}.request") for i,(k,_) in enumerate(order)}
    original._check(plan)
    require(plan == original.reconstruct.packets(), "different W1 bytes")
    return plan


def prior():
    from replay import replay
    manifest = TECH/"checks/observations.sha256"
    require(file_hash(manifest) == EVIDENCE, "technical evidence changed")
    for line in manifest.read_text("utf-8").splitlines():
        sha, key = line.split("  ",1)
        require(file_hash(safe(TECH/key, inside=False)) == sha, "probe trace drift")
    proof = replay()
    require(proof == decode((TECH/"checks/replay-1.json").read_bytes()), "probe audit drift")
    folder = TECH/decode((TECH/"technical").read_bytes())["directory"]
    change = proof["overall"]["used_max"] - decode((folder/"limits.json").read_bytes())["low"]
    require(change == 18021.3046875, "unexpected prior allocation")
    return change


def unused():
    require(not any((LAB/n).exists() for n in ("live","dispatch.json","completed.json",
            "interrupted.json","freeze.json")), "W2 already claimed, never resume")
    w1_idle()


def w1_idle():
    require(not any((W1/n).exists() for n in ("live","dispatch.json","qualification.json",
                                              "qualification-evidence.zip")), "W1 conflict")


@contextmanager
def shared_lock(path):
    """Same path as W1 lock. Windows denies another opener and unlinks on close."""
    fd = os.open(path, os.O_CREAT|os.O_EXCL|os.O_TEMPORARY|os.O_BINARY|os.O_RDWR)
    try:
        import msvcrt
        msvcrt.locking(fd, msvcrt.LK_NBLCK, 1)
        yield
    finally:
        os.close(fd)


@contextmanager
def exclusive(cfg):
    create_mutex = dw._kernel("CreateMutexW", dw.H, dw.U, c.c_wchar_p, result=dw.H)
    c.set_last_error(0)
    h = dw._ok(create_mutex(None, 1, "Global\\NeuroBuild-"+cfg["gpu_uuid"]))
    try:
        require(c.get_last_error() != 183, "GPU already claimed")
        try:
            with shared_lock(safe(W1/"gpu.lock")), shared_lock(private(LAB/"gpu.lock")):
                w1_idle()
                yield
        finally:
            dw._ok(dw._kernel("ReleaseMutex", dw.H)(h))
    finally:
        dw._close(h)
