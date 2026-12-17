"""Offline, byte-preserving reconstruction. No old run, service, model or ledger access."""
import ast
import builtins
import importlib.util
import json
from pathlib import Path
import sys
from types import ModuleType, SimpleNamespace

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
ORIGINAL = HERE.parent / 'foundation13'
RECOVERY = HERE.parent / 'foundation13_recovery'
RULES = 'e99536c1d15a00955a852f909deb5754659c4982323a6dab72f486412b04946f'
SCENES = '6ee1d6dd3a33739ba2bb0aaade8b18b3abc3d8dfc80fb87d28ba0a8d24949c90'
SUPPLEMENT = '705d462a15e382e773be0f358c1895829a1c8fc929dde815f4df21c095fc0f0c'

# Only these reviewed project files can supply code to the selective adapter.
# Byte hashes are from b38a13a. No string from model input or evidence is code.
_ADAPTER_SOURCES = {
    'foundation10/dispatch10.py': '038f02dec832a348d426e67a5b7be21c9da52bbeed6ae64a35d5c2752065dcc6',
    'foundation10_p02/packets.py': '907412f03fa887b7b46d0004489dacee5babdcc9a6b4787313e3780f44fb95bb',
    'foundation13/live13.py': 'b2bb6167931a524e80005e23975fc4539665232431e5f28de99c18a2c0e9220d',
    'foundation13/plan13.py': '4f9947a33c28318084d0f259694e87f064f26f077297f87ed1d1165d08fb0ec1',
    'foundation13_recovery/plan_r.py': '5d3b84204dd36b827a46d50edfc3ec7a6b9af0cde02f6e8935f3ed8795e7858b',
    'foundation11/stats11.py': '03bbe9a7bb6ee4c6fc47a44cc8b2fcb898f1b08230a1bf89c8402943d4cb596a',
    'foundation13/stats13.py': '2a618a08e789d971ce7b063e9a9c6a39d5d5642f95976a1dc661f1b00113973d',
    'foundation13_recovery/comparison_r.py': 'b3c38e84361e49c7a7a62eb24167d492c90e678154d69a2a4efee40fdff1e9f9',
    'foundation13/labels13.py': '6a851a6241da118276e7cba49fa720fcd9fda66757e1301c3c4e460db159afd4',
}

# Bare legacy imports change sys.path. Keep the process's search path intact.
_before = sys.path[:]
try:
    sys.path.insert(0, str(ORIGINAL))
    from scene_seal import scene_data
    from schedule13 import schedule
    from forms10 import encode, sha  # original unsorted JSON, no newline
    import guard10
    import grade13
    import controls13
    import quote13  # bind before restoring sys.path for the isolated stats13 import
    sys.path.insert(0, str(RECOVERY))
    import contact_r
finally:
    sys.path[:] = _before


def require(ok, message):
    if not ok:
        raise ValueError(message)


def _source(file):
    require(file.is_relative_to(ROOT / 'experiments') and file.resolve(strict=True) == file,
            'redirected study dependency')
    return file.read_bytes()


def _reviewed(file):
    key = file.relative_to(HERE.parent).as_posix()
    require(key in _ADAPTER_SOURCES, 'unexpected offline module')
    raw = _source(file)
    require(sha(raw) == _ADAPTER_SOURCES[key], 'changed offline module ' + key)
    return raw


def _pure_functions(file, names, **scope):
    """Select fixed, offline definitions from mixed Linux modules.

    Compile only named project functions. No Linux imports, module initializers,
    request text, responses or runtime files enter this code path.
    """
    tree = ast.parse(_reviewed(file), filename=str(file))
    funcs = [f for f in tree.body if isinstance(f, ast.FunctionDef) and f.name in names]
    require(sorted(f.name for f in funcs) == sorted(names), 'offline dependency changed')
    module = ModuleType(file.stem)
    vars(module).update(scope)
    exec(compile(ast.Module(funcs, type_ignores=[]), str(file), 'exec'), vars(module))
    return module


