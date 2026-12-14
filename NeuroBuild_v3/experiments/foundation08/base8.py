"""Shared paths. Prior modules keep all files in their original locations."""
from pathlib import Path
import sys, time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
LAB = ROOT/'runtime/foundations/08'
BATCH = LAB/'batch'
SEVEN = HERE.parent/'foundation07'
sys.path.insert(0, str(SEVEN))
import common7 as ctx
from common7 import F4, F5, lang, Problem, encode, read, save, sha, digest, messages, geometry, compose, relation, MODEL, SEEDS, lock, tr
from interface import calculate
import pairs7, oracle7, grade, cad, trials

PRIOR = ctx.LAB
ctx.LAB = tr.LAB = ctx.process.LAB = LAB
OLDHASH = '72a6868311402fe710260c662864cb1baf98d19c8c4b9fe106b03af4d700639d'
OLDRECORD = 'e71175f3686f1336d6b2698271ddb3b0fab4527222b9bb099c05445a74753f13'

def engine(folder, oracle):
    e = ctx.engine(folder, oracle7)
    if oracle is oracle7:
        return e
    e.TASKS, e.sequence = oracle.TASKS, oracle.sequence
    e.allowed, e.boundaries = oracle.allowed, oracle.boundaries
    previous = e.job
    code = (F4/'observe.py').read_bytes().split(b'if __name__ == "__main__":')[0] + (HERE/'reader8.py').read_bytes()
    source = folder/'reader8.py'
    with source.open('xb') as f:
        f.write(code)
    def job(root, script, inputs):
        if script!='observe.py' or inputs['expected.json']['case'] not in oracle.NEW:
            return previous(root,script,inputs)
        key=ctx.uuid.uuid4().hex[:16]
        path=root/'work'/key
        path.mkdir(parents=True)
        assert source.read_bytes()==code
        (path/script).write_bytes(code)
        for k,v in inputs.items():
            (path/k).write_bytes(v if isinstance(v,bytes) else encode(v))
        info=ctx.process._launch(path,script,25,{script:source})
        save(path/'job.json',info)
        return key,'' if info['code']==0 and info['access_ok'] else info.get('error','reader failed')
    e.job=job
    return e

def checked(path,case,r,oracle):
    seq=oracle.sequence(case,oracle.TASKS[case]['inputs'])
    assert list(r['steps'])==[s for s,_,_ in seq]
    assert r['valid']==all(s['ok'] for s in r['steps'].values())
    assert r['success']==(r['valid'] and all(b['correct'] for b in r['invalid']))
    assert len(r['invalid'])==sum(len(b[-1]) for b in oracle.boundaries(case))
    counts=grade.sustained(path,r)
    assert not counts.get('environment'),path
    for st in [*r['steps'].values(),*r['invalid']]:
        assert st['status'] not in ('infrastructure','observer'),(path,st)
    if r['valid']:
        files={k:v['files'] for k,v in r['steps'].items()}
        assert files['xy']==files['yx'] and files['start']==files['xy_back']==files['yx_back'],path
    return dict(stable=digest(encode(cad.reduced(path,r))),counts=counts)

def run_doc(e,path,case,doc,oracle):
    start=time.perf_counter()
    save(path/'submission.json',doc)
    r=e.design(path,case,'F2',doc)
    save(path/'result.json',r)
    proof=checked(path,case,r,oracle)
    save(path/'time.json',time.perf_counter()-start)
    return proof,r

def measure(e,path,t,dims,config,rows):
    """Same independent -31/+46 sensor tests as study 7, never prompt feedback."""
    start=time.perf_counter()
    states=[]
    for i,trial in enumerate(trials.points(dims,config)):
        params=dict(t['inputs'],**trial)
        here=path/str(i)
        store=here/'document.json'
        save(store,dict(inputs=params,outputs=t['outputs'],commands=rows))
        rec=e.state(here,dict(zip(dims,config[1],strict=True)),store,{},params,True)
        save(here/'state.json',rec)
        assert rec['status'] not in ('observer','infrastructure'),(here,rec)
        actual={}
        for role in ('worker','observer'):
            if role in rec:
                wd=here/'work'/rec[role]
                job=read(wd/'job.json')
                assert job['job'] and job['access_ok'] and job['unchanged'] and not job['code']
                assert all(sha(wd/k)==v for k,v in job['files'].items())
        ob={}
        if 'observer' in rec:
            ob=read(here/'work'/rec['observer']/'observation.json')
            ob.pop('pid')
            if ob['pass']:
                actual=ob['values']
        ok=True
        for k,v in trial.items():
            init=states[0]['actual'].get(k) if i else v
            delta=v-states[0]['target'][k] if i else 0
            ok &= (actual.get(k)!=None and init!=None and abs(v-actual[k])<=.05
                   and abs(actual[k]-init-delta)<=.05)
        states.append(dict(target=trial,actual=actual,status=rec['status'],ok=ok,
                           files=rec.get('files'),observation=digest(encode(ob))))
    save(path/'time.json',time.perf_counter()-start)
    save(path/'proof.json',states)
    return states
