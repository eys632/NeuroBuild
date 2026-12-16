"""Counterbalance the four treatments within each private matched block."""
from collections import Counter
from itertools import permutations

import paths11
import design10
from input11 import axes

ORDERS = ('ABDC', 'BCAD', 'CDBA', 'DACB')


def schedule():
    result = []
    for row in design10.schedule()[:72:2]:
        f, i, seed = (row[k] for k in ('family', 'intent', 'seed'))
        index = (2*(f-1) + int(i == 'b') + design10.SEEDS.index(seed)) % 4
        for a in ORDERS[index]:
            result.append(dict(key=f'f{f}-{i}-{seed}-{a}', family=f, intent=i, seed=seed,
                               arm=a, axis=axes[f]))
    return result


def balance(slots):
    orders = [''.join(r['arm'] for r in slots[j:j+4]) for j in range(0, len(slots), 4)]
    if slots != schedule() or Counter(orders) != {s: 9 for s in ORDERS}:
        raise ValueError('assignment')
    pairs = [''.join(p) for p in permutations('ABCD', 2)]
    counts = dict(position={k: [sum(s[j] == k for s in orders) for j in range(4)] for k in 'ABCD'},
                  adjacent={k: sum(k in s for s in orders) for k in pairs},
                  earlier={a+b: sum(s.index(a) < s.index(b) for s in orders) for a, b in pairs})
    if (any(v != [9]*4 for v in counts['position'].values())
            or set(counts['adjacent'].values()) != {9} or set(counts['earlier'].values()) != {18}):
        raise ValueError('unbalanced order')
    return counts
