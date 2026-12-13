"""Local-only ordered trial. Evaluator and oracle are inaccessible to the designer."""
import argparse
import subprocess
import uuid
from .protocol import ROOT,HERE,LAB,OLD,read,write,ready,identity,core,vm,digest,utc
from . import agent

def assignment():
    order=[]
    def add(arm,case,seed,subset):
        order.append(dict(key=f'{arm}-{case}-{seed}',arm=arm,case=case,seed=seed,
                          subset=subset,job_id=uuid.uuid4().hex))
    cases=[(k,s,'main')for s in (101,202,303)for k in range(1,6)]
    cases+=[('N'+str(j),404,'new') for j in range(1,9)]
    cases+=[('D'+str(j),606,'transfer') for j in range(1,7)]
    cases+=[('E'+str(j),707,'unseen') for j in range(1,7)]
    cases+=[('F'+str(j),808,'fresh') for j in range(1,13)]
    for i,(k,s,t) in enumerate(cases):
        for arm in ('WGT','GTW','TWG','WTG','TGW','GWT')[i%6]:add(arm,k,s,t)
    assert len(set(i['key']for i in order))==len(order)==141
    return order

def sha(p):return digest(p.read_bytes())

def sources():
    old=read(OLD/'frozen.json')
    assert all(sha(ROOT/p)==h for p,h in old['sources'].items())
    assert sha(OLD/'frozen.json')==(OLD/'frozen.sha256').read_text().strip().split()[0]
    assert read(LAB/'inputs.json')==old['inputs'] and sha(LAB/'base.ifc')==old['inputs']['sha256']
    register=LAB/'transfer/frozen.json'
    assert sha(register)==(LAB/'transfer/frozen.sha256').read_text().strip()
    # Protected labels are outside the designer path. Their hashes are registered by the evaluator.
    policy=read(LAB/'policy.json')
    assert all(sha(ROOT/p)==h for p,h in policy['sources'].items())
    files=[LAB/'inputs.json',LAB/'base.ifc',OLD/'frozen.json',LAB/'transfer/inputs.json',register,
           LAB/'phase1.json',LAB/'isolation.json',LAB/'policy.json']
    files.extend([HERE/'study.py',HERE/'evaluation.md',HERE/'authority.py',HERE/'authority.md',HERE/'test_authority.py',*sorted(HERE.glob('evaluate*.py')),*sorted(HERE.glob('transfer*.py'))])
    return {**policy['sources'],**{p.relative_to(ROOT).as_posix():sha(p) for p in sorted(set(files))}}

def freeze():
    assert __debug__ and not (LAB/'frozen.json').exists()
    tree=sources()
    commit=subprocess.check_output(['git','rev-parse','HEAD'],cwd=ROOT,text=True).strip()
    for name in tree:
        if name.startswith('experiments/minimal18/'):
            data=subprocess.check_output(['git','show',commit+':'+name],cwd=ROOT)
            if data.replace(b'\r\n',b'\n')!=(ROOT/name).read_bytes().replace(b'\r\n',b'\n'):
                raise RuntimeError('uncommitted '+name)
    old=read(OLD/'frozen.json')
    model=identity().identity
    setting=dict(old['settings'],seeds=[101,202,303,404,606,707,808],
                 order='WGT GTW TWG WTG TGW GWT rotating by triplet')
    fixed=dict(created=utc(),commit=commit,order=assignment(),sources=tree,
        settings=setting,ollama=model['ollama_version'],models=[model],inputs=old['inputs'],
        guest_versions=old['guest_versions'],isolation=ready(True),
        arms={a:dict(old['arms']['W'],spatial_map=a=='T',policy='17' if a=='W' else '18') for a in 'WGT'})
    write(LAB/'frozen.json',fixed)
    with (LAB/'frozen.sha256').open('x',encoding='ascii') as f:f.write(sha(LAB/'frozen.json'))
    print(commit,sha(LAB/'frozen.json'),len(fixed['order']))

