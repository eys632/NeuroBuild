"""Frozen offline lab runner. No adjudication imports, ground truth or live project API."""
import argparse
import subprocess
import uuid
from backend import sandbox_runner as vm
from .protocol import ROOT,LAB,OLD,HERE,MODELS,identity,read,write,core,digest,utc
from . import agent
SEEDS=(101,202,303)
TRANSFER=LAB/'transfer'

def assignment():
    order=[]
    for n in range(15):
        case=1+n%5
        seed=SEEDS[n%3]
        for arm in ('ABDC','BCAD','CDBA','DACB')[n%4]:
            order.append(dict(key=f'{arm}-{case}-{seed}',arm=arm,case=case,seed=seed,job_id=uuid.uuid4().hex))
    assert len(set(s['key'] for s in order))==60
    return order

def sha(path):return digest(path.read_bytes())

def sources():
    old=read(OLD/'frozen.json')
    assert sha(OLD/'frozen.json')==(OLD/'frozen.sha256').read_text()
    assert old['settings']['library']==core.bim_knowledge.LIBRARY_HASH
    assert old['settings']['options']==core.OPTIONS and old['settings']['budget']==core.LIMITS
    assert all(sha(ROOT/p)==h for p,h in old['sources'].items())
    assert read(LAB/'inputs.json')==old['inputs'] and sha(LAB/'base.ifc')==old['inputs']['sha256']
    assert sha(TRANSFER/'frozen.json')==(TRANSFER/'frozen.sha256').read_text().strip().split()[0]
    transfer=read(TRANSFER/'frozen.json')
    assert transfer['model_digest']==old['arms']['D']['digest']
    files=[LAB/'inputs.json',LAB/'base.ifc',OLD/'frozen.json',TRANSFER/'frozen.json',
           LAB/'blind/sealed.json',LAB/'historical/sealed.json',LAB/'blind/protocol.json',
           LAB/'blind/summary.json',LAB/'before.json']
    for k,v in transfer['files'].items():
        assert sha(ROOT/k)==v
        files.append(ROOT/k)
    files.extend(p for p in HERE.rglob('*') if p.is_file() and '__pycache__' not in p.parts)
    files.extend((ROOT/'experiments/minimal13').rglob('*.py'))
    files.extend((ROOT/'backend').rglob('*.py'))
    files.extend((ROOT/'scripts/sandbox/guest').rglob('*.py'))
    return {**old['sources'],**{p.relative_to(ROOT).as_posix():sha(p) for p in sorted(set(files))}}

def freeze():
    assert __debug__
    if (LAB/'frozen.json').exists():raise RuntimeError('already frozen')
    tree=sources()
    prior=read(OLD/'frozen.json')
    commit=subprocess.check_output(['git','rev-parse','HEAD'],cwd=ROOT,text=True).strip()
    for path in tree:
        if path.startswith('experiments/minimal14/'):
            if subprocess.check_output(['git','show',commit+':'+path],cwd=ROOT).replace(b'\r\n',b'\n')!=(ROOT/path).read_bytes().replace(b'\r\n',b'\n'):
                raise RuntimeError('uncommitted '+path)
    recorded=[identity(n).identity for n in MODELS]
    arms={a:dict(prior['arms']['D'],linked=a in 'CD',bounded=a in 'BD') for a in 'ABCD'}
    transfer={str(i+1):uuid.uuid4().hex for i,_ in enumerate(read(TRANSFER/'inputs.json')['jobs'])}
    assert len(transfer)==5
    write(LAB/'frozen.json',dict(created=utc(),commit=commit,order=assignment(),arms=arms,
        transfer=transfer,models=recorded,ollama=prior['ollama'],inputs=read(LAB/'inputs.json'),
        sources=tree,isolation=core.check_isolation(),guest_versions=prior['guest_versions'],
        settings=dict(options=core.OPTIONS,budget=core.LIMITS,seeds=SEEDS,investigations=4,
            library=core.bim_knowledge.LIBRARY_HASH,order='ABDC BCAD CDBA DACB over 15 blocks; then transfer D 101')))
    lock=sha(LAB/'frozen.json')
    with (LAB/'frozen.sha256').open('x') as f:f.write(lock)
    print(commit,lock,flush=True)

