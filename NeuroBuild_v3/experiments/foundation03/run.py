"""Independent design authoring, replay and readback. No production inputs."""
import argparse
import concurrent.futures as futures
import datetime
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import time
import uuid

from author import CASES, dims, initial, equivalent

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
LAB = ROOT/'runtime/foundations/03'
CAD = ROOT/'.tools/FreeCAD-26.3/FreeCAD_26.3-Windows-x86_64/bin/python.exe'
CHANNELS = 'ABCD'
# Start isolated, then after loading the CAD runtime, audit the local program and its reads.
BOOT = """
import sys,os,runpy,json,math,re,operator,hashlib,pathlib
from pathlib import Path
home=Path(sys.executable).resolve().parent
sys.path.insert(0,str(home))
dll=os.add_dll_directory(str(home))
import FreeCAD,Part
import sys,os,runpy,json
from pathlib import Path
home=Path(sys.executable).resolve().parent
script=sys.argv[1]
if script=='observe.py':
    import MeshPart,itertools
root=Path.cwd().resolve()
allowed={p.name for p in root.iterdir() if p.is_file()}
events=[]
def audit(event,args):
    if event in ('socket.connect','subprocess.Popen','os.system'):
        raise PermissionError(event)
    if event!='open' or isinstance(args[0],int):
        return
    p=Path(os.fsdecode(args[0])).resolve()
    if p.is_relative_to(home.parent):
        return
    flag=args[2]&os.O_ACCMODE if hasattr(os,'O_ACCMODE') else args[2]&3
    write=flag!=0
    ok=p.parent==root and (p.name in allowed if not write else p.name in
        {'next.json','engine-log.json','observation.json','access.json'})
    events.append([p.name,'write' if write else 'read',ok])
    if not ok:
        raise PermissionError(str(p))
sys.addaudithook(audit)
try:
    runpy.run_path(script,run_name='__main__')
finally:
    with open('access.json','x',encoding='utf8') as fp:
        json.dump(events,fp)
"""


