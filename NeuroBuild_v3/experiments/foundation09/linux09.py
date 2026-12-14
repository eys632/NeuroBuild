"""Linux, single-state adapter for foundation04.bench.job. No model transport.

Use a fresh UUID for every worker *and* reader. The only source roots are fixed
below. Each process sees one declarative document or only a BREP and public
measurements. Never use this launcher to execute code supplied by the model.
"""
from __future__ import annotations

import contextlib
import fcntl
import hashlib
import json
import os
from pathlib import Path
import selectors
import signal
import stat
import subprocess
import sys
import time
import uuid

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
LAB = ROOT / "runtime/foundations/09"
CAD_HOME = LAB / "tools/freecad/usr"
F4 = HERE.parent / "foundation04"
F8 = HERE.parent / "foundation08"
TIMEOUT = 25
CAP_MIB = 2560
MAX_FILE = 32 << 20
MAX_CONSOLE = 64 << 10
SOLIDS = {"o.brep", "j.brep", "k.brep", "u.brep"}
OLD = frozenset("fixedtop fixbase elevation balance freegap facemid hollow skin crown rim plumb slant".split())
OUTPUTS = {"worker.py": SOLIDS | {"next.json", "engine-log.json"},
           "observe.py": {"observation.json"}, "probe": {"probe.json"}}
PROBES = frozenset(["limits", "timeout", "overflow", "partial", "audit", "memory", "routine"])
_SELFTEST = b"""import json
import language
from pathlib import Path
value = json.loads(Path('test.json').read_bytes())
rows = language.parse('F1', '[["result",["+",1,2]]]')
with Path("probe.json").open("x", encoding="utf8") as f:
    json.dump({"input":value, "rows":rows}, f)
"""


def _encode(data):
    return json.dumps(data, ensure_ascii=False, allow_nan=False, separators=(",", ":")).encode()


def _file(path):
    st = path.lstat()
    if (not stat.S_ISREG(st.st_mode) or st.st_nlink != 1 or
            st.st_uid != os.getuid() or st.st_size > MAX_FILE):
        raise ValueError("not a private bounded file: " + path.name)
    return st


def _read(path):
    """Read a single regular file. No redirects through links, no unbounded read."""
    if path.resolve(strict=True) != path:
        raise ValueError("symlink or noncanonical input")
    st = _file(path)
    with os.fdopen(os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK), "rb") as inp:
        if not os.path.samestat(st, os.fstat(inp.fileno())):
            raise ValueError("file changed during open")
        data = inp.read(MAX_FILE + 1)
        if len(data) != st.st_size:
            raise ValueError("file changed during read")
        return data


def _sha(data):
    return hashlib.sha256(data).hexdigest()


def _directory(root):
    base = Path(root).absolute()
    if ".." in base.parts or not base.is_relative_to(LAB):
        raise ValueError("job outside runtime/foundations/09")
    p = ROOT
    for name in base.relative_to(ROOT).parts:
        p = p / name
        p.mkdir(mode=0o700, exist_ok=True)
        st = p.lstat()
        if not stat.S_ISDIR(st.st_mode) or st.st_uid != os.getuid():
            raise ValueError("redirected directory or owner mismatch")
    return base


def _publish(path, data):
    """Atomic, no-replace publication within the private job directory."""
    partial = path.with_name(path.name + ".part")
    with partial.open("xb") as out:
        out.write(data)
        out.flush()
        os.fsync(out.fileno())
    os.link(partial, path)
    partial.unlink()


@contextlib.contextmanager
def _slot():
    """Two CAD jobs across all cooperating launchers, including readers."""
    while True:
        for number in range(2):
            path = LAB / f".cad-slot-{number}"
            with os.fdopen(os.open(path, os.O_NOFOLLOW | os.O_CREAT | os.O_RDWR, 0o600), "rb+") as lock:
                if not os.path.samestat(_file(path), os.fstat(lock.fileno())):
                    raise ValueError("replaced CAD lock")
                try:
                    fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
                except BlockingIOError:
                    continue
                yield
                return
        time.sleep(.2)


