"""Private Study 9 archive. Offline, single-threaded, no extraction or replacement.

Run plan before create. The command accepts only the frozen run's short label.
Paths inside the ZIP are relative to the source root. SHA256SUMS covers each
payload file. The detached checksum also covers the manifest and ZIP framing.
This is a local, file-permission-protected copy. It is not encrypted or signed.
"""
from __future__ import annotations

from collections import Counter
from contextlib import contextmanager
from hashlib import sha256
import fcntl
import json
import os
from pathlib import Path, PurePosixPath
import re
import stat
import sys
import uuid
from zipfile import ZIP_DEFLATED, ZipFile

ROOT = Path(__file__).absolute().parents[2]
SRC = "experiments/foundation09"
LAB = "runtime/foundations/09"
OUT = LAB + "/archives"
REPORT = "docs/foundations/09_autonomous_decomposition.md"
MANIFEST = "SHA256SUMS"
# Keep legacy inputs explicit. A compromised or stale freeze must not choose
# which local files the archive reads.
LEGACY = {
    3: "engine",
    4: "worker observe language spec tasks criteria bench",
    5: "designs checks",
    6: "transport interface cases standards targets",
    7: "trials pairs7 oracle7 sensor",
    8: "pairs8 shapes equations sampling disclosure8 oracle8 reader8",
}
FROZEN = {f"experiments/foundation{n:02}/{name}.py"
          for n, names in LEGACY.items() for name in names.split()}
FROZEN.add("experiments/foundation08/shapes.md")
FROZEN.update(SRC + "/" + name for name in """
    protocol.md contract09.py compat09.py audit08.py plan09.py tasks09.py aids09.py
    oracle09.py reader9.py collector09.py linux09.py worker09.py live09.py grader09.py
    calibrate09.py seal09.py session09.py summary09.py contrast09.py
""".split())
DIRECT = {"AGENTS.md", REPORT}
LAB_FILES = {"device.json", "device.sha256", "HANDOFF.md"}
EXT = {
    "source": {"py", "md", "html", "css", "mjs", "js"},
    "freeze": {"json", "sha256"},
    "runs": {"json", "jsonl", "py", "log", "receipt", "brep", "csv", "md", "sha256"},
    "pilot": {"json", "jsonl", "log", "txt", "sha256"},
    "ops": {"md", "py", "json", "jsonl", "log"},
    "calibration": {"json", "jsonl", "py", "log", "brep", "csv", "sha256"},
    "preflight-vocab": {"json", "jsonl", "txt", "md", "csv", "log", "sha256"},
    "audit08": {"json", "csv", "sha256", "brep", "log", "py"},
    "review": {"csv", "json", "html", "png", "log", "md", "txt", "sha256"},
}
CAD_SOURCES = {"worker.py", "engine.py", "language.py", "observe.py"}
SAVED_SOURCES = {
    "audit08": CAD_SOURCES,
    "runs": CAD_SOURCES,
    "calibration": CAD_SOURCES | {"original-reader9.py", "original-calibrate09.py"},
}
SKIP_DIR = {"private", "tmp", "temp", "tools", "archives", "models", "blobs", "db",
            "downloads", "node_modules", "service-home", "local storage", "indexeddb",
            "user data", "site-packages", "venv", "browser", "secrets", "keys"}
SKIP_EXT = set("""
    zip rar tar tgz gz xz zst bz2 7z whl appimage bin so exe dll dylib deb safetensors
    gguf pt pth onnx sqlite sqlite3 db db3 sqlite-wal sqlite-shm db-wal db-shm pem
    pfx p12 pub key crt cer der env pyc pyo bak tmp
""".split())
FORBIDDEN = re.compile(
    r"paper_neurobuild|nb_thesis_pilot|backup|백업|cache|profile|"
    r"(?:^|[-_. ])(?:secret[s]?|credentials?|cookies?|auth|id_rsa|id_ed25519|token|"
    r"password|api[-_]?key|private[-_]?key|ssh|database|model[s]?|gguf|safetensors)(?:$|[-_. ])",
    re.I)
