"""Replay frozen model replies, run the data-only CAD process and a second reader."""
import sys
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from interface import LAB,lang,read,save,encode,digest,sha
from cases import TASKS,PAIR,FAMILY,DIMS
from judge import plan,decide,ARMS,component,task_id
from standards import geometry_text
from schedule import SEEDS,MODELS,collect,frozen,request
import transport
from execute import engine_at,observations,measured,run_probe
import targets
import cad

def fingerprint(path,result):
    return digest(encode(cad.reduced(path,result)))

def inspect_job(path,record):
    counts=Counter()
    for mode in ('worker','observer'):
        if mode not in record:
            continue
        wd=path/'work'/record[mode]
        info=read(wd/'job.json')
        counts[mode]+=1
        if not (info['job'] and info['unchanged'] and info['access_ok'] and info['code']==0):
            counts['environment']+=1
        assert all(sha(wd/name)==tag for name,tag in info['files'].items())
        if mode=='worker':
            assert record['preserved']
            if 'files' in record:
                assert record['files']['u.brep']=='02f7d5511c230dee4ef3353505fff55370fdf6f41a838db6254417edaefa1f51'
                assert all(sha(wd/name)==tag for name,tag in record['files'].items())
        elif (wd/'observation.json').exists():
            ob=read(wd/'observation.json')
            assert all(record['files'][k+'.brep']==v['sha256'] for k,v in ob['objects'].items())
            assert ob['pass']==all(m['ok'] for m in ob['metrics'])==record['ok']
            counts['measurements']+=len(ob['metrics'])
    return counts

def sustained(path,r):
    counts=Counter()
    for row in [*r['steps'].values(),*r['invalid']]:
        counts.update(inspect_job(path,row))
    return dict(counts)

def check_expected(path,case):
    r=read(path/'result.json')
    by_step=observations(path,r)
    labels=targets.labels(FAMILY[case])
    values={s:measured(o,labels) for s,o in by_step.items()}
    if r['steps']:
        ps=targets.states(case,TASKS[case]['inputs'])
        assert ps=={s:rec['p'] for s,rec in r['steps'].items()}
        assert r['valid']==all(a['ok'] for a in r['steps'].values())
        assert r['success']==(r['valid'] and all(a['correct'] for a in r['invalid']))
        for s,obs in by_step.items():
            truth=targets.goals(case,ps[s])
            metrics={m['label']:m for m in obs['metrics']}
            for key,label in labels.items():
                if label in metrics:
                    assert abs(metrics[label]['target']-truth[key])<1e-6
    return dict(stable=fingerprint(path,r),values=values,jobs=sustained(path,r))

def check_probe(path):
    data=read(path/'probe.json')
    counts=Counter()
    light=[]
    for row in data['items']:
        v={k:x for k,x in row.items() if k!='state'}
        if 'state' in row:
            rec=row['state']
            counts.update(inspect_job(path,rec))
            state={k:x for k,x in rec.items() if k not in ('worker','observer')}
            for mode,file in [('worker','engine-log.json'),('observer','observation.json')]:
                if mode in rec and (path/'work'/rec[mode]/file).exists():
                    payload=read(path/'work'/rec[mode]/file)
                    payload.pop('pid',None)
                    state[mode]=digest(encode(payload))
            v['state_hash']=digest(encode(state))
        light.append(v)
    return dict(items=light,ok=data['ok'],jobs=dict(counts),error=data.get('error'))