def _sources(script, inputs):
    if script == "worker.py":
        if set(inputs) != {"document.json", "edit.json"}:
            raise ValueError("unexpected document keys")
        return {"worker.py": _read(F4 / "worker.py"), "language.py": _read(F4 / "language.py"),
                "engine.py": _read(F4.parent / "foundation03/engine.py")}
    if script != "observe.py":
        raise ValueError("unapproved entry point")
    if not {"o.brep", "u.brep", "expected.json"} <= set(inputs) <= SOLIDS | {"expected.json"}:
        raise ValueError("unexpected BREP keys")
    case = inputs["expected.json"]["case"]
    reader = _read(F4 / "observe.py")
    if isinstance(case, dict):  # same-meaning diagnostics only, never a scoring rule
        marker, suffix = b"def slabs(", HERE.parent / "foundation07/sensor.py"
    elif type(case) is str:
        marker = b'if __name__ == "__main__":'
        suffix = F8 / "reader8.py" if case in OLD else HERE / "reader9.py"
    else:
        raise ValueError("invalid observer case")
    if reader.count(marker) != 1:
        raise RuntimeError("observer boundary changed")
    return {"observe.py": reader.split(marker)[0] + _read(suffix)}


def cad_paths():
    """Use only an operator-selected local installation. No shell, no PATH search."""
    python = Path(os.environ.get("NB09_CAD_PYTHON", CAD_HOME / "bin/python"))
    libs = [Path(p) for p in os.environ.get("NB09_CAD_LIB", str(CAD_HOME / "lib")).split(os.pathsep) if p]
    trusted = (ROOT / ".tools", LAB / "tools", Path("/usr"), Path("/opt"))
    for item in [python, *libs]:
        if not item.is_absolute() or not any(item.resolve(strict=True).is_relative_to(p) for p in trusted):
            raise ValueError("CAD path outside approved installation roots")
    if not python.is_file() or not os.access(python, os.X_OK) or not all(p.is_dir() for p in libs):
        raise ValueError("incomplete CAD paths")
    return str(python), [str(p.resolve()) for p in libs]


def _invoke(wd, script, spec, timeout, info):
    python, libs = (sys.executable, []) if script == "probe" else cad_paths()
    private = wd / "private"
    private.mkdir(mode=0o700)
    # The approved 26.3 build checks this profile directory on import.
    # No file-creation rights are needed in the library initialization stage.
    (private / "FreeCAD/v26-3/temp").mkdir(mode=0o700, parents=True)
    env = dict.fromkeys(("HOME", "TMP", "TEMP", "TMPDIR", "FREECAD_USER_HOME",
                         "XDG_CACHE_HOME", "XDG_CONFIG_HOME", "XDG_DATA_HOME"), str(private))
    env.update(LANG="C.UTF-8", LC_ALL="C.UTF-8", PATH=str(Path(python).parent),
               QT_QPA_PLATFORM="offscreen", CUDA_VISIBLE_DEVICES="", OPENBLAS_NUM_THREADS="1",
               MALLOC_ARENA_MAX="2")
    if libs:
        env["LD_LIBRARY_PATH"] = os.pathsep.join(libs)
    bootstrap = HERE / "worker09.py"
    info["bootstrap_sha256"] = _sha(_read(bootstrap))
    spec["libs"] = libs
    command = [python, "-I", "-B", "-S", str(bootstrap), _encode(spec).decode()]
    log = bytearray()
    end = time.monotonic() + timeout
    with subprocess.Popen(command, cwd=wd, env=env, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                          stderr=subprocess.STDOUT, start_new_session=True, close_fds=True) as child:
        info.update(pid=child.pid, console_bytes=0)
        try:
            with selectors.DefaultSelector() as monitor:
                monitor.register(child.stdout, selectors.EVENT_READ)
                while True:
                    left = end - time.monotonic()
                    if left <= 0 or not monitor.select(left):
                        raise subprocess.TimeoutExpired("CAD", timeout)
                    buf = os.read(child.stdout.fileno(), 8192)
                    if not buf:
                        break
                    log.extend(buf)
                    del log[:-16384]
                    info["console_bytes"] += len(buf)
                    if info["console_bytes"] > MAX_CONSOLE:
                        raise OverflowError("console output limit")
                info["code"] = child.wait(timeout=max(0., end - time.monotonic()))
        except subprocess.TimeoutExpired:
            info["error"] = "timeout"
        except OverflowError:
            info["error"] = "console output limit"
        finally:
            if child.returncode is None:
                with contextlib.suppress(ProcessLookupError):
                    os.killpg(child.pid, signal.SIGKILL)
                info["code"] = child.wait()
            if log:
                _publish(wd / "console.log", bytes(log))


