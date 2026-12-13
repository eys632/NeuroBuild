"""Separate post-seal accounting. No influence on any actual model response or review."""
from collections import Counter
from .compare import check,h,LAB,OUT,PAIR,read,seal,write,obs
from .control import CAUSES
from .invariants import validate
from experiments.minimal15.aggregate import export
from . import verifier
from experiments.minimal15 import binding as b

def score(s,v,j,arm,idx):
    name=arm+'-'+s['key']
    f=OUT/'jobs'/name/'result.json'
    base=read(f)
    x=read(OUT/'reviews'/(name+'-'+str(idx))/'result.json')
    assert x['prior']==h(f) and x['candidate_sha256']==v['sha256']
    for k in ('entry','intent'):assert x.get(k)==base.get(k)
    assert all(r['input_sha256']==s['sha256'] and r['request']==s['request'] and
               r['selected_ids']==s['selected_ids'] for r in (base,x))
    last={}
    if x['attempts']:
        a,=x['attempts']
        assert a['measurement']==obs.record(s,v)['measurement']
        last=next(iter(a.get('self_observations',[])),{})
    if last and arm=='V':
        from .boundary import link
        link(base['intent'],s['request'],s['selected_ids'],a,last)
    d=last.get('binding',{})
    if d:assert d['candidate']==v['sha256'] and d['base']==s['sha256']
    ok=x['status']=='finish'
    assert not ok or last['action']==last['effective']=='finish' and not (d['warnings'] or d['violations'])
    why=d.get('violations',[])+d.get('warnings',[])
    if not ok and not why:why=[x.get('error') or base.get('error') or x['status']]
    raw=next((c['public_response'] for c in x['calls'] if c['stage']=='observe'),'')
    import json
    if raw:assert json.loads(raw)['action']==last['action']
    # Count only explicit, confirmed physical contradictions. Warnings without a violation
    # are kept separately, even when a human reader could infer the defect.
    diagnosed=any(pattern in reason for reason in d.get('violations',[]) for pattern in CAUSES[s['key']])
    return dict(entry=base.get('entry'),intent=base.get('intent'),reachability=base['reachability'],
           raw=json.loads(raw) if raw else {},action=x['status'],passed=ok,reasons=why,checks=d.get('checks',[]),
           diagnosed=diagnosed,warning=d.get('warnings',[]),violation=d.get('violations',[]),
           elapsed_ms=x['duration_ms'],model_ms=sum(c['duration_ms'] for c in x['calls']),
           calls=len(x['calls']),pre_calls=len(base['calls']),pre_ms=base['duration_ms'])

def cross(s,idx):
    """Only compare the shared permission obligation on the same original and measured edit.
    No model citations, no actual handoff inferred, no reconstruction of missing interpretations."""
    rec=obs.record(s,s['variants'][idx])
    m=rec['measurement']
    rows={}
    for arm in 'BV':
        t=read(OUT/'jobs'/(arm+'-'+s['key'])/'result.json').get('intent')
        if not t:continue
        ops=set(f for p in t['permissions']for f in p['fields'])
        if (not ops<= {'move','name','rotation'} or t['additions']!='no' or
            m['extra']['assembly']['ids'] or m['extra']['cuts'] or
            any(p.get('mode','required')!='required' for p in t['permissions'])):continue
        e,_=verifier.linked_input(s['request'],s['selected_ids'],rec)
        old=b.scope(t,e,m)
        # Compare only the set relation, no conversion of type/quantity/wording evidence.
        grants=b.authority(t)
        def differences(fn):
            errs={}
            for k in s['selected_ids']:
                bound=set(grants.get(k,[]));actual=set(fn(k))
                errs[k]=dict(missing=sorted(bound-actual),extra=sorted(actual-bound))
            return dict(subset=not any(e['extra']for e in errs.values()),
                        complete=not any(e['missing']for e in errs.values()),by_id=errs)
        rows[arm]=dict(old_fields=differences(lambda k:b.changed_fields(m,k)),
                new_fields=differences(lambda k:verifier.change_set(m,k)[0]),old_scope=old)
    return rows if len(rows)==2 else None

