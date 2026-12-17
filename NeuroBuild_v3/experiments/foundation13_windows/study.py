"""Independent Windows study. The command line offers offline operations only."""
from contextlib import closing
from pathlib import Path
import argparse
import hashlib
import re
import subprocess
import sys
import time

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parent))

from storage import (BASE, HERE, LAB, ROOT, STUDY, decode, digest, encode, folder,
                     lock, read, require, safe, save, workspace)
import journal_win as journal
from prepare_win import IMAGE, file_hash, verify

FROZEN = LAB / "frozen"
BUDGET = dict(load=1, pilot=1, main=288, posts=290, generations=289)
SOURCE_DIRS = ["experiments/foundation" + suffix for suffix in (
    "04", "05", "06", "07", "08", "09", "10", "10_p02", "10_recovery", "11", "12", "12b",
    "13", "13_recovery")] + ["scripts/implementation_gpu"]


def original():
    """Check on-disk inputs against actual Git blobs, independently of sparse index metadata."""
    inventory = subprocess.check_output(["git", "ls-tree", "-rz", BASE, "--", *SOURCE_DIRS],
                                        cwd=ROOT)
    result = {}
    for record in inventory.rstrip(b"\0").split(b"\0"):
        header, path = record.split(b"\t", 1)
        mode, kind, oid = header.split()
        name = path.decode()
        require(kind == b"blob" and mode in (b"100644", b"100755"), "unexpected source type")
        if not name.endswith((".py", ".md", ".html")):
            continue
        raw = safe(ROOT / name, inside=False).read_bytes()
        obj = b"blob %d\0" % len(raw) + raw
        require(hashlib.sha1(obj).hexdigest() == oid.decode(), "original bytes changed " + name)
        result[name] = digest(raw)
    require(all(any(k.startswith(d + "/") for k in result) for d in SOURCE_DIRS), "missing sources")
    for d in SOURCE_DIRS:
        for p in (ROOT / d).rglob("*.py"):
            require(p.relative_to(ROOT).as_posix() in result, "additional imported source")
    return result


def current():
    return {p.name: digest(safe(p, inside=False).read_bytes()) for p in HERE.iterdir()
            if p.suffix in (".py", ".md")}


def freeze(*, create=False):
    pins = original()
    import reconstruct
    plan, audit = reconstruct._build()
    journal._check(plan)
    doc = encode(dict(study=STUDY, base=BASE, original=pins, windows=current(), limits=BUDGET,
                      python=sys.version, platform=sys.platform, audit=audit,
                      order=[[k, digest(b)] for k, b in plan.items()]))
    contents = {f"{j:03d}.request": data for j, data in enumerate(plan.values())}
    contents["manifest.json"] = doc
    contents["seal.sha256"] = (digest(doc) + "\n").encode()
    if create:
        folder(FROZEN, new=True)
        for name, data in contents.items():
            save(FROZEN / name, data)
    require({p.name for p in safe(FROZEN).iterdir()} == set(contents)
            and all(read(FROZEN / k) == v for k, v in contents.items()), "frozen study differs")
    return digest(doc), plan


def profile():
    cfg = decode(read(LAB / "host.json"))
    require(set(cfg) == {"gpu_uuid", "driver", "port"} and
            re.fullmatch(r"GPU-[a-f0-9]{8}(?:-[a-f0-9]{4}){3}-[a-f0-9]{12}", cfg["gpu_uuid"]) and
            re.fullmatch(r"\d+\.\d+", cfg["driver"]) and type(cfg["port"]) is int and
            1024 <= cfg["port"] <= 65535, "unexpected Windows host configuration")
    return dict(cfg, ollama=IMAGE / "ollama/ollama.exe", models=IMAGE / "models")


