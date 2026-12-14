"""Regenerate paired counts, isolated diagnostics, costs and recovery from saved calls."""
import csv
import sys
from collections import Counter
from statistics import median
from interface import LAB,read,save,encode,sha
from schedule import SEEDS,MODELS,collect,frozen
from cases import PAIR
from judge import ARMS,cost,recovery
import targets

def export(p,rows):
    labels=list(dict.fromkeys(k for row in rows for k in row))
    def field(v):
        if isinstance(v,(dict,list)):
            return encode(v).decode()
        if type(v)==str and v.startswith(('+','-','=','@','\t','\n','\r')):
            return "'"+v
        return v
    with p.open('x',encoding='utf-8-sig',newline='') as f:
        writer=csv.DictWriter(f,fieldnames=labels)
        writer.writeheader()
        for row in rows:
            writer.writerow({k:field(v) for k,v in row.items()})

def detail(rows):
    f={k:sum(int(x[k]) for x in rows) for k in ['cad','initial','valid','success','environment',
        'planned_bad','blocked_bad','tested_bad','correct_bad','bad_accept','bad_cad','preserved_bad']}
    return dict(n=len(rows),**f,after_initial=f['initial']-f['valid'],
        after_valid=f['valid']-f['success'],first=dict(Counter(d['stage'] for d in rows)))