def check():
    if not __debug__:raise RuntimeError('assertions required')
    assert sha(LAB/'frozen.json')==(LAB/'frozen.sha256').read_text()
    fixed=read(LAB/'frozen.json')
    if sources()!=fixed['sources']:raise RuntimeError('source or protocol drift')
    ready=core.check_isolation()
    if any(ready[k]!=fixed['isolation'][k] for k in ('vm_id','dev_identity_absent','limits','teardown')):
        raise RuntimeError('environment drift')
    return fixed

def archive(log,spec):
    for rec in log['attempts']:
        if not rec.get('candidate_sha256'):continue
        execution=rec['runner']
        assert execution['verification']['status']=='passed' and not execution['resource_violation']
        view=LAB/'views'/f"{spec['key']}-{rec['attempt']}"
        view.mkdir(parents=True,exist_ok=True)
        for filename in ('candidate.ifc','scene.json'):
            data=vm.read_artifact(execution['job_id'],filename)
            if filename=='candidate.ifc':assert digest(data)==rec['candidate_sha256']
            path=view/filename
            if path.exists():assert path.read_bytes()==data
            else:
                with path.open('xb') as f:f.write(data)

def immutable_jobs(base):
    return {p.relative_to(base).as_posix():sha(p) for p in sorted((base/'jobs').glob('*/*')) if p.is_file()}

def run(transfer=False):
    fixed=check()
    if transfer:
        assert read(LAB/'sealed.json')['jobs']==immutable_jobs(LAB)
        root=TRANSFER
        tasks=read(root/'inputs.json')['jobs']
        order=[dict(arm='D',case=int(n),seed=101,key='transfer-'+n,job_id=v) for n,v in fixed['transfer'].items()]
        write(root/'run.json',dict(cases=fixed['transfer']))
    else:
        root=LAB
        tasks=fixed['inputs']['jobs']
        order=fixed['order']
    for i,item in enumerate(order,1):
        key,uid=item['key'],item['job_id']
        folder=root/'jobs'/uid
        target=folder/'selection.json'
        if target.exists():
            assert (folder/'result.json').exists()
            continue
        check()
        setting=fixed['arms'][item['arm']]
        model=identity(setting['model'])
        spec=tasks[item['case']-1]
        filename=root/spec['filename'] if transfer else LAB/'base.ifc'
        h=spec['sha256'] if transfer else fixed['inputs']['sha256']
        subject=dict(request=spec['request'],selected_ids=spec['selected_ids'],input_ifc=filename.read_bytes(),
                     revision=spec.get('revision',fixed['inputs']['revision']),previous=[])
        assert digest(subject['input_ifc'])==h
        print(utc(),i,key,uid,'start',flush=True)
        if folder.exists():
            log=read(folder/'result.json')
            if log['status']=='running' or log.get('agent_version')!='minimal14':
                raise RuntimeError('incomplete execution requires explicit audit before resumption')
            choice=agent.finalize(log)
        else:
            log,choice=agent.run(subject,model,item['seed'],folder.parent,uid,setting['linked'],setting['bounded'])
        if log.get('survey') and log['survey']['versions']!=fixed['guest_versions']:raise RuntimeError('guest drift')
        assert log['input_sha256']==h and log['job_id']==uid
        assert all(c['digest']==setting['digest'] for c in log['calls'])
        if not transfer:archive(log,item)
        write(target,choice)
        print(utc(),key,log['status'],len(log['calls']),[t['status'] for t in log['attempts']],
              'focus',choice['selected'],choice['status'],str(log.get('error',''))[-140:],flush=True)
        if log['status']=='infrastructure_failed':raise RuntimeError('inspect archived infrastructure error')
    check()
    write(root/'sealed.json',dict(freeze=sha(LAB/'frozen.json'),jobs=immutable_jobs(root)))
    print(utc(),'sealed',len(order),flush=True)

if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('mode',choices=['freeze','check','primary','transfer'])
    mode=parser.parse_args().mode
    if mode=='freeze':freeze()
    elif mode=='check':print(check()['commit'])
    else:run(mode=='transfer')
