"""Counterfactual policy check. The generation arm and submitted text never change."""
from collections import Counter
import math
import json

import paths_r
from grade13 import grade, close
from contact_r import check_geometry
from schedule13 import ARMS, schedule
from stage10 import encode, require, sha
from stats13 import compare
from stats11 import contrast

MODES = ('original','expanded')


def rescore(bundle, records, previous):
    slots = schedule()
    require(len(records) in (95,288) and list(records)==[r['key'] for r in slots[:len(records)]],
            'observations out of order')
    require(len(previous)==95, 'missing original grades')
    out = []
    for j,(s,(key, record)) in enumerate(zip(slots[:len(records)],records.items(),strict=True)):
        require(record['state']=='confirmed' and record['stage'] in ('ok','truncated'), 'unconfirmed record')
        text = record['text']
        require(record['stage']!='truncated' or text=='', 'truncated envelope')
        digest = sha(text.encode())
        f,i,arm = str(s['family']),s['intent'],s['arm']
        truth = bundle['truth'][f][i]
        original = grade(text, arm, s['axis'], truth)
        expanded = grade(text, 'D', s['axis'], truth)
        if j<95:
            old = previous[j]
            expected = {k:v for k,v in old['official'].items() if k!='diagnosis'}
            require(old['key']==key and old['before']==digest and old['raw']==text
                    and old['request_sha']==record['request_sha'] and old['response_sha']==record['response_sha'] and encode(original)==encode(expected),
                    'p01 baseline mismatch')
        require(digest==sha(record['text'].encode()), 'response changed')
        if original['format_ok'] or arm=='D':
            require(encode(original)==encode(expanded), 'formerly valid or D grade changed')
        violation = original['reason'] in ('syntax: unknown base','syntax: unknown alignment')
        outcome = None
        if violation:
            outcome = ('recovered' if expanded['final'] else
                       'coordinates' if expanded['available'] else 'format_or_calculation')
        out.append(dict(**s, source='p01' if j<95 else 'r01', text=text, text_sha=digest,
                        response_sha=record['response_sha'], request_sha=record['request_sha'],
                        original=original, expanded=expanded, outcome=outcome))
    return out


def _object(text):
    """JSON identity is independent of vocabulary and scalar compilation."""
    def unique(items):
        if len(items)!=len(dict(items)):
            raise ValueError('duplicate key')
        return dict(items)

    def finite(token):
        value = float(token)
        if not math.isfinite(value):
            raise ValueError('nonfinite')
        return value

    try:
        obj = json.loads(text, object_pairs_hook=unique, parse_float=finite, parse_constant=finite)
    except (ValueError, RecursionError, OverflowError):
        return None
    if type(obj) is dict and set(obj)=={'base','align','offset'} and all(
            type(obj[k]) is str for k in ('base','align')) and type(obj['offset']) in (int,float,str):
        return obj
    return None


def equivalence(left, right):
    """No inference of equality from matching labels or a pair of failed parses."""
    raw = left['text'].encode()==right['text'].encode()
    one, two = left['expanded'], right['expanded']
    x, y = _object(left['text']), _object(right['text'])
    comparable = x is not None and y is not None
    equal = x==y if comparable else None
    same_type = type(x['offset'])==type(y['offset']) if comparable else None
    same_location = None
    if one['available'] and two['available']:
        same_location = all(close(cell[e],two['states'][k][e])
                            for k,cell in one['states'].items() for e in ('lo','hi'))
    return dict(raw=raw, object=equal, offset_type=same_type,
                typed_object=(equal and same_type) if comparable else None, location=same_location)


def blocks(rows):
    result = {}
    for j in range(0,len(rows),4):
        part = rows[j:j+4]
        if len(part)!=4:
            continue
        by_arm = {r['arm']:r for r in part}
        key = str(part[0]['family'])+part[0]['intent']+'-'+str(part[0]['seed'])
        checks = {a:equivalence(by_arm[a],by_arm['D']) for a in 'ABC'}
        common = {}
        for field in checks['A']:
            vals = [c[field] for c in checks.values()]
            common[field] = False if False in vals else None if None in vals else True
        result[key] = dict(valid=all(r['original']['format_ok'] for r in part),
                           comparisons=checks, **common)
    return result


def tables(rows, mode):
    one = {a:{(r['family'],r['intent'],r['seed']):r[mode]['final']
              for r in rows if r['arm']==a} for a in ARMS}
    pairs = {a:{(f,s):v and g[f,'b',s] for (f,i,s),v in g.items() if i=='a' and (f,'b',s) in g}
             for a,g in one.items()}
    def common(t):
        keys = sorted(set.intersection(*(set(g) for g in t.values())))
        return {a:{k:g[k] for k in keys} for a,g in t.items()}
    return common(one), common(pairs)


def describe(rows, bundle):
    audit = check_geometry(bundle, rows)
    tab = {}
    for m in MODES:
        ind, pairs = tables(rows,m)
        tab[m] = pairs
        totals = audit[m]
        totals['individual'] = compare(ind)
        totals['pairs'] = compare(pairs)
        for a in ARMS:
            require(sum(ind[a].values())==totals['arms'][a]['common_final']
                    and sum(pairs[a].values())==totals['arms'][a]['common_pairs'], 'contact recount')
    a,x,d = tab['original']['A'],tab['expanded']['A'],tab['original']['D']
    steps = dict(total=contrast(d,a), menu=contrast(x,a), residual=contrast(d,x))
    require(steps['total']['delta']==steps['menu']['delta']+steps['residual']['delta'], 'decomposition')
    cases = [dict(family=f,seed=s,a=a[f,s],x=x[f,s],d=d[f,s]) for f,s in a]
    same = blocks(rows)
    equal = [k for k,v in same.items() if v['object']]
    return dict(audit=audit, decomposition=steps, cases=cases, blocks=same, identical=equal,
                all_valid_identical=[k for k in equal if same[k]['valid']],
                difference=[k for k in equal if not same[k]['valid']],
                violations=dict(Counter(r['outcome'] for r in rows if r['outcome'])),
                inputs=sha(encode([[r['key'],r['response_sha'],r['text_sha']] for r in rows])))
