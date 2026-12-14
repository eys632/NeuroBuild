"""Study 7 local evidence only. Make one new ZIP64 archive or check every member and the sidecar."""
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
LAB = ROOT / BASE / "07"
REPORT = "docs/foundations/07_feedback.md"
VIEW = BASE + "07/review/index.html"
TREES = {
    "06": ("batch", "primary", "tables/primary"),
    "07": ("smoke", "prior", "calibration", "batch", "primary", "replay", "tables"),
}
FIXED = {
    "06": {"replay/summary.json", "recheck/summary.json", "final-audit.json"},
    "07": {"view.json", "review/index.html", "tests.txt", "regression/summary.json",
           "regression/postcheck.json", "regression/frontend.json", "regression/suite.log"},
}
OPTIONAL = {"regression/" + n for n in (
    "commands.txt", "backend.py", "verify.py", "summary.py", "frontend.log", "checked.json"
)}
COMMON = {
    REPORT, "docs/foundations/07_prior.md", "docs/foundations/06_relation_geometry.md",
    "scripts/sandbox/loopback_browser.mjs",
    "experiments/foundation07/prior.py", "experiments/foundation07/evidence.py",
    "experiments/foundation06/grade.py", "experiments/foundation06/schedule.py",
} | {
    "experiments/foundation03/" + name + ".py" for name in ("author", "engine")
} | {
    "experiments/foundation04/" + name + ".py" for name in
    "tasks reading language wire spec reference process bench worker criteria observe".split()
}
TRACKED = {"experiments/foundation05", "experiments/foundation06", "experiments/foundation07"}
SOURCE_TYPES = {".md", ".py", ".mjs", ".css", ".ps1"}
DATA_TYPES = {".json", ".csv", ".brep", ".py", ".sha256"}
BREPS = {"o.brep", "j.brep", "k.brep", "u.brep"}
SKIP = {"private", "chrome-profile", "browser-profile", "profile", "__pycache__", ".git",
        "credentials", "node_modules", ".venv", ".tools", "secrets", "server", "service"}
SENSITIVE = re.compile(r"(^|[._-])(keys?|credentials?|passwords?|tokens?|secrets?|cookies?|profile|private|"
                       r"api[_-]?key|ssh|env|db|sqlite[0-9]*|ifc|id_rsa|id_ed25519)([._-]|$)", re.I)
CHUNK = 1024 * 1024


def require(ok, detail):
    if not ok:
        raise ValueError(str(detail))


def needed06(rel):
    """Only study 6 artifacts read by prior.py, including the files hashed by grade.audit."""
    if rel in FIXED["06"]:
        return True
    if rel.startswith("batch/"):
        return (rel in {"batch/frozen.json", "batch/frozen.sha256", "batch/records.json"}
                or re.fullmatch(r"batch/requests/[\w-]+\.json", rel)
                or re.fullmatch(r"batch/calls/[\w-]+/(record|[12]/(meta|request|response))\.json", rel))
    if rel.startswith("tables/primary/"):
        return rel.removeprefix("tables/primary/") in {"counts.json", "assignments.csv", "calls.csv", "interventions.csv",
                             "invalid.csv", "paired.csv", "probes.csv", "steps.csv"}
    if rel in {"primary/summary.json", "primary/time.json"}:
        return True
    match = re.fullmatch(r"primary/(rows|probes)/[\w-]+/(work/[a-f0-9]{16}/)?([^/]+)", rel)
    if not match:
        return False
    group, work, name = match.groups()
    if work:
        return name in BREPS or name in {
            "job.json", "document.json", "next.json", "edit.json", "engine-log.json", "engine.py",
            "language.py", "worker.py", "observation.json", "expected.json", "observe.py",
        }
    if group == "probes":
        return name == "probe.json"
    return name in {"result.json", "submission.json", "document.json"}


def allowed(name, screen):
    """Apply the same file policy before writing and when verifying a ZIP without extraction."""
    pieces = name.split("/")
    if any(v in ("", ".", "..") or v.rstrip(". ") != v or v.casefold() in SKIP
           or ":" in v or "\\" in v or SENSITIVE.search(v) for v in pieces):
        return False
    if name in COMMON:
        return True
    ext = os.path.splitext(pieces[-1])[1]
    if len(pieces) == 3 and "/".join(pieces[:2]) in TRACKED:
        return ext in SOURCE_TYPES
    if not name.startswith(BASE) or len(pieces) < 4 or pieces[2] not in TREES:
        return False
    rel = "/".join(pieces[3:])
    if pieces[2] == "06":
        return bool(needed06(rel))
    if rel in FIXED["07"] or rel in OPTIONAL:
        return True
    if pieces[3] == screen and len(pieces) == 5:
        return pieces[-1] == "result.json" or ext == ".png"
    if pieces[3] not in TREES["07"] or len(pieces) < 5:
        return False
    if pieces[3] == "smoke":
        return ext in {".json", ".sha256"}
    if pieces[3] == "prior":
        return rel in {"prior/audit.json", "prior/responses.csv"}
    if ext == ".brep":
        return pieces[-1] in BREPS
    return ext in DATA_TYPES


def check_screen(screen):
    require(re.fullmatch(r"viewer-check-[a-zA-Z0-9_-]+", screen), "viewer folder name")


def git(*args):
    return check_output(["git", *args], cwd=ROOT).decode("utf8")