def observe(*, admission=False):
    """Read-only Windows observations, no Ollama, CUDA context or HTTP requests."""
    from device_win import Inventory, listener
    cfg = profile()
    observations = []
    with closing(Inventory(cfg)) as inv:
        for i in range(3):
            if i:
                time.sleep(.45)
            card = inv.read(timeout=5)
            pids = card.pop("compute")
            observations.append(dict(card, compute_count=len(pids),
                                     unknown_bytes=sum(v is None for v in pids.values()),
                                     headroom_mib=card["total_mib"] - card["used_mib"],
                                     port_free=listener(cfg["port"]) is None))
    save(LAB / "logs" / f"inventory-{time.time_ns()}.json", encode(observations))
    if admission:
        require(all(o["port_free"] and not o["compute_count"] and o["headroom_mib"] >= 24000
                    for o in observations), "host not ready; no dispatch claim made")
    return [dict(headroom_mib=r["headroom_mib"], free_mib=r["free_mib"],
                 memory_floor=r["headroom_mib"] >= 24000, compute=r["compute_count"],
                 unknown_bytes=r["unknown_bytes"], port_free=r["port_free"]) for r in observations]


def authorization(evidence_hash, approved, seal):
    """Caller supplies a separately reviewed local qualification hash and exact grant.

    No qualification or permission is derived from the static inventory or mock run.
    """
    require(approved == dict(study=STUDY, seal=seal, allowed=BUDGET, approved=True)
            and approved["approved"] is True, "independent session not approved")
    raw = read(LAB / "qualification.json")
    require(digest(raw) == evidence_hash, "different Windows qualification")
    proof = decode(raw)
    require(proof["seal"] == seal and proof["host"] == digest(read(LAB / "host.json"))
            and proof["image"] == digest(read(LAB / "image.json"))
            and proof["memory_floor_mib"] == 24000 and proof["windows_memory_validated"] is True
            and proof["exclusive_compute_verified"] is True
            and proof["release_verified"] is True, "Windows profile not qualified")
    require(file_hash(safe(LAB / "qualification-evidence.zip")) == proof["evidence"],
            "unverified qualification evidence")
    return raw


def collect_approved(*, approved, evidence_hash):
    """Future controller entry, deliberately not reachable through the preparation CLI."""
    workspace()
    from service_win import Service
    with lock(LAB / "gpu.lock"):
        require(not journal.LIVE.exists(), "session already claimed")
        seal, plan = freeze()
        config = profile()
        proof = authorization(evidence_hash, approved, seal)
        require(read(LAB / "image.json") == encode(verify()), "deployment drift")
        require(profile() == config and freeze()[0] == seal, "configuration changed")
        observe(admission=True)
        # Immutable second claim outside the journal. A failed startup cannot renew the budget.
        save(LAB / "dispatch.json", encode(dict(approved=approved, qualification=digest(proof),
                                              image=digest(read(LAB / "image.json")))))
        service = Service(dict(config, memory_validated=True), journal.LIVE)
        journal.collect(journal.LIVE, seal, plan, service, mock=False)


def evaluate(*, mock, replay):
    seal, plan = freeze()
    root = journal.MOCK if mock else journal.LIVE
    if not mock:
        claim = decode(read(LAB / "dispatch.json"))
        authorization(claim["qualification"], claim["approved"], seal)
    replies, latency = journal.replay(root, seal, plan, mock=mock)
    import score
    result = score.evaluate(replies, latency_ms=None if mock else latency)
    require(result["mock"] is mock, "response origin")
    # Preserve the reference encoder and its ordering for independent replay.
    raw = score.encode(result)
    if replay:
        require(raw == read(root / "primary.json"), "replay mismatch")
    dest = root / ("replay.json" if replay else "primary.json")
    if not dest.exists():
        save(dest, raw)
    require(read(dest) == raw, "different stored grade")
    return dict(mock=mock, trials=len(replies), states=result["quoted_contact"]["states"],
                seal=seal, grade=digest(raw), replay=replay)


def main():
    workspace()
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("inventory", "freeze", "check", "mock", "grade", "replay"))
    action = parser.parse_args().action
    if action == "inventory":
        return observe()
    if action in ("grade", "replay"):
        return evaluate(mock=True, replay=action == "replay")
    seal, plan = freeze(create=action == "freeze")
    if action == "mock":
        journal.simulate(seal, plan)
    import reconstruct
    return dict(action=action, seal=seal, live_posts=0, **reconstruct.audit())


if __name__ == "__main__":
    print(encode(main()).decode(), end="")
