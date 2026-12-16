"""Predefined matched comparisons. Official and reversible quoting paths never pool."""
from collections import Counter
from itertools import product
from statistics import median

import paths13
from grade13 import grade, close
from quote13 import transform
from schedule13 import ARMS, TYPES, SEEDS, schedule
from stats11 import contrast
from stage10 import encode, sha, require

COMPARISONS = ('DA','BA','DC','CA','DB')
FAMILIES = range(1,13)
DIRECT = ('S','L','U','K','V','reverse_U','reverse_V','UV','LK','all')


def diagnose(r, targets, requested):
    obj = r['expression'] if r['format_ok'] else None
    same_base = bool(obj and obj['base']==requested['base'])
    same_align = bool(obj and obj['align']==requested['align'])
    same_gap = r['available'] and all(close(v['offset'],requested['offset']) for v in r['states'].values())
    out = dict(same_base=same_base, same_align=same_align, same_gap=same_gap,
               direct=same_base and same_align and same_gap,
               alternate=r['final'] and not (same_base and same_align and same_gap),
               edit_loss=r['initial'] and not r['final'], doubled=[], slopes={})
    if r['available']:
        # Isolate the submitted gap's response to independent changes. Double counting
        # is flagged only for the same signed contribution and wrong endpoint motion.
        zero = r['states']['start']
        for x in ('U','V','K'):
            keys = [x,'reverse_'+x] if x in 'UV' else [x]
            dup = True
            for k in keys:
                obs = r['states'][k]
                dx = targets[k]['inputs'][x]-targets['start']['inputs'][x]
                dg = (obs['offset']-zero['offset'])/dx
                implicit = (obs['lo']-zero['lo'])/dx-dg
                wanted = (targets[k]['lo']-targets['start']['lo'])/dx
                out['slopes'][k] = dict(gap=dg, automatic=implicit, wanted=wanted,
                                         compensates=not close(dg,0) and close(implicit+dg,wanted))
                dup &= not close(implicit,0) and close(implicit,dg) and not close(implicit+dg,wanted)
            if dup:
                out['doubled'].append(x)
    return out


def score(records, bundle):
    rows = []
    for slot in schedule():
        key, f, i, a = slot['key'],str(slot['family']),slot['intent'],slot['arm']
        record = records[key]
        require(record['state']=='confirmed' and record['stage'] in ('ok','truncated'), 'technical hold')
        targets = bundle['truth'][f][i]
        spec = bundle['specs'][f]
        text = record['text']
        patch = transform(text,a)
        body = patch['body']
        official = grade(text,a,slot['axis'],targets)
        if record['stage']=='truncated':
            require(not text and not official['format_ok'], 'truncated envelope')
        quoted = official if body==text else grade(body,a,slot['axis'],targets)
        require(not official['format_ok'] or body==text, 'changed valid submission')
        raw = bytearray(body.encode())
        for j,at in reversed(list(enumerate(patch['insertions']))):
            require(raw.pop(at+j)==34,'quote position')
        require(raw==text.encode(),'irreversible patch')
        for r in (official,quoted):
            if 'diagnosis' not in r:
                r['diagnosis'] = diagnose(r,targets,spec[i])
        usage = {k:record.get(k) for k in ('request_sha','response_sha','tokens_in','tokens_out','latency_ms')}
        rows.append(dict(**slot,**usage,raw=text,body=body,official=official,quoted=quoted,
                         patch=patch['insertions'],status=patch['status'],envelope=record['stage'],
                         before=sha(text.encode()),after=sha(body.encode()),edit=spec['edit'],
                         direction='positive' if spec[i]['offset']>0 else 'negative',
                         floor=spec[i]['base']=='world.zero',kind=TYPES[(int(f)-1)%4]))
    return rows