KEY_BYTES = re.compile(
    rb"-----BEGIN [A-Z0-9 ]{0,24}PRIVATE KEY-----|"
    rb"(?<![a-zA-Z0-9])(?:gh[pousr]_|github_pat_|sk-(?:proj-)?)[a-zA-Z0-9_-]{24,}|"
    rb"(?i:authorization[ \t]*:[ \t]*bearer[ \t]+[a-z0-9._-]{12,})")
OPS_EMAIL = re.compile(rb"(?i)\b[a-z0-9._%+-]{1,64}@[a-z0-9.-]+\.[a-z]{2,}\b")
DIR = os.O_DIRECTORY | os.O_NOFOLLOW | os.O_RDONLY | os.O_CLOEXEC
FILE = os.O_NONBLOCK | os.O_NOFOLLOW | os.O_RDONLY | os.O_CLOEXEC
CHUNK = 1 << 20


def check(condition, message):
    if not condition:
        raise ValueError("archive: " + message)


def _label(rid):
    check(isinstance(rid, str) and re.fullmatch("[a-zA-Z0-9-]{1,64}", rid), "invalid run label")
    return rid


def _parts(name):
    check(isinstance(name, str) and 0 < len(name.encode()) <= 4096
          and name.isprintable() and not any(s in name for s in ("\\", ":", "\x00")), "unsafe member")
    parts = name.split("/")
    check(all(part not in ("", ".", "..") and part == part.strip() and not part.endswith(".")
              and not re.fullmatch(r"(?i:con|prn|aux|nul|com[1-9]|lpt[1-9])(?:\..*)?", part)
              for part in parts), "unsafe component")
    return parts


def _log(filename):
    return (not _skip(filename) and
            re.fullmatch(r"(?:suite|calibration-)[a-zA-Z0-9_.-]*\.log", filename) is not None)


def _skip(name, directory=False):
    lower = name.lower()
    return (lower.startswith(".") or FORBIDDEN.search(lower) is not None or
            (lower in SKIP_DIR if directory else bool(set(lower.split(".")[1:]) & SKIP_EXT)))


def _area(name, rid):
    """Reapply the same scope on creation and when verifying a detached archive."""
    parts = _parts(name)
    if name in DIRECT or name in FROZEN:
        return "source"
    if name.startswith(SRC + "/") and len(parts) == 3:
        area, tail = "source", parts[2:]
    elif name.startswith(LAB + "/"):
        if len(parts) == 4 and (parts[3] in LAB_FILES or _log(parts[3])):
            return "logs" if _log(parts[3]) else "metadata"
        check(len(parts) >= 5 and parts[3] in EXT and parts[3] != "source", "unexpected subtree")
        area, tail = parts[3], parts[4:]
        if area == "runs":
            check(len(tail) >= 2 and tail[0] == rid, "wrong run")
            tail = tail[1:]
        check(area != "ops" or tail[0] != "screen", "screen socket directory")
    else:
        raise ValueError("archive: outside the evidence selection")
    for p in tail[:-1]:
        check(not _skip(p, True), "forbidden subtree")
    filename = tail[-1]
    if (area == "runs" and len(tail) == 2 and tail[0] == "collector"
            and re.fullmatch(r"\.partial-[a-f0-9]{32}", filename)):
        return area
    check(not _skip(filename), "forbidden file")
    ext = PurePosixPath(filename).suffix[1:].lower()
    if ext not in EXT[area] or (area in SAVED_SOURCES and ext == "py" and filename not in SAVED_SOURCES[area]):
        return None
    return area


@contextmanager
def _directory(name=None, *, create=False):
    check(ROOT.is_absolute() and ROOT.resolve(strict=True) == ROOT, "linked source root")
    fd = os.open(ROOT, DIR)
    try:
        base = os.fstat(fd)
        check(base.st_uid == os.geteuid(), "wrong source owner")
        for item in (_parts(name) if name else []):
            if create and name == OUT and item == "archives":
                try:
                    os.mkdir(item, mode=0o700, dir_fd=fd)
                except FileExistsError:
                    pass
            child = os.open(item, DIR, dir_fd=fd)
            os.close(fd)
            fd = child
            st = os.fstat(fd)
            check(st.st_uid == base.st_uid and st.st_dev == base.st_dev, "foreign subtree")
        if name == OUT:
            check(os.fstat(fd).st_mode & 0o077 == 0, "archive directory must be private")
        yield fd
    finally:
        os.close(fd)


