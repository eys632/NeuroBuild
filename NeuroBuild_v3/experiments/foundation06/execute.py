"""Study 6 adapter. Trusted bench/worker are unchanged. Data only."""
from interface import F4,F5,HERE,LAB,lang,read,save,digest,encode
from pathlib import Path
import uuid
import cad
import process
import checks

def engine_at(root,tasks,edits=None):
    assert root.resolve().is_relative_to(LAB)
    cad.LAB=LAB
    engine=cad.adapted(root)
    engine.TASKS=tasks
    if edits is None:
        return engine
    engine.sequence=edits.sequence
    engine.allowed=edits.allowed
    engine.boundaries=edits.boundaries
    work=engine.job
    observer=root/'new-observer.py'
    code=(F4/'observe.py').read_bytes().split(b'if __name__ == "__main__":')[0]+(HERE/'measure.py').read_bytes()
    with observer.open('xb') as h:
        h.write(code)
    def job(wd,script,inputs):
        if script!='observe.py' or inputs['expected.json']['case'] not in edits.NEW:
            return work(wd,script,inputs)
        key=uuid.uuid4().hex[:16]
        path=wd/'work'/key
        path.mkdir(parents=True)
        assert observer.read_bytes()==code
        (path/script).write_bytes(code)
        for k,v in inputs.items():
            if isinstance(v,bytes):
                (path/k).write_bytes(v)
            else:
                save(path/k,v)
        info=process._launch(path,script,25,{script:observer})
        save(path/'job.json',info)
        return key,'' if info['code']==0 and info['access_ok'] else info.get('error','observer failed')
    engine.job=job
    return engine

def observations(root,r):
    return {s:read(root/'work'/x['observer']/'observation.json') for s,x in r['steps'].items()
            if 'observer' in x and x['status']!='observer'}

def measured(observation,labels):
    metrics={m['label']:m['actual'] for m in observation.get('metrics',[])}
    return {key:metrics[label] if type(metrics.get(label)) in (float,int) else None
            for key,label in labels.items()}

def run_probe(engine,root,case,t,labels,rowset,states):
    """Independent dimension stress. Original public inputs never change.
    Read the measured quantities alone, ignoring the ordinary relationship targets."""
    store=root/'document.json'
    start=states[0]
    save(store,dict(inputs=dict(t['inputs'],**start),commands=rowset,outputs=t['outputs']))
    items=[]
    source=store
    for i,values in enumerate(states):
        edit={k:v for k,v in values.items() if v!=start[k]}
        assert len(edit)==int(i>0)
        if i and source==store:
            items.append(dict(target=values,ok=False,status='blocked'))
            continue
        rec=engine.state(root,case,source,edit,dict(t['inputs'],**values),not i)
        if i==0 and 'files' in rec:
            source=root/'work'/rec['worker']/'next.json'
        actual=measured(observations(root,dict(steps={'s':rec})).get('s',{}),labels)
        delta={k:actual[k]-items[0]['actual'][k] if i and None not in
            (actual[k],items[0]['actual'][k]) else None for k in values}
        good=all(actual[k]!=None and abs(actual[k]-v)<=.05 and
                 (not i or (delta[k]!=None and abs(delta[k]-(v-start[k]))<=.05)) for k,v in values.items())
        items.append(dict(target=values,actual=actual,delta=delta,ok=good,status=rec['status'],state=rec))
    return dict(ok=all(it['ok'] for it in items),items=items)
