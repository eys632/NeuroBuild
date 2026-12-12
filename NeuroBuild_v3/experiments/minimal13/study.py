"""Freeze and run the isolated experiment. No scoring imports or publication API."""
from pathlib import Path
from hashlib import sha256
import json, sys, os, subprocess, uuid, argparse
from datetime import datetime,timezone
from backend import autonomous_agent as core, sandbox_runner as vm
from backend.code_agent import LocalModel,digest,utc
from .remeasure import LAB,OLD,read,write
from . import agent

ROOT=LAB.parents[2]
HERE=Path(__file__).resolve().parent
SEEDS=(101,202,303)
def assignment():
    # Balanced Williams rows in 15 blocks. Rotate task order and interleave seeds.
    rows=('ABDC','BCAD','CDBA','DACB')
    order=[]
    for n in range(15):
        seed=SEEDS[n%3]
        case=1+(n%5)
        for arm in rows[n%4]:
            order.append(dict(key=f'{arm}-{case}-{seed}',arm=arm,case=case,seed=seed,job_id=uuid.uuid4().hex))
    for n in range(15):
        case=1+(n%5)
        seed=SEEDS[n%3]
        order.append(dict(key=f'E-{case}-{seed}',arm='E',case=case,seed=seed,job_id=uuid.uuid4().hex))
    assert len({o['key'] for o in order})==75
    return order

def hashes():
    files=[LAB/'inputs.json',LAB/'base.ifc',OLD/'inputs.json',OLD/'frozen.json',
           OLD/'baseline/criteria.md',ROOT/'experiments/root_cause_11/criteria.md',
           ROOT/'experiments/root_cause_11/geometry.vm.py',ROOT/'experiments/root_cause_11/minimal.py',
           HERE/'criteria.md',ROOT/'experiments/minimal12/criteria.md',ROOT/'docs/autonomous/generalization/release.json']
    for folder in [ROOT/'backend',ROOT/'experiments/minimal12',HERE]:
        files+=list(folder.rglob('*.py'))
    files+=list((ROOT/'scripts/sandbox/guest').rglob('*.py'))
    files+=[p for p in (HERE/'viewer').rglob('*') if p.is_file()]
    return {p.relative_to(ROOT).as_posix():digest(p.read_bytes()) for p in sorted(set(files))}

def sources():
    tags=read(OLD/'frozen.json')
    prior=read(LAB/'preflight.json')
    opts=tags['settings']
    if (core.LIMITS!=opts['budget'] or dict(core.OPTIONS,seed=101)!=opts['options']
        or opts['library_sha256']!=core.bim_knowledge.LIBRARY_HASH):raise RuntimeError('execution drift')
    for path,h in read(OLD/'baseline/release.json')['sources_sha256'].items():
        if digest((ROOT/path).read_bytes())!=h:raise RuntimeError(path)
    if (read(LAB/'inputs.json')!=read(OLD/'inputs.json') or
        digest((LAB/'base.ifc').read_bytes())!=read(LAB/'inputs.json')['sha256']):
        raise RuntimeError('input drift')
    for idx,k in enumerate(['C','D']):
        if prior['models'][idx]['digest']!=tags['arms'][k]['digest']:raise RuntimeError('unexpected installation')
    return tags

def identity(name,expected,version):
    m=LocalModel(name)
    if m.identity['ollama_version']!=version or m.identity['digest']!=expected or m.identity['quantization']!='Q4_K_M':
        raise RuntimeError('Ollama identity mismatch')
    return m

