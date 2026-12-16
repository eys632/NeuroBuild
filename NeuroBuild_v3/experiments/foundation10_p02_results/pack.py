"""Create or verify the completed study's private evidence ZIP, without extraction.

From the source root run this file with --report docs/foundations/<report>.md
--extra review10.html [--extra <other file under operations>] --create.
Repeat the same command without --create for read-only byte verification.
Only previously saved files are read. No project module is imported.
"""
import argparse
from contextlib import contextmanager
import fcntl
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import stat
from tempfile import NamedTemporaryFile
import zipfile

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
LAB = ROOT / "runtime/foundations/10"
OLD, RUN = LAB / "s10-20261215-p01", LAB / "s10-20261216-p02"
OUT = RUN / "operations"
SEAL = "696dee11fac57612240b361744f824ae9373696c368fd49dd43465ea41c4b59e"
NAME = "study10-p02.zip"
SKIP = {"home", "tmp", "empty", "cache", "private", "__pycache__", ".git"}
EXTRA = {".json", ".jsonl", ".md", ".log", ".txt", ".csv", ".html", ".png", ".sha256"}
ALLOWED = EXTRA | {".py", ".mjs", ".js", ".css", ".brep", ".request", ".response", ".kst"}
LIMIT = 128 << 20
MAX_ARCHIVE = 4 << 30


def check(ok, reason):
    if not ok:
        raise ValueError(reason)


def sha(raw):
    return sha256(raw).hexdigest()


def safe_name(name, extensions=ALLOWED):
    parts = name.split("/")
    return (all(re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]*", s) and s.lower() not in SKIP
                and not s.lower().endswith("-test")
                and not re.search(r"(^|[._-])(models?|secrets?|credentials?|password|tokens?|"
                                  r"config|cookies?|venv|id_rsa|id_ed25519)([._-]|$)", s, re.I)
                for s in parts) and Path(name).suffix in extensions)


def directory(path):
    check(path.is_absolute() and path.is_relative_to(ROOT) and ".." not in path.parts, "outside project")
    for base in (*reversed(path.relative_to(ROOT).parents), path.relative_to(ROOT)):
        st = (ROOT / base).lstat()
        check(stat.S_ISDIR(st.st_mode) and st.st_uid == os.getuid(), "linked or foreign folder")


def identity(st):
    return st.st_dev, st.st_ino, st.st_size, st.st_mtime_ns, st.st_ctime_ns, st.st_nlink


@contextmanager
def opened(path, limit):
    directory(path.parent)
    old = path.lstat()
    check(stat.S_ISREG(old.st_mode) and old.st_uid == os.getuid() and old.st_nlink == 1
          and old.st_size <= limit, "unsafe or oversized input " + path.name)
    with os.fdopen(os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK), "rb") as f:
        check(identity(os.fstat(f.fileno())) == identity(old), "file replaced during open")
        yield f
        check(identity(path.lstat()) == identity(os.fstat(f.fileno())) == identity(old),
              "file changed while reading")


def read(path):
    with opened(path, LIMIT) as f:
        size = os.fstat(f.fileno()).st_size
        data = f.read(size+1)
        check(len(data) == size, "short or oversized read")
        return data


def files(folder):
    directory(folder)
    for path in folder.iterdir():
        if path.name in SKIP:
            continue
        if stat.S_ISDIR(path.lstat().st_mode):
            check(safe_name(path.name + "/x.json"), "unexpected evidence directory")
            yield from files(path)
        else:
            check(stat.S_ISREG(path.lstat().st_mode), "linked or irregular evidence")
            yield path


