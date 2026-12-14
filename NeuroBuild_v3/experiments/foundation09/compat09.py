"""Load fixed 04–08 data, language and packet code without their runners.

Old scripts rely on bare imports and change sys.path and shared LAB globals.
Each dependency below is private to this adapter. There is no model-provided
source, and no change to the interpreter's import path or application modules.
"""
import builtins
import importlib.util
from importlib.machinery import SourceFileLoader
import json
import sys
from pathlib import Path
from types import SimpleNamespace

if not __debug__:
    raise RuntimeError("Study 9 requires assertions enabled")

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
LAB = ROOT / "runtime/foundations/09"
F4 = HERE.parent / "foundation04"
F8 = HERE.parent / "foundation08"
SEEDS = (101, 202, 303)

# No imports through sys.path for a bare historical module name. The legacy
# scripts' sys.path.insert() calls only affect a private, unused list.
_modules = {"sys": SimpleNamespace(path=[])}
SOURCES = {}


def _dependency(name, globals=None, locals=None, fromlist=(), level=0):
    if level == 0 and name in _modules:
        return _modules[name]
    if level or name.partition(".")[0] not in sys.stdlib_module_names:
        raise ImportError(f"unexpected legacy dependency: {name}")
    return builtins.__import__(name, globals, locals, fromlist, level)


class _SourceOnly(SourceFileLoader):
    """Read fixed source directly without accepting or writing a .pyc sidecar."""
    def get_code(self, fullname):
        return self.source_to_code(self.get_data(self.path), self.path)


def _load(study, name):
    source = HERE.parent / f"foundation{study:02}" / (name + ".py")
    if source.resolve(strict=True) != source:
        raise ValueError(f"linked legacy source: {source.name}")
    loader = _SourceOnly("study09_fixed_" + name, str(source))
    spec = importlib.util.spec_from_file_location(loader.name, source, loader=loader)
    module = importlib.util.module_from_spec(spec)
    module.__builtins__ = dict(vars(builtins), __import__=_dependency)
    spec.loader.exec_module(module)
    _modules[name] = module
    SOURCES[str(source.relative_to(ROOT))] = source
    return module


def _disabled(*args, **kwargs):
    raise RuntimeError("Legacy execution and collection disabled in study 9")


def _file(path):
    path = Path(path).absolute()
    if path == LAB or not path.is_relative_to(LAB) or path.resolve() != path:
        raise ValueError("Study 9 requires an unlinked, confined path")
    return path


def _read(path):
    return json.loads(_file(path).read_bytes())


def _save(path, value):
    target = _file(path)
    target.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    with target.open("xb") as out:
        out.write(encode(value))


transport = _load(6, "transport")
for _name in ("_save", "_request", "_get", "identity", "_send", "_load", "call", "smoke"):
    setattr(transport, _name, _disabled)
encode, digest = transport.encode, transport.digest
MODEL = transport.MODEL27
lang = _load(4, "language")
Problem = lang.Problem
spec = _load(4, "spec")
tasks = _load(4, "tasks")
# core.py and wire.py in 05/04 would configure unrelated legacy HTTP clients.
_modules["wire"] = _modules["core"] = SimpleNamespace(
    HERE=F4, lang=lang, spec=spec, encode=encode, digest=digest, read=_read, save=_save)
interface = _load(6, "interface")
_load(5, "designs")
_load(6, "cases")
# No common7/base8 runner imports, mutable LAB redirection, or hidden oracles
# on the public request path. Only these fields enter the old constructors.
_modules["common7"] = SimpleNamespace(encode=encode, lang=lang)
trials = _load(7, "trials")
pairs7 = _load(7, "pairs7")
_modules["base8"] = SimpleNamespace(
    pairs7=pairs7, trials=trials, messages=interface.messages, tr=transport,
    MODEL=MODEL, SEEDS=SEEDS, encode=encode, lang=lang, calculate=interface.calculate,
    compose=interface.compose, geometry=interface.geometry, relation=interface.relation)
pairs8 = _load(8, "pairs8")
shapes = _load(8, "shapes")
equations = _load(8, "equations")
sampling = _load(8, "sampling")
for _name in ("freeze", "previous", "records", "collect", "sources"):
    setattr(sampling, _name, _disabled)
disclosure8 = _load(8, "disclosure8")
for _name in ("audit_requests", "preflight", "verify", "transaction"):
    setattr(disclosure8, _name, _disabled)


def fresh_bench():
    """Return a separate state machine. The caller must supply a Linux job."""
    _modules["process"] = SimpleNamespace(run=_disabled)
    _load(4, "criteria")
    engine = _load(4, "bench")
    engine.job = _disabled
    return engine


def __getattr__(name):
    if name == "oracle8":
        _load(4, "criteria")
        _load(5, "checks")
        _load(6, "standards")
        _load(6, "targets")
        _modules["base8"].oracle7 = _load(7, "oracle7")
        globals()[name] = _load(8, "oracle8")
    elif name == "bench":
        globals()[name] = fresh_bench()
    else:
        raise AttributeError(name)
    return globals()[name]
