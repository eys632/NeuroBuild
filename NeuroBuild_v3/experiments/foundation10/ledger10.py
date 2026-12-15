"""Offline reservation model for synthetic keys and SHA-256 strings only.

Each reservation is durably spent before returning. Only its original open
session can add a receipt. A torn write or inconsistent mirror stops resumption.
The local digest chain detects corruption, not a coordinated replacement of both
files. Supply an independently retained head to detect such a rollback.
"""
import fcntl
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import stat


TMP_ROOT = Path(__file__).resolve().parents[2] / "runtime/foundations/10"
FILES = ("events", "chain")
HEX = re.compile(r"[a-f0-9]{64}")
KEY = re.compile(r"[A-Za-z0-9][A-Za-z0-9:_.-]{0,79}")


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def digest(value):
    require(type(value) is str and HEX.fullmatch(value), "expected SHA-256")
    return value


def line(obj):
    return (json.dumps(obj, separators=(",", ":"), allow_nan=False) + "\n").encode()


class Ledger:
    """One exclusive session on a dedicated temporary directory. No transport hooks."""

    def __init__(self, folder, freeze_sha, ordered_pairs, *, create=False, expected_head=None):
        self.folder = Path(folder).absolute()
        self.plan = tuple((k, digest(h)) for k, h in ordered_pairs)
        keys = [k for k, _ in self.plan]
        require(keys and all(type(k) is str and KEY.fullmatch(k) for k in keys), "invalid key")
        require(len(set(keys)) == len(set(h for _, h in self.plan)) == len(keys), "duplicate key or request")
        self.header = line(["offline-v1", digest(freeze_sha), self.plan])
        self.create = create
        self.expected = None if expected_head is None else digest(expected_head)
        require(type(create) is bool and not (create and self.expected), "invalid opening mode")
        self.fd = None
        self._spent, self._active = {}, None

    def __enter__(self):
        path = self.folder
        require(self.fd is None and path.parent.name == "tmp" and path.parent.parent.parent == TMP_ROOT
                and path.resolve(strict=True) == path, "outside private scratch directory")
        self.fd = os.open(path, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
        self.owner = os.getpid()
        try:
            fcntl.flock(self.fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            self._spent, self._active = {}, None
            self._raw, self._chain = b"", b""
            self._fault = False
            if self.create:
                require(not os.listdir(self.fd), "directory already used")
                self._append(self.header, create=True)
            else:
                raw, chain = self._read()
                require(raw.startswith(self.header), "frozen plan mismatch")
                self._extend(self.header)
                for data in raw[len(self.header):].splitlines(keepends=True):
                    event, key, fingerprint = json.loads(data)
                    require(data == line([event, key, fingerprint]), "noncanonical event")
                    self._transition(event, key, fingerprint)
                    self._extend(data)
                require(chain == self._chain, "digest chain mismatch")
                require(self.expected is None or self.head == self.expected, "external head mismatch")
                self._active = None
            return self
        except BaseException:
            self.__exit__()
            raise

    def __exit__(self, *exc):
        os.close(self.fd)
        self.fd = None

    def _file(self, name, flags):
        fd = os.open(name, flags | os.O_NOFOLLOW | os.O_NONBLOCK, 0o600, dir_fd=self.fd)
        st = os.fstat(fd)
        if not (stat.S_ISREG(st.st_mode) and st.st_nlink == 1 and st.st_uid == os.getuid()):
            os.close(fd)
            raise ValueError("unsafe record")
        return fd

    def _read(self):
        require(set(os.listdir(self.fd)) == set(FILES), "missing or extra file")
        parts = []
        limit = len(self.header) + (2 * len(self.plan) + 1) * 256
        for name in FILES:
            with os.fdopen(self._file(name, os.O_RDONLY), "rb") as src:
                data = src.read(limit + 1)
                require(len(data) <= limit, "oversized journal")
                parts.append(data)
        return tuple(parts)

    def _extend(self, data):
        self._raw += data
        self._chain += sha256(self._chain[-65:] + data).hexdigest().encode() + b"\n"

    def _append(self, data, *, create=False):
        self._extend(data)
        flags = os.O_WRONLY | os.O_APPEND | (os.O_CREAT | os.O_EXCL if create else 0)
        for name, part in zip(FILES, (data, self._chain[-65:]), strict=True):
            with os.fdopen(self._file(name, flags), "ab") as dst:
                dst.write(part)
                dst.flush()
                os.fsync(dst.fileno())
        if create:
            os.fsync(self.fd)

    def _transition(self, event, key, fingerprint):
        require(type(key) is str, "invalid key")
        digest(fingerprint)
        if event == "reserve":
            i = len(self._spent)
            require(i < len(self.plan) and self.plan[i] == (key, fingerprint), "wrong slot or spent")
            self._active = key
            self._spent[key] = "uncertain"
        else:
            require(event == "receipt" and self._active == key, "no live reservation")
            self._active = None
            self._spent[key] = "received"

    def _record(self, event, key, fingerprint):
        require(self.fd is not None and self.owner == os.getpid(), "closed or foreign session")
        require(not self._fault and self._read() == (self._raw, self._chain), "journal failure or change")
        self._transition(event, key, fingerprint)
        self._fault = True
        self._append(line([event, key, fingerprint]))
        self._fault = False

    def reserve(self, key, request_sha):
        require(self.fd is not None and self._active is None, "another reservation open")
        self._record("reserve", key, request_sha)

    def finish(self, key, receipt_sha):
        self._record("receipt", key, receipt_sha)

    @property
    def states(self):
        require(self.fd is not None and not self._fault, "no verified session")
        return {k: self._spent.get(k, "pending") for k, _ in self.plan}

    @property
    def head(self):
        require(self.fd is not None and not self._fault, "no verified session")
        return self._chain[-65:-1].decode()
