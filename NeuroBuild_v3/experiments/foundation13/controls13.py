"""Offline reference submissions and geometric error controls for the sealed scenes."""
from collections import Counter
import json
from math import isclose

from grade13 import grade
from scenes13 import SCENES
from truth13 import ORDER, specs, table


# Each entry gives the two named faces and signed distance from the brief.
# The last column is a second hand solution for the global low end, in mm.
# These expressions are fixtures only. Neither the scorer nor the oracle needs them.
_HAND = {
    1: {'a': ('frame.joint', 'min', 180, 'S+U+180'),
        'b': ('frame.min', 'min', 560, 'S+560')},
    2: {'a': ('frame.max', 'joint', -420, 'S+L-420-V'),
        'b': ('frame.max', 'max', -160, 'S+L-160-K')},
    3: {'a': ('frame.joint', 'joint', 240, 'S+U+240-V'),
        'b': ('frame.center', 'center', 590, 'S+(L-K)/2+590')},
    4: {'a': ('frame.center', 'center', -340, 'S+(L-K)/2-340'),
        'b': ('frame.center', 'min', -660, 'S+L/2-660')},
    5: {'a': ('frame.joint', 'max', -140, 'S+U-140-K'),
        'b': ('frame.max', 'max', -1080, 'S+L-1080-K')},
    6: {'a': ('frame.min', 'joint', 650, 'S+650-V'),
        'b': ('frame.min', 'min', 410, 'S+410')},
    7: {'a': ('frame.joint', 'joint', -160, 'S+U-160-V'),
        'b': ('frame.min', 'min', -230, 'S-230')},
    8: {'a': ('frame.max', 'min', 130, 'S+L+130'),
        'b': ('frame.max', 'center', 360, 'S+L+360-K/2')},
    9: {'a': ('frame.joint', 'center', 260, 'S+U+260-K/2'),
        'b': ('frame.min', 'center', 1380, 'S+1380-K/2')},
    10: {'a': ('world.zero', 'joint', 1260, '1260-V'),
         'b': ('world.zero', 'max', 1930, '1930-K')},
    11: {'a': ('frame.joint', 'joint', -210, 'S+U-210-V'),
         'b': ('frame.max', 'max', -880, 'S+L-880-K')},
    12: {'a': ('frame.center', 'max', -280, 'S+L/2-280-K'),
         'b': ('frame.center', 'center', -620, 'S+(L-K)/2-620')},
}


def _named(family, intent, arm, reverse=False):
    if arm not in ('A', 'B', 'C', 'D'):
        raise ValueError('arm')
    base, align, d, _ = _HAND[family][intent]
    offset = -d if reverse else d
    if base == 'frame.joint' and arm in 'AC':
        base, offset = 'frame.min', f'{offset}+U'
    if align == 'joint' and arm in 'AB':
        align, offset = 'min', f'{offset}-V'
    return dict(base=base, align=align, offset=offset)


def normal(family, intent, arm):
    """Use the named faces where available and compensate for inaccessible ones."""
    return _named(family, intent, arm)


def _global(offset, align='min'):
    return dict(base='world.zero', align=align, offset=offset)


def _fixtures(f, i, arm, pair):
    """Yield the submitted expression and its predicted translation error in mm."""
    ref, target, d, lo = _HAND[f][i]
    direct = normal(f, i, arm)
    other = 'b' if i == 'a' else 'a'
    initial = pair[i]['start']['lo']
    yield 'normal', direct, lambda x: 0
    # Keep the floor task's alternate distinct even when the target joint is hidden.
    alternative = _global(lo + '+K/2', 'center') if ref == 'world.zero' else _global(lo)
    yield 'alternative', alternative, lambda x: 0

    # Using a low-end formula for the middle or far end subtracts the width again.
    yield 'double_half', _global(lo, 'center'), lambda x: -x['K']/2
    yield 'double_full', _global(lo, 'max'), lambda x: -x['K']
    yield 'wrong_span', _global(lo + '+L', 'max'), lambda x: x['L']-x['K']
    yield 'reverse_distance', _named(f, i, arm, reverse=True), lambda x: -2*d
    if ref == 'world.zero':
        yield 'follow_frame', dict(direct, base='frame.min'), lambda x: x['S']
    else:
        yield 'omit_origin', _global(lo + '-S'), lambda x: -x['S']
    if ref == 'frame.joint':
        yield 'double_U', dict(direct, offset=f"({direct['offset']})+U"), lambda x: x['U']
        yield 'U_as_V', _global(lo.replace('U', 'V')), lambda x: x['V']-x['U']
    if target == 'joint':
        yield 'double_V', dict(direct, offset=f"({direct['offset']})-V"), lambda x: -x['V']
        yield 'V_as_U', _global(lo.replace('V', 'U')), lambda x: x['V']-x['U']
    yield 'fixed_low', _global(initial), None
    yield 'swapped', normal(f, other, arm), None


def _case(f, i, arm, edit, pair, kind, expression, shift):
    truth = pair[i]
    result = grade(json.dumps(expression, allow_nan=False), arm, SCENES[f]['axis'], truth)
    case = dict(family=f, intent=i, arm=arm, kind=kind, expression=expression, edit=edit)
    if not result['format_ok'] or not result['available'] or tuple(result['states']) != ORDER:
        raise ValueError(('control must compute in every state', case))
    states = {}
    for name, goal in truth.items():
        inputs = goal['inputs']
        target = [goal['lo'], goal['hi']]
        if kind == 'swapped':
            other = pair['b' if i == 'a' else 'a'][name]
            expected = [other['lo'], other['hi']]
        elif kind == 'fixed_low':
            low = truth['start']['lo']
            expected = [low, low+inputs['K']]
        else:
            expected = [x+shift(inputs) for x in target]
        cell = result['states'][name]
        actual = [cell['lo'], cell['hi']]
        ok = all(isclose(a, t, rel_tol=0, abs_tol=1e-9) for a, t in zip(actual, target))
        if cell['ok'] != ok or ok != (expected == target) or any(
                not isclose(a, e, rel_tol=0, abs_tol=1e-9) for a, e in zip(actual, expected)):
            raise ValueError(('control boundary or verdict', case, name, actual, expected, target))
        states[name] = dict(target=target, expected=expected, actual=actual, ok=ok)
    first = next((name for name in ORDER if not states[name]['ok']), None)
    success = kind in ('normal', 'alternative')
    if (first is None) != success or result['first'] != first or result['final'] != success \
            or result['initial'] != (success or kind in ('fixed_low', 'swapped')):
        raise ValueError(('control outcome', case, first))
    if kind == 'swapped' and states[edit]['ok']:
        raise ValueError(('paired intent not distinguished', case))
    return dict(case, first=first, states=states)


def check():
    """Return JSON evidence for each independent arm, intent, fixture and edit."""
    frozen, labels = table(), specs()
    cases, counts, state_counts = [], Counter(), {}
    for f, intents in _HAND.items():
        pair, label = frozen[str(f)], labels[str(f)]
        for i in intents:
            if label[i] != normal(f, i, 'D'):
                raise ValueError(('named faces disagree with brief', f, i))
            for arm in 'ABCD':
                for kind, expr, shift in _fixtures(f, i, arm, pair):
                    case = _case(f, i, arm, label['edit'], pair, kind, expr, shift)
                    cases.append(case)
                    counts[kind] += 1
                    totals = state_counts.setdefault(kind, {'pass': 0, 'fail': 0})
                    for row in case['states'].values():
                        totals['pass' if row['ok'] else 'fail'] += 1
    return dict(counts=dict(counts), state_counts=state_counts, cases=cases)
