"""Offline lab runner. One directory per immutable invocation, including failures."""
from concurrent.futures import ThreadPoolExecutor
import sys, os, json, time, hashlib, subprocess, datetime
from pathlib import Path

HERE=Path(__file__).resolve().parent
ROOT=HERE.parents[1]
LAB=ROOT/'runtime/foundations/02'
BIN=ROOT/'.tools/FreeCAD-26.3/FreeCAD_26.3-Windows-x86_64/bin/python.exe'
BOOT="""import os,sys
sys.path.insert(0,os.path.dirname(sys.executable))
dll=os.add_dll_directory(sys.path[0])
import FreeCAD,Part,runpy
sys.path.insert(0,os.path.dirname(sys.argv[1]))
runpy.run_path(sys.argv[1],run_name='__main__')
"""


def dump(path,item):
    with path.open('x',encoding='utf8') as fp:
        json.dump(item,fp,ensure_ascii=False,indent=2,allow_nan=False)


def digest(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()


def plan(mode):
    cases=json.loads((HERE/('transfer.json' if mode=='transfer' else 'base.json')).read_bytes())
    if mode=='negative':
        for name,arm,fault in [('box','B','shift'),('box','B','volume'),('bore','B','blind'),
                ('bore','B','film'),('spiral','B','missing'),('box','D','open'),('box','D','flip')]:
            yield dict(id=name,p=next(c[2] for c in cases if c[0]==name),arm=arm,mode=mode,variant=fault,fault=fault)
        return
    if mode=='ablate':
        for name,_,p,_ in cases:
            if name in ('cylinder','cone','dome','shell','pipe','arch','bore','curve','morph','saddle'):
                yield dict(id=name,p=p,arm='D',mode=mode,variant='coarse')
            for variant in ('no_index','no_vertex'):
                yield dict(id=name,p=p,arm='D',mode=mode,variant=variant)
        for op,keys in {'revolve':'cone dome shell','sweep':'pipe','loft':'taper morph saddle helix',
                    'circular':'cylinder bore arch curve spiral dome shell pipe',
                    'extrude':'box cylinder elbow stairs roof bore arch curve spiral',
                    'union':'elbow','cut':'bore arch','boolean':'elbow bore arch'}.items():
            for key in keys.split():
                yield dict(id=key,p=next(c[2] for c in cases if c[0]==key),arm='C',mode=mode,variant=op,omit=op)
        return
    for i,(name,_,params,brief) in enumerate(cases):
        for variant in ['base','edit']:
            p=params.copy()
            if variant=='edit':
                k=next(iter(p))
                p[k]=round(p[k]*1.12,7)
            for j in range(4):
                yield dict(id=name,p=p,arm='ABCD'[(i+j)%4],mode=mode,variant=variant)


def submit(folder,task):
    key='-'.join(task[k] for k in ('id','arm','variant'))
    d=folder/key
    d.mkdir()
    private=d/'private'
    private.mkdir()
    env=os.environ.copy()
    for k in ('APPDATA','LOCALAPPDATA','FREECAD_USER_HOME','TEMP','TMP'):
        env[k]=str(private)
    for k in ('PYTHONPATH','PYTHONHOME','FREECAD_USER_LIB','FREECAD_LIB'):
        env.pop(k,None)
    env['PATH']=str(BIN.parent)+os.pathsep+env['PATH']
    env['OPENBLAS_NUM_THREADS']=env['OMP_NUM_THREADS']='1'
    cfg=dict(task,launch_ns=time.time_ns())
    dump(d/'task.json',cfg)
    reason='no result'
    with (d/'process.log').open('xb') as log:
        try:
            proc=subprocess.run([str(BIN),'-I','-B','-c',BOOT,str(HERE/'worker.py')],cwd=d,env=env,
                                stdout=log,stderr=subprocess.STDOUT,timeout=120)
            reason='exit '+str(proc.returncode)
        except subprocess.TimeoutExpired:
            reason='120 s timeout'
    if not (d/'score.json').exists():
        dump(d/'score.json',dict(config=cfg,passed=False,saved=False,valid=False,phase='process',reason=reason))
    row=json.loads((d/'score.json').read_bytes())
    print(key, row['reason'],flush=True)
    return key,row


def run(mode,selection):
    assert mode in ('main','ablate','negative','transfer')
    folder=LAB/(mode+'-'+datetime.datetime.now().strftime('%Y%m%d-%H%M%S-%f'))
    folder.mkdir(parents=True)
    jobs=[j for j in plan(mode) if not selection or j['id'] in selection]
    workers=3
    print(folder,flush=True)
    def files():
        return {p.name:digest(p) for p in HERE.iterdir() if p.suffix in ('.json','.py','.md')}
    before=files()
    dump(folder/'plan.json',dict(program=before,jobs=jobs,workers=workers,python=digest(BIN)))
    with ThreadPoolExecutor(workers) as pool:
        rows=dict(pool.map(lambda job:submit(folder,job),jobs))
    dump(folder/'all.json',rows)
    dump(folder/'manifest.json',{p.relative_to(folder).as_posix():digest(p)
        for p in [*folder.glob('*/*.*'),folder/'all.json',folder/'plan.json'] if p.is_file()})
    assert all(files()[k]==h for k,h in before.items())
    print('passed',sum(r['passed'] for r in rows.values()),'of',len(rows))


if __name__=='__main__':
    run(sys.argv[1],sys.argv[2:])