def _pure_module(file, **bindings):
    """Reuse the original module with local imports only; no sys.modules patches."""
    def dependency(name, globals=None, locals=None, fromlist=(), level=0):
        if not level and name in bindings:
            return bindings[name]
        return builtins.__import__(name, globals, locals, fromlist, level)

    spec = importlib.util.spec_from_file_location('windows_offline_' + file.stem, file)
    module = importlib.util.module_from_spec(spec)
    module.__builtins__ = dict(vars(builtins), __import__=dependency)
    exec(compile(_reviewed(file), str(file), 'exec'), vars(module))
    return module


# The scientific functions use no stage10 file locking or device management.
_stage = SimpleNamespace(encode=encode, sha=sha, require=require)
dispatch = _pure_functions(
    HERE.parent / 'foundation10/dispatch10.py',
    ('_require', '_unique', '_loads', '_live_packet', '_normalize'),
    MODEL=guard10.MODEL, json=json)
_setup = _pure_functions(
    HERE.parent / 'foundation10_p02/packets.py', ('setup', 'load_ok'),
    LOAD='preload-p02', PILOT='pilot-p02', guard10=guard10, dispatch10=dispatch,
    encode=encode, require=require, sha=sha)
_live_checks = _pure_functions(
    ORIGINAL / 'live13.py', ('validate',), schedule=schedule, POSTS=290,
    dispatch10=dispatch, guard10=guard10, setup=_setup.setup, LOAD=_setup.LOAD, PILOT=_setup.PILOT)
_plan = _pure_module(ORIGINAL / 'plan13.py', live13=_live_checks, stage10=_stage)
_suffix = _pure_module(RECOVERY / 'plan_r.py', live13=_live_checks, stage10=_stage, packets=_setup)


def fingerprints(plan):
    return sha(encode([[key, sha(raw)] for key, raw in plan.items()]))


def _build():
    rules = ('paths13.py', 'schedule13.py', 'input13.py', 'protocol.md')
    sums = ''.join(f'{sha(_source(ORIGINAL / n))}  experiments/foundation13/{n}\n' for n in rules)
    require(sha(sums.encode()) == RULES, 'original four-file manifest')
    require(sha(_source(RECOVERY / 'protocol.md')) == SUPPLEMENT, 'supplement protocol')
    bundle = scene_data()
    require(sha(encode(bundle)) == SCENES, 'scene, public text or independent oracle changed')
    plan, checks = _plan.make_plan()
    # The original menu-removal test also checks the byte-exact non-menu text.
    require(len(checks['common']) == 72 and len(checks['orders']) == 24, 'order audit')
    for slot in schedule():
        messages = dispatch._loads(plan[slot['key']])['messages']
        require(messages[1]['content'] == bundle['texts'][str(slot['family']) + slot['intent']],
                'request differs from sealed user text')
    suffix = _suffix.from_original(plan)  # checks the 2+193 ordered SHA-256 list
    return plan, dict(rules=RULES, scene=SCENES, supplement=SUPPLEMENT,
                      full=fingerprints(plan), setup_and_suffix=fingerprints(suffix),
                      setup=2, trials=288, states=4896, matched_pairs=36,
                      common_blocks=len(checks['common']), orders=checks['orders'],
                      first_suffix=list(suffix)[2], suffix_trials=len(suffix)-2)


def packets():
    """Fresh ordered bytes including both setup requests. Never send from here."""
    return _build()[0]


def audit():
    _, report = _build()
    controls = controls13.check()
    counts = controls['counts']
    require(counts['normal'] == counts['alternative'] == 96 and len(controls['cases']) == 960,
            'control coverage')
    report.update(controls=counts, control_states=len(controls['cases']) * 17,
                  controls_sha=sha(encode(controls)))
    return report


if __name__ == '__main__':
    print(json.dumps(audit(), indent=2))