class Evidence:
    """Only explicit inputs and closed run trees. Members keep source-relative paths."""

    def __init__(self):
        self.pins = {}

    def add(self, path, expected=None):
        name = path.relative_to(ROOT).as_posix()
        check(safe_name(name), "unexpected member " + name)
        if expected is not None:
            check(re.fullmatch("[0-9a-f]{64}", expected) and self.pins.get(name) in (None, expected),
                  "inconsistent evidence pin " + name)
            self.pins[name] = expected
        else:
            self.pins.setdefault(name, None)

    def document(self, path, expected=None):
        self.add(path, expected)
        data = read(path)
        self.add(path, sha(data))
        return json.loads(data)

    def tree(self, folder):
        for path in files(folder):
            self.add(path)

    def sources(self, mapping):
        for name, expected in mapping.items():
            check(safe_name(name, {".py", ".md"}) and
                  name.startswith(("experiments/foundation", "scripts/implementation_gpu/", "docs/foundations/")),
                  "unexpected sealed code path")
            self.add(ROOT / name, expected)

    def previous(self, old):
        check(old["run"] == OLD.name, "wrong predecessor")
        for rel in ("phase2", "phase1/requirements", "recovery-v1"):
            self.tree(OLD / rel)
        for rel in ("phase1/files.sha256", "operations/pre-dispatch-evidence.json", "operations/start-01.log"):
            self.add(OLD / rel)
        provisional = self.document(OLD / "phase1/provisional.json", old["provisional_sha256"])
        prepared = self.document(OLD / "prepared.json", provisional["parent"])
        self.add(OLD / "mocks.json", prepared["mock_sha256"])
        self.sources(prepared["source_sha256"])
        self.sources(provisional["files"])
        criteria = OLD / "phase1/requirements"
        spec = self.document(criteria / "requirements.json", old["requirements_sha256"])
        self.add(criteria / "criteria.json", spec["criteria"])
        self.add(OLD / "phase2/final.json", old["final_sha256"])
        self.add(OLD / "phase2/journal/live/pilot/events.jsonl", old["journal_sha256"])
        self.add(OLD / "phase2/anchor/live/pilot/heads.sha256", old["anchor_sha256"])
        self.add(OLD / "recovery-v1/0001.end.json", old["recovery_end_sha256"])
        return spec["order"]

    def cad(self, folder, saved):
        """Link the writer bytes, separately copied BREP and the actual observation."""
        state = self.document(folder / "state.json")
        self.add(folder / "request.json")
        outputs = state["files"]
        jobs = [("writer", outputs, "worker.py")]
        if saved or "reader" in state:
            check(state["reader"] != state["writer"], "shared CAD job")
            jobs.append(("reader", {"observation.json": state["observation"]}, "observe.py"))
        pids = set()
        for role, expected, script in jobs:
            job = state[role]
            check(re.fullmatch("[0-9a-f]{32}", job), "invalid CAD job")
            wd = folder / "work" / job
            meta = self.document(wd / "job.json")
            check(meta["script"] == script and meta["outputs"] == expected and meta["pid"] not in pids
                  and meta["code"] == 0 and meta["unchanged"] and meta["access_ok"], "CAD job mismatch")
            pids.add(meta["pid"])
            self.add(wd / "access.json")
            self.add(wd / "limits.json")
            for mapping in (meta["files"], meta["outputs"]):
                for name, digest in mapping.items():
                    check(safe_name(name) and "/" not in name, "unsafe job member")
                    self.add(wd / name, digest)
            if role == "reader":
                objects = self.document(wd / "observation.json")["objects"]
                shapes = {k: v for k, v in outputs.items() if k.endswith(".brep")}
                check(shapes and shapes == {k+".brep": v["sha256"] for k, v in objects.items()}
                      == {k: v for k, v in meta["files"].items() if k.endswith(".brep")},
                      "BREP writer/reader mismatch")

    def completed(self, frozen):
        phase = RUN / "phase2"
        final = self.document(phase / "completed.json")
        result, ledger = final["result"], final["p02"]
        check(final["seal"] == SEAL and result["mode"] == "live" and not ledger["hold"]
              and ledger["charged"] == frozen["budget"] and not any(ledger["remaining"].values()),
              "incomplete or synthetic run")
        end = self.document(phase / "window/end.json", final["release_sha256"])
        service = self.document(phase / "service/released.json")
        check(all(d["returned"] and d["monitor_ok"] for d in (end, service))
              and service["posts"] == 98 and service["pending"] is None, "unconfirmed return")
        self.add(phase / "report.md", result["report_sha256"])
        self.add(phase / "analysis.json", result["analysis_sha256"])
        self.add(phase / "collection.sha256", sha(result["collection_sha256"].encode()))
        replay = self.document(phase / "reproduction.json")
        check(replay == result["replay"] and replay["equal"] == 96 and replay["same_summary"]
              and replay["same_scores"] and not replay["different"], "reproduction mismatch")
        keys = [k for k, _, _ in frozen["ordered"]]
        check(ledger["states"] == dict.fromkeys(keys, "confirmed"), "unconfirmed ledger")
        proofs = self.document(phase / "proofs.json")["proofs"]
        for group, names, book in zip(("pilot", "main"), (keys[:2], keys[2:]), ledger["journals"], strict=True):
            journal = phase / "journal/live" / group
            self.add(journal / "events.jsonl", book["events"])
            self.add(phase / "anchor/live" / group / "heads.sha256", book["anchor"])
            for i, key in enumerate(names):
                self.add(phase / "service" / (key + "-before.json"))
                sample = self.document(phase / "service" / (key + "-after.json"), proofs[key]["evidence"])
                self.add(journal / f"{i:03d}.response", sample["response_sha256"])
        initial = self.document(phase / "primary.json")
        check(self.document(phase / "replay.json") == initial
              and set(initial["proofs"]) == set(keys[2:]), "different scores or evidence")
        for stage in ("primary", "replay"):
            for key, pin in initial["proofs"].items():
                doc = self.document(phase / stage / "evidence" / (key + ".json"), pin)
                if key.startswith("natural-"):
                    for step, state in doc["states"].items():
                        if state.get("saved") or "flags" in state:
                            self.cad(phase / stage / key / step, state["saved"])


