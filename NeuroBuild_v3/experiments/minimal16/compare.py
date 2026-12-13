"""Original-only blind interpretation, then evaluate BOTH variants independently without labels."""
import argparse,sys,subprocess
from uuid import uuid4
from .protocol import LAB,OLD,ROOT,HERE,read,write,identity,ready,utc,core,digest,fingerprint
from . import agent as new,observations as obs
from .agent import baseline,Stopped
from experiments.minimal15.units import TOL

OUT=LAB/'comparison'
TALK=LAB/'phrasing'
PAIR=LAB/'pairs'
SEED=101
def h(p):return digest(p.read_bytes())
def commit():return subprocess.check_output(['git','rev-parse','HEAD'],cwd=ROOT,text=True).strip()
def files():
    roster=[HERE/(n+'.py') for n in ('protocol','agent','intent','verifier','observe_guest','measure','observations',
            'control','compare','forensic','fixtures','fixture_guest','phrasing','transfer','transfer_guest')]
    roster+=[HERE/'criteria.md',PAIR/'inputs.json',PAIR/'sealed.json',PAIR/'truth.json',TALK/'inputs.json',
             TALK/'inputs.sealed.json',TALK/'truth.json',TALK/'replies.json',LAB/'transfer/frozen.json',
             LAB/'measurements/sealed.json',OLD/'frozen.json',LAB/'isolation.json']
    return {p.relative_to(ROOT).as_posix():h(p) for p in roster}
def schedule(folder):
    return [arm+'-'+s['key'] for j,s in enumerate(read(folder/'inputs.json')['jobs'])
            for arm in ('BV' if j%2==0 else 'VB')]
def freeze():
    assert __debug__ and not (OUT/'frozen.json').exists()
    m=identity().identity
    source=files()
    for p in source:
        if p.startswith('experiments/'):
            d=subprocess.check_output(['git','show','HEAD:'+p])
            assert d.replace(b'\r\n',b'\n')==(ROOT/p).read_bytes().replace(b'\r\n',b'\n')
    assert all(h(ROOT/p)==v for p,v in read(OLD/'frozen.json')['sources'].items())
    write(OUT/'frozen.json',dict(time=utc(),commit=commit(),sources=source,model=m,
          budget=core.LIMITS,options=core.OPTIONS,seed=SEED,tolerance=TOL,order=schedule(PAIR),
          phrases=schedule(TALK),review='per original interpretation in order, indices 0 then 1, fresh context',
          ready=ready()))
    (OUT/'frozen.sha256').write_text(h(OUT/'frozen.json'),encoding='ascii')
def check():
    f=read(OUT/'frozen.json')
    assert __debug__ and h(OUT/'frozen.json')==(OUT/'frozen.sha256').read_text().strip()
    assert f['sources']==files() and f['budget']==core.LIMITS and f['options']==core.OPTIONS
    seal=read(LAB/'measurements/sealed.json')
    assert all(h(LAB/'measurements'/p)==v for p,v in seal['files'].items())
    for root,manifest in ((PAIR,PAIR/'sealed.json'),(TALK,TALK/'inputs.sealed.json'),
                          (ROOT,LAB/'transfer/frozen.json')):
        assert all(h(root/p)==v for p,v in read(manifest)['files'].items())
    return f

def subject(folder,s):
    raw=(folder/s['filename']).read_bytes()
    assert digest(raw)==s['sha256']
    return dict(request=s['request'],selected_ids=s['selected_ids'],revision=s['revision'],input_ifc=raw,
           input_sha256=s['sha256'],previous=[],conditions='Respect existing project units, objects and storeys.')

def instance(arm,case,folder,name,model):
    model.identity['options']=dict(core.OPTIONS,seed=SEED)
    job=(baseline if arm=='B' else new).Job(case,folder,model,SEED,job_id=name,library=True,attempts=3)
    job.arm='C'
    job.measured=job.judgment=job.bounded=job.linked=True
    job.additional_map=False
    job.parent=None
    job.result['readiness']=ready()
    return job
def finish(job,arm):
    job.result.update(reachability=new.classification(arm,job.result),lookups=job.lookups,
            duration_ms=job.elapsed(),finished_at=utc())
    job.persist()
    print(job.job_id,job.result['status'],len(job.result['calls']),job.result.get('error','')[:120],flush=True)