def describe(group, mode):
    verdicts = [r[mode] for r in group]
    diag = [v['diagnosis'] for v in verdicts]
    counts = {k:sum(v[k] for v in verdicts) for k in ('format_ok','available','initial','final')}
    counts.update({k:sum(d[k] for d in diag) for k in
                   ('same_base','same_align','same_gap','direct','alternate','edit_loss')})
    counts['n'] = len(group)
    counts['by_edit'] = {k:sum(v['states'][k]['ok'] for v in verdicts) for k in DIRECT}
    counts['both_U'] = sum(v['states']['U']['ok'] and v['states']['reverse_U']['ok'] for v in verdicts)
    counts['both_V'] = sum(v['states']['V']['ok'] and v['states']['reverse_V']['ok'] for v in verdicts)
    counts['distinguish'] = sum(r[mode]['states'][r['edit']]['ok'] for r in group)
    counts['doubled'] = {x:sum(x in d['doubled'] for d in diag) for x in 'UVK'}
    counts['gap_compensation'] = {x:sum(d['slopes'].get(x,{}).get('compensates',False) for d in diag) for x in 'UVK'}
    counts['commands'] = dict(Counter(v['expression']['base']+'/'+v['expression']['align']
                                      for v in verdicts if v['format_ok']))
    return counts


def compare(tables):
    out = {k:contrast(tables[k[0]],tables[k[1]]) for k in COMPARISONS}
    delta = out['DC']['delta']-out['BA']['delta']
    out['interaction'] = dict(delta=delta,pp=100*delta/len(tables['A']))
    return out


def summary(rows, mode):
    slots = schedule()
    require([{k:r[k] for k in slots[0]} for r in rows]==slots, 'unbalanced or reordered')
    arms, individuals, pairs = {}, {}, {}
    for a in ARMS:
        group = [r for r in rows if r['arm']==a]
        one = individuals[a] = {(r['family'],r['intent'],r['seed']):r[mode]['final'] for r in group}
        both = pairs[a] = {(f,s):one[f,'a',s] and one[f,'b',s] for f,s in product(FAMILIES,SEEDS)}
        by_family = [sum(both[f,s] for s in SEEDS) for f in FAMILIES]
        arm = arms[a] = describe(group,mode)
        arm.update(pairs=sum(by_family),by_family=by_family,
                   any=sum(bool(n) for n in by_family),all_seeds=by_family.count(3),
                   omit=[sum(by_family)-n for n in by_family],
                   seeds=[[s for s in SEEDS if both[f,s]] for f in FAMILIES])
        arm['subsets'] = {tag:describe([r for r in group if r[key]==value],mode)
            for tag,key,value in [*((t,'kind',t) for t in TYPES),('positive','direction','positive'),
                                  ('negative','direction','negative'),('floor','floor',True),('mobile','floor',False)]}
        arm['by_type'] = {t:sum(by_family[j::4]) for j,t in enumerate(TYPES)}
        for field in ('tokens_in','tokens_out','latency_ms'):
            values = [r[field] for r in group if r[field] is not None]
            arm[field] = dict(n=len(values),sum=sum(values),median=median(values) if values else None)
    blocks = Counter()
    for j in range(0,len(rows),4):
        vs = [r[mode] for r in rows[j:j+4]]
        if not all(v['format_ok'] for v in vs):
            blocks['incomplete']+=1
            continue
        blocks['valid']+=1
        exprs = [v['expression'] for v in vs]
        blocks['same_faces'] += int(len({(o['base'],o['align']) for o in exprs})==1)
        blocks['same_command'] += int(all(o==exprs[0] for o in exprs))
    by_type = {t:compare({a:{k:v for k,v in group.items() if (k[0]-1)%4==j}
                          for a,group in pairs.items()}) for j,t in enumerate(TYPES)}
    return dict(arms=arms, pairs=compare(pairs),individual=compare(individuals),
                by_type=by_type, blocks=dict(blocks))


def result(records, bundle, seal):
    rows = score(records,bundle)
    scores = {k:summary(rows,k) for k in ('official','quoted')}
    return dict(seal=seal, rows=rows,summary=scores,summary_sha256=sha(encode(scores)))