def select(report, extras):
    check(re.fullmatch(r"docs/foundations/10[a-zA-Z0-9_-]*\.md", report), "expected final study report")
    check("review10.html" in extras, "include the offline viewer with --extra review10.html")
    bundle = Evidence()
    frozen = bundle.document(RUN / "phase1/freeze.json", SEAL)
    check(frozen["run"] == RUN.name and len(frozen["ordered"]) == 98, "wrong p02 run")
    bundle.add(RUN / "phase1/freeze.sha256", sha(SEAL.encode()))
    bundle.sources(frozen["sources"])
    order = bundle.previous(frozen["previous"])
    for i, (key, size, pin) in enumerate(frozen["ordered"]):
        if i < 2:
            path = RUN / "phase1" / (key + ".request")
        else:
            path = OLD / "phase1/requirements" / f"{i-1:03d}.request.json"
            check(order[i-2] == dict(key=key, file=path.name, size=size, sha256=pin), "request drift")
        bundle.add(path, pin)
    bundle.tree(RUN / "phase1")
    bundle.tree(RUN / "phase2")
    bundle.completed(frozen)
    for name in ("prepared.log", "inspect.json", "final-inspect.json", "offline-suite.json",
                 "preserved.sha256", "verified-remote.json"):
        bundle.add(RUN / "checks" / name)
    for name in ("launch.kst", "run.log", "host.jsonl", *extras):
        check(name in ("launch.kst", "run.log") or safe_name(name, EXTRA), "unsafe export")
        bundle.add(OUT / name)
    tables = OUT / "tables"
    review = bundle.document(tables / "verification.json")
    check(review["seal"] == SEAL and review["confirmed"] == 98 and review["verified_evidence"] == 96
          and review["files"], "incomplete table verification")
    for name, pin in review["files"].items():
        check(safe_name(name, {".csv"}) and "/" not in name, "unexpected table name")
        bundle.add(tables / name, pin["sha256"])
    for name in (report, "docs/foundations/10_p02.md", "docs/foundations/10_pilot_stop.md",
                 "docs/implementation_gpu_preload.md", "experiments/foundation09/viewer09.mjs",
                 "experiments/foundation09/browser09.py", "experiments/foundation10_report/viewer10.py",
                 "experiments/foundation10_report/viewer10_mesh.py"):
        bundle.add(ROOT / name)
    for folder in (HERE, HERE.parent / "foundation10_recovery"):
        directory(folder)
        for path in folder.iterdir():
            if path.suffix in {".py", ".js", ".mjs", ".css", ".html", ".md"}:
                bundle.add(path)
    return bundle.pins, frozen["previous"]["calibration"]


