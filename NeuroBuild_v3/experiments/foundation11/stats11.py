"""Predeclared summaries of matched assignments, never independent edit counts."""
from collections import Counter
from itertools import product
from statistics import median

import paths11
import schedule11
from grade11 import close, grade
from stage10 import require

ARMS = 'ABCD'
FAMILIES = range(1, 7)
SEEDS = (101, 202, 303)
CONTRASTS = ('BA', 'DC', 'CA', 'DB')


def same(a, b):
    return all(a[k] is not None and b[k] is not None and close(a[k], b[k]) for k in ('lo', 'hi'))


def measurements(states, verdict):
    results = verdict['states']
    # Repeated restored states are checked but never gain another vote.
    unique = {}
    for k, row in states.items():
        unique.setdefault(tuple(row['inputs'].items()), k)
    changed = [k for k in unique.values() if not same(states[k], states['start'])]
    matches = [k for k in changed if same(results[k], results['start'])]
    evaluable = all(r['lo'] is not None for r in results.values())
    result = dict(evaluable=evaluable, change_required=bool(changed),
                  fixed_states=matches, fixed_any=verdict['initial'] and bool(matches),
                  fixed_all=verdict['initial'] and bool(changed) and len(matches) == len(changed),
                  lost=verdict['initial'] and not verdict['final'])
    for field in ('lo', 'size'):
        result[field+'_all'] = evaluable and all(r[field+'_ok'] for r in results.values())
    result['component'] = ('unavailable' if not evaluable else 'pass' if verdict['final']
                           else 'both_within' if result['lo_all'] and result['size_all']
                           else 'size_only' if result['size_all'] else 'start_only' if result['lo_all']
                           else 'neither')
    return result


def choices(s, states, verdict, detail):
    """Descriptive comparison to one frame. Never part of the verdict."""
    if s['arm'] not in 'BD' or not detail['evaluable']:
        return None
    from controls11 import RELATION
    from stage10 import encode
    example = RELATION[s['family'], s['intent']]
    reference = grade(encode(example).decode(), s['arm'], s['axis'], states)
    require(reference['final'], 'reference frame')
    chosen = verdict['states']
    same_fields = {field: all(close(r[field], reference['states'][k][field]) for k, r in chosen.items())
                   for field in ('base', 'offset', 'size')}
    align = chosen['start']['align']
    same_fields['align'] = align == example['align']
    zero = all(close(r['offset'], 0) for r in chosen.values())
    exact = all(same_fields.values())
    return dict(align=align, min_zero=align == 'min' and zero, same=same_fields,
                reference=exact, alternative=verdict['final'] and not exact)


def score(records, truth):
    out = []
    for s in schedule11.schedule():
        row = records[s['key']]
        require(row['state'] == 'confirmed' and row['stage'] in ('ok', 'truncated'), 'technical hold')
        states = truth[str(s['family'])][s['intent']]
        verdict = grade(row['text'], s['arm'], s['axis'], states)
        detail = measurements(states, verdict)
        cost = {k: row.get(k) for k in ('tokens_in', 'tokens_out', 'latency_ms')}
        out.append(dict(**s, **verdict, **detail, **cost, choices=choices(s, states, verdict, detail),
                        response_sha=row['response_sha'], request_sha=row['request_sha'],
                        envelope=row['stage']))
    return out


def counts(rows):
    tallies = {k: sum(r[k] for r in rows) for k in ('format_ok', 'initial', 'final', 'lost',
               'fixed_any', 'fixed_all', 'evaluable')}
    tallies['retention'] = tallies['final']/tallies['initial'] if tallies['initial'] else None
    tallies['eligible'] = sum(r['initial'] and r['change_required'] for r in rows)
    tallies['components'] = dict(Counter(r['component'] for r in rows))
    for k in ('tokens_in', 'tokens_out', 'latency_ms'):
        values = [r[k] for r in rows if r[k] is not None]
        tallies[k] = dict(n=len(values), total=sum(values) if values else None,
                          median=median(values) if values else None)
    choices = [r['choices'] for r in rows if r['choices']]
    if choices:
        tallies['choices'] = dict(n=len(choices), align=dict(Counter(c['align'] for c in choices)),
            fields={k: sum(c['same'][k] for c in choices) for k in ('base', 'align', 'offset', 'size')},
            **{k: sum(c[k] for c in choices) for k in ('min_zero', 'reference', 'alternative')},
            min_zero_pass=sum(r['final'] and r['choices']['min_zero'] for r in rows if r['choices']))
    return tallies


def contrast(left, right):
    # left minus right, keyed by identical family, seed and (if individual) intent.
    require(left.keys() == right.keys(), 'different matched sets')
    recovered = [k for k in left if left[k] and not right[k]]
    lost = [k for k in left if right[k] and not left[k]]
    delta = len(recovered) - len(lost)
    return dict(n=len(left), delta=delta, pp=100*delta/len(left), recovered=recovered, lost=lost,
                both=sum(left[k] and right[k] for k in left),
                neither=sum(not left[k] and not right[k] for k in left))


def summary(rows):
    expected = schedule11.schedule()
    require([{k: r[k] for k in expected[0]} for r in rows] == expected,
            'incomplete or reordered results')
    arms, pairs, singles = {}, {}, {}
    for a in ARMS:
        group = [r for r in rows if r['arm'] == a]
        single = singles[a] = {(r['family'], r['intent'], r['seed']): r['final'] for r in group}
        pair = pairs[a] = {(f, s): single[f, 'a', s] and single[f, 'b', s]
                           for f, s in product(FAMILIES, SEEDS)}
        kinds = [sum(pair[f, s] for s in SEEDS) for f in FAMILIES]
        arms[a] = dict(**counts(group), pairs=sum(kinds), by_family=kinds, any=sum(bool(n) for n in kinds),
                       all_seeds=kinds.count(3), omit=[sum(kinds)-n for n in kinds])
    def compare(table):
        result = {a+b: contrast(table[a], table[b]) for a, b in CONTRASTS}
        change = result['DC']['delta'] - result['BA']['delta']
        result['interaction'] = dict(delta=change, pp=100*change/result['BA']['n'])
        return result
    return dict(arms=arms, pair=compare(pairs), individual=compare(singles))
