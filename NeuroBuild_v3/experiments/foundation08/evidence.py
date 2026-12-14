"""Study 8 local evidence. Create one ZIP64 archive and check CRCs, SHA-256 and scope."""
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import stat
from subprocess import check_output
import sys
from zipfile import ZIP_DEFLATED, ZipFile


ROOT = Path(__file__).resolve().parents[2]
BASE = "runtime/foundations/"
LAB = ROOT / BASE / "08"
REPORT = "docs/foundations/08_compilation.md"
VIEW = BASE + "08/review/index.html"
SOURCE = {
    REPORT, "docs/foundations/08_prior.md", "docs/foundations/07_feedback.md",
    "docs/foundations/07_prior.md", "docs/foundations/06_relation_geometry.md",
    "scripts/sandbox/loopback_browser.mjs",
    "experiments/foundation03/author.py", "experiments/foundation03/engine.py",
} | {
    "experiments/foundation04/" + k + ".py"
    for k in "tasks reading language wire spec reference process bench worker criteria observe".split()
}
TRACKED = {f"experiments/foundation0{i}" for i in range(5, 9)}
REQUIRED = SOURCE | {"experiments/foundation08/" + k for k in (
    "prior.py sampling.py equations.py shapes.py controls.py calibrate.py base8.py "
    "evaluate8.py oracle8.py pairs8.py reader8.py disclosure8.py tables8.py evidence.py "
    "view_data8.py view_check.mjs viewer.css viewer.mjs protocol.md test_equations.py test_shapes.py"
).split()}
RUNS = ("retro", "retro2", "primary", "replay")
TREES = {
    "06": ("batch/requests", "batch/calls"),
    "07": ("batch/done", "batch/calls", "batch/probes"),
    "08": ("batch", "prior", "smoke", "calibration", "manual/primary", "tables", *RUNS),
}
FIXED = {
    "06": {"batch/frozen.json", "batch/frozen.sha256", "batch/records.json"},
    "07": {"batch/frozen.json", "batch/records.json", "tables/disclosure.json", "smoke/context.json",
           "calibration/proof.json", "primary/summary.json", "replay/summary.json"},
    "08": {"review/index.html", "view.json", "tests.txt", "regression/summary.json",
           "regression/postcheck.json", "regression/frontend.json", "regression/suite.log"},
}
REGRESSION = {"regression/" + n for n in (
    "commands.txt", "backend.py", "verify.py", "summary.py", "frontend.log", "checked.json"
)}
SKIP = {"private", ".git", "__pycache__", "chrome-profile", "browser-profile", "profile",
        "credentials", "node_modules", ".venv", ".tools", "secrets", "transport", "service", "server"}
BAD = re.compile(r"(?:^|[./_-])(?:key|credentials?|passwords?|secrets?|cookies?|private|profile|"
                 r"api[_-]?key|ssh|env|db|sqlite[0-9]*|ifc|id_rsa|id_ed25519)(?:[./_-]|$)", re.I)
WORK = {"o.brep", "u.brep", "j.brep", "k.brep", "engine.py", "worker.py", "observe.py", "language.py",
        "document.json", "edit.json", "job.json", "expected.json", "observation.json", "next.json",
        "engine-log.json", "access.json"}
CAD = re.compile(
    r"(?:manual/primary/docs/[\w-]+|calibration/(?:cad/\w+|sensors/\w+/[0-4])|"
    r"(?:primary|replay|retro2?)/(?:docs/[0-9a-f]{24}|sensors/[0-9a-f]{24}/[0-4]))"
    r"/work/[0-9a-f]{16}/([^/]+)"
)
MAX = 256 << 20


def require(ok, detail):
    if not ok:
        raise ValueError(str(detail))


def historical(phase, rel):
    # schedule.frozen hashes all 180 requests. Only 54 transactions are reused.
    if phase == "06":
        return bool(re.fullmatch(
            r"batch/(?:requests/[\w-]+\.json|calls/27-\w+-(?:101|202|303)-[RG]/"
            r"(?:record|1/(?:meta|request|response))\.json)", rel))
    # disclosure.verify additionally reopens the 44 original probe packets,
    # observations, inputs and transactions. No study 7 primary CAD jobs.
    match = re.fullmatch(r"batch/probes/[\w-]+/[0-4]/work/[0-9a-f]{16}/([^/]+)", rel)
    if match:
        return match[1] in WORK and match[1] != "access.json"
    return bool(re.fullmatch(
        r"batch/(?:done/[\w-]+\.json|calls/[\w-]+/(?:1|2|G|B|C|D|CD)/"
        r"(?:record|1/(?:meta|request|response))\.json|probes/[\w-]+/"
        r"(?:reader7\.py|public\.json|report\.json|[0-4]/(?:document|state)\.json))", rel))