def sha(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()


def read(path):
    return json.loads(path.read_bytes())


def put(path, item):
    with path.open('x', encoding='utf8') as out:
        json.dump(item,out,ensure_ascii=False,allow_nan=False,separators=(',',':'))


def phase(root,script,inputs):
    # A random leaf, independent of case and arm. No inherited PYTHONPATH or caller CWD.
    folder = root/'workers'/uuid.uuid4().hex[:14]
    folder.mkdir(parents=True)
    for name,value in inputs.items():
        if isinstance(value,Path):
            shutil.copyfile(value,folder/name)
        else:
            put(folder/name,value)
    shutil.copyfile(HERE/script,folder/script)
    hashes = {p.name:sha(p) for p in folder.iterdir()}
    temp = folder/'private'
    temp.mkdir()
    env = {k:v for k,v in os.environ.items() if k.upper() in
           {'SYSTEMROOT','WINDIR','NUMBER_OF_PROCESSORS','PROCESSOR_ARCHITECTURE','COMSPEC'}}
    env['PATH'] = os.pathsep.join((str(CAD.parent),str(Path(os.environ['SystemRoot'])/'System32')))
    for key in ('APPDATA','LOCALAPPDATA','FREECAD_USER_HOME','TEMP','TMP','USERPROFILE'):
        env[key]=str(temp)
    start=time.perf_counter()
    try:
        proc=subprocess.run([str(CAD),'-I','-B','-c',BOOT,script],cwd=folder,env=env,
                            capture_output=True,timeout=80)
        code=proc.returncode
        if proc.stderr or proc.stdout:
            (folder/'console.log').write_bytes(proc.stdout+proc.stderr)
    except subprocess.TimeoutExpired:
        code=-1
    log=dict(files=hashes,ms=round((time.perf_counter()-start)*1000,2),code=code)
    log['unchanged']=all(sha(folder/n)==h for n,h in hashes.items())
    log['access_ok']=(folder/'access.json').exists() and all(
        allowed for _,_,allowed in read(folder/'access.json'))
    put(folder/'audit.json',log)
    if not log['access_ok'] or not log['unchanged'] or code:
        raise RuntimeError('worker failed '+str(folder)+' '+str(log))
    return folder


def execute(root, doc, request, static=None):
    provided = {'document.json':doc,'edit.json':request}
    if static:
        for k,path in static.items():
            provided['static_'+k+'.brep']=path
    return phase(root,'engine.py',provided)


def shapes(folder):
    return {f.stem:f for f in folder.glob('*.brep') if not f.name.startswith('static_')}


def inspect(root,folder,case,params):
    inputs = {k+'.brep':p for k,p in shapes(folder).items()}
    inputs['expected.json']={'case':case,'p':params}
    return phase(root,'observe.py',inputs)


def trial(root,doc,request,case,params,static=None):
    row=dict(case=case,p=dict(params),edit=request,ok=False)
    stage='engine'
    try:
        folder=execute(root,doc,request,static)
        row['run']=folder.name
        log=read(folder/'engine-log.json')
        if not log['ok']:
            row.update(error=log['error'],failure='rejected')
            return row
        saved=read(folder/'next.json')
        row.update(labels=saved['inputs']==params,document=sha(folder/'next.json'),
                   solids={k:sha(p) for k,p in shapes(folder).items()})
        stage='measurement'
        obs=inspect(root,folder,case,params)
        row['read']=obs.name
        result=read(obs/'observation.json')
        assert log['version']==result['version']==[['26','3','0'],'8.0.2']
        assert {k:v['sha256'] for k,v in result['objects'].items()}==row['solids']
        row['geometry']=result['pass']
        row['ok']=row['labels'] and row['geometry']
        row['failed_metrics']=[m['label'] for m in result['metrics'] if not m['ok']]
        if not row['ok']:
            row['failure']='geometry' if row['labels'] else 'labels'
    except Exception as exc:
        row.update(error=str(exc),failure=stage)
    return row


STEPS = ['start','x','xy','xy_y0','xy_back','y','yx','yx_x0','yx_back']


def sequence(case):
    params = dims(case)
    x,y = params
    for step,(key,index,parent) in zip(STEPS,[
            (None,None,None),(x,1,'start'),(y,1,'x'),(y,0,'xy'),(x,0,'xy_y0'),
            (y,1,'start'),(x,1,'y'),(x,0,'yx'),(y,0,'yx_x0')]):
        yield step,parent,{} if not key else {key:params[key][index]}


def series(root,case,arm,seeds):
    first = root/'designs'/(case+'-'+arm+'.json')
    rows = {}
    static=seeds[case] if arm=='A' else None
    for step,parent,edit in sequence(case):
        if parent:
            prev=rows[parent]
            if not prev.get('document'):
                rows[step]=dict(ok=False,failure='prior',edit=edit,case=case)
                continue
            doc=root/'workers'/prev['run']/'next.json'
            assert sha(doc)==prev['document']
            params={**prev['p'],**edit}
            if arm=='A':
                # Static replay uses the last saved shapes, never the seed after the first step.
                static=shapes(doc.parent)
        else:
            doc=first
            params=initial(case)
        row=trial(root,doc,edit,case,params,static)
        row['parent']=parent
        rows[step]=row
    put(root/'rows'/(case+'-'+arm+'.json'),rows)
    print(case,arm,sum(r['ok'] for r in rows.values()),[r.get('error','') for r in rows.values() if 'error' in r][:1],flush=True)
    return rows


def seed(root,name):
    folder=execute(root,root/'designs'/(name+'-C.json'),{})
    assert read(folder/'engine-log.json')['ok'], folder
    return shapes(folder)


def start():
    import controls
    arg=argparse.ArgumentParser()
    arg.add_argument('--jobs',type=int,choices=range(1,9),default=5)
    opts=arg.parse_args()
    stamp=datetime.datetime.now().strftime('%Y%m%d-%H%M%S-%f')
    root=LAB/('trial-'+stamp)
    (root/'rows').mkdir(parents=True)
    print(root,flush=True)
    scripts=['engine.py','author.py','observe.py','controls.py','run.py','protocol.md','metrology.md','transfer.md']
    hashes={key:sha(HERE/key) for key in scripts}
    put(root/'plan.json',dict(hashes=hashes,binary=sha(CAD),workers=opts.jobs,sequence=STEPS))
    subprocess.run([sys.executable,'-I','-B',str(HERE/'author.py'),str(root/'designs')],check=True)
    for case in CASES:
        assert equivalent(*[read(root/'designs'/(case+'-'+arm+'.json')) for arm in 'CD'])
    with futures.ThreadPoolExecutor(opts.jobs) as pool:
        seeds=dict(zip(CASES,pool.map(lambda n:seed(root,n),CASES)))
        put(root/'seed.json',{n:next(iter(m.values())).parent.name for n,m in seeds.items()})
        jobs = {(case,arm):pool.submit(series,root,case,arm,seeds) for case in CASES for arm in CHANNELS}
        rows={case+'-'+arm:future.result() for (case,arm),future in jobs.items()}
        put(root/'main.json',rows)
        controls.run(sys.modules[__name__],root,pool,rows)
    assert hashes=={key:sha(HERE/key) for key in scripts}
    files={str(p.relative_to(root).as_posix()):sha(p) for p in sorted(root.rglob('*'))
           if p.is_file() and 'private' not in p.parts}
    put(root/'manifest.json',files)
    print(len(files),'sealed',root,flush=True)


if __name__=='__main__':
    if not __debug__:
        raise SystemExit('Assertions required')
    start()