def _stamp(st, parent):
    check(stat.S_ISREG(st.st_mode) and st.st_nlink == 1 and st.st_uid == os.geteuid()
          and st.st_dev == os.fstat(parent).st_dev, "not a local single-link regular file")
    return st.st_dev, st.st_ino, st.st_size, st.st_mtime_ns, st.st_ctime_ns


@contextmanager
def _open(parent, leaf, stamp=None):
    check(len(_parts(leaf)) == 1, "not a leaf")
    with os.fdopen(os.open(leaf, FILE, dir_fd=parent), "rb") as inp:
        actual = _stamp(os.fstat(inp.fileno()), parent)
        check(stamp is None or actual == stamp, "input replaced before read")
        yield inp
        check(actual == _stamp(os.fstat(inp.fileno()), parent), "input changed during read")


def _small(name, stamp, limit=16 << 20):
    parent, leaf = name.rsplit("/", 1)
    with _directory(parent) as folder, _open(folder, leaf, stamp) as src:
        check(stamp[2] <= limit, "oversized metadata")
        return src.read(limit + 1)


def _required(rid):
    run = f"{LAB}/runs/{rid}"
    names = DIRECT | FROZEN | {SRC + "/README.md"} | {LAB + "/" + p for p in LAB_FILES}
    names.update(LAB + "/" + p for p in ("freeze/prepared.json", "freeze/prepared.sha256",
                 "preflight-vocab/lexical.json", "audit08/verified.json", "review/index.html"))
    names.update(run + "/" + p for p in ("primary/summary.json", "replay/summary.json",
                 "primary/usage.json", "replay/usage.json", "collector/checkpoint.json"))
    return names


def _freeze(rid, files):
    path = LAB + "/freeze/prepared.json"
    sig = LAB + "/freeze/prepared.sha256"
    body = _small(path, files[path])
    check(sha256(body).hexdigest() == _small(sig, files[sig], 256).decode().strip(), "freeze digest")
    frozen = json.loads(body)
    check(frozen["id"] == rid and set(frozen["source"]) == FROZEN and len(FROZEN) == 46,
          "unexpected frozen run or source inventory")
    for name, expected in frozen["source"].items():
        check(sha256(_small(name, files[name])).hexdigest() == expected, "frozen source drift " + name)
    return frozen["source"]


