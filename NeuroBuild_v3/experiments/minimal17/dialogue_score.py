"""Read-only post-seal assessor. No calls to the designer or selection logic."""
from __future__ import annotations

import math
from .protocol import digest, read, write
from .dialogue_state import require

TOLERANCE=dict(m=1e-4,rotation=1e-6,volume_m3=1e-7,triangle_m=1e-6)
ZERO=[0,0,0]


def adjudicate(base,new,truth):
    """Check actual SI min/max, origin, axes, shapes, all names and protected graph."""
    uid=truth['target']
    require(uid in base['items'] and bool(truth['name'])!=bool(truth['delta_m']),'bad criterion')
    checks=dict(roots=base['roots']==new['roots'],products=set(base['items'])==set(new['items']),
                protected_graph=base['scope']==new['scope'] and not new['corrected_prior_links'],
                schema=base['schema']==new['schema'],scale=base['scale']==new['scale'],
                warnings=not(base['warnings'] or new['warnings']))
    failures=[k for k,v in checks.items() if not v]
    details={}
    for key,x in base['items'].items():
        if key not in new['items']:
            failures.append(key+'/absent')
            continue
        y=new['items'][key]
        delta=truth['delta_m'] if key==uid and truth['delta_m'] else ZERO
        expected=truth['name'] if key==uid and truth['name'] else x['name']
        changed={}
        for attr in ['min','max','origin']:
            def vec(item):
                return [r[3] for r in item['matrix'][:3]] if attr=='origin' else item[attr]
            changed[attr]=[round(v-u,9) for u,v in zip(vec(x),vec(y),strict=True)]
        angular=max(abs(x['matrix'][i][j]-y['matrix'][i][j]) for i in range(3) for j in range(3))
        traits={item:x[item]==y[item] for item in ('kind','element','storey','local','closed')}
        traits.update(name=y['name']==expected,
            triangle_hash=delta!=ZERO or x['triangle_hash']==y['triangle_hash'],
            volume=math.isclose(x['volume'],y['volume'],abs_tol=TOLERANCE['volume_m3'],rel_tol=0),
            axis=angular<=TOLERANCE['rotation'],
            **{k:all(abs(v-w)<=TOLERANCE['m'] for v,w in zip(d,delta,strict=True))
               for k,d in changed.items()})
        failures.extend(key+'/'+k for k,v in traits.items() if not v)
        details[key]=dict(name_before=x['name'],name_after=y['name'],expected=expected,
                delta_m=changed,expected_m=delta,axis_error=angular,checks=traits)
    return dict(base=base['sha256'],candidate=new['sha256'],target=uid,checks=checks,
                verified=len(details),objects=details,reasons=failures,fit=not failures)


def measure(out,raw,roots,allowed,live):
    # The guest parses a copy, validates it independently and must return the identical bytes.
    from experiments.minimal15 import transfer
    from .protocol import core, LAB, ready
    require(core.DATA==LAB,'changed marker')
    p=out/'measured.json'
    if not p.exists():
        require(live,'missing live evidence')
        ready()
        measured,scene=transfer.measure(raw,roots,allowed)
        out.mkdir(parents=True,exist_ok=True)
        with (out/'scene.json').open('xb') as f:
            f.write(scene)
        write(p,measured)
    m=read(p)
    require(m['sha256']==digest(raw) and m['scene_sha256']==digest((out/'scene.json').read_bytes())
           and m['program_sha256']==digest(transfer.guest_source(roots,allowed).encode()),'probe drift')
    return m