def index(hashes):
    return "".join(digest + "  " + name + "\n" for name, digest in sorted(hashes.items())).encode()


def write(target, pins):
    with zipfile.ZipFile(target, "w") as z:
        for name in sorted(pins):
            check(safe_name(name), "unsafe ZIP member")
            value = read(ROOT / name)
            digest = sha(value)
            check(pins[name] in (None, digest), "changed evidence " + name)
            pins[name] = digest
            member(z, name, value)
        member(z, "SHA256SUMS", index(pins))


def member(z, name, value):
    # Fixed time, permissions and order for deterministic regeneration.
    info = zipfile.ZipInfo(name, (1980, 1, 1, 0, 0, 0))
    info.create_system = 3
    info.external_attr = (stat.S_IFREG | 0o600) << 16
    z.writestr(info, value, compress_type=zipfile.ZIP_DEFLATED, compresslevel=3)


def verify(path, pins, calibration):
    with opened(path, MAX_ARCHIVE) as f:
        with zipfile.ZipFile(f) as z:
            check(z.namelist() == [*sorted(pins), "SHA256SUMS"], "unexpected, duplicate or missing member")
            hashes = {}
            for name, pin in sorted(pins.items()):
                check(safe_name(name), "unsafe member")
                raw = read(ROOT / name)
                hashes[name] = sha(raw)
                check(pin in (None, hashes[name]) and z.getinfo(name).file_size == len(raw)
                      and z.read(name) == raw, "changed archive member or evidence " + name)
            lines = index(hashes)
            check(z.getinfo("SHA256SUMS").file_size == len(lines) and z.read("SHA256SUMS") == lines,
                  "invalid SHA256SUMS")
            old = OLD.relative_to(ROOT).as_posix() + "/"
            controls = {k[len(old):]: v for k, v in hashes.items() if k.startswith(old+"phase2/calibration/")}
            check(len(controls) == calibration["files"] and sha(index(controls)) == calibration["index_sha256"],
                  "calibration inventory mismatch")
        f.seek(0)
        h = sha256()
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
        return h.hexdigest()


def archive(out, pins, calibration, create):
    path, sidecar = out / NAME, out / (NAME + ".sha256")
    directory(out)
    if create:
        check(not any(p.is_symlink() or p.exists() for p in (path, sidecar)), "already archived")
        with NamedTemporaryFile(dir=out) as pending, NamedTemporaryFile(dir=out) as receipt:
            write(pending, pins)
            pending.flush()
            os.fsync(pending.fileno())
            fingerprint = verify(Path(pending.name), pins, calibration)
            receipt.write((fingerprint + "  " + NAME + "\n").encode())
            receipt.flush()
            os.fsync(receipt.fileno())
            os.link(pending.name, path)
            os.link(receipt.name, sidecar)
    else:
        fingerprint = verify(path, pins, calibration)
    check(read(sidecar) == (fingerprint + "  " + NAME + "\n").encode(), "wrong ZIP sidecar")
    return dict(file=NAME, sha256=fingerprint, members=len(pins)+1, bytes=path.stat().st_size)


def main():
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--create", action="store_true")
    parser.add_argument("--report", required=True)
    parser.add_argument("--extra", action="append", default=[])
    args = parser.parse_args()
    directory(OUT)
    check(not OUT.stat().st_mode & 0o077, "private operations directory required")
    fd = os.open(RUN, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        fcntl.flock(fd, fcntl.LOCK_SH | fcntl.LOCK_NB)
        result = archive(OUT, *select(args.report, args.extra), args.create)
    finally:
        os.close(fd)
    print(json.dumps(result))


if __name__ == "__main__":
    main()