def freeze():
    old=sources()
    arms={}
    for arm in 'ABCDE':
        spec=old['arms']['D' if arm=='E' else 'C']
        m=identity(spec['model'],spec['digest'],old['ollama'])
        arms[arm]=dict(model=spec['model'],digest=spec['digest'],judgment=arm in 'BDE',
                       selection=arm in 'CDE',quantization=m.identity['quantization'],capabilities=m.identity['capabilities'])
    tree=hashes()
    commit=subprocess.check_output(['git','rev-parse','HEAD'],cwd=ROOT,text=True).strip()
    for path in tree:
        if path.startswith('experiments/minimal13/'):
            if subprocess.check_output(['git','show',commit+':'+path],cwd=ROOT).replace(b'\r\n',b'\n')!=(ROOT/path).read_bytes().replace(b'\r\n',b'\n'):
                raise RuntimeError('uncommitted '+path)
    write(LAB/'frozen.json',dict(created=utc(),commit=commit,order=assignment(),arms=arms,ollama=old['ollama'],
          inputs=read(LAB/'inputs.json'),sources=tree,isolation=core.check_isolation(),guest_versions=read(OLD/'C/jobs'/next(iter(read(OLD/'C/run.json')['cases'].values()))/'result.json')['survey']['versions'],
          settings=dict(options=core.OPTIONS,budget=core.LIMITS,seeds=SEEDS,investigations=4,
             library=core.bim_knowledge.LIBRARY_HASH,order='ABDC BCAD CDBA DACB x 3 + first 3 blocks; then E')))
    lock=sha256((LAB/'frozen.json').read_bytes()).hexdigest()
    with (LAB/'frozen.sha256').open('x')as f:f.write(lock)
    print(commit,lock,flush=True)

def check():
    if digest((LAB/'frozen.json').read_bytes())!=(LAB/'frozen.sha256').read_text():raise RuntimeError('freeze altered')
    protocol=read(LAB/'frozen.json')
    if hashes()!=protocol['sources']:raise RuntimeError('source drift')
    ready=core.check_isolation()
    if any(ready[k]!=protocol['isolation'][k] for k in ('vm_id','dev_identity_absent','limits','teardown')):
        raise RuntimeError('environment drift')
    return protocol

def archive(folder,log,spec):
    for t in log['attempts']:
        if not t.get('candidate_sha256'):continue
        execution=t['runner']
        assert execution['verification']['status']=='passed' and not execution['resource_violation']
        view=LAB/'views'/f"{spec['key']}-{t['attempt']}"
        view.mkdir(parents=True,exist_ok=True)
        for filename in ('candidate.ifc','scene.json'):
            data=vm.read_artifact(execution['job_id'],filename)
            if filename=='candidate.ifc':assert digest(data)==t['candidate_sha256']
            p=view/filename
            if p.exists():assert p.read_bytes()==data
            else:
                with p.open('xb') as f:f.write(data)

def run(arms):
    fixed=check()
    sources()
    for i,item in enumerate(fixed['order']):
        arm=item['arm']
        if arm not in arms:continue
        key,uid=item['key'],item['job_id']
        folder=LAB/'jobs'/uid
        target=folder/'selection.json'
        if target.exists():continue
        check()
        setting=fixed['arms'][arm]
        mod=identity(setting['model'],setting['digest'],fixed['ollama'])
        print(utc(),i+1,key,uid,'start',flush=True)
        case=dict(fixed['inputs']['jobs'][item['case']-1],input_ifc=(LAB/'base.ifc').read_bytes(),
                  revision=fixed['inputs']['revision'],previous=[])
        if folder.exists():
            log=read(folder/'result.json')
            if log['status']=='running':raise RuntimeError('unsealed job: inspect interruption before resuming')
            selection=agent.finalize(log,setting['selection'])
        else:
            log,selection=agent.run(case,mod,item['seed'],folder.parent,uid,setting['judgment'],setting['selection'])
        if log.get('survey') and log['survey']['versions']!=fixed['guest_versions']:raise RuntimeError('versions')
        assert log['input_sha256']==fixed['inputs']['sha256'] and log['job_id']==uid
        assert all(c['digest']==setting['digest'] for c in log['calls'])
        archive(folder,log,item)
        write(target,selection)
        print(utc(),key,log['status'],len(log['calls']),[t['status'] for t in log['attempts']],
              'focus',selection['selected'],selection['status'],str(log.get('error',''))[-125:],flush=True)
        if log['status']=='infrastructure_failed':raise RuntimeError('inspect archived infrastructure error')

if __name__=='__main__':
    args=argparse.ArgumentParser()
    args.add_argument('mode',choices=['freeze','check','primary','secondary'])
    mode=args.parse_args().mode
    if mode=='freeze':freeze()
    elif mode=='check':print(check()['commit'])
    elif mode=='primary':run('ABCD')
    elif mode=='secondary':
        fixed=check()
        assert all((LAB/'evaluation'/(r['key']+'.json')).is_file() for r in fixed['order'] if r['arm']!='E')
        run('E')
