"""Study 10 BREP bridge. Only run() starts jobs, after the caller's live authorization.

Worker and reader have different process IDs, working directories and input
contracts. Neither the input document nor the original commands enter the reader.
"""

from contextlib import contextmanager
import fcntl
from importlib.machinery import SourceFileLoader
from itertools import combinations
import json
import math
import os
from pathlib import Path
import re
import time
from types import FunctionType, ModuleType

if __package__:
    from . import worker_stage10 as reader
else:
    import worker_stage10 as reader


HERE = Path(__file__).resolve().parent
LAB = HERE.parents[1] / "runtime/foundations/10"
VERSION = [["26", "3", "0"], "8.0.2"]
OUTPUTS = {"o", "j", "k"}


class ToolError(RuntimeError):
    """Never score a failed launcher, evidence check or measuring tool as a design result."""


class DesignError(ValueError):
    def __init__(self, stage, reason, flags=None):
        self.stage = stage
        self.flags = flags or {}
        super().__init__(reason)


def _require(condition, reason):
    if not condition:
        raise ToolError(reason)


def _folder(folder):
    path = Path(folder)
    _require(path.is_absolute() and path.is_relative_to(LAB), "outside study 10")
    parts = path.relative_to(LAB).parts
    _require(len(parts) == 5 and parts[1] == "phase2"
             and parts[2] in ("calibration", "primary", "replay")
             and all(re.fullmatch("[A-Za-z0-9][A-Za-z0-9_.-]{0,127}", v) for v in parts),
             "invalid CAD state path")
    current = LAB.parents[2]
    for component in path.relative_to(current).parts:
        current = current / component
        _require(not current.is_symlink(), "linked CAD state path")
    return path


@contextmanager
def _slot(linux, old):
    """Take one of the two original flock slots without modifying the study 9 tree."""
    while True:
        for i in range(2):
            path = old / f".cad-slot-{i}"
            _require(path.resolve(strict=True) == path, "redirected CAD slot")
            with os.fdopen(os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK), "rb") as lock:
                _require(os.path.samestat(linux._file(path), os.fstat(lock.fileno())), "replaced CAD slot")
                try:
                    fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
                except BlockingIOError:
                    continue
                yield
                return
        time.sleep(.2)


class _Source(SourceFileLoader):
    def get_code(self, fullname):
        return self.source_to_code(self.get_data(self.path), self.path)


def _isolated(folder):
    """Use the original bootstrap, engine and Linux limits with private module globals."""
    path = HERE.parent / "foundation09/linux09.py"
    _require(path.resolve(strict=True) == path, "linked Linux source")
    linux = ModuleType("study10_isolated")
    linux.__file__ = str(path)
    _Source(linux.__name__, str(path)).exec_module(linux)
    _require((linux.TIMEOUT, linux.CAP_MIB, linux.MAX_FILE) == (25, 2560, 32 << 20),
             "unexpected isolation limits")
    old, original = linux.LAB, linux._sources
    install = FunctionType(linux.cad_paths.__code__, dict(vars(linux)))

    def paths():
        _require(not any(k in os.environ for k in ("NB09_CAD_PYTHON", "NB09_CAD_LIB")),
                 "CAD installation override")
        return install()

    def sources(script, inputs):
        if script == "worker.py":
            return original(script, inputs)
        _require(script == "observe.py" and {"expected.json", "u.brep"} < inputs.keys()
                 and inputs.keys() <= linux.SOLIDS | {"expected.json"}, "invalid observer inputs")
        return {"observe.py": linux._read(HERE / "worker_stage10.py")}

    linux.LAB = folder
    linux.cad_paths = paths
    linux._slot = lambda: _slot(linux, old)
    linux._sources = sources
    return linux


def _targets(targets):
    _require(type(targets) is dict and targets and targets.keys() <= OUTPUTS, "output set")
    for boxes in targets.values():
        _require(type(boxes) is list and 1 <= len(boxes) <= 64, "box count")
        for box in boxes:
            _require(type(box) is list and len(box) == 6
                     and all(type(x) in (int, float) and abs(x) <= 1e6 and math.isfinite(x) for x in box)
                     and all(box[i+3]-box[i] > reader.EPS for i in range(3)), "invalid expected box")
        for a, b in combinations(boxes, 2):
            _require(any(min(a[i+3], b[i+3]) <= max(a[i], b[i]) for i in range(3)),
                     "expected partition has overlapping interiors")
        list(reader.probes(boxes))


