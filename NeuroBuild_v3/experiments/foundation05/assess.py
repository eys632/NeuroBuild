"""Offline reconstruction. Only a final F2 array with all required solids reaches CAD."""
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import json
import sys
import time

from core import LAB,read,save,lang,digest,encode,unwrap,constraint,FINISH
from seal import TASKS,NEW,confirm,sha
from collect import process
from controls import matches
import cad
import links


def normalize(value):
    return digest(json.dumps(value,sort_keys=True,ensure_ascii=False,separators=(',',':'),allow_nan=False).encode())


def calls(root,r,group,t):
    data=[]
    seen={k:set() for k in ('raw','normal','operation')}
    for row in r['history']:
        m=row['attempts'][-1]
        path=root/f"{row['step']:02d}"/str(len(row['attempts']))
        item=dict(step=row['step'],state=row['messages'],seed=row['seed'],before=row['before'],
                  result=row['outcome'],attempts=len(row['attempts']),conforms=None)
        if m['ok']:
            raw=read(path/'response.json')['message']['content']
            item['raw']=m['content_sha']
            if group!='A':
                item['conforms']=False
                try:
                    obj=json.loads(raw,object_pairs_hook=lang.unique)
                    schema=constraint(t,r['commands'][:row['step']])
                    if group=='C':
                        assert read(path/'request.json')['format']==schema
                    item['conforms']=matches(obj,schema)
                    if type(obj) is dict:
                        item['normal']=normalize(obj)
                        if 'op' in obj:
                            item['operation']=normalize({k:v for k,v in obj.items() if k!='id'})
                except (ValueError,RecursionError,OverflowError):
                    pass
            for kind in seen:
                if kind in item:
                    item[kind+'_repeat']=item[kind] in seen[kind]
                    seen[kind].add(item[kind])
        data.append(item)
    return data


def cost(r):
    tries=[m for step in r.get('history',[r]) for m in step['attempts']]
    return dict(calls=len(tries),transport=sum(not m['ok'] for m in tries),
                seconds=sum(m['seconds'] for m in tries),
                prompt=sum(m.get('prompt_eval_count',0) for m in tries),
                output=sum(m.get('eval_count',0) for m in tries),
                eval_ns=sum(m.get('eval_duration',0) for m in tries),
                reason_counts=dict(Counter(m.get('done_reason','error') for m in tries)))


def funnel(group,t,r):
    returned=(r['history'][-1]['attempts'][-1].get('done_reason')=='stop'
              if group=='A' else r['finished'])
    syntax=typed=False
    if returned and r['document']:
        try:
            rows=lang.parse('F2',r['document'])
            syntax=True
            lang.bind(rows,t['inputs'],[])
            typed=True
            lang.bind(rows,t['inputs'],t['outputs'])
            assert r['stage']=='ready'
        except lang.Problem:
            assert r['stage']!='ready'
    return dict(returned=returned,syntax=syntax,typed=typed,ready=r['stage']=='ready')


def same_state(rows):
    pairs={}
    for b in rows:
        if not b.endswith('-B'):
            continue
        c=b[:-1]+'C'
        equal=identical=0
        for x,y in zip(rows[b]['calls'],rows[c]['calls']):
            if x['state']!=y['state']:
                break
            assert x['seed']==y['seed']
            equal+=1
            if x['before']==y['before']:
                identical+=1
        assert identical>=1
        pairs[b[:-2]]=dict(common_messages=equal,equal_budget=identical)
    return pairs


