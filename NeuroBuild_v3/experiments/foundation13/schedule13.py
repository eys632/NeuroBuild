"""Each axis has all 24 permutations. Rotate both task and intent order."""
from collections import Counter
from itertools import permutations

ARMS = 'ABCD'
SEEDS = (101,202,303)
TYPES = ('frame','target','both','control')
ORDERS = tuple(''.join(p) for p in permutations(ARMS))


def schedule():
    rows = []
    for j, seed in enumerate(SEEDS):
        for i in range(12):
            family = 1+(5*i+7*j) % 12
            axis, kind = divmod(family-1, 4)
            for bit in ((i+j+axis)%2, (i+j+axis+1)%2):
                intent = 'ab'[bit]
                order = ORDERS[((kind*6+bit*3+j)*7+5*axis) % 24]
                for arm in order:
                    rows.append(dict(key=f'f{family}-{intent}-{seed}-{arm}', family=family,
                                     intent=intent, seed=seed, arm=arm, axis='XYZ'[axis]))
    return rows


def check(rows):
    orders = Counter()
    if len(rows) != 288 or len({r['key'] for r in rows}) != 288:
        raise ValueError('allocation')
    for i in range(0, len(rows), 4):
        block = rows[i:i+4]
        if len({(s['family'],s['intent'],s['seed']) for s in block}) != 1:
            raise ValueError('mixed block')
        orders[block[0]['axis'], ''.join(r['arm'] for r in block)] += 1
    if orders != {(x,o):1 for x in 'XYZ' for o in ORDERS}:
        raise ValueError('unbalanced orders')
    return {o:sum(orders[x,o] for x in 'XYZ') for o in ORDERS}
