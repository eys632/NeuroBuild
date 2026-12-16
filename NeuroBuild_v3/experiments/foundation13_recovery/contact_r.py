"""Offline audit of the requested face distance from each measured endpoint."""
from fractions import Fraction
from math import isfinite

import paths_r
from schedule13 import ARMS, schedule


# Read the stored float exactly before adding or subtracting a component span.
# Otherwise a second rounding at the joint can change a comparison near tolerance.
TOLERANCE = Fraction(1e-9)


def _exact(value):
    if type(value) not in (int, float) or not isfinite(value):
        raise ValueError('non-numeric or non-finite coordinate')
    return Fraction(value)


def _contact(goal, spec):
    s, length, u, width, v = (_exact(goal['inputs'][k]) for k in 'SLUKV')
    if not 0 < u < length or not 0 < v < width:
        raise ValueError('invalid component lengths')
    seam = s + u
    end = seam + (length - u)
    ref = {'world.zero': 0, 'frame.min': s, 'frame.center': (s + end)/2,
           'frame.joint': seam, 'frame.max': end}[spec['base']]
    left, right = {'min': (0, width), 'center': (width/2, width/2),
                   'max': (width, 0), 'joint': (v, width-v)}[spec['align']]
    point = ref + _exact(spec['offset'])
    if _exact(goal['lo']) + left != point or _exact(goal['hi']) - right != point:
        raise ValueError('frozen ends disagree with the requested distance')
    return point, left, right


def _state(cell, contact, where):
    point, left, right = contact
    if cell['lo'] is None and cell['hi'] is None:
        if cell['size'] is not None:
            raise ValueError(('partial measurement', where))
        flags = (None, None, None, False)
    else:
        # Traverse the two pieces from opposite ends. Each distance must agree
        # with the requested gap, regardless of the command's chosen surfaces.
        low = abs(_exact(cell['lo']) + left - point) <= TOLERANCE
        high = abs(_exact(cell['hi']) - right - point) <= TOLERANCE
        width = abs(_exact(cell['size']) - left - right) <= TOLERANCE
        if not width:
            raise ValueError(('program-managed length changed', where))
        flags = (low, high, width, low and high)
    for key, expected in zip(('lo_ok', 'hi_ok', 'size_ok', 'ok'), flags):
        if cell[key] is not expected:
            raise ValueError(('geometry verdict', where, key))
    return flags[0] is not None, flags[-1]


def _counts(by_arm):
    # Only pairs with both observed intents are eligible. A missing request
    # changes the common support, not the number of failures.
    pairs = {}
    for arm, entries in by_arm.items():
        pairs[arm] = {(f, s): ok and entries[f, s, 'b']
                      for (f, s, i), ok in entries.items() if i == 'a' and (f, s, 'b') in entries}
    common = set.intersection(*(set(t) for t in by_arm.values()))
    joint = set.intersection(*(set(t) for t in pairs.values()))
    arms = {}
    for a, entries in by_arm.items():
        arms[a] = dict(n=len(entries), final=sum(entries.values()),
                       pair_n=len(pairs[a]), pairs=sum(pairs[a].values()),
                       common_final=sum(entries[k] for k in common),
                       common_pairs=sum(pairs[a][k] for k in joint))
    return dict(common_n=len(common), common_pair_n=len(joint), arms=arms)


def check_geometry(bundle, rows):
    """Check the closed prefix or complete joined trial in its frozen order."""
    if len(rows) not in (95, 288):
        raise ValueError('expected the closed prefix or joined trial')
    targets = {}
    for slot, row in zip(schedule()[:len(rows)], rows, strict=True):
        if any(row.get(k) != slot[k] for k in ('family', 'intent', 'seed', 'arm')) or any(
                k in row and row[k] != slot[k] for k in ('key', 'axis')):
            raise ValueError('reordered, missing or duplicate assignment')
        key = str(slot['family']), slot['intent']
        if key not in targets:
            f, i = key
            truth = bundle['truth'][f][i]
            if len(truth) != 17 or next(iter(truth)) != 'start':
                raise ValueError('incomplete reference states')
            targets[key] = {k: _contact(g, bundle['specs'][f][i]) for k, g in truth.items()}

    out = {}
    for mode in ('original', 'expanded'):
        n = measured = passed = successful = 0
        by_arm = {a: {} for a in ARMS}
        for row in rows:
            f, i, seed, arm = (row[k] for k in ('family', 'intent', 'seed', 'arm'))
            result = row[mode]
            expected = targets[str(f), i]
            cells = result['states']
            if cells.keys() != expected.keys():
                raise ValueError('incomplete measured states')
            first = None
            available = True
            for name, contact in expected.items():
                present, ok = _state(cells[name], contact, (mode, f, i, seed, arm, name))
                if present and result['format_ok'] is not True:
                    raise ValueError('measurement for rejected submission')
                n += 1
                measured += present
                passed += ok
                available &= present
                if not ok and first is None:
                    first = name
            won = first is None
            if (result['initial'] is not cells['start']['ok'] or result['available'] is not available
                    or result['first'] != first or result['final'] is not won):
                raise ValueError(('submission verdict', mode, f, i, seed, arm))
            by_arm[arm][f, seed, i] = won
            successful += won
        out[mode] = dict(states=n, measured=measured, passed=passed, submissions=len(rows),
                         successful=successful, **_counts(by_arm))
    return out