def check():
    assert __debug__ and sha(LAB/'frozen.json')==(LAB/'frozen.sha256').read_text()
    fixed=read(LAB/'frozen.json')
    if sources()!=fixed['sources']:raise RuntimeError('code or protocol drift')
    live=ready()
    assert all(live[k]==v for k,v in fixed['isolation'].items() if k!='checked_at')
    return fixed

def archive(log,spec,base=LAB):
    for rec in log['attempts']:
        if not rec.get('candidate_sha256'):continue
        execution=rec['runner']
        assert execution['verification']['status']=='passed' and not execution['resource_violation']
        view=base/'views'/f"{spec.get('key',spec['job_id'])}-{rec['attempt']}"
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

def run():
    fixed=check()
    extra={v['key']:v for v in read(LAB/'transfer/inputs.json')['jobs']}
    for i,item in enumerate(fixed['order'],1):
        uid,key,case=item['job_id'],item['key'],item['case']
        folder=LAB/'jobs'/uid
        target=folder/'selection.json'
        if target.exists():
            assert (folder/'result.json').exists() and (folder/'bound.json').exists()
            assert read(folder/'bound.json')=={'selection':sha(target),'job':sha(folder/'result.json')}
            continue
        check()
        model=identity()
        setting=fixed['arms'][item['arm']]
        spec=extra[case] if case in extra else fixed['inputs']['jobs'][case-1]
        path=LAB/'transfer'/spec['filename'] if case in extra else LAB/'base.ifc'
        h=spec.get('sha256',fixed['inputs']['sha256'])
        subject=dict(request=spec['request'],selected_ids=spec['selected_ids'],input_ifc=path.read_bytes(),
                     revision=spec.get('revision',fixed['inputs']['revision']),previous=[])
        assert digest(subject['input_ifc'])==h
        print(utc(),i,key,uid,'start',flush=True)
        if folder.exists():raise RuntimeError('inspect unfinished job without resampling')
        args=(subject,model,item['seed'],folder.parent,uid)
        log,choice=agent.run_policy(item['arm'],*args)
        if log.get('survey'):assert log['survey']['versions']==fixed['guest_versions']
        assert log['input_sha256']==h and log['job_id']==uid and sha(path)==h
        assert all(c['digest']==setting['digest'] for c in log['calls'])
        assert not log.get('verified_for_approval') and not choice['verified_for_approval']
        assert all(c['context_length']==16384 for c in log['calls'])
        if log.get('shared'):
            mate=next(t for t in fixed['order'] if (t['case'],t['seed'])==(case,item['seed'])
                      and t['arm'] not in ('W',item['arm']))
            paired=folder.parent/mate['job_id']/'result.json'
            if paired.exists():
                other=read(paired)
                assert log['shared']==other['shared']
                n=log['shared']['calls']
                assert log['calls'][:n]==other['calls'][:n]
                assert all(log.get(k)==other.get(k) for k in ('intent','input_sha256','revision','request','selected_ids'))
                for index in range(1,n+1):
                    path0='call-%d.json'%index
                    assert sha(folder/path0)==sha(paired.parent/path0)
        archive(log,item)
        write(target,choice)
        write(folder/'bound.json',dict(selection=sha(target),job=sha(folder/'result.json')))
        print(utc(),key,log['status'],len(log['calls']),[t['status'] for t in log['attempts']],
              'focus',choice['selected'],choice['status'],str(log.get('error',''))[-140:],flush=True)
        if log['status']=='infrastructure_failed':raise RuntimeError('inspect archived infrastructure error')
    check()
    write(LAB/'sealed.json',dict(freeze=sha(LAB/'frozen.json'),jobs=immutable_jobs(LAB),
          shared={p.relative_to(LAB).as_posix():sha(p) for p in sorted((LAB/'shared').glob('*/*')) if p.is_file()},
          artifacts={v.relative_to(LAB).as_posix():sha(v) for v in sorted((LAB/'views').glob('*/*')) if v.is_file()}))
    print(utc(),'sealed',len(fixed['order']),flush=True)

if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('mode',choices=['freeze','check','run'])
    mode=parser.parse_args().mode
    if mode=='freeze':freeze()
    elif mode=='check':print(check()['commit'])
    else:run()
