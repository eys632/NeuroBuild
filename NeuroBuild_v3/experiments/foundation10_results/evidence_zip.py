"""Create and re-read the private evidence archive for the stopped pilot. No extraction."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import stat
import sys
import zipfile

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from pilot_stop import checked_tables, csv_bytes, require, sha, source, st

NAME = "study10-pilot-stop.zip"
SKIP = {"home", "cache", "empty", "tmp", "__pycache__"}
EXT = {".json", ".jsonl", ".sha256", ".log", ".py", ".brep", ".csv", ".html", ".md", ".png"}


def digest(path):
    with path.open("rb") as stream:
        h = hashlib.sha256()
        for block in iter(lambda: stream.read(1 << 20), b""):
            h.update(block)
        return h.hexdigest()


def eligible(name):
    return (all(re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9._-]*", part) and part not in SKIP
                for part in name.split("/")) and Path(name).suffix in EXT)


def walk(folder):
    require(folder.resolve(strict=True) == folder, "linked inputs")
    for child in sorted(folder.iterdir()):
        if child.name in SKIP:
            continue
        require(not child.is_symlink(), "linked evidence")
        if child.is_dir():
            yield from walk(child)
        else:
            yield child


def selected(run, out):
    # Explicit scope. Do not traverse tool installations, service homes, old archives,
    # build environments, browser profiles, other studies or arbitrary run files.
    for rel in ("prepared.json", "mocks.json", "phase1/provisional.json",
                "operations/pre-dispatch-evidence.json", "operations/start-01.log",
                "operations/visual/viewer10_controls.html"):
        yield run / rel
    for rel in ("phase1/requirements", "phase2", "recovery-v1"):
        yield from walk(run / rel)
    for rel in ("timing.json", "pre.json", "post-original.json", "preflight.json", "postflight.json", "resume.log",
                "inspect-stop.log", "inspect-ledger.log", "tests.log", "tests-final.log", "controls/browser_controls.py",
                "controls/calibration_only.html", "product/source.json", "product/dist.sha256",
                "product/status.log", "product/build.log"):
        yield out / rel
    for rel in ("calibration", "tables", "device"):
        yield from walk(out / rel)
    browser, = (out / "controls/browser").glob("viewer-*/report.json")
    yield browser
    yield from sorted(browser.parent.glob("*.png"))
    suite, = (out / "product/regression").iterdir()
    for mode in ("native", "compat"):
        for name in ("result.json", "manifest.json", "unittest.log"):
            yield suite / mode / name


def contents(out):
    run = out.parent
    require(run.parent == st.LAB and re.fullmatch(r"analysis-[0-9]{8}-[0-9]{6}", out.name)
            and out.resolve(strict=True) == out, "private analysis folder required")
    report, tables = checked_tables(run)
    for name, rows in tables.items():
        require(source(out / "tables" / (name + ".csv")) == csv_bytes(rows), "changed table")
    require(json.loads(source(out / "tables/audit.json")) == report, "changed analysis")
    files = {p.relative_to(run).as_posix(): p for p in selected(run, out)}
    for name in ("foundation10_host/session_host.py", "foundation10_report/calibration10.py"):
        files["local-code/" + name] = HERE.parent / name
    files["analysis-code/README.md"] = HERE / "README.md"
    files["report.md"] = st.ROOT / "docs/foundations/10_pilot_stop.md"
    for p in sorted(HERE.glob("*.py")):
        files["analysis-code/" + p.name] = p
    for path in (out / "device/devices.json", out / "tables/assignments.csv",
                 out / "calibration/calibration.json"):
        require(path in files.values(), "missing export")
    return files


def payload(path):
    mode = path.lstat()
    require(stat.S_ISREG(mode.st_mode) and mode.st_uid == os.getuid() and mode.st_nlink == 1
            and mode.st_size <= 64 << 20 and path.resolve(strict=True) == path, "unsafe input")
    raw = path.read_bytes()
    after = path.lstat()
    require(os.path.samestat(mode, after) and mode.st_ctime_ns == after.st_ctime_ns
            and mode.st_size == len(raw), "changed input")
    return raw


def create(path, files):
    with zipfile.ZipFile(path, "x", zipfile.ZIP_DEFLATED, compresslevel=3) as archive:
        entries = []
        for name, p in sorted(files.items()):
            require(eligible(name), "wrong archive scope")
            data = payload(p)
            archive.writestr(name, data)
            entries.append(sha(data) + "  " + name + "\n")
        archive.writestr("SHA256SUMS", "".join(entries))


def verify(path, files):
    with zipfile.ZipFile(path) as archive:
        names = archive.namelist()
        require(len(names) == len(files) + 1 and set(names) == set(files) | {"SHA256SUMS"},
                "unexpected member list")
        require(archive.getinfo("SHA256SUMS").file_size <= 8 << 20, "oversized index")
        lines = archive.read("SHA256SUMS").decode().splitlines()
        require(len(lines) == len(files), "incomplete index")
        for name, line in zip(sorted(files), lines, strict=True):
            require(eligible(name) and archive.getinfo(name).file_size <= 64 << 20, "unsafe member")
            raw = archive.read(name)  # also checks each member's CRC
            require(line == sha(raw) + "  " + name and raw == payload(files[name]), "member mismatch")
    return len(files)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--analysis", type=Path, required=True)
    parser.add_argument("--create", action="store_true")
    args = parser.parse_args()
    os.umask(0o077)
    out = args.analysis.absolute()
    path, sidecar = out / NAME, out / (NAME + ".sha256")
    st.validate_run(out.parent)
    with st.exclusive(out.parent):
        files = contents(out)
        if args.create:
            require(not sidecar.exists() and not sidecar.is_symlink(), "checksum already present")
            create(path, files)
        require(path.resolve(strict=True) == path and path.is_file(), "untrusted archive")
        count = verify(path, files)
        line = digest(path) + "  " + path.name + "\n"
        if args.create:
            with sidecar.open("x") as file:
                file.write(line)
        require(payload(sidecar) == line.encode(), "ZIP fingerprint mismatch")
        print(count, line.strip())


if __name__ == "__main__":
    main()
