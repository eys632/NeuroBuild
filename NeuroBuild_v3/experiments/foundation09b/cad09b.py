"""Confined Study 9b adapter. No model transport and no CAD calls on import."""

import builtins
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
import fcntl
from importlib.machinery import SourceFileLoader
import os
from pathlib import Path
import sys
import time
from types import FunctionType, ModuleType, SimpleNamespace


HERE = Path(__file__).resolve().parent
SOURCE = HERE.parent / "foundation09"
ROOT = HERE.parents[1] / "runtime/foundations/09b/s09b-20261215-p01/phase2"


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


class _Source(SourceFileLoader):
    def get_code(self, fullname):
        return self.source_to_code(self.get_data(self.path), self.path)


@contextmanager
def _slot(linux, old):
    """flock uses the exact original inodes. Never create or write an 09 file."""
    while True:
        for i in range(2):
            path = old / f".cad-slot-{i}"
            require(path.resolve(strict=True) == path, "redirected slot")
            with os.fdopen(os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK), "rb") as fd:
                require(os.path.samestat(linux._file(path), os.fstat(fd.fileno())), "replaced slot")
                try:
                    fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
                except BlockingIOError:
                    continue
                yield
                return
        time.sleep(.2)


def _runtime(root):
    """Private module globals also cover the deferred grader import in session09._row."""
    modules = {
        "collector09": SimpleNamespace(Collector=None, _exchange=None),
        "plan09": SimpleNamespace(keys=None, traverse=None, documents=None),
        "live09": SimpleNamespace(),
    }

    def dependency(name, globals=None, locals=None, fromlist=(), level=0):
        if not level and name in modules:
            return modules[name]
        if level or name.partition(".")[0] not in sys.stdlib_module_names:
            raise ImportError(name)
        return builtins.__import__(name, globals, locals, fromlist, level)

    def load(name):
        path = SOURCE / (name + ".py")
        require(path.resolve(strict=True) == path, "linked source")
        mod = ModuleType("private09b_" + name)
        mod.__file__ = str(path)
        mod.__builtins__ = dict(vars(builtins), __import__=dependency)
        _Source(mod.__name__, str(path)).exec_module(mod)
        modules[name] = mod
        return mod

    linux = load("linux09")
    old = linux.LAB
    # Keep original installation trust roots, source paths, worker and resource limits.
    linux.cad_paths = FunctionType(linux.cad_paths.__code__, dict(vars(linux)))
    linux.LAB = root
    linux._slot = lambda: _slot(linux, old)
    original_publish = linux._publish

    def publish(path, data):
        require(path.is_relative_to(root) and ".." not in path.parts
                and path.parent.resolve(strict=True) == path.parent, "publication outside 09b")
        original_publish(path, data)

    linux._publish = publish
    load("compat09")
    load("tasks09")
    load("contract09")
    aids = load("aids09")
    load("oracle09")
    load("grader09")
    session = load("session09")
    session.LAB = root
    return linux, session, aids


def _assignments(items, aids):
    seen = set()
    for b, s in items:
        g, seed, side = b["group"], b["seed"], s["side"]
        key = f"{g}-{seed}"
        require(g in aids.PAIR and seed in (101, 202, 303) and side in ("a", "b")
                and b["key"] == key and b["cohort"] == ("new" if g in aids.NEW_PAIRS else "old")
                and s["arm"] == "B" and s["case"] == aids.PAIR[g][int(side == "b")]
                and s["key"] == key + "-B" + side and s["key"] not in seen
                and s["r_key"] == key + "-BR" + side and s["g_key"] == key + "-BG" + side,
                "invalid or repeated B assignment")
        seen.add(s["key"])
    require(seen, "no follow-up submissions")


def _summary(session, rows, inputs):
    stable = [{k: v for k, v in r.items() if not k.endswith("_seconds")} for r in rows]
    return dict(rows=rows, stable=session.digest(session.encode(stable)), items_sha256=inputs)


def _original(linux, session, root, items, inputs):
    folder = root / "primary"
    saved = linux._read_json(folder / "summary.json")
    rows = []
    for _, item in items:
        path = folder / item["key"]
        require(linux._read(path / "compiled.json") == session.encode(item["submitted"]),
                "primary submission changed")
        row = linux._read_json(path / "verdict.json")
        require(row["key"] == item["key"], "primary key changed")
        rows.append(row)
    require(saved == _summary(session, rows, inputs), "primary input or verdict changed")
    return saved


def run(root, phase, items):
    """Caller owns the authorized execution window. A replay needs a completed primary."""
    root = Path(root)
    require(root.is_absolute() and root == ROOT and root.resolve() == root, "09b phase2 root only")
    require(phase in ("primary", "replay"), "unknown evaluation phase")
    linux, session, aids = _runtime(root)
    items = list(items)
    _assignments(items, aids)
    inputs = session.digest(session.encode(items))
    # An independent directory lease avoids interfering with the caller's run lease.
    with session.lease(root / ".cad.lock"):
        original = None
        intent = dict(items_sha256=inputs, keys=[s["key"] for _, s in items])
        if phase == "replay":
            original = _original(linux, session, root, items, inputs)
        elif (root / "replay").exists():
            raise ValueError("cannot return to primary after replay has started")
        session.record(root / "cad-input.json", intent)
        folder = linux._directory(root / phase)

        def process(pair):
            return session._row(folder, *pair)

        with ThreadPoolExecutor(max_workers=2) as pool:
            rows = list(pool.map(process, items))
        result = _summary(session, rows, inputs)
        session.record(folder / "summary.json", result)
        if original is not None:
            require(result["stable"] == original["stable"], "replay disagreement, both records kept")
        return result