def seal(root,folder,names):
    out=root/folder
    for name in names:
        assert read(out/name/'result.json')['status']!='running'
    return {p.relative_to(root).as_posix():h(p) for name in names for p in sorted((out/name).glob('*.json'))}

def interpret():
    f=check()
    assert (LAB/'rules/sealed.json').exists()
    model=identity()
    for root,base,names in ((TALK,TALK,f['phrases']),(OUT,PAIR,f['order'])):
        specs={s['key']:s for s in read(base/'inputs.json')['jobs']}
        for name in names:
            arm,key=name.split('-')
            if (root/'jobs'/name/'result.json').exists():
                assert read(root/'jobs'/name/'result.json')['status']!='running'
                continue
            s=specs[key]
            job=instance(arm,subject(base,s),root/'jobs',name,model)
            job.result.update(conversation_id=uuid4().hex,selection_hash=fingerprint(s['selected_ids']))
            try:
                info=job.discover()
                job.result.update(info=info,status='interpreted')
            except Stopped as exc:job.result.update(error=str(exc),status=exc.status)
            except Exception as exc:job.result.update(error=repr(exc),status='infrastructure_failed')
            job.result['waiting']=job.result['status']=='needs_info'
            finish(job,arm)
        write(root/'interpretations.json',seal(root,'jobs',names))

def review():
    f=check();model=identity()
    assert seal(OUT,'jobs',f['order'])==read(OUT/'interpretations.json')
    specs={s['key']:s for s in read(PAIR/'inputs.json')['jobs']}
    orders=[]
    for name in f['order']:
        arm,key=name.split('-')
        s=specs[key]
        first=read(OUT/'jobs'/name/'result.json')
        for index,v in enumerate(s['variants']):
            uid=name+'-'+str(index);orders.append(uid)
            if (OUT/'reviews'/uid/'result.json').exists():
                assert read(OUT/'reviews'/uid/'result.json')['status']!='running'
                continue
            assert h(PAIR/v['filename'])==v['sha256']
            job=instance(arm,subject(PAIR,s),OUT/'reviews',uid,model)
            job.result.update({k:first.get(k) for k in ('entry','intent','plan')})
            job.result.update(prior=h(OUT/'jobs'/name/'result.json'),candidate_sha256=v['sha256'])
            if first['status']!='interpreted':
                job.result.update(status='no_entry')
            else:
                job.plan=first['plan'];job.catalog=first['catalog']
                job.attempt=1
                record=obs.record(s,v)
                job.result['attempts']=[record]
                try:
                    item,e=job.review(first['info'],record,{})
                    assert item['binding']['candidate']==v['sha256']
                    job.result.update(status=item['effective'])
                except Stopped as exc:job.result.update(error=str(exc),status=exc.status)
                except Exception as exc:job.result.update(error=repr(exc),status='infrastructure_failed')
            finish(job,arm)
    write(OUT/'sealed.json',dict(interpretations=h(OUT/'interpretations.json'),
          reviews=seal(OUT,'reviews',orders),rules=h(LAB/'rules/sealed.json')))

def resume(names):
    f=check()
    assert seal(TALK,'jobs',f['phrases'])==read(TALK/'interpretations.json')
    specs={s['key']:s for s in read(TALK/'inputs.json')['jobs']}
    model=identity()
    for name in names:
        arm,key=name.split('-')
        p=TALK/'jobs'/name/'result.json'
        initial=read(p);s=specs[key]
        assert initial['waiting'] and not initial['attempts'] and len(initial['calls'])==1
        reply=read(TALK/'replies.json')[key]
        parent=dict(conversation_id=initial['conversation_id'],question=initial['question'],answer=reply,
                    prior=h(p),version=1,selection_hash=fingerprint(s['selected_ids']),base=s['sha256'])
        folder=TALK/'resume'/name
        folder.mkdir(parents=True)
        case=subject(TALK,s)
        case.update(request=s['request']+'\n사용자 답변: '+reply)
        log,selection=new.run_policy(arm,case,model,SEED,folder,uuid4().hex,parent)
        write(folder/'result.json',log)
        write(folder/'selection.json',selection)
        from .study import archive
        archive(log,dict(job_id=log['job_id']),folder)
        print(name,log['status'],selection['normal'],flush=True)
    write(TALK/'resumed.json',seal(TALK,'resume',names))

if __name__=='__main__':
    if sys.argv[1]=='resume':resume(sys.argv[2:])
    else:dict(freeze=freeze,interpret=interpret,review=review)[sys.argv[1]]()