def _local(p, folder=False):
    meta = p.lstat()
    require(not getattr(meta, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT, p)
    if folder:
        require(stat.S_ISDIR(meta.st_mode), p)
    else:
        require(stat.S_ISREG(meta.st_mode) and meta.st_nlink == 1, p)


def _fail(exc):
    raise exc


def paths(screen):
    check_screen(screen)
    required = COMMON
    tracked = set(git("ls-files", "-z", "--", *sorted(required | TRACKED)).split("\0")) - {""}
    require(required <= tracked, f"untracked required sources: {sorted(required - tracked)}")
    for name in tracked:
        yield ROOT / name
    for phase, groups in TREES.items():
        lab = ROOT / BASE / phase
        for item in FIXED[phase]:
            yield lab / item
        if phase == "07":
            for item in OPTIONAL:
                if (lab / item).is_file():
                    yield lab / item
        for group in groups:
            base = lab / group
            _local(base, folder=True)
            require(base.resolve() == base, base)
            for d, dirs, files in os.walk(base, onerror=_fail, followlinks=False):
                dirs[:] = [x for x in dirs if x.casefold() not in SKIP]
                for sub in dirs:
                    _local(Path(d) / sub, folder=True)
                for file in files:
                    path = Path(d) / file
                    if phase == "07" or needed06(path.relative_to(lab).as_posix()):
                        yield path
    directory = LAB / screen
    _local(directory, folder=True)
    yield directory / "result.json"
    shots = list(directory.glob("*.png"))
    require(shots, "no viewer screenshots")
    yield from shots


def complete(names, screen):
    required = COMMON | {BASE + phase + "/" + rel for phase in FIXED for rel in FIXED[phase]}
    required.update(BASE + "06/" + rel for rel in (
        "batch/frozen.json", "batch/frozen.sha256", "batch/records.json",
        "primary/summary.json", "primary/time.json", "tables/primary/counts.json"))
    required.update(BASE + "07/" + rel for rel in (
        "prior/responses.csv", "prior/audit.json", screen + "/result.json"))
    require(required <= names, f"missing evidence: {sorted(required - names)}")
    require(any(k.startswith(BASE + "07/" + screen + "/") and k.endswith(".png") for k in names),
            "missing screenshots")
    for phase, groups in TREES.items():
        for group in groups:
            prefix = BASE + phase + "/" + group + "/"
            require(any(k.startswith(prefix) for k in names), f"empty evidence directory: {prefix}")
    require(len({k.casefold() for k in names}) == len(names), "ambiguous Windows names")


def _inventory(screen):
    """Check the entire input set before creating any ZIP file."""
    found = {}
    seen_parents = set()
    for path in paths(screen):
        name = path.relative_to(ROOT).as_posix()
        require(allowed(name, screen), f"outside evidence scope: {name}")
        if path.parent not in seen_parents:
            require(path.parent.resolve() == path.parent, path.parent)
            seen_parents.add(path.parent)
        _local(path)
        found[name] = path
    complete(found.keys(), screen)
    return found


def _read_digest(src, dst=None):
    h = sha256()
    while chunk := src.read(CHUNK):
        if dst is not None:
            dst.write(chunk)
        h.update(chunk)
    return h.hexdigest()


def verify(file):
    """Reading through EOF performs the ZIP CRC check in addition to SHA-256."""
    with ZipFile(file, "r") as z:
        names = z.namelist()
        require(len(names) == len({k.casefold() for k in names}), "duplicate archive paths")
        index = json.loads(z.read("SHA256.json"))
        check_screen(index["screen"])
        require(index["report"] == REPORT and index["viewer"] == VIEW, "study identifier")
        expected = index["files"]
        require(set(names) == set(expected) | {"SHA256.json"} and "SHA256.json" not in expected,
                "member list differs from manifest")
        complete(expected.keys(), index["screen"])
        for name, h in expected.items():
            require(allowed(name, index["screen"]), f"unexpected member: {name}")
            with z.open(name) as member:
                require(_read_digest(member) == h, name)
    with file.open("rb") as stream:
        signature = _read_digest(stream)
    print(len(names), "entries verified", file.stat().st_size, "bytes", signature, flush=True)
    return signature


def archive(screen):
    members = _inventory(screen)
    target = LAB / "output/NeuroBuild_foundation07.zip"
    target.parent.mkdir(exist_ok=True)
    require(target.parent.resolve() == target.parent, target.parent)
    side = target.with_suffix(".zip.sha256")
    require(not side.exists(), side)
    index = dict(source=git("rev-parse", "HEAD").strip(), report=REPORT, viewer=VIEW,
                 screen=screen, files={})
    print("archiving", len(members), "files", flush=True)
    with ZipFile(target, "x", compression=ZIP_DEFLATED, compresslevel=4, allowZip64=True) as z:
        for name in sorted(members):
            path = members[name]
            _local(path)
            with path.open("rb") as src, z.open(name, "w", force_zip64=path.stat().st_size >= 1<<30) as out:
                index["files"][name] = _read_digest(src, out)
        z.writestr("SHA256.json", json.dumps(index, indent=2).encode())
    h = verify(target)
    with side.open("x", encoding="ascii") as f:
        f.write(h + "  " + target.name + "\n")
    print(target, flush=True)


if __name__ == "__main__":
    if len(sys.argv) == 2:
        archive(sys.argv[1])
    elif len(sys.argv) == 3 and sys.argv[1] == "check":
        print(len(_inventory(sys.argv[2])), "files ready")
    elif len(sys.argv) == 3 and sys.argv[1] == "verify":
        path = Path(sys.argv[2])
        expected = path.with_suffix(".zip.sha256").read_text("ascii").split()
        require(expected == [verify(path), path.name], "external SHA-256 mismatch")
    else:
        raise SystemExit("evidence.py [check] viewer-check-<id> | evidence.py verify <archive.zip>")