def _validate(wd, script, given, reserved, info):
    limits = _read_json(wd / "limits.json")
    if limits["pid"] != info["pid"]:
        raise ValueError("worker PID mismatch")
    info.update(limits=limits)
    if not (limits["landlock"] >= 3 and limits["seccomp"] and limits["cap_mib"] == CAP_MIB and
            limits["file_bytes"] == MAX_FILE and limits["cpu_seconds"] == TIMEOUT):
        raise ValueError("sandbox evidence missing")
    info["job"] = True
    written = set()
    for name, previous in reserved.items():
        p = wd / name
        current = _file(p)
        if not os.path.samestat(previous, current):
            raise ValueError("replaced output")
        if not current.st_size:  # remove only this launcher's unused reservations
            p.unlink()
        else:
            written.add(name)
    info["unchanged"] = all(_sha(_read(wd / k)) == v for k, v in given.items())
    final = {p.name: _sha(_read(p)) for p in wd.iterdir() if p.name != "private"}
    if not set(final) <= set(given) | written | {"access.json", "console.log", "limits.json"}:
        raise ValueError("unexpected output")
    if not info["unchanged"]:
        raise ValueError("job inputs changed")
    if info["code"] != 0 or "error" in info:
        info.setdefault("error", "exit " + str(info["code"]))
        return
    events = _read_json(wd / "access.json")
    if (not events or not all(e[2] is True for e in events) or
            (script != "probe" and [script, "read", True] not in events)):
        raise ValueError("incomplete access audit")
    for name in written:
        if name.endswith(".json"):
            _read_json(wd / name)
    if script == "worker.py":
        log = _read_json(wd / "engine-log.json")
        required = {"engine-log.json"}
        if log["status"] == "ok":
            required |= {"next.json", "u.brep"}
            required |= {k + ".brep" for k in _read_json(wd / "next.json")["outputs"]}
        if log["pid"] != info["pid"] or written != required:
            raise ValueError("partial or inconsistent worker output")
    elif script == "observe.py":
        if _read_json(wd / "observation.json")["pid"] != info["pid"]:
            raise ValueError("reader PID mismatch")
    elif written != {"probe.json"}:
        raise ValueError("probe output missing")
    info.update(access_ok=True, outputs={k: final[k] for k in sorted(written)})


def _read_json(path):
    return json.loads(_read(path))


def _launch(root, script, inputs, timeout, probe=None):
    if not 0 < timeout <= TIMEOUT:
        raise ValueError("invalid deadline")
    if probe is not None:
        if script != "probe" or probe not in PROBES or inputs != {"test.json": {"probe": probe}}:
            raise ValueError("invalid self test")
        sources = {"selftest.py": _SELFTEST, "language.py": _read(F4 / "language.py")} if probe == "routine" else {}
    else:
        sources = _sources(script, inputs)
    data = {k: v if type(v) is bytes else _encode(v) for k, v in inputs.items()}
    if any(not v or len(v) > MAX_FILE for v in data.values()):
        raise ValueError("empty or oversized input")
    key = uuid.uuid4().hex
    wd = _directory(Path(root) / "work") / key
    wd.mkdir(mode=0o700)
    start = time.monotonic()
    info = dict(script=script, code=-2, job=False, access_ok=False, unchanged=False, timeout=timeout,
                cap_mib=CAP_MIB, files={})
    try:
        for name, raw in {**data, **sources}.items():
            with (wd / name).open("xb") as stream:
                stream.write(raw)
            info["files"][name] = _sha(raw)
        if set(p.name for p in wd.iterdir()) != set(info["files"]):
            raise ValueError("unlisted input")
        if any(_sha(_read(wd / k)) != h for k, h in info["files"].items()):
            raise ValueError("input or source mismatch")
        reserved = {}
        for out in sorted(OUTPUTS[script]):
            path = wd / out
            path.touch(mode=0o600, exist_ok=False)
            reserved[out] = _file(path)
        spec = dict(script=script, probe=probe, files=info["files"], outputs=sorted(reserved))
        with _slot():
            _invoke(wd, script, spec, timeout, info)
        _validate(wd, script, info["files"], reserved, info)
    except Exception as exc:
        info.setdefault("error", f"{type(exc).__name__} {str(exc)[:300]}")
    if "error" in info and (wd / "console.log").exists():
        info["console_tail"] = _read(wd / "console.log").decode(errors="replace")[-240:]
        if info["code"] and "error" in info and not info["job"]:
            info["error"] = f"bootstrap exit {info['code']}: {info['console_tail']}"
    info.update(ms=round((time.monotonic() - start) * 1000, 2))
    _publish(wd / "job.json", _encode(info))
    return key, info.get("error", "")


def job(root, script, inputs):
    """Drop-in for bench.job. Fail closed on a missing runtime, metadata or output."""
    return _launch(root, script, inputs, TIMEOUT)


def probe(root, mode, timeout=TIMEOUT):
    if not Path(root).absolute().is_relative_to(LAB / "linux-tests"):
        raise ValueError("probes require a dedicated subtree")
    return _launch(root, "probe", {"test.json": {"probe": mode}}, timeout, probe=mode)
