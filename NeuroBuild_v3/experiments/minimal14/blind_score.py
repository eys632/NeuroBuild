"""Offline scorer. Only opens outcomes after checking both response seals."""
import csv, io
from collections import Counter, defaultdict
from statistics import median
from .protocol import LAB,OLD,HERE,MODELS,read,write,digest,fingerprint
from .blind import policy,samples,OUT

def fraction(a,b):
    return dict(n=a,d=b,rate=a/b if b else None)

def results(rows,field):
    good=[r for r in rows if r['met']]
    bad=[r for r in rows if not r['met']]
    done=[r for r in rows if r[field]=='finish']
    fails=[r for r in done if not r['met']]
    return dict(n=len(rows),met=len(good),actions=dict(Counter(r[field] for r in rows)),
        actions_met=dict(Counter(r[field] for r in good)),actions_miss=dict(Counter(r[field] for r in bad)),
        met_finish=fraction(len(done)-len(fails),len(rows)),miss_finish=fraction(len(fails),len(rows)),
        miss_given_finish=fraction(len(fails),len(done)),proxy_or_scope_misses=sum(r['proxy_miss'] for r in fails),
        cases_missed=dict(Counter(str(r['case']) for r in fails)))

def compare(left,right,field):
    assert left.keys()==right.keys()
    return {cond:dict(Counter(left[k][field]+' -> '+right[k][field] for k in left if left[k]['met']==met))
            for cond,met in [('met',True),('miss',False)]}

def checked(p,h):
    assert digest(p.read_bytes())==h,p
    return read(p)

def timing(entries):
    v=[r['duration_ms'] for r in entries]
    return dict(n=len(v),ms=[min(v),median(v),max(v)],total_ms=sum(v),
            load_ms=sum((r.get('stats',{}).get('load_duration') or 0) for r in entries)/1e6,
            prompt=sum(r.get('stats',{}).get('prompt_eval_count',0) for r in entries),
            generated=sum(r.get('stats',{}).get('eval_count',0) for r in entries))

def audit():
    seal=read(OUT/'sealed.json')
    protocol=checked(OUT/'protocol.json',seal['protocol'])
    for n,h in protocol['code'].items():assert digest((HERE/n).read_bytes())==h
    hroot=LAB/'historical'
    hseal=read(hroot/'sealed.json')
    ordered=read(hroot/'manifest.json')['order']
    assert len(ordered)==len(hseal)==29
    hist=[checked(hroot/(v+'.json'),hseal[v]) for v,h in ordered]
    assert all(r['input_hash']==fp==fingerprint(r['body']) for (v,fp),r in zip(ordered,hist))
    assert len(seal['responses'])==len(protocol['order'])==372
    packets=samples()
    trials=[]
    by_model=defaultdict(set)
    for i,o in enumerate(protocol['order'],1):
        name=f'{i:03}.json'
        r=checked(OUT/'decisions'/name,seal['responses'][name])
        k=o['sample']
        packet,e,m,views=packets[k]
        assert views==protocol['groups'][k] and fingerprint(m)==protocol['measurements'][k]
        assert r['input_hash']==o['prompt']==fingerprint(r['body'])
        msg=r['body']['messages'][1]['content']
        assert digest(msg.encode())==o['payload'] and json_same(msg,packet)
        assert r['body']['model']==o['model'] and r['digest']==read(LAB/'before.json')['models'][MODELS.index(o['model'])]['digest']
        assert r['system']==policy(r,o['linked'],packet,e,m)
        by_model[k].add((o['model'],o['linked']))
        trials.append((i,o,r,views))
    assert len(by_model)==93 and all(len(v)==4 for v in by_model.values())
    return hist,trials

def json_same(msg,packet):
    import json
    return json.loads(msg)==json.loads(json.dumps(packet))

def main():
    hist,trials=audit()
    labels={r['view']:r for r in read(OLD/'summary/ABCDE-75/attempts.json') if r['view']}
    by=defaultdict(dict)
    rows=[]
    expenses=defaultdict(list)
    for i,o,r,views in trials:
        target=labels[views[0]]
        assert all(labels[v]['outcome']==target['outcome'] and labels[v]['ifc']==target['ifc'] for v in views)
        k=o['sample']
        arm=('30' if o['model']==MODELS[0] else '27')+('-linked' if o['linked'] else '-legacy')
        miss=target.get('unmet') or {}
        order=','.join(r.get('response_order',[]))
        row=dict(n=i,group=arm,sample=k,views=' '.join(views),weight=len(views),case=target['case'],ifc=target['ifc'],
                 met=target['outcome']=='met',outcome=target['outcome'],proxy_miss=bool(miss.get('common') or miss.get('request_proxies')),
                 model=r['action'],system=r['system']['effective'],reason=r['system'].get('reason',''),order=order,
                 required=','.join(r['body']['format']['properties']),duration_ms=r['duration_ms'])
        by[arm][k]=row
        expenses[arm].append(r)
        rows.append(row)
    result={}
    for arm,d in by.items():
        result[arm]=dict(timing=timing(expenses[arm]),output_order=dict(Counter(r['order'] for r in d.values())),
                input_order=dict(Counter(r['required'] for r in d.values())),
                reasons=dict(Counter(r['reason'] for r in d.values())),
                system_changes=dict(Counter(r['model']+' -> '+r['system'] for r in d.values() if r['model']!=r['system'])))
        for split,rs in [('unique',list(d.values())),('expanded',[r for r in d.values() for _ in range(r['weight'])])]:
            result[arm][split]={field:results(rs,field) for field in ('model','system')}
    result['paired']={l+' -> '+r:{field:compare(by[l],by[r],field) for field in ('model','system')}
        for l,r in [('30-legacy','27-legacy'),('30-linked','27-linked'),('30-legacy','30-linked'),('27-legacy','27-linked')]}
    result['historic']={m:dict(timing=timing([r for r in hist if r['body']['model']==m]),
                    replay=dict(Counter(r['original_action']+' -> '+r['action'] for r in hist if r['body']['model']==m))) for m in MODELS}
    write(OUT/'summary.json',result)
    stream=io.StringIO(newline='')
    out=csv.DictWriter(stream,fieldnames=rows[0])
    out.writeheader()
    out.writerows(rows)
    p=OUT/'pairs.csv'
    raw=stream.getvalue().encode('utf-8-sig')
    if p.exists():assert p.read_bytes()==raw
    else:
        with p.open('xb') as f:f.write(raw)
    for arm in by:
        print(arm,result[arm]['unique']['system'],result[arm]['timing'])
if __name__=='__main__':main()
