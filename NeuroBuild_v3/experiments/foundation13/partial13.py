"""Separate offline description of the 95 confirmed trials. Never complete or send a plan."""
import argparse
from collections import Counter
import json
import os
from pathlib import Path
import sys

if __name__ == '__main__':
    sys.path.insert(0, str(Path(__file__).resolve().parent))

from paths13 import RUN
from grade13 import grade
from quote13 import transform
from ledger13 import save
from run13 import read_seal
from schedule13 import ARMS, TYPES, schedule
from stage10 import encode, exclusive, require, sha, source
from stats13 import compare, describe, diagnose

OBSERVED = 95
MODES = ('official', 'quoted')


def score_observed(records, bundle):
    """Use the sealed grade and diagnostics only on actual, journal-confirmed rows."""
    slots = schedule()[:OBSERVED]
    require(list(records) == [s['key'] for s in slots], 'not the confirmed prefix')
    rows = []
    for slot in slots:
        r = records[slot['key']]
        require(r['state']=='confirmed' and r['stage'] in ('ok', 'truncated'), 'technical hold')
        f, i, arm = str(slot['family']), slot['intent'], slot['arm']
        targets, spec = bundle['truth'][f][i], bundle['specs'][f]
        text = r['text']
        patch = transform(text, arm)
        body = patch['body']
        official = grade(text, arm, slot['axis'], targets)
        quoted = official if body == text else grade(body, arm, slot['axis'], targets)
        require(body == text or not official['format_ok'], 'changed valid submission')
        require(r['stage'] != 'truncated' or not text and not official['format_ok'], 'truncation')
        raw = bytearray(body.encode())
        for j, at in reversed(list(enumerate(patch['insertions']))):
            require(raw.pop(at+j)==34, 'quote offset')
        require(raw == text.encode(), 'irreversible edit')
        for g in (official, quoted):
            g['diagnosis'] = diagnose(g, targets, spec[i])
        usage = {k:r.get(k) for k in ('request_sha','response_sha','tokens_in','tokens_out','latency_ms')}
        rows.append(dict(**slot, **usage, raw=text, body=body, official=official, quoted=quoted,
                         patch=patch['insertions'], status=patch['status'], envelope=r['stage'],
                         before=sha(text.encode()), after=sha(body.encode()), edit=spec['edit'],
                         direction='positive' if spec[i]['offset']>0 else 'negative',
                         floor=spec[i]['base']=='world.zero', kind=TYPES[(int(f)-1)%4]))
    return rows


def subset(tables, keys):
    return {a:{k:table[k] for k in sorted(keys)} for a,table in tables.items()}


def summary(rows, mode):
    """Disclose each arm's observed denominator and restrict contrasts to common support."""
    slots = schedule()[:OBSERVED]
    require([{k:r[k] for k in slots[0]} for r in rows] == slots, 'reordered or incomplete')
    arms, individuals, pairs = {}, {}, {}
    for a in ARMS:
        group = [r for r in rows if r['arm']==a]
        one = individuals[a] = {(r['family'],r['intent']):r[mode]['final'] for r in group}
        both = pairs[a] = {f:one[f,'a'] and one[f,'b'] for f in range(1,13)
                           if (f,'a') in one and (f,'b') in one}
        arm = arms[a] = describe(group, mode)
        arm.update(pairs=sum(both.values()), pair_n=len(both),
                   by_family=[both.get(f) for f in range(1,13)])
        arm['subsets'] = {tag:describe([r for r in group if r[key]==v],mode)
                          for tag,key,v in [('positive','direction','positive'),('negative','direction','negative'),
                                            ('floor','floor',True),('mobile','floor',False)]}
        for field in ('tokens_in','tokens_out','latency_ms'):
            values = [r[field] for r in group if r[field] is not None]
            arm[field] = dict(n=len(values), sum=sum(values))
    common = set.intersection(*(set(t) for t in pairs.values()))
    individual = set.intersection(*(set(t) for t in individuals.values()))
    require(len(common) == 11 and len(individual) == 23, 'unexpected coverage')
    matched = subset(pairs, common)
    kinds = {}
    for j, kind in enumerate(TYPES):
        tab = subset(matched, [f for f in common if (f-1)%4 == j])
        kinds[kind] = dict(counts={a:sum(t.values()) for a,t in tab.items()}, contrasts=compare(tab))
    blocks = Counter()
    for j in range(0,len(rows),4):
        vs = [r[mode] for r in rows[j:j+4]]
        if len(vs) != 4:
            blocks['not_sent'] += 1
        elif not all(v['format_ok'] for v in vs):
            blocks['invalid'] += 1
        else:
            exprs = [v['expression'] for v in vs]
            blocks['valid'] += 1
            blocks['same_faces'] += int(len({(v['base'],v['align']) for v in exprs}) == 1)
            blocks['same_command'] += int(all(v==exprs[0] for v in exprs))
    return dict(arms=arms, matched={a:sum(t.values()) for a,t in matched.items()},
                common=sorted(common), pairs=compare(matched), by_type=kinds,
                individual=compare(subset(individuals, individual)), blocks=dict(blocks),
                omit={str(f):compare(subset(matched,common-{f})) for f in sorted(common)})


def main():
    from proof13 import read_prefix, verified
    os.umask(0o077)
    ap = argparse.ArgumentParser()
    ap.add_argument('action', choices=['grade','replay'])
    action = ap.parse_args().action
    with exclusive(RUN):
        seal, plan, bundle = read_seal()
        records = read_prefix(seal, plan)
        rows = score_observed({k:records[k] for k in list(plan)[2:2+OBSERVED]}, bundle)
        require(verified(seal, plan, rows)==source(RUN/'service-audit.json'), 'service audit drift')
        totals = {m:summary(rows, m) for m in MODES}
        result = dict(status='interrupted', complete=False, seal=seal, rows=rows, summary=totals,
                      unattempted=list(plan)[2+OBSERVED:], summary_sha256=sha(encode(totals)))
        blob = encode(result)
        first = RUN/'partial-primary.json'
        target = first if action=='grade' else RUN/'partial-replay.json'
        if action=='replay':
            require(source(first)==blob, 'partial replay mismatch')
        if not target.exists():
            save(target, blob)
        require(source(target)==blob, 'existing result changed')
        print(action, len(rows), 'observations', len(rows)*17, 'states per mode', sha(blob))
        print('summary', result['summary_sha256'])
        print('exploratory /11', {m:v['matched'] for m,v in totals.items()})


if __name__ == '__main__':
    main()
