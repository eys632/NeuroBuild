"""Account once per physical transaction and separately per unshared design."""
from collections import Counter,defaultdict
from statistics import median
from collect7 import *
from tables7 import write

def expense(v):
    return dict(calls=v['calls'],seconds=v['seconds'],prompt=v['prompt'],output=v['output'],
                load_s=sum(t.get('load_duration',0)*1.e-9 for t in v['attempts']),
                generation_s=v['eval_ns']*1.e-9,network=v['transport'])

def describe(rows):
    if not rows:
        return {}
    keys=['calls','prompt','output','seconds','generation_s','load_s','network','probe','cad','total_s']
    result={k:sum(t[k] for t in rows) for k in keys if k in rows[0]}
    total=[q.get('total_s',q['seconds']) for q in rows]
    result.update(n=len(rows),mean=sum(total)/len(rows),median=median(total))
    return result

def tally(src,dest):
    records=read(src/'summary.json')['rows']
    times={k.parent.name:read(k) for k in (src/'docs').glob('*/time.json')}
    actual=[]
    estimates=[]
    branches=[]
    probe_times={}
    for a in assignments():
        k,g,scope=a['key'],a['group'],a['scope']
        data=read(BATCH/'done'/(k+'.json'))
        report=read(BATCH/'probes'/k/'report.json')
        probe=read(BATCH/'probes'/k/'time.json')
        probe_times[k]=probe
        init,replies=data['initial'],data['replies']
        for role,v in {**init,**replies}.items():
            if 'calls' not in v:
                continue
            source='reuse' if scope=='old' and role in ('1','2','G') else 'fresh'
            actual.append(dict(key=k,scope=scope,source=source,
                role='R' if role in ('1','2') else role,slot=role,stage=v['stage'],
                request=v['attempts'][0]['request'],reply=digest(encode(v['text'])),**expense(v)))
        for arm,o in data['chosen'].items():
            extra=[]
            if arm!='A':
                extra=[replies[data['mapping'][arm]]]
            chosen=o['record']
            branches.append(dict(key=k,arm=arm,scope=scope,group=g,seed=a['seed'],static=report['stage'],
                available=data['measured'],shared=data['mapping'].get(arm)=='CD',
                trial=digest(encode(init['G']['text'])),answer=digest(encode((extra or [init['G']])[0]['text'])),
                adopted=digest(encode(chosen['text'])),action=o['action'],termination=chosen['stage'],
                duplicate=chosen['text']==init['G']['text'],evidence=data['probe']))
            if scope=='synthetic':
                continue
            for i,case in enumerate(PAIR[g]):
                r=records[f'{k}/{arm}/RG/{case}']
                rec=Counter()
                for item in [init[str(i+1)],init['G'],*extra]:
                    rec.update(expense(item))
                t=times.get(r['token'],0)
                extra_probe=probe if arm=='D' and data['static']=='ok' else 0
                estimates.append(dict(key=k,scope=scope,case=case,arm=arm,success=r['success'],
                    probe=extra_probe,cad=t,total_s=t+extra_probe+rec['seconds'],**rec))
    fresh=[r for r in actual if r['source']=='fresh']
    main=[r for r in fresh if r['scope']!='synthetic']
    assert len(main)==162-sum(a['shared'] for a in branches if a['scope']!='synthetic' and a['arm']=='D')
    assert len(actual)-len(fresh)==54 and len(fresh)<=178
    act={s:describe(records) for s,records in [('physical',fresh),('main',main),
        ('reuse',[r for r in actual if r['source']=='reuse']),
        ('synthetic',[r for r in fresh if r['scope']=='synthetic'])]}
    for role in ['G','R','B','C','D','CD']:
        act[role]=describe([r for r in main if r['role']==role])
    est={f'{s}/{arm}':describe([x for x in estimates if x['arm']==arm and (s=='all' or x['scope']==s)])
         for s in ['all','new','old'] for arm in 'ABCD'}
    probe_total=sum(probe_times.values())
    stats=dict(cad=sum(times.values()),unique=len(times),probe=probe_total,actual=act,estimated=est)
    save(dest/'cost.json',stats)
    write(dest/'actual.csv',actual)
    write(dest/'per_design.csv',estimates)
    write(dest/'revisions.csv',branches)
    print('transactions',len(main),len(fresh)-len(main),'physical docs',len(times))

if __name__=='__main__':
    tally(LAB/sys.argv[1],LAB/'tables'/sys.argv[1])