def aggregate(batch,base,output):
    assert not output.exists() and output.resolve().is_relative_to(LAB)
    output.mkdir(parents=True)
    got=collect(batch,True)
    lock=frozen(batch)
    data=read(base/'summary.json')
    assert data['batch']==sha(batch/'frozen.json') and data['records']==sha(batch/'records.json')
    assert read(base/'time.json')['summary']==sha(base/'summary.json')
    records=data['rows']
    assert len(records)==360
    samples,details,pairs,steps,probes,failed,invalid=[],[],[],[],[],[],[]
    results={}
    for no,r in enumerate(lock['order']):
        k=r['key']
        v=got[k]
        samples.append(dict(**r,order=no+1,request=lock['requests'][k],**{i:v[i] for i in
            ('calls','transport','stage','seconds','prompt','output','done_reason','thinking_present')},
            load_s=sum(m.get('load_duration',0) or 0 for m in v['attempts'])/1.e9,
            eval_s=v['eval_ns']/1.e9,answer=v['attempts'][-1].get('content_sha')))
    seen=set()
    for key,r in records.items():
        m,case,seed,arm=key.split('-')
        label=dict(key=key,model=m,pair=r['pair'],case=case,scope=r['scope'],seed=int(seed),arm=arm)
        assert r['model']==MODELS[m] and r['case']==case and r['seed']==int(seed)
        assert all(s.startswith(m+'-') for s in r['sources'])
        assert cost([got[s] for s in r['sources']])==r['cost']
        saved=read(base/r['path']/'result.json')
        for flag in ['stage','success','cad','reason','initial','valid']:
            assert saved[flag]==r[flag]
        for step,v in r['series'].items():
            steps.append(dict(**label,step=step,**v))
        for near,parent,name,good,bad in targets.boundaries(case):
            for value in bad:
                found=next((b for b in r['invalid'] if b['near']==near and b['edit']=={name:value}),None)
                invalid.append(dict(**label,near_step=near,edge_status=r['series'][near]['status'],
                                parameter=name,ok_value=good,value=value,
                                **(found or dict(verdict='blocked',correct=None,preserved=None))))
        assigned=[i for i in invalid if i['key']==key]
        tested=[i for i in assigned if i['verdict']!='blocked']
        details.append(dict(**label,**{k:r[k] for k in
            ('path','sources','stage','reason','first','cad','initial','valid','success','r_ok','g_ok','environment','r_error','g_error')},
            r_initial=r['series']['start']['r_pass'],**r['cost'],
            planned_bad=len(assigned),tested_bad=len(tested),blocked_bad=len(assigned)-len(tested),
            correct_bad=sum(bool(x['correct']) for x in tested),bad_accept=sum(x['verdict']=='accepted' for x in tested),
            bad_cad=sum(x['verdict']=='cad' for x in tested),preserved_bad=sum(bool(x['preserved']) for x in tested)))
        if arm=='G':
            gkey=r['sources'][0]
            if gkey not in seen:
                seen.add(gkey)
                p=r['probe']
                probes.append(dict(key=gkey,model=m,scope=r['scope'],pair=r['pair'],seed=int(seed),
                    parsed=not bool(r['g_error']),ok=p['ok'],states=p['items'],error=p.get('error'),
                    observed=sum('actual' in x and any(q is not None for q in x['actual'].values()) for x in p['items']),
                    first=bool(p['items'] and p['items'][0]['ok'])))
    assert len(probes)==36
    for m in MODELS:
        for seed in SEEDS:
            for family,cases in PAIR.items():
                sub={}
                for case in cases:
                    group={arm:records[f'{m}-{case}-{seed}-{arm}'] for arm in ARMS}
                    sub[case]=group
                    failed.append(dict(model=m,pair=family,case=case,seed=seed,scope=group['RG']['scope'],
                        outcome=recovery(group),**{k:v['stage'] for k,v in group.items()},
                        standalone_R=group['R']['r_ok'],standalone_G=group['G']['g_ok']))
                for arm in ARMS:
                    a,b=[sub[k][arm] for k in cases]
                    if arm in ['G','RG']:
                        assert a['sources'][-1]==b['sources'][-1] and a['geometry']==b['geometry']
                        assert a['probe']==b['probe']
                    pairs.append(dict(model=m,pair=family,scope=a['scope'],seed=seed,arm=arm,
                          left=a['success'],right=b['success'],initial=a['initial'] and b['initial'],
                          success=a['success'] and b['success']))
    for m in MODELS:
        def profile(rows):
            c=cost(rows)
            return dict(c,n=len(rows),mean_s=c['seconds']/len(rows),median_s=median(r['seconds'] for r in rows),
                **{k:sum(x[k] for x in rows) for k in ('transport','load_s','eval_s') if k in rows[0]},
                status=dict(Counter(x['stage'] for x in rows)))
        results[m]={}
        sample=[i for i in samples if i['model_id']==m]
        report={key:profile([x for x in sample if key=='all' or x['mode']==key]) for key in ('all','D','R','G')}
        report['split_per_case']=profile([x for x in details if x['model']==m and x['arm']=='RG'])
        results[m]['cost']=report
        for scope in ('old','new','all'):
            def subset(source):
                return [x for x in source if x['model']==m and scope in ('all',x['scope'])]
            def choose(source,arm):
                return [x for x in subset(source) if x['arm']==arm]
            test=results[m][scope]={}
            for arm in ARMS:
                p=choose(pairs,arm)
                a=choose(details,arm)
                passed=Counter(v['pair'] for v in p if v['success'])
                assert len(a)==len(p)*2==(36 if scope=='all' else 18)
                test[arm]=dict(detail(a),pairs_n=len(p),pair_pass=sum(passed.values()),solved=dict(passed),
                           unique=len(passed),all_seeds=sum(n==3 for n in passed.values()),
                           only_one=sum(x['left']!=x['right'] for x in p))
            test['recovery']=dict(Counter(x['outcome'] for x in subset(failed)))
            r=choose(details,'R')
            g=subset(probes)
            test['diagnostic']=dict(r_start=sum(v['r_initial'] for v in r),r_all=sum(v['r_ok'] for v in r),
                r_parsed=sum(not v['r_error'] for v in r),g_parsed=sum(v['parsed'] for v in g),
                g_first=sum(v['first'] for v in g),g_all=sum(v['ok'] for v in g),
                g_observed=sum(v['observed'] for v in g))
    for name,rows in dict(calls=samples,assignments=details,steps=steps,paired=pairs,probes=probes,
                          interventions=failed,invalid=invalid).items():
        export(output/(name+'.csv'),rows)
    save(output/'counts.json',results)
    for m,r in results.items():
        print(m,[(arm,r['all'][arm]['pair_pass'],r['all'][arm]['success']) for arm in ARMS],
              r['all']['diagnostic'],r['all']['recovery'])

if __name__=='__main__':
    aggregate(*[LAB/k for k in sys.argv[1:]])