def run():
    f=check()
    lock=read(OUT/'sealed.json')
    assert lock['interpretations']==h(OUT/'interpretations.json') and lock['rules']==h(LAB/'rules/sealed.json')
    assert all(h(OUT/k)==v for k,v in {**lock['reviews'],**read(OUT/'interpretations.json')}.items())
    assert all(h(LAB/'rules'/p)==v for p,v in read(LAB/'rules/sealed.json').items())
    rules=read(LAB/'rules/decisions.json')
    truth=read(PAIR/'truth.json')
    rows=[];table=[];compatible=[]
    for s in read(PAIR/'inputs.json')['jobs']:
        k=s['key'];gold=truth[k]
        r=dict(key=k,request=s['request'],selected_ids=s['selected_ids'],original='pairs/'+s['scene'],defect=gold['defect'])
        for side in ('positive','negative'):
            ix=gold[side]
            v=s['variants'][ix]
            rec=obs.record(s,v)
            from .boundary import enforce
            enforce(s['request'],rec,s['sha256'],live=True,selected=s['selected_ids'])
            correct=side=='positive'
            assert gold['observations'][ix]['sha256']==v['sha256'] and gold['observations'][ix]['passed']==correct
            rule=rules[k][ix]
            assert rule['candidate']==v['sha256'] and rule['passed']==correct
            r[side]=dict(sha256=v['sha256'],scene='pairs/'+v['scene'],rule=rule)
            for arm in 'BV':r[side][arm]=score(s,v,rule,arm,ix)
            paired=cross(s,ix)
            if paired:compatible.append(dict(key=k,side=side,paired=paired))
        for arm in ('rule','B','V'):
            a=r['positive'][arm];b1=r['negative'][arm]
            cat={ (True,False):'only_positive',(True,True):'both',(False,False):'neither',(False,True):'only_negative'}[a['passed'],b1['passed']]
            table.append(dict(key=k,arm=arm,request=s['request'],defect=gold['defect'],category=cat,
                              detected=not b1['passed'] and b1.get('diagnosed',True),
                              state=a.get('reachability',{}).get('state','test'),
                              positive=r['positive']['sha256'],negative=r['negative']['sha256'],
                              positive_action=a.get('action'),negative_action=b1.get('action'),
                              raw_positive=a.get('raw',{}).get('action'),raw_negative=b1.get('raw',{}).get('action'),
                              reasons_positive=a['reasons'],reasons_negative=b1['reasons'],
                              calls=a.get('pre_calls',0)+a.get('calls',0)+b1.get('calls',0),
                              duration_ms=a.get('pre_ms',0)+a.get('elapsed_ms',0)+b1.get('elapsed_ms',0)))
        rows.append(r)
    assert len(rows)==10 and len(f['order'])==20
    write(OUT/'view.json',rows)
    write(OUT/'paired.json',table)
    write(OUT/'compatible.json',compatible)
    path=OUT/'paired.csv'
    raw=export(table)
    if path.exists():assert path.read_bytes()==raw
    else:path.write_bytes(raw)
    counts={}
    for arm in ('rule','B','V'):
        group=[r for r in table if r['arm']==arm]
        counts[arm]=dict(categories=dict(Counter(r['category']for r in group)),
            diagnosed=sum(r['detected']for r in group),calls=sum(r['calls']for r in group),
            duration_ms=sum(r['duration_ms']for r in group))
    eligible=all(not r['negative'][arm]['passed'] for r in rows for arm in ('rule','B','V')) and any(
              r['positive']['V']['passed'] for r in rows)
    write(OUT/'gate.json',dict(eligible=eligible,counts=counts,paired=h(OUT/'paired.json'),seal=h(OUT/'sealed.json')))
    print(counts,eligible,flush=True)
if __name__=='__main__':run()