def independently(out,source,folder,log,pick,truth,live):
    uid=truth['target']
    allowed={uid:dict(delta=truth['delta_m'] or ZERO,rotation_deg=0)}
    if truth['name']:
        allowed[uid]['name']=True
    base=measure(out/'original',source,[],allowed,live)
    results=[]
    for item in log['attempts']:
        n=item['attempt']
        r=dict(attempt=n,status=item['status'],fit=False,candidate=item.get('candidate_sha256'),
               reasons=['no verified candidate'],selected=pick['selected']==n)
        results.append(r)
        if not r['candidate']:
            continue
        runner=item['runner']
        require(runner['verification']['status']=='passed' and not runner['resource_violation'] and
            runner['status']=='succeeded' and item['input_sha256']==base['sha256'],'unverified IFC')
        raw=(folder/'views'/f"{log['job_id']}-{n}"/'candidate.ifc').read_bytes()
        require(digest(raw)==r['candidate'],'archived IFC drift')
        pos=out/str(n)
        m=measure(pos,raw,base['roots'],allowed,live)
        require(m['job_id']!=base['job_id'] and runner['job_id'] not in [base['job_id'],m['job_id']],
                'reused measurement')
        report=adjudicate(base,m,truth)
        report.update(original_probe=base['job_id'],candidate_probe=m['job_id'],execution=runner['job_id'])
        write(pos/'verdict.json',report)
        r.update(verified=report['verified'],checks=report['checks'],object=report['objects'].get(uid),
            assessment=m['job_id'],reasons=report['reasons'],fit=report['fit'])
    return results


def normal_delivery(log,pick,results):
    selected=[r for r in results if r['selected']]
    require(len(selected)<=1,'ambiguous choice')
    fit=bool(selected and selected[0]['fit'])
    any_fit=any(r['fit'] for r in results)
    if not pick['normal']:
        return dict(any_fit=any_fit,fit=fit,normal=False,delivered=False)
    require(len(selected)==1 and bool(selected[0]['candidate']) and
            selected[0]['candidate']==pick['candidate_id']==log['candidate_sha256'] and
            log['status']==pick['termination']=='candidate_only' and not pick['budget_exhausted'],
            'normal without selected candidate')
    c,=[c for c in pick['candidates'] if c['attempt']==pick['selected']]
    require(c['id']==pick['candidate_id'] and c['model_action']==c['action']=='finish' and
            c['decisions'] and c['decisions'][-1]['action']=='finish' and not c['violations'],
            'normal without effective model finish')
    return dict(any_fit=any_fit,fit=fit,normal=True,delivered=fit)


def counts(rows):
    need=[r for r in rows if r['reserved']]
    no=[r for r in rows if not r['reserved']]
    resumed=[r for r in need if r['resumed']]
    def rate(n,d):
        return dict(n=n,d=d,ratio=None if not d else n/d)
    def rates(group):
        return {k:rate(sum(bool(r[k]) for r in group),len(group)) for k in (
            'matched','prior_code','resumed','any_fit','fit','normal','delivered','reasked')}
    return dict(total=len(rows),required=len(need),immediate=len(no),
        unnecessary=rate(sum(bool(r['question']) for r in no),len(no)),
        immediate_go=rate(sum(r['status']=='inspect_original' for r in no),len(no)),
        go_before_answer=rate(sum(r['status']=='inspect_original' for r in need),len(need)),
        blocked_entry=sum(r['status'] not in ('inspect_original','needs_info') for r in rows),
        early_runs=sum(r['early_runs'] for r in need),all_required=rates(need),resumed=rates(resumed),
        false_normal=rate(sum(r['normal'] and not r['fit'] for r in need),sum(r['normal'] for r in need)),
        entry_calls=sum(r['calls'] for r in rows),entry_ms=sum(r['ms'] for r in rows),
        resume_calls=sum(r['resume_calls'] for r in rows),resume_ms=sum(r['resume_ms'] for r in rows),
        model_ms=sum(r['model_ms'] for r in rows),tokens=sum(r['tokens'] for r in rows),
        delivered_ms=sum(r['ms']+r['resume_ms'] for r in rows if r['delivered']))


def totals(rows):
    return {arm:{group:counts([r for r in rows if r['arm']==arm and (group=='all' or r['group']==group)])
                 for group in ('original','contrast','all')} for arm in 'VW'}
