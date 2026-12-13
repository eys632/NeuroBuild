"""A separate scorer with defect taxonomy frozen before inference."""
from .compare import check,OUT,PAIR,seal,h,read
from .protocol import write
from .forensic import once,export
from collections import Counter

# Credit only measured contradictions, not unclear language or a reviewer veto.
CONFLICT=dict(displacement=['displacement'],prohibited_movement=['outside scope move'],
    direction=['displacement'],target=['outside scope move','missing required move'],height=['height'],
    connectivity=['connected','orthogonal_turn'],gap=['gap'],through=['through'],
    assignment=['assignment has no complete match'],rotation=['outside scope rotation'],
    count=['count'],relative_direction=['relative_side','gap'],support_offset=['centered_on'],
    alignment=['aligned'],optional_direction=['displacement'])

def audit(log,t):
    rec=(log['attempts'] or [{}])[0]
    item=(rec.get('self_observations') or [{}])[-1]
    bind=item.get('binding',{})
    grants=bind.get('rights',{})
    proof=bind.get('object_proof',{})
    events=[]
    for r in (t or {}).get('rejected',[]):
        discharged=any(v['proposal']==r for v in grants.get('discharged',[]))
        witness=next((v for v in proof.get('rejections',[])if v['proposal']==r),{})
        c=rec['measurement']['details']['delta']
        if r['op']=='create':
            p=witness.get('proof') or {}
            supported=(witness.get('proven',False) and p.get('added')==c['added'] and
                p.get('roots')==c['new_roots'] and (not c['added'] or (
                    {v['id'] for v in p['full_inventory']}==set(c['added']) and all(
                    x['level'] and x['count_source'] and x['source'] and x['witness'] and x['shape']['closed']
                    and x['contacts'] for x in p['full_inventory']))))
        else:
            k=r['id'];op='void' if r['op']=='cut' else r['op']
            supported=bool(k in grants.get('observed',{}) and op not in grants['observed'][k] and grants.get('graph')
                          and not grants['violations'] and not grants['warnings'])
        events.append(dict(proposal=r,released=discharged,unproved=bool(discharged and not supported)))
    return dict(status=log['status'],pass_control=log['status']=='finish',violations=bind.get('violations',[]),
        warnings=bind.get('warnings',[]),action=item.get('action'),role=item.get('role'),
        role_expected=bind.get('authorized_role'),rejections=events,error=log.get('error'))

def run():
    f=check()
    sealed=read(OUT/'sealed.json')
    assert seal(OUT,'jobs',f['order'])==read(OUT/'interpretations.json')
    assert sealed['interpretations']==h(OUT/'interpretations.json')
    assert seal(OUT,'reviews',[k+'-'+i for k in f['order'] for i in '01'])==sealed['reviews']
    truth=read(PAIR/'truth.json')
    result=[]
    for name in f['order']:
        arm,key=name.split('-')
        initial=read(OUT/'jobs'/name/'result.json')
        t=initial.get('intent') or {}
        logs=[read(OUT/'reviews'/(name+'-'+i)/'result.json')for i in '01']
        assert all(l.get('intent')==initial.get('intent') and l['prior']==h(OUT/'jobs'/name/'result.json') for l in logs)
        actual=[audit(r,t)for r in logs]
        meta=truth[key]
        p,n=actual[meta['positive']],actual[meta['negative']]
        v=meta['defect']
        reasons=[b for b in n['violations']if any(b==kind or b.startswith(kind+' ')for kind in CONFLICT[v])]
        calls=[c for z in [initial]+logs for c in z['calls']]
        result.append(dict(arm=arm,key=key,defect=v,positive=p['pass_control'],negative=n['pass_control'],
                hit=bool(reasons and not n['pass_control']),matches=reasons,proposed=t.get('proposal',{}).get('actions',[]),
                reason=actual,positive_index=meta['positive'],calls=len(calls),elapsed_ms=sum(z['duration_ms'] for z in [initial]+logs),
                inference_ms=sum(x['duration_ms'] for x in calls),generated=sum(x['eval_count'] for x in calls),
                input_tokens=sum(x['prompt_tokens']for x in calls)))
    write(OUT/'summary.json',dict(rows=result));once(OUT/'summary.csv',export(result))
    for a in 'VW':
        for prefix in ('P','J'):
            r=[x for x in result if x['arm']==a and x['key'].startswith(prefix)]
            print(a,prefix,Counter((x['positive'],x['negative'])for x in r),sum(x['hit'] for x in r),
                 sum(s['unproved']for x in r for y in x['reason']for s in y['rejections']))
if __name__=='__main__':run()