def inventory(rid):
    """Only specifically selected subtrees are traversed. No descent into denied directories."""
    _label(rid)
    files, areas, excluded, unknown = {}, Counter(), Counter(), Counter()

    def add(parent, leaf, name, st):
        area = _area(name, rid)
        if not area:
            suffix = PurePosixPath(leaf).suffix[:32] or "(none)"
            unknown[(name.split("/")[3] if name.startswith(LAB + "/") else "source") + "/" + suffix] += 1
            return
        check(name not in files, "duplicate selection")
        files[name] = _stamp(st, parent)
        areas[area] += 1

    def scan(dirfd, prefix):
        for leaf in sorted(os.listdir(dirfd)):
            path = prefix + "/" + leaf
            _parts(path)
            st = os.stat(leaf, dir_fd=dirfd, follow_symlinks=False)
            check(not stat.S_ISLNK(st.st_mode), "symbolic link in selected tree")
            is_dir = stat.S_ISDIR(st.st_mode)
            partial = prefix == f"{LAB}/runs/{rid}/collector" and re.fullmatch(r"\.partial-[0-9a-f]{32}", leaf)
            if path == LAB + "/ops/screen" or (_skip(leaf, is_dir) and not partial):
                excluded["directories" if is_dir else "files"] += 1
                continue
            if is_dir:
                if prefix == SRC:
                    unknown["source/subdirectory"] += 1
                    continue
                child = os.open(leaf, DIR, dir_fd=dirfd)
                try:
                    check(st.st_uid == os.geteuid() and st.st_dev == os.fstat(dirfd).st_dev and
                          os.path.samestat(st, os.fstat(child)), "directory replaced or foreign")
                    scan(child, path)
                finally:
                    os.close(child)
            else:
                add(dirfd, leaf, path, st)

    folders = [SRC] + [LAB + "/" + name for name in EXT if name not in ("source", "runs")]
    folders.append(f"{LAB}/runs/{rid}")
    for prefix in folders:
        with _directory(prefix) as fd:
            scan(fd, prefix)
    for name in sorted(DIRECT | {f for f in FROZEN if not f.startswith(SRC + "/")}):
        parent, _, leaf = name.rpartition("/")
        with _directory(parent) as fd:
            add(fd, leaf, name, os.stat(leaf, dir_fd=fd, follow_symlinks=False))
    with _directory(LAB) as fd:
        for leaf in sorted(os.listdir(fd)):
            if leaf in LAB_FILES or _log(leaf):
                add(fd, leaf, LAB + "/" + leaf, os.stat(leaf, dir_fd=fd, follow_symlinks=False))
    missing = sorted(_required(rid) - files.keys())
    missing.extend("empty/" + name for name in EXT if not areas[name])
    report = dict(files=len(files), bytes=sum(s[2] for s in files.values()), areas=dict(areas),
                  excluded=dict(excluded), unknown=dict(unknown), missing=missing, frozen=0)
    if not missing:
        report["frozen"] = len(_freeze(rid, files))
    return files, report


def _stream(src, *, member=None, out=None):
    """Hash exactly the bytes copied. Do not treat a file suffix as proof of content."""
    h, size, carry = sha256(), 0, b""
    png = member and member.lower().endswith(".png")
    while block := src.read(CHUNK):
        if member is not None:
            if not size:
                if png:
                    check(block.startswith(b"\x89PNG\r\n\x1a\n"), "invalid image")
                else:
                    check(not block.startswith((b"GGUF", b"SQLite format 3", b"PK\x03\x04",
                                                b"PK\x05\x06", b"\x7fELF")), "disallowed binary")
            if not png:
                check(b"\x00" not in block, "binary inside a text class")
                sample = carry + block
                check(not KEY_BYTES.search(sample), "potential credential in " + member)
                if member.startswith(LAB + "/ops/"):
                    check(not OPS_EMAIL.search(sample), "potential personal address in " + member)
                carry = sample[-256:]
        if out is not None:
            out.write(block)
        h.update(block)
        size += len(block)
    check(not png or size, "empty image")
    return h.hexdigest(), size


def _write(out, files):
    from itertools import groupby
    manifest = bytearray()
    # stdlib zipfile uses one thread and an independent deflater for each entry.
    with ZipFile(out, "w", compression=ZIP_DEFLATED, compresslevel=1, allowZip64=True) as archive:
        for directory, paths in groupby(sorted(files), key=lambda p: p.rpartition("/")[0]):
            with _directory(directory) as folder:
                for path in paths:
                    stamp = files[path]
                    with _open(folder, path.rsplit("/", 1)[-1], stamp) as src:
                        with archive.open(path, "w", force_zip64=stamp[2] >= (1 << 30)) as member:
                            sha, size = _stream(src, member=path, out=member)
                    check(size == stamp[2], "incomplete source")
                    manifest.extend((sha + "  " + path + "\n").encode())
        archive.writestr(MANIFEST, bytes(manifest))
    out.flush()
    os.fsync(out.fileno())
    return sha256(manifest).hexdigest()


