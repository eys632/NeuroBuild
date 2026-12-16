"""Frozen comparisons. The matched unit is a family and seed, not a state."""
from collections import Counter
from itertools import product
import re
from statistics import median

import paths12
from grade12 import PRIMARY, MOVED, grade, close
from history12 import displacements, equal_intervals
from schedule12 import schedule
from stage10 import require
from stats11 import contrast
from truth12 import SHIFTS

ARMS = 'ABC'
COMPARISONS = ('CA', 'BA', 'CB')
KINDS = range(1, 7)
SEEDS = (101, 202, 303)


def subset(states, keys):
    return {k: states[k] for k in keys}


def differences(rows, old, new):
    return {k: rows[new][k]-rows[old][k] for k in ('base', 'offset', 'lo', 'hi')}


def cancels(d):
    return not close(d['base'], 0) and close(d['base']+d['offset'], 0)


def diagnostics(slot, verdict, truth):
    states = verdict['states']
    main = subset(states, PRIMARY)
    available = all(v['lo'] is not None for v in main.values())
    moved_available = all(states[k]['lo'] is not None for k in MOVED)
    valid = available and moved_available
    delta = displacements(main, subset(truth, PRIMARY))
    shape = available and all(v['size_ok'] for v in main.values())
    changes = available and all(x['ok'] for x in delta.values())
    origin = main['start']
    shift = origin['lo']-truth['start']['lo'] if available else None
    same_shift = available and not close(shift, 0) and all(
        close(v[d]-truth[k][d], shift) for k, v in main.items() for d in ('lo', 'hi'))
    shifts = {k: differences(states, parent, k) for k, (parent, _) in SHIFTS.items()} if valid else {}
    dx = differences(main, 'start', 'x') if available else {}
    motion_ok = valid and all(close(d[side], truth[k][side]-truth[SHIFTS[k][0]][side])
                              for k, d in shifts.items() for side in ('lo', 'hi'))
    submission = verdict['expression'] if verdict['format_ok'] else {}
    uses = [k for k in ('base', 'offset', 'size')
            if re.search(r'(?<![A-Za-z0-9_])S(?![A-Za-z0-9_])', str(submission.get(k, '')))]
    anchor = submission.get('base') if slot['arm'] == 'C' else None
    zero = anchor == 'world.zero'
    return dict(available=available, moved_available=moved_available, available17=valid, delta=delta,
                size_only=shape and not verdict['final'], delta_ok=changes,
                delta_after_miss=changes and not verdict['initial'], constant=same_shift,
                translation=shift if same_shift else None, dx=dx, motion=shifts, motion_ok=motion_ok,
                world_case=slot['family'] == 5 and slot['intent'] == 'b',
                uses_s=uses, anchor=anchor, zero=zero, zero_min=zero and submission['align'] == 'min',
                cancel_x=available and cancels(dx), cancel_s=valid and all(map(cancels, shifts.values())))


def score(records, truth):
    rows = []
    for slot in schedule():
        raw = records[slot['key']]
        require(raw['state'] == 'confirmed' and raw['stage'] in ('ok', 'truncated'), 'technical hold')
        targets = truth[str(slot['family'])][slot['intent']]
        verdict = grade(raw['text'], slot['arm'], slot['axis'], targets)
        usage = {k: raw.get(k) for k in ('tokens_in', 'tokens_out', 'latency_ms')}
        rows.append(dict(**slot, **verdict, **diagnostics(slot, verdict, targets), **usage,
                         response_sha=raw['response_sha'], request_sha=raw['request_sha'], envelope=raw['stage']))
    return rows


def tally(group):
    counts = {k: sum(r[k] for r in group) for k in (
        'format_ok', 'initial', 'final', 'moved', 'all17', 'available', 'moved_available', 'available17',
        'size_only', 'delta_ok', 'delta_after_miss', 'constant', 'motion_ok', 'zero', 'zero_min',
        'cancel_x', 'cancel_s')}
    counts.update(retention=counts['final']/counts['initial'] if counts['initial'] else None,
                  uses_s=sum(bool(r['uses_s']) for r in group),
                  anchors=dict(Counter(r['anchor'] for r in group if r['anchor'])),
                  edit_loss=counts['initial']-counts['final'], move_loss=counts['final']-counts['all17'])
    for field in ('tokens_in', 'tokens_out', 'latency_ms'):
        values = [r[field] for r in group if r[field] is not None]
        counts[field] = dict(n=len(values), total=sum(values), median=median(values) if values else None)
    return counts


def summary(rows):
    expected = schedule()
    require([{k: r[k] for k in expected[0]} for r in rows] == expected, 'incomplete or reordered')
    arms, contrasts = {}, {}
    for arm in ARMS:
        group = [r for r in rows if r['arm'] == arm]
        arms[arm] = tally(group)
        index = {(r['family'], r['seed'], r['intent']): r for r in group}
        equal, denominator = [], 0
        for f, s in product(KINDS, SEEDS):
            a, b = (index[f, s, i] for i in 'ab')
            if a['available'] and b['available']:
                denominator += 1
                if equal_intervals(*(subset(x['states'], PRIMARY) for x in (a, b))):
                    equal.append([f, s])
        arms[arm].update(identical_pairs=equal, computable_pairs=denominator)
    for test, suffix in (('initial', '_initial'), ('final', ''), ('moved', '4'), ('all17', '17')):
        individuals, pairs = {}, {}
        for arm in ARMS:
            one = individuals[arm] = {(r['family'], r['intent'], r['seed']): r[test]
                                      for r in rows if r['arm'] == arm}
            both = pairs[arm] = {(f, s): one[f, 'a', s] and one[f, 'b', s] for f, s in product(KINDS, SEEDS)}
            kinds = [sum(both[f, s] for s in SEEDS) for f in KINDS]
            stats = dict(pairs=sum(kinds), by_family=kinds, any=sum(bool(n) for n in kinds),
                         all_seeds=kinds.count(3), omit=[sum(kinds)-n for n in kinds])
            arms[arm].update({k+suffix: v for k, v in stats.items()})
        contrasts[test] = {unit: {a+b: contrast(table[a], table[b]) for a, b in COMPARISONS}
                           for unit, table in (('individual', individuals), ('pair', pairs))}
    return dict(arms=arms, comparisons=contrasts)