def _json(linux, path):
    data = linux._read_json(path)
    linux._encode(data)  # reject non-finite serialized numbers
    return data


def _job(linux, folder, script, inputs, key):
    if key is None:
        key, error = linux.job(folder, script, inputs)
        _require(not error, "isolated " + script + " failed: " + str(error)[:200])
    _require(re.fullmatch("[0-9a-f]{32}", key), "invalid job id")
    wd = folder / "work" / key
    meta = _json(linux, wd / "job.json")
    limits = _json(linux, wd / "limits.json")
    _require(meta["job"] and meta["code"] == 0 and meta["script"] == script and not meta.get("error")
             and meta["access_ok"] and meta["unchanged"] and limits == meta["limits"]
             and limits["pid"] == meta["pid"] > 0 and limits["landlock"] >= 3 and limits["seccomp"]
             and limits["cap_mib"] == meta["cap_mib"] == 2560 and limits["file_bytes"] == 32 << 20
             and limits["cpu_seconds"] == meta["timeout"] == 25, "sandbox evidence")
    events = _json(linux, wd / "access.json")
    _require([script, "read", True] in events and all(item[2] is True for item in events), "access audit")
    sources = linux._sources(script, inputs)
    hashes = {k: linux._sha(v if type(v) is bytes else linux._encode(v))
              for k, v in {**inputs, **sources}.items()}
    _require(meta["files"] == hashes and meta["outputs"].keys() <= linux.OUTPUTS[script]
             and meta["bootstrap_sha256"] == linux._sha(linux._read(linux.HERE / "worker09.py")),
             "worker contract")
    for name, checksum in {**hashes, **meta["outputs"]}.items():
        _require(linux._sha(linux._read(wd / name)) == checksum, "changed artifact " + name)
    log = "engine-log.json" if script == "worker.py" else "observation.json"
    result = _json(linux, wd / log)
    _require(log in meta["outputs"] and meta["pid"] == result["pid"] and result["version"] == VERSION,
             "CAD version or process identity")
    return key, wd, meta["outputs"], result


def _protect(item):
    _require(item["valid"] and item["closed"] and item["solids"] == 1
             and all(abs(v-w) <= .05 for v, w in zip(item["bbox"], reader.PROTECTED, strict=True))
             and abs(item["volume"]-9.e6) <= 900 and max(item["missing"], item["extra"]) <= 900
             and item["angle"] <= .01 and max(item["gap"], item["residual"]) <= .01,
             "protected solid mismatch")


def _snapshot(linux, previous):
    """Hash the actual previous output files, not just the index that lists them."""
    state = _json(linux, previous / "state.json")
    _require(state["stage"] == "ok" and re.fullmatch("[0-9a-f]{32}", state["writer"]),
             "previous state not available")
    wd = previous / "work" / state["writer"]
    files = state["files"]
    _require({"u.brep", "next.json", "engine-log.json"} < files.keys()
             and files.keys() <= linux.OUTPUTS["worker.py"], "prior files")
    for name, signature in files.items():
        _require(linux._sha(linux._read(wd / name)) == signature, "previous state changed")
    return state, linux._read(wd / "next.json")


def _publish(linux, path, value):
    raw = linux._encode(value)
    if path.exists():
        _require(linux._read(path) == raw, "changed checkpoint " + path.name)
    else:
        linux._publish(path, raw)


def _inputs(linux, rows, inputs, outputs, before):
    edited = dict(inputs=inputs, outputs=outputs, commands=rows)
    if before is None:
        return edited, {"document.json": linux._encode(edited), "edit.json": {}}
    prior = json.loads(before[1])
    _require(prior["commands"] == rows and prior["outputs"] == outputs
             and prior["inputs"].keys() == inputs.keys(), "changed document or edit schema")
    change = {k: v for k, v in inputs.items() if v != prior["inputs"][k]}
    _require(len(change) <= 1, "only one edited variable per saved state")
    return edited, {"document.json": before[1], "edit.json": change}


