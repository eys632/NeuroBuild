"""Offline check of the requested gap from each observed end. No expression evaluation."""
from fractions import Fraction
from itertools import product


def _contact(values, spec):
    # Retain the exact stored numbers when moving from an end to the named face.
    s, length, u, width, v = (Fraction(values[k]) for k in 'SLUKV')
    if not 0 < u < length or not 0 < v < width:
        raise ValueError('invalid member lengths')
    seam = s + u
    end = seam + (length - u)
    reference = {'world.zero': 0, 'frame.min': s, 'frame.center': (s + end)/2,
                 'frame.joint': seam, 'frame.max': end}[spec['base']]
    left, right = {'min': (0, width), 'center': (width/2, width/2),
                   'max': (width, 0), 'joint': (v, width-v)}[spec['align']]
    return reference + spec['offset'], left, right


def check_geometry(bundle, rows):
    """Audit both modes against the sealed scene, without reading model commands."""
    seeds = (101,)
    slots = set(product(range(1, 13), 'ab', seeds, 'ABCD')) - {(8, 'b', 101, 'D')}
    ids = [(r['family'], r['intent'], r['seed'], r['arm']) for r in rows]
    if len(ids) != 95 or set(ids) != slots:
        raise ValueError('incomplete or duplicate geometry assignments')
    out = {}
    for mode in ('official', 'quoted'):
        n = measured = passed = 0
        wins = set()
        for slot, row in zip(ids, rows):
            f, intent, seed, arm = slot
            truth = bundle['truth'][str(f)][intent]
            spec = bundle['specs'][str(f)][intent]
            result = row[mode]
            cells = result['states']
            if len(truth) != 17 or truth.keys() != cells.keys():
                raise ValueError(('state coverage', mode, slot))
            first = None
            available = True
            for name, goal in truth.items():
                point, left, right = _contact(goal['inputs'], spec)
                if goal['lo'] + left != point or goal['hi'] - right != point:
                    raise ValueError(('reference gap', slot, name))
                cell = cells[name]
                lo, hi = cell['lo'], cell['hi']
                n += 1
                if lo is None and hi is None:
                    available = ok = False
                else:
                    if not result['format_ok'] or any(type(x) not in (int, float) for x in (lo, hi)):
                        raise ValueError(('invalid measurement', mode, slot, name))
                    measured += 1
                    # Computing the contact from either end tests each bound separately.
                    errors = (Fraction(lo)+left-point, Fraction(hi)-right-point)
                    ok = all(abs(e) <= 1e-9 for e in errors)
                if ok is not cell['ok']:
                    raise ValueError(('gap verdict', mode, slot, name))
                passed += ok
                if not ok and first is None:
                    first = name
            if (result['initial'] is not cells['start']['ok'] or result['available'] is not available
                    or result['first'] != first or result['final'] is not (first is None)):
                raise ValueError(('submission verdict', mode, slot))
            if first is None:
                wins.add(slot)
        out[mode] = dict(states=n, measured=measured, passed=passed, submissions=len(ids),
                         successful=len(wins), arms={
                             a: dict(final=sum(slot[3] == a for slot in wins),
                                     pairs=sum(all((f, i, s, a) in wins for i in 'ab')
                                               for f, s in product(range(1, 13), seeds)))
                             for a in 'ABCD'})
    return out
