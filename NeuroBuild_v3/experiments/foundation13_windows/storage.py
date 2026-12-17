"""Windows-only private study directory, exclusive creation and nonblocking OS locks."""
from contextlib import contextmanager
from hashlib import sha256
import json
import os
from pathlib import Path
import stat
import sys
import msvcrt

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
LAB = ROOT / "runtime/foundations/13_windows"
STUDY = "foundation13-windows-independent-v1"
BASE = "b38a13aa1a75f08b14417a3361c6a11423e53072"
MODEL = "qwen3.5:27b"
PIN = "64ae5b1d651fb2709d5928ccb8dcfb4bb2cc9c2c8001ac34497e36a6cf905b59"


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def digest(data):
    return sha256(data).hexdigest()


def encode(value):
    return (json.dumps(value, ensure_ascii=False, allow_nan=False, sort_keys=True,
                       separators=(",", ":")) + "\n").encode()


def decode(raw):
    def unique(items):
        result = dict(items)
        require(len(items) == len(result), "duplicate field")
        return result

    def invalid(value):
        raise ValueError("non-finite number")

    data = json.loads(raw.decode("utf-8"), object_pairs_hook=unique, parse_constant=invalid)
    encode(data)  # also reject overflows and unpaired Unicode
    return data


def safe(path, *, inside=True):
    path = Path(path)
    require(path.is_absolute() and ".." not in path.parts and
            (not inside or path.is_relative_to(LAB)), "path outside the study")
    require(path.resolve() == path and ":" not in str(path)[2:], "redirected path")
    for item in (path, *path.parents):
        if item.exists() or item.is_symlink():
            st = item.lstat()
            require(not (st.st_file_attributes & stat.FILE_ATTRIBUTE_REPARSE_POINT), "reparse point")
            if not stat.S_ISDIR(st.st_mode):
                require(stat.S_ISREG(st.st_mode) and st.st_nlink == 1, "unexpected file link")
    return path


def folder(path, *, new=False):
    safe(path).mkdir(parents=True, exist_ok=not new)
    return safe(path)


def save(path, data):
    with safe(path).open("xb") as stream:
        stream.write(data)
        stream.flush()
        os.fsync(stream.fileno())
    return digest(data)


def read(path):
    return safe(path).read_bytes()


@contextmanager
def lock(path):
    with safe(path).open("a+b") as file:
        file.seek(0)
        msvcrt.locking(file.fileno(), msvcrt.LK_NBLCK, 1)
        try:
            yield
        finally:
            file.seek(0)
            msvcrt.locking(file.fileno(), msvcrt.LK_UNLCK, 1)


def workspace():
    require(Path(sys.prefix) == ROOT / ".venv" and sys.version_info[:3] == (3, 11, 9)
            and sys.flags.isolated and sys.dont_write_bytecode and not sys.flags.optimize,
            "use the project Python 3.11.9 with -I -B")
    folder(LAB)
    for name, part in (("TMP", "tmp"), ("TEMP", "tmp"), ("XDG_CACHE_HOME", "cache"),
                       ("CUDA_CACHE_PATH", "cache/cuda"), ("PYTHONPYCACHEPREFIX", "cache/py")):
        os.environ[name] = str(folder(LAB / part))
    folder(LAB / "logs")