def _verify_members(stream, rid, *, expected_manifest=None):
    """Stream stored members without unpacking. Reject extras and duplicate names."""
    _label(rid)
    stream.seek(0)
    with ZipFile(stream, "r") as archive:
        entries = archive.infolist()
        check(len(entries) > 1 and entries[-1].filename == MANIFEST, "missing manifest")
        names, total = [], 0
        for entry in entries:
            check(entry.orig_filename == entry.filename and not entry.is_dir()
                  and stat.S_IFMT(entry.external_attr >> 16) in (0, stat.S_IFREG)
                  and not (entry.flag_bits & 1) and entry.compress_type == ZIP_DEFLATED,
                  "invalid ZIP entry")
            if entry is not entries[-1]:
                check(_area(entry.filename, rid) is not None, "unrecognized archive entry")
                names.append(entry.filename)
        check(names == sorted(set(names)) and _required(rid) <= set(names), "duplicate or missing payload")
        manifest = sha256()
        with archive.open(entries[-1]) as listing:
            for entry in entries[:-1]:
                line = listing.readline(8192)
                manifest.update(line)
                with archive.open(entry) as src:
                    sha, size = _stream(src, member=entry.filename)
                check(line == (sha + "  " + entry.filename + "\n").encode()
                      and size == entry.file_size, "payload digest " + entry.filename)
                total += size
            check(not listing.read(1), "extra manifest records")
        if expected_manifest is not None:
            check(manifest.hexdigest() == expected_manifest, "manifest changed")
        return dict(files=len(names), bytes=total, manifest=manifest.hexdigest())


def _line(sha, name):
    return (sha + "  " + name + "\n").encode("ascii")


def _verify_pair(fd, rid):
    name = _label(rid) + ".zip"
    with _open(fd, name + ".sha256") as checksum, _open(fd, name) as archive:
        sha, size = _stream(archive)
        check(checksum.read(1024) == _line(sha, name), "detached checksum mismatch")
        result = _verify_members(archive, rid)
    return dict(result, archive=OUT + "/" + name, sha256=sha, archive_bytes=size)


def verify(rid):
    _label(rid)
    with _directory(OUT) as fd:
        return _verify_pair(fd, rid)


@contextmanager
def _stage(fd, leaf):
    # The random temporary name is private to this process. O_EXCL and link()
    # never replace an earlier file, including an incomplete evidence pair.
    path = "." + uuid.uuid4().hex + "." + leaf
    handle = os.open(path, os.O_RDWR | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600, dir_fd=fd)
    try:
        with os.fdopen(handle, "w+b") as stream:
            yield path, stream
    finally:
        os.unlink(path, dir_fd=fd)


def create(rid):
    name = _label(rid) + ".zip"
    with _directory(OUT, create=True) as fd:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        check(not {name, name + ".sha256"}.intersection(os.listdir(fd)), "destination already exists")
        files, report = inventory(rid)
        check(not report["unknown"] and not report["missing"], "incomplete selection, run plan")
        with _stage(fd, name) as (temp, out), _stage(fd, name + ".sha256") as (side, checksum):
            manifest = _write(out, files)
            result = _verify_members(out, rid, expected_manifest=manifest)
            out.seek(0)
            sha, size = _stream(out)
            checksum.write(_line(sha, name))
            checksum.flush()
            os.fsync(checksum.fileno())
            # Detect additions, substitutions or late log writes during export.
            check(inventory(rid) == (files, report), "selection changed during export")
            os.link(temp, name, src_dir_fd=fd, dst_dir_fd=fd, follow_symlinks=False)
            os.link(side, name + ".sha256", src_dir_fd=fd, dst_dir_fd=fd, follow_symlinks=False)
        os.fsync(fd)
        # Rehash the published file. Its payload was already streamed from the
        # same inode and compared to the original member-by-member manifest.
        with _open(fd, name) as stream, _open(fd, name + ".sha256") as checksum:
            check(_stream(stream) == (sha, size) and checksum.read(1024) == _line(sha, name),
                  "publication mismatch")
        return dict(result, archive=OUT + "/" + name, sha256=sha, archive_bytes=size)


def main(argv):
    if len(argv) != 2 or argv[0] not in ("plan", "create", "verify"):
        raise SystemExit("archive09.py plan|create|verify RUN_ID")
    mode, rid = argv
    if mode == "plan":
        _, result = inventory(rid)
    else:
        result = (create if mode == "create" else verify)(rid)
    print(json.dumps(result, ensure_ascii=False, sort_keys=True))
    return int(bool(result.get("unknown") or result.get("missing")))


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
