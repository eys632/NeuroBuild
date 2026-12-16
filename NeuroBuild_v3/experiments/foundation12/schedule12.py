"""Every family sees every permutation once. No schedule metadata in the messages."""
from collections import Counter
from itertools import permutations

import paths12
import design10
from input12 import axes

ORDERS = ('ABC', 'ACB', 'BCA', 'CBA', 'CAB', 'BAC')


def schedule():
    result = []
    for source in design10.schedule()[:72:2]:
        f, i, s = (source[k] for k in ('family', 'intent', 'seed'))
        order = ORDERS[(f-1 + int(i == 'b') + 2*design10.SEEDS.index(s)) % 6]
        for a in order:
            result.append(dict(key=f'f{f}-{i}-{s}-{a}', family=f, intent=i, seed=s, arm=a, axis=axes[f]))
    return result


def balance(slots):
    if len(slots) != 108 or slots != schedule():
        raise ValueError('bad assignment list')
    blocks = [(r['family'], r['intent'], r['seed'], ''.join(v['arm'] for v in slots[j:j+3]))
              for j, r in enumerate(slots) if j % 3 == 0]
    orders = {''.join(p) for p in permutations('ABC')}
    for n, values, count in ((0, range(1, 7), 1), (1, 'ab', 3), (2, design10.SEEDS, 2)):
        for v in values:
            if Counter(b[3] for b in blocks if b[n] == v) != dict.fromkeys(orders, count):
                raise ValueError('unbalanced strata')
    for f in range(1, 7):
        for i in 'ab':
            for pos in range(3):
                if {o[pos] for k, a, _, o in blocks if f == k and i == a} != set('ABC'):
                    raise ValueError('unbalanced position')
    return dict(Counter(b[3] for b in blocks))