def run(batch,base,threads=4,watch=False,finalize=False):
    assert base.exists()==finalize and base.resolve().is_relative_to(LAB) and 1<=threads<=10
    assert not (base/'summary.json').exists()
    start=time.perf_counter()
    schedule=frozen(batch)['order']
    replies={}
    engine=None if finalize else engine_at(base,TASKS,targets)
    queue={}
    assignments={}
    docs={}
    probes={}

    def prepare(mid,case,seed,arm):
        t=TASKS[case]
        group=FAMILY[case]
        id_=f'{mid}-{case}-{seed}-{arm}'
        j,text,fail=plan(MODELS[mid],mid,case,seed,arm,replies)
        # A task/document pair may share jobs. Its original sampling costs and errors stay separate.
        key=(case,digest(encode(text if text is not None else fail)))
        if key not in docs:
            docs[key]='rows/'+id_
            queue[docs[key]]=('design',case,text,fail)
        j['path']=docs[key]
        if arm!='D':
            sample=(replies[task_id(case,seed,mid,'G')] if 'G' in arm else
                    dict(stage='ok',text=geometry_text(group)))
            header=PAIR[group][0]
            g,err=component(sample,'G',TASKS[header],DIMS[group])
            pk=(group,digest(encode([g,err])))
            if pk not in probes:
                probes[pk]='probes/'+id_
                queue[probes[pk]]=('probe',header,g,err)
            j['probe_path']=probes[pk]
        assignments[id_]=j
    def launch(item):
        name,(kind,case,doc,err)=item
        path=base/name
        t=TASKS[case]
        if finalize:
            if kind=='design':
                assert read(path/'submission.json')==doc
                result=read(path/'result.json')
                if err:
                    assert result==err
                else:
                    assert read(path/'document.json')==dict(inputs=t['inputs'],outputs=t['outputs'],
                                                           commands=lang.parse('F2',doc))
                return check_expected(path,case),result
            if not err:
                assert read(path/'document.json')==dict(inputs=dict(t['inputs'],**targets.probes(case,t['inputs'])[0]),
                                                        commands=doc,outputs=t['outputs'])
            return check_probe(path),None
        if kind=='design':
            result=err or engine.design(path,case,'F2',doc)
            save(path/'result.json',result)
            save(path/'submission.json',doc)
            detail=check_expected(path,case)
            return detail,result
        if err:
            data=dict(ok=False,items=[],error=err)
        else:
            data=run_probe(engine,path,case,t,targets.labels(FAMILY[case]),doc,targets.probes(case,t['inputs']))
        save(path/'probe.json',data)
        return check_probe(path),None

    proof={}
    results={}
    with ThreadPoolExecutor(threads) as pool:
        pending={}
        for begin in range(0,len(schedule),5):
            block=schedule[begin:begin+5]
            assert len({(r['model_id'],r['pair'],r['seed']) for r in block})==1
            for r in block:
                key=r['key']
                folder=batch/'calls'/key
                while watch and not (folder/'record.json').exists():
                    if time.perf_counter()-start>5400:
                        raise TimeoutError(key)
                    time.sleep(1)
                saved=transport.call(folder,request(r),offline=True)
                assert (folder/'record.json').read_bytes()==encode(saved)
                replies[key]=saved
            for case in PAIR[r['pair']]:
                for arm in ARMS:
                    prepare(r['model_id'],case,r['seed'],arm)
            for name,item in queue.items():
                if name not in pending:
                    pending[name]=pool.submit(launch,(name,item))
            for f in pending.values():
                if f.done():
                    f.result()
            print('offline',begin+5,'jobs',len(pending),flush=True)
        while watch and not (batch/'records.json').exists() and time.perf_counter()-start<5400:
            time.sleep(.5)
        assert replies==collect(batch,True)
        assert len(assignments)==360
        for i,(name,future) in enumerate(pending.items()):
            detail,result=future.result()
            proof[name]=detail
            if result:
                results[name]=result
            if (i+1)%20==0:
                print('checked',i+1,'of',len(queue),round(time.perf_counter()-start,1),flush=True)

    for key,j in assignments.items():
        data=proof[j['path']]
        if j['arm']!='D' and not j['r_error']:
            # Confirm the interpreter's intermediate values against the R-only calculator.
            for s,x in results[j['path']]['steps'].items():
                if 'files' not in x:
                    continue
                doc=read(base/j['path']/'work'/x['worker']/'next.json')
                assert doc['inputs']==x['p']
                evaluated=read(base/j['path']/'work'/x['worker']/'engine-log.json')['calculated']
                calc=j['series'][s]['computed']
                for name,bind in j['bindings'].items():
                    v=bind
                    if type(v) is str:
                        v=x['p'][bind[1:]] if bind[1:] in x['p'] else evaluated[bind[1:]]
                    assert name.startswith('@') and abs(v-calc[name[1:]])<1e-6
        decide(j,results[j['path']],data['values'],proof.get(j.get('probe_path')))
        if j['arm']=='ref':
            assert j['success'] and j['r_ok'] and j['g_ok']
    jobs=Counter()
    for rec in proof.values():
        jobs.update(rec['jobs'])
    data=dict(rows=assignments,checks=proof,jobs=dict(jobs),batch=sha(batch/'frozen.json'),records=sha(batch/'records.json'))
    save(base/'summary.json',data)
    save(base/'time.json',dict(seconds=time.perf_counter()-start,finalize_only=finalize,
         summary=sha(base/'summary.json'),code=sha(Path(__file__))))
    print(read(base/'time.json'),data['jobs'],flush=True)

def audit(root):
    summary=read(root/'summary.json')
    assert sha(root/'summary.json')==read(root/'time.json')['summary']
    cases={row['path']:row['case'] for row in summary['rows'].values()}
    for folder,saved in summary['checks'].items():
        p=root/folder
        current=check_probe(p) if folder.startswith('probes/') else check_expected(p,cases[folder])
        assert current==saved,folder
    return summary

def compare(a,b):
    assert a.resolve()!=b.resolve()
    x,y=audit(a),audit(b)
    diff=[k for k in x['checks'] if x['checks'][k]!=y['checks'][k]]
    print('different',diff,sha(a/'summary.json'),sha(b/'summary.json'))
    assert not diff and x==y and sha(a/'summary.json')==sha(b/'summary.json')

if __name__=='__main__':
    cmd,a,b=sys.argv[1:]
    assert cmd in ('run','compare','watch','finalize')
    if cmd=='compare':
        compare(LAB/a,LAB/b)
    else:
        run(LAB/a,LAB/b,watch=cmd=='watch',finalize=cmd=='finalize')
