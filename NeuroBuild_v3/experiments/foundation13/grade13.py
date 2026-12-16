"""Project one submitted relation onto the scene axis, without task-specific rules."""
import json

import paths13
import axis10
import grade11
from axis10 import Problem, number, require
from grade11 import TOLERANCE, close
from input13 import NAMES, aligns, bases


def _decode(text, arm):
    require(type(text) is str and len(text) <= axis10.shapes.LIMIT, 'response limit')
    try:
        require(len(text.encode()) <= axis10.shapes.LIMIT, 'response limit')
        obj = json.loads(text, object_pairs_hook=axis10.lang.unique,
                         parse_constant=lambda _: require(False, 'nonfinite literal', 'range'))
    except Problem:
        raise
    except (ValueError, RecursionError, OverflowError):
        raise Problem('syntax', 'invalid JSON') from None
    require(type(obj) is dict and set(obj) == {'base', 'align', 'offset'}, 'expected base, align, offset')
    require(obj['base'] in bases(arm), 'unknown base')
    require(obj['align'] in aligns(arm), 'unknown alignment')
    value = obj['offset']
    if type(value) is str:
        require(0 < len(value) <= 200, 'expression length')
        try:
            value.encode()
        except UnicodeError:
            raise Problem('syntax', 'invalid scalar encoding') from None
    else:
        require(type(value) in (int, float), 'scalar required', 'types')
        number(value)
    return obj


def _compile(obj, inputs):
    """Only the first operand comes from the model. No internal field is in scope there."""
    base = {'world.zero': 0, 'frame.min': '@S', 'frame.center': 'S+L/2',
            'frame.max': 'S+L', 'frame.joint': 'S+U'}[obj['base']]
    distance = {'min': 0, 'center': 'K/2', 'max': '@K', 'joint': '@V'}[obj['align']]
    rows = [
        dict(id='offset', op='+', left=obj['offset'], right=0),
        dict(id='base', op='+', left=base, right=0),
        dict(id='distance', op='+', left=distance, right=0),
        dict(id='target', op='+', left='@base', right='@offset'),
        dict(id='start', op='-', left='@target', right='@distance'),
    ]
    trace = {}
    program = axis10.compile_axis(json.dumps(rows, allow_nan=False), inputs, [], trace)
    # The existing interval checker adds the given K and checks both bounds independently.
    return program, trace, dict(base='base', offset='offset', start='start', size='K')


def grade(text, arm, axis, states):
    """Compile once, then substitute each edit independently in the frozen state order."""
    if arm not in ('A', 'B', 'C', 'D') or axis not in axis10.AXES or len(states) != 17 \
            or next(iter(states)) != 'start':
        raise ValueError('invalid assignment')
    for row in states.values():
        v = row['inputs']
        if v.keys() != set(NAMES) or not (0 < v['U'] < v['L'] and 0 < v['V'] < v['K']):
            raise ValueError('invalid scene')
    obj = None
    try:
        obj = _decode(text, arm)
        compiled = _compile(obj, states['start']['inputs'])
    except Problem as exc:
        cells = {key: grade11._invalid(grade11._error(exc)) for key in states}
        valid = False
    else:
        cells = {key: grade11._measure(compiled, obj, row) for key, row in states.items()}
        valid = True
    first = next((key for key, cell in cells.items() if not cell['ok']), None)
    return dict(format_ok=valid, expression=obj, states=cells, initial=cells['start']['ok'],
                available=all(cell['lo'] is not None for cell in cells.values()),
                final=first is None, first=first, reason=cells[first]['reason'] if first is not None else None)