def allowed(name, screen):
    parts = name.split("/")
    if (not re.fullmatch(r"[A-Za-z0-9_./-]+", name) or BAD.search(name)
            or any(not s or s.endswith(".") or s.lower() in SKIP for s in parts)):
        return False
    if name in SOURCE:
        return True
    ext = os.path.splitext(parts[-1])[1]
    if len(parts) == 3 and "/".join(parts[:2]) in TRACKED:
        return ext in {".md", ".py", ".mjs", ".css", ".ps1"}
    if not name.startswith(BASE) or len(parts) < 4 or parts[2] not in TREES:
        return False
    phase, rel = parts[2], "/".join(parts[3:])
    if rel in FIXED[phase]:
        return True
    if phase != "08":
        return historical(phase, rel)
    if rel in REGRESSION:
        return True
    if parts[3] == screen and len(parts) == 5:
        return parts[-1] == "result.json" or ext == ".png"
    if parts[3] == "tables":
        return ext in {".csv", ".json", ".sha256"}
    if "/work/" in rel:
        match = CAD.fullmatch(rel)
        return bool(match and match[1] in WORK)
    if parts[3] not in TREES["08"] and not rel.startswith("manual/primary/"):
        return False
    return (ext in {".json", ".sha256", ".csv"} or
            parts[-1] in {"new-observer.py", "observer-source.py", "reader7.py", "reader8.py"})


def complete(names, screen):
    require(re.fullmatch(r"viewer-check-[a-zA-Z0-9_-]+", screen), screen)
    required = REQUIRED | {BASE + p + "/" + r for p in FIXED for r in FIXED[p]}
    prefix = BASE + "08/"
    required.update(prefix + rel for rel in (
        "prior/sources.csv", "prior/static.csv", "prior/checks.json", "smoke/context.json",
        "calibration/proof.json", "manual/primary/inputs.json", "manual/primary/summary.json",
        "batch/frozen.json", "batch/records.json", "tables/disclosure.json",
        screen + "/result.json", screen + "/overview.png", screen + "/scores.png",
    ))
    for run in RUNS:
        required.update(prefix + run + "/" + f for f in ("time.json", "summary.json"))
        required.update(prefix + "tables/" + run + "/" + f for f in
                        ("counts.json", "individual.csv", "pairs.csv", "source_map.csv", "totals.csv"))
    require(required <= names, f"missing evidence {sorted(required - names)}")
    counts = {}
    for name in names:
        if name.startswith(BASE):
            phase, path = name[len(BASE):].split("/", 1)
            if path.startswith(("batch/requests/", "batch/done/")) or path.endswith("/record.json"):
                key = phase + "/" + path.split("/")[1]
                counts[key] = counts.get(key, 0) + 1
    require(counts == {"06/requests": 180, "06/calls": 54, "07/done": 44, "07/calls": 158,
                       "08/done": 54, "08/calls": 378}, counts)
    require(len({k.casefold() for k in names}) == len(names), "ambiguous Windows names")


def git(*args):
    return check_output(["git", *args], cwd=ROOT).decode("utf8")


def directory(path):
    require(path.resolve(strict=True) == path and path.is_dir(), path)