def _state(linux, folder, rows, inputs, targets, before):
    expected, payload = _inputs(linux, rows, inputs, sorted(targets), before)
    token = dict(targets=targets, source=linux._sha(payload["document.json"]), edit=payload["edit.json"],
                 parent=None if before is None else before[0]["files"])
    _publish(linux, folder / "request.json", token)
    save = folder / "state.json"
    old = _json(linux, save) if save.exists() else {}
    writer, wd, files, log = _job(linux, folder, "worker.py", payload, old.get("writer"))
    state = dict(writer=writer, files=files, stage=log["status"], flags=log["flags"])
    if log["status"] != "ok":
        _require(files.keys() == {"engine-log.json"}, "partial outputs")
        if log["status"] == "guard":
            _require(any(f["ok"] is False for f in log["flags"].values()), "missing rejected guard")
        _publish(linux, save, state)
        raise DesignError(log["status"], log["error"], log["flags"])
    from axis10 import lang
    _require(log["flags"] == lang.inspect_values(rows, inputs), "worker comparison mismatch")
    names = {n + ".brep" for n in targets} | {"u.brep"}
    _require(set(files) == names | {"next.json", "engine-log.json"}
             and _json(linux, wd / "next.json") == expected
             and all(f["ok"] is True for f in log["flags"].values()), "worker output mismatch")
    if before is not None:
        _require(files["u.brep"] == before[0]["files"]["u.brep"], "protected body changed")
    observe = {name: linux._read(wd / name) for name in names}
    observe["expected.json"] = {"targets": targets}
    worker, _, proof, reopened = _job(linux, folder, "observe.py", observe, old.get("reader"))
    _require(writer != worker and log["pid"] != reopened["pid"] and proof.keys() == {"observation.json"},
             "non-independent reader")
    objects = reopened["objects"]
    _require({k + ".brep": v["sha256"] for k, v in objects.items()} == {k: files[k] for k in names},
             "wrong readback files")
    _protect(objects.pop("u"))
    for name, checksum in files.items():
        _require(linux._sha(linux._read(wd / name)) == checksum, "writer files changed after readback")
    state.update(reader=worker, observation=proof["observation.json"])
    if not all(x["valid"] and x["closed"] and x["solids"] == 1 for x in objects.values()):
        state.update(stage="readback")
        _publish(linux, save, state)
        raise DesignError("readback", "invalid reopened object", log["flags"])
    _publish(linux, save, state)
    return objects


def _run(linux, folder, rows, inputs, targets, previous):
    _targets(targets)
    _require(type(inputs) is dict and inputs and "u" not in inputs and not inputs.keys() & targets.keys()
             and all(re.fullmatch("[a-zA-Z][a-zA-Z0-9_]{0,31}", k)
                     and type(v) in (int, float) and abs(v) <= 1.e6 for k, v in inputs.items()),
             "public inputs")
    _require(type(rows) is list and 1 <= len(rows) <= 64, "invalid F2 record")
    folder = linux._directory(folder)
    fd = os.open(folder, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        before = _snapshot(linux, previous) if previous is not None else None
        try:
            return _state(linux, folder, rows, inputs, targets, before)
        finally:
            if before is not None:
                _require(_snapshot(linux, previous) == before, "prior files changed during edit")
    finally:
        os.close(fd)


def run(job_folder, rows, inputs, targets, *, previous=None):
    """Grade one saved state. The caller checks explicit guards and place sizes before entry.

    rows are the frozen compiler's ordered F2 rows. Targets map named outputs
    to disjoint world-coordinate boxes [xmin,ymin,zmin,xmax,ymax,zmax]. A
    predecessor must belong to this design and differ by at most one input.
    Raw per-output evidence is returned without assigning a correctness score.
    """
    try:
        folder = _folder(job_folder)
        if previous is not None:
            previous = _folder(previous)
            _require(previous.parent == folder.parent and previous != folder, "foreign parent")
        # Canonicalize JSON array inputs once. No Python program is accepted.
        data = json.loads(json.dumps([rows, inputs, targets], allow_nan=False))
        return _run(_isolated(folder), folder, *data, previous)
    except (DesignError, ToolError):
        raise
    except Exception as exc:
        raise ToolError(f"{type(exc).__name__} {str(exc)[:200]}") from exc