def run(batch,dest,threads=8):
    start=time.perf_counter()
    frozen=confirm(batch)
    assert dest.is_relative_to(LAB) and not dest.exists() and 1<=threads<=10
    plan=frozen['plan']
    hashes=process(batch,plan,TASKS,offline=True)
    assert hashes==read(batch/'records.json')
    for key,record in read(batch/'checks.json')['initial'].items():
        assert sha(batch/'calls'/key/'00/1/request.json')==record['payload']
    engine=cad.adapted(dest)

    def one(key):
        item=plan[key]
        root=batch/'calls'/key
        path=dest/'rows'/key
        r=read(root/'record.json')
        if 'condition' in item:
            return dict(**item,cost=cost(r),grade=r['grade'],source=hashes[key])
        group,case=item['group'],item['case']
        t=TASKS[case]
        stages=funnel(group,t,r)
        events=calls(root,r,group,t)
        if stages['ready']:
            result=engine.design(path,case,'F2',r['document'])
            assert result['types']
        else:
            result=dict(success=False,stage=r['stage'],first=None,reason=r['reason'],steps={},invalid=[])
        save(path/'result.json',result)
        props=cad.reduced(path,result)
        save(path/'stable.json',props)
        observed={s:read(path/'work'/x['observer']/'observation.json')
                  for s,x in result['steps'].items() if x.get('observer') and
                  (path/'work'/x['observer']/'observation.json').exists()}
        link=links.analyze(t,r['commands'],result,observed)
        save(path/'links.json',link)
        stages.update(cad=result.get('cad',False),initial=result.get('initial',False),
                      valid=result.get('valid',False),success=result['success'])
        assert list(stages.values())==sorted(stages.values(),reverse=True)
        return dict(**item,scope='new' if case in NEW else 'old',source=hashes[key],
                    calls=events,cost=cost(r),stages=stages,reason=result['reason'],
                    stage=result['stage'],first=result['first'],steps=len(result['steps']),
                    observations=len(observed),metrics=sum(len(s['metrics']) for s in observed.values()),
                    adopted=len(r['commands']),normalized=normalize(r['commands']) if r['commands'] else None,
                    analysis=normalize(link),stable=normalize(props))

    with ThreadPoolExecutor(threads) as pool:
        rows={}
        jobs={k:pool.submit(one,k) for k in plan}
        for i,(key,job) in enumerate(jobs.items(),1):
            rows[key]=job.result()
            if i%30==0:
                print('scored',i,round(time.perf_counter()-start,1),flush=True)
    pairs=same_state(rows)
    counts={}
    for scope in ('old','new','all'):
        for g in 'ABC':
            pick=[x for x in rows.values() if x.get('group')==g and scope in ('all',x['scope'])]
            counts[scope+g]=dict(n=len(pick),stages={k:sum(x['stages'][k] for x in pick) for k in pick[0]['stages']},
                first=dict(Counter(x['stage'] for x in pick)))
    save(dest/'summary.json',dict(counts=counts,rows=rows,pairs=pairs))
    save(dest/'time.json',dict(seconds=time.perf_counter()-start,sha256=sha(dest/'summary.json'),
                               batch=sha(batch/'frozen.json'),script=sha(Path(__file__))))
    print({k:v['stages']['success'] for k,v in counts.items()},flush=True)


def compare(a,b):
    assert a.resolve()!=b.resolve()
    for base in (a,b):
        data=read(base/'summary.json')
        assert sha(base/'summary.json')==read(base/'time.json')['sha256']
        for k,v in data['rows'].items():
            if 'condition' not in v:
                wd=base/'rows'/k
                assert normalize(cad.reduced(wd,read(wd/'result.json')))==v['stable']
                assert normalize(read(wd/'links.json'))==v['analysis']
    x,y=[read(folder/'summary.json') for folder in (a,b)]
    different=[key for key in x['rows'] if x['rows'][key]!=y['rows'][key]]
    print('different',different,sha(a/'summary.json'),sha(b/'summary.json'))
    assert x==y and sha(a/'summary.json')==sha(b/'summary.json')


if __name__=='__main__':
    mode=sys.argv[1]
    assert mode in ('run','compare')
    (run if mode=='run' else compare)(*[Path(s).resolve() for s in sys.argv[2:]])
