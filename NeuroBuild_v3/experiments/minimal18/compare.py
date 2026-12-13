"""C. Blinded controls. Reuse each arm's one interpretation for both variants."""
from uuid import uuid4
import sys,subprocess
from .protocol import LAB,OLD,ROOT,HERE,read,write,core,vm,identity,utc,ready,digest,fingerprint
from . import bridge,agent
from experiments.minimal17 import agent as w, observations as obs
from experiments.minimal16 import invariants,measure
from backend.autonomous_agent import Stopped

OUT=LAB/'comparison'
K=LAB/'contrast'
PAIR=OLD/'pairs'


def h(p):return digest(p.read_bytes())


def specs():
    jobs=read(PAIR/'inputs.json')['jobs']
    for row in jobs:
        row.update(seed=101,folder=PAIR)
    for s in read(K/'inputs.json')['jobs']:
        sides=['positive','negative']
        if int(fingerprint(s['case'])[:4],16)%2:sides.reverse()
        variants=[dict(filename=s[a],runner=s['runners'][a],sha256=s['sha256'][a]) for a in sides]
        jobs.append(dict(key=s['case'],filename=s['source'],request=s['text'],selected_ids=s['selection'],
            sha256=s['sha256']['source'],revision='synthetic-'+s['sha256']['source'][:16],
            seed=s['seed'],variants=variants,folder=K))
    return {s['key']:s for s in jobs}


def files():
    paths=[LAB/'policy.json',HERE/'compare.py',HERE/'compare_score.py',PAIR/'inputs.json',PAIR/'truth.json',
        PAIR/'sealed.json',OLD/'measurements/sealed.json',K/'inputs.json',*sorted(HERE.glob('contrast*.py'))]
    for s in specs().values():
        base=s['folder']
        assert h(base/s['filename'])==s['sha256']
        for v in s['variants']:
            assert h(base/v['filename'])==v['sha256']
            if base==K:paths.extend([base/s['filename'],base/v['filename'],base/v['runner']])
    return {p.relative_to(ROOT).as_posix():h(p) for p in sorted(set(paths))}


def freeze():
    proof=read(OLD/'measurements/sealed.json')
    assert all(h(OLD/'measurements'/p)==v for p,v in proof['files'].items())
    assert all(h(PAIR/p)==v for p,v in read(PAIR/'sealed.json').items())
    group=specs()
    assert len(group)>22
    order=[arm+'-'+s for j,s in enumerate(group) for arm in ('WG' if j%2==0 else 'GW')]
    manifest=dict(time=utc(),commit=subprocess.check_output(['git','rev-parse','HEAD'],text=True).strip(),
        model=identity().identity,order=order,files=files(),ready=ready(),schedule='one scope per arm, variants in sealed order')
    write(OUT/'frozen.json',manifest)
    (OUT/'frozen.sha256').write_text(h(OUT/'frozen.json'),encoding='ascii')
    print(manifest['commit'],len(order),h(OUT/'frozen.json'))


def check():
    f=read(OUT/'frozen.json')
    assert __debug__ and h(OUT/'frozen.json')==(OUT/'frozen.sha256').read_text('ascii')
    assert f['files']==files()
    assert all(h(ROOT/p)==v for p,v in read(LAB/'policy.json')['sources'].items())
    return f


def make(s,v):
    if s['folder']==PAIR:return obs.record(s,v)
    filename=OUT/'observations'/(fingerprint([s['sha256'],s['selected_ids'],v['sha256']])+'.json')
    if not filename.exists():
        m=measure.measure((K/s['filename']).read_bytes(),(K/v['filename']).read_bytes(),s['selected_ids'],[])
        write(filename,m)
    runner=read(K/v['runner'])
    assert runner['verification']['status']=='passed'
    assert digest(vm.read_artifact(runner['job_id'],'candidate.ifc'))==v['sha256']
    return dict(runner=runner,measurement=read(filename),code_sha256=None,attempt=1,
                input_sha256=s['sha256'],candidate_sha256=v['sha256'])


def instance(arm,s,folder,uid,model):
    seed=s['seed']
    model.identity['options']=dict(core.OPTIONS,seed=seed)
    case=dict(request=s['request'],selected_ids=s['selected_ids'],revision=s['revision'],
           input_ifc=(s['folder']/s['filename']).read_bytes(),input_sha256=s['sha256'],previous=[],
           conditions='Respect existing project units, objects and storeys.')
    cls=w.Job if arm=='W' else agent.Job
    job=cls(case,folder,model,seed,job_id=uid,library=True,attempts=3)
    job.arm='C'
    job.measured=job.judgment=job.bounded=job.linked=True
    job.additional_map=False
    job.parent=None
    job.result.update(readiness=ready(),guest_checks=[])
    return job


def seal(folder,names):
    for name in names:
        assert read(OUT/folder/name/'result.json')['status']!='running'
    return {p.relative_to(OUT).as_posix():h(p) for name in names for p in sorted((OUT/folder/name).glob('*.json'))}


def run():
    f=check()
    model=identity()
    group=specs()
    names=[]
    for phase in ('jobs','reviews'):
        for name in f['order']:
            arm,key=name.split('-')
            s=group[key]
            for idx in ([None] if phase=='jobs' else [0,1]):
                uid=name if idx is None else name+'-'+str(idx)
                path=OUT/phase/uid/'result.json'
                if idx is not None:names.append(uid)
                if path.exists():
                    assert read(path)['status']!='running'
                    continue
                job=instance(arm,s,OUT/phase,uid,model)
                log=job.result
                with bridge.isolated(arm=='W',log['guest_checks']):
                    try:
                        if idx is None:log.update(info=job.discover(),status='interpreted')
                        else:
                            base=OUT/'jobs'/name/'result.json'
                            first=read(base)
                            variant=s['variants'][idx]
                            log.update({k:first.get(k) for k in ('entry','intent','plan')})
                            log.update(prior=h(base),candidate_sha256=variant['sha256'])
                            if first['status']!='interpreted':log.update(status='no_entry')
                            else:
                                job.plan=first['plan'];job.catalog=first['catalog'];job.attempt=1
                                rec=make(s,variant)
                                log['attempts']=[rec]
                                item,_=job.review(first['info'],rec,{})
                                assert item['binding']['candidate']==variant['sha256']
                                log.update(status=item['effective'])
                    except Stopped as exc:log.update(error=str(exc),status=exc.status)
                    except Exception as exc:log.update(error=repr(exc),status='infrastructure_failed')
                log.update(lookups=job.lookups,duration_ms=job.elapsed(),finished_at=utc())
                job.persist()
                print(utc(),uid,log['status'],len(log['calls']),log.get('error','')[-160:],flush=True)
                if log['status']=='infrastructure_failed':raise RuntimeError('inspect retained observation')
        if phase=='jobs':write(OUT/'interpretations.json',seal(phase,f['order']))
    assert seal('jobs',f['order'])==read(OUT/'interpretations.json')
    check()
    write(OUT/'sealed.json',dict(interpretations=h(OUT/'interpretations.json'),
          reviews=seal('reviews',names),rules=h(LAB/'policy.json')))


if __name__=='__main__':dict(freeze=freeze,run=run,check=check)[sys.argv[1]]()
