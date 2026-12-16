"""One restricted expression program per submission, independent of expected geometry."""
import json

import paths12
import axis10
import grade11
from axis10 import Problem, require
from grade11 import TOLERANCE, close

PRIMARY = ('start', 'x', 'xy', 'ux', 'home1', 'y', 'yx', 'uy', 'home2',
           'extra1', 'extra2', 'edge', 'near')
MOVED = ('start_m17', 'start_p29', 'x_m17', 'x_p29')
ORDER = PRIMARY + MOVED
ANCHORS = ('world.zero', 'frame.min', 'frame.center', 'frame.max')


def _compile(obj, arm, axis, inputs, length):
    """Bind global base, signed offset and size before the frozen place conversion."""
    # S addition in B is a separate operation, preserving the full expression budget.
    # In C only these four public definitions can enter the numeric compiler.
    base = obj['base']
    if arm == 'C':
        require(base in ANCHORS, 'unknown anchor')
        base = {'world.zero': 0, 'frame.min': '@S', 'frame.center': 'S+'+length+'/2',
                'frame.max': 'S+'+length}[base]
    strings = [v for v in obj.values() if type(v) is str]
    rows, refs = [], {}

    def bind(field, left, right=0):
        # A user field may refer only to inputs, not to intermediate bindings.
        serial = 0
        alias = 'slot'+field
        while alias in inputs or any(alias in s for s in strings):
            serial += 1
            alias = f'slot{field}{serial}'
        rows.append(dict(id=alias, op='+', left=left, right=right))
        refs[field] = '@'+alias

    if arm == 'B':
        bind('base', '@S', base)
    else:
        bind('base', base)
    bind('offset', obj['offset'])
    bind('size', obj['size'])
    bind('start', dict(op='place', axis=axis, align=obj['align'], **refs))
    trace = {}
    program = axis10.compile_axis(json.dumps(rows, allow_nan=False), inputs, [], trace)
    return program, trace, {k: v[1:] for k, v in refs.items()}


def grade(text, arm, axis, states):
    """Return primary (final), moved and combined (all17) verdicts separately."""
    if arm not in ('A', 'B', 'C') or axis not in axis10.AXES or set(states) != set(ORDER):
        raise ValueError('invalid assignment')
    inputs = states['start']['inputs']
    lengths = inputs.keys() & {'W', 'L', 'D', 'H'}
    if len(lengths) != 1 or 'S' not in inputs or len(inputs) != 3 or any(
            r['inputs'].keys() != inputs.keys() for r in states.values()):
        raise ValueError('invalid frame inputs')
    obj = None
    try:
        obj = grade11._decode(text, relation=True)
        compiled = _compile(obj, arm, axis, inputs, next(iter(lengths)))
    except Problem as exc:
        results = {k: grade11._invalid(grade11._error(exc)) for k in ORDER}
        valid = False
    else:
        results = {k: grade11._measure(compiled, obj, states[k]) for k in ORDER}
        valid = True
    first = next((k for k in ORDER if not results[k]['ok']), None)
    final = all(results[k]['ok'] for k in PRIMARY)
    moved = all(results[k]['ok'] for k in MOVED)
    return dict(format_ok=valid, initial=results['start']['ok'], final=final, moved=moved,
                all17=final and moved, first=first, reason=results[first]['reason'] if first else None,
                expression=obj, states=results)