def scan(path, prefix):
    # Directory metadata from scandir avoids one extra system call per CAD file.
    with os.scandir(path) as entries:
        for item in entries:
            if item.name.casefold() in SKIP:
                continue
            meta = item.stat(follow_symlinks=False)
            require(not getattr(meta, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT,
                    item.path)
            key = prefix + "/" + item.name
            if stat.S_ISDIR(meta.st_mode):
                yield from scan(item.path, key)
            else:
                require(stat.S_ISREG(meta.st_mode), item.path)
                yield key, meta.st_size


def paths(screen):
    require(re.fullmatch(r"viewer-check-[a-zA-Z0-9_-]+", screen), screen)
    selected = sorted(SOURCE | TRACKED)
    git("diff", "--quiet", "HEAD", "--", *selected)
    tracked = git("ls-files", "-z", "--", *selected).split("\0")
    individual = {name for name in tracked if name}
    for phase, groups in TREES.items():
        lab = ROOT / BASE / phase
        individual.update(BASE + phase + "/" + name for name in FIXED[phase])
        for group in groups:
            directory(lab / group)
            for rel, size in scan(lab / group, group):
                if phase == "08" or historical(phase, rel):
                    yield BASE + phase + "/" + rel, size
    individual.update(BASE + "08/" + name for name in REGRESSION if (LAB / name).exists())
    directory(LAB / screen)
    individual.add(BASE + "08/" + screen + "/result.json")
    individual.update(BASE + "08/" + screen + "/" + p.name for p in (LAB / screen).glob("*.png"))
    for name in individual:
        path = ROOT / name
        require(path.resolve(strict=True) == path, path)
        yield name, path.stat().st_size


def inventory(screen):
    files = {}
    for name, size in paths(screen):
        require(allowed(name, screen) and size <= MAX and name not in files, name)
        files[name] = size
    complete(files.keys(), screen)
    return files


def stream_hash(f):
    h = sha256()
    while block := f.read(1 << 20):
        h.update(block)
    return h.hexdigest()


def verify(file):
    """Consume every member to EOF for the CRC and the independent manifest hash."""
    with ZipFile(file) as z:
        entries = z.infolist()
        names = {entry.filename for entry in entries}
        require(len(entries) == len(names), "duplicate archive members")
        require(z.getinfo("SHA256.json").file_size <= MAX, "manifest size")
        index = json.loads(z.read("SHA256.json"))
        require(index["report"] == REPORT and index["viewer"] == VIEW, "study identifier")
        expected = index["files"]
        require(set(expected) == names - {"SHA256.json"}, "member list differs from manifest")
        complete(expected.keys(), index["screen"])
        for item in entries:
            name = item.filename
            if name == "SHA256.json":
                continue
            require(allowed(name, index["screen"]) and item.file_size <= MAX, name)
            with z.open(item) as member:
                require(stream_hash(member) == expected[name], name)
    with file.open("rb") as f:
        signature = stream_hash(f)
    print(len(entries), "entries verified", file.stat().st_size, "bytes", signature, flush=True)
    return signature


def read_batch(batch):
    contents = []
    for name, size in batch:
        with open(ROOT / name, "rb") as f:
            st = os.fstat(f.fileno())
            require(stat.S_ISREG(st.st_mode) and st.st_nlink == 1 and st.st_size == size, name)
            data = f.read(size + 1)
            require(len(data) == size and os.fstat(f.fileno()).st_mtime_ns == st.st_mtime_ns, name)
        contents.append((name, data, sha256(data).hexdigest()))
    return contents


def batches(files):
    batch, size = [], 0
    for name in sorted(files):
        if batch and (len(batch) >= 96 or size + files[name] > 2 << 20):
            yield batch
            batch, size = [], 0
        batch.append((name, files[name]))
        size += files[name]
    if batch:
        yield batch


def archive(screen):
    files = inventory(screen)
    target = LAB / "output/NeuroBuild_foundation08.zip"
    target.parent.mkdir(exist_ok=True)
    directory(target.parent)
    side = target.with_suffix(".zip.sha256")
    require(not side.exists(), side)
    index = dict(source=git("rev-parse", "HEAD").strip(), report=REPORT, viewer=VIEW,
                 screen=screen, files={})
    print("archiving", len(files), "files", sum(files.values()), "bytes", flush=True)
    # Keep the writer serial. Bounded read-ahead overlaps Windows small-file I/O
    # with deflate without keeping a future or an open handle for each member.
    with ZipFile(target, "x", compression=ZIP_DEFLATED, compresslevel=1, allowZip64=True) as z:
        with ThreadPoolExecutor(4) as pool:
            from itertools import islice
            it = batches(files)
            pending = [pool.submit(read_batch, group) for group in islice(it, 5)]
            while pending:
                block = pending.pop(0).result()
                if group := next(it, None):
                    pending.append(pool.submit(read_batch, group))
                for name, data, digest in block:
                    z.writestr(name, data)
                    index["files"][name] = digest
                if len(index["files"]) // 25000 > (len(index["files"]) - len(block)) // 25000:
                    print(len(index["files"]), "stored", flush=True)
        z.writestr("SHA256.json", json.dumps(index, separators=(",", ":")).encode())
    del files, index, z
    signature = verify(target)
    with side.open("x", encoding="ascii") as f:
        f.write(signature + "  " + target.name + "\n")
    print(target, flush=True)


if __name__ == "__main__":
    if len(sys.argv) == 2:
        archive(sys.argv[1])
    elif len(sys.argv) == 3 and sys.argv[1] == "check":
        print(len(inventory(sys.argv[2])), "files ready")
    elif len(sys.argv) == 3 and sys.argv[1] == "verify":
        path = Path(sys.argv[2])
        expected = path.with_suffix(".zip.sha256").read_text("ascii").split()
        require(expected == [verify(path), path.name], "external SHA-256 mismatch")
    else:
        raise SystemExit("evidence.py [check] viewer-check-<id> | evidence.py verify <archive.zip>")
