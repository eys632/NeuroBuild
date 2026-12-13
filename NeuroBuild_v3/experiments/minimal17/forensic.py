"""Read-only reconstruction, prior decisions first and independent labels joined separately."""
from collections import Counter
import json
from .protocol import OLD,LAB,read,write,digest,fingerprint
from experiments.minimal16 import agent as v,verifier,observations,boundary
from experiments.minimal15.aggregate import export
from experiments.minimal14.transfer import once

ROOT=LAB/'forensic'
def samples():
    for i in read(OLD/'frozen.json')['order']:
        if i['arm']!='V':continue
        path=OLD/'jobs'/i['job_id']
        log=read(path/'result.json')
        for a in log['attempts']:
            if a.get('candidate_sha256'):
                yield i['key']+'-'+str(a['attempt']),path,log,a
    for s in read(OLD/'pairs/inputs.json')['jobs']:
        for index,_ in enumerate(s['variants']):
            key='V-'+s['key']+'-'+str(index)
            path=OLD/'comparison/reviews'/key
            log=read(path/'result.json')
            yield key,path,log,log['attempts'][0]

def reconstruct(log,a,path):
    n,c=next((n,c)for n,c in enumerate(log['calls'],1)if c['stage']=='observe' and c['attempt']==a['attempt'])
    raw=json.loads(c['public_response'])
    transmitted=read(path/f'call-{n}.json')
    sent=json.loads(transmitted['messages'][1]['content'])
    t=log['intent']
    boundary.enforce(log['request'],a,log['input_sha256'],True,log['selected_ids'])
    e,data,d=verifier.assess(t,a)
    v.packet(t,data,d)
    data['untrusted_defaults']=log['plan'].get('proposed_defaults','')[:500]
    assert sent==data and transmitted['messages'][0]['content']==v.proof.REVIEW+v.earlier.ROLES
    control=v.control(raw,t,sent,d)
    old,=a['self_observations']
    assert control==old['binding'] and control['effective']==old['before_budget_gate']
    assert all(old[k]==x for k,x in raw.items())
    boundary.link(t,log['request'],log['selected_ids'],a,old)
    return e,sent,raw,d,old

def run():
    lock=read(OLD/'sealed.json')
    assert all(digest((OLD/p).read_bytes())==h for p,h in {**lock['jobs'],**lock['artifacts']}.items())
    c=read(OLD/'comparison/sealed.json')
    assert digest((OLD/'comparison/interpretations.json').read_bytes())==c['interpretations']
    assert all(digest((OLD/'comparison'/p).read_bytes())==h for p,h in
               {**c['reviews'],**read(OLD/'comparison/interpretations.json')}.items())
    reconstructed=[]
    for key,path,log,a in samples():
        e,sent,raw,d,old=reconstruct(log,a,path)
        t=log['intent']
        fields=[k['measure']for k in sent['facts'].values()]
        reconstructed.append(dict(key=key,request=log['request'],selection=log['selected_ids'],
            base=e['base'],candidate=e['id'],ops=len(t['operations']),passed=d['passed'],role=raw['role'],
            role_expected=old['binding']['authorized_role'],action=raw['action'],control=old['effective'],
            warnings=old['binding']['warnings'],violations=d['violations'],discharged=d['rights']['discharged'],
            proposed=t['proposal']['actions'],rejected=t['rejected'],omitted=sent['unlisted_probes'],
            input_id=fingerprint(sent),facts=fields,missing_data=[x['value']for x in sent['facts'].values()
                   if x['measure']=='missing data'],defaults=sent['untrusted_defaults'],cited=raw['checks'],
            linked=old['binding']['checks'],call_directory=path.relative_to(OLD).as_posix()))
    assert len(reconstructed)==56
    write(ROOT/'prior.json',reconstructed)
    write(ROOT/'prior-sha.json',dict(sha=digest((ROOT/'prior.json').read_bytes())))
    order=read(OLD/'frozen.json')['order']
    jobs={r['key']:r for r in read(OLD/'summary/jobs.json')}
    trials={(r['key'],r['attempt']):r for r in read(OLD/'summary/attempts.json')}
    matched=[];creation=[]
    for j in range(0,len(order),2):
        pair=sorted(order[j:j+2],key=lambda q:q['arm'])
        b,w=[jobs[i['key']]for i in pair]
        families=[read(OLD/'jobs'/i['job_id']/'result.json')for i in pair]
        assert all(families[0][k]==families[1][k] for k in ('seed','input_sha256','revision','request','selected_ids'))
        decisions=[read(OLD/'jobs'/i['job_id']/'selection.json') for i in pair]
        row=dict(case=w['case'],seed=w['seed'],request=families[0]['request'],subset=w['subset'])
        for i,r,q,g in zip(pair,(b,w),decisions,families):
            assert q['normal']==r['normal'] and r['blocked_in_advance']==g['reachability']['blocked']
            row[i['arm']]=dict(ever=r['ever_met'],delivered=r['normal_met'],false=r['false_normal'],
                blocked=r['blocked_in_advance'],selected=q['candidate_id'],status=g['status'])
        if w['case'] in (1,2,5,'N5','N6','D3','D4','D5','D6'):
            t=families[1]['intent']
            creation.append(dict(key=w['key'],selected=bool(t['selection']),
                claims=[a['subject'] for a in t['proposal']['actions'] if a['op']=='create']))
        matched.append(row)
    joined=[];role=[];lost=[]
    truth=read(OLD/'pairs/truth.json')
    for r in reconstructed:
        k,n=r['key'].rsplit('-',1)
        if k.startswith('V-P'):
            met=truth[k[2:]]['positive']==int(n)
            selected=None
        else:
            a=trials[k,int(n)]
            assert a['ifc']==r['candidate'] and a['effective']==r['control']
            met=a['outcome']=='met';selected=a['chosen_normal']
            if r['passed'] and r['action']=='finish':
                role.append([r['ops'],selected])
                if not selected:
                    assert r['warnings']==['unresolved reviewer role']
                    lost.append(k)
        joined.append(dict(**r,met=met,delivered=selected))
    tallies={a:{k:sum(p[a][k]for p in matched) for k in ('ever','delivered','false','blocked')}for a in 'BV'}
    assert len(matched)==29 and len(lost)==6
    assert all(v['claims'] and all(u.startswith('S') if v['selected'] else u=='fresh' for u in v['claims']) for v in creation)
    identical=[v for v in joined if v['candidate']==next(x['candidate'] for x in joined if x['key'].startswith('V-P1-')and x['met'])]
    assert len(identical)==4 and sum(x['met']for x in identical)==3
    result=dict(tallies=tallies,passed_finish=role,missed=lost,creation=creation,identical=[i['key']for i in identical])
    write(ROOT/'summary.json',result)
    for n,s in (('matches',matched),('reconstruction',joined)):
        write(ROOT/(n+'.json'),s)
        once(ROOT/(n+'.csv'),export(s))
    print(tallies,role,lost,result['identical'])

if __name__=='__main__':run()
