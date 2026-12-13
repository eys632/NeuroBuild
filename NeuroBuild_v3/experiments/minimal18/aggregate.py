"""Join sealed judgment rows, without recomputing scene geometry. No model or VM execution."""
from .protocol import LAB,read,write,digest,fingerprint,core,vm
from .evaluate import protocol,subject
from .recount import recount
from .forensic import export
import json

OUT=LAB/'summary'


def costs(log):
    calls=log['calls']
    steps=log['attempts']
    probes=set((log.get('survey') or {}).get('probes',[]))
    def add(uid):
        if uid:probes.add(uid)
    add((log.get('catalog') or {}).get('job_id'))
    for entry in log.get('static',[])+log.get('investigations',[]):add(entry.get('job_id'))
    for row in steps:
        add(row.get('runner',{}).get('job_id'))
        add(row.get('result_probe'))
        for uid in (row.get('measurement') or {}).get('job_ids',[]):add(uid)
    for row in log.get('guest_checks',[]):add(row['job'])
    # Read only job metadata. Model timing and guest timing have separate clocks.
    times={uid:vm.get_job(uid)['duration_ms'] for uid in sorted(probes)}
    assert all(x['context_length']==16384 for x in calls)
    return dict(ms=log.get('duration_ms',0),calls=len(calls),input=sum(c['prompt_tokens']for c in calls),
        generated=sum(c['eval_count']for c in calls),inference_ms=sum(c['duration_ms']for c in calls),
        review_ms=sum(c['duration_ms']for c in calls if c['stage']=='observe'),
        retry_ms=sum(c['duration_ms']for c in calls if c['stage']=='repair'),
        retry_execution_ms=sum((t.get('runner') or {}).get('duration_ms',0)for t in steps if t['attempt']>1),
        vm_ms=sum(times.values()),vm_jobs=len(times),lookups=log.get('lookups',0),
        investigations=len(log.get('investigations',[]))+log.get('remeasured',0),
        submissions=sum(c['stage'] in ('submit','repair') for c in calls))


def reason(log,rows,selected,good,normal,bad):
    notes=[]
    if bad:notes.append('audit failed on delivery')
    if good and not selected:notes.append('selection loss')
    if good and selected and not normal:notes.append('verified design withheld')
    if not rows:notes.append(log['status'])
    scope=log.get('reachability',{})
    notes+=scope.get('reasons',[])
    for row in rows:
        if row['met']:continue
        if not row['sha']:notes.append(row['status']+' '+row['error'][-180:])
        notes+=row['misses']
        notes.extend(str(x) for x in row['authority']['reasons'])
        if row['purpose']['state'] in ('contradicted','unverified'):
            notes.append('IFC '+row['purpose']['state']+' '+row['purpose']['reason'])
    for entry in log['attempts']:
        for review in entry.get('self_observations',[]):
            if review['effective']!='finish':notes+=review.get('violations',[])+review.get('unknown',[])
    if log.get('error'):notes.append(log['error'][-180:])
    if normal and good and not bad:category='delivered after correction' if not rows[0]['met'] else 'delivered'
    elif bad:category='wrong handoff'
    elif good:category='review' if selected else 'selection'
    elif not rows:category='entry or generation'
    elif not rows[0]['sha']:category=rows[0]['status']
    elif rows[0]['authority']['forbidden']:category='unauthorized change'
    elif rows[0]['outcome']!='met':category='requirements or geometry'
    elif rows[0]['purpose']['state'] in ('contradicted','unverified'):category='IFC purpose'
    else:category='unproved'
    return category,list(dict.fromkeys(str(z) for z in notes))


def join(spec,files):
    folder,job,choice=files
    key,arm=spec['key'],spec['arm']
    grade=read(LAB/'score'/f'{key}.json')
    authority=read(LAB/'authority'/f'{key}.json')
    assert grade['selected']==choice['selected'] and grade['normal']==choice['normal']
    assert authority['source']==job['input_sha256'] and grade['key']==key==authority['key']
    calls=job['calls']
    designs=[(i,c)for i,c in enumerate(calls,1) if c['stage'] in ('submit','repair')]
    statuses=[]
    for t,g,a in zip(job['attempts'],grade['attempts'],authority['attempts'],strict=True):
        n=t['attempt'];sha=t.get('candidate_sha256')
        assert sha==g['candidate_sha256']==a['candidate_sha256'] and n==g['attempt']==a['attempt']
        obs=t.get('self_observations',[])
        final=(obs or [{}])[-1]
        verdict=final.get('binding',{})
        m=t.get('measurement') or {}
        delta=m.get('details',{}).get('delta',{})
        cand=next((c for c in choice['candidates'] if c['attempt']==n),{})
        met=bool(g['audited_met'] and a['state']=='pass' and sha)
        msg=folder/f'call-{designs[n-1][0]}.json'
        request=read(msg)
        payload=json.loads(request['messages'][1]['content'])
        assert payload['request']==job['request']
        if arm!='W':
            info=job['delivery'][n-1]
            assert info['sent_sha']==fingerprint(payload) and info['code_sha256']==t['code_sha256']
            assert info['system_sha']==digest(request['messages'][0]['content'].encode())
        statuses.append(dict(attempt=n,status=t['status'],sha=sha,mesh=cand.get('fingerprint'),
            code=t['code_sha256'],sent=digest(msg.read_bytes()),error=(t.get('error') or '')[-500:],
            met=met,raw=g['outcome']=='met',outcome=g['outcome'],misses=g['misses'],purpose=g['purpose'],
            authority=a,protection=g['protection'],evaluator_ms=g['probe_ms'],
            added=delta.get('added',[]),modified=delta.get('modified',[]),deleted=delta.get('deleted',[]),
            action=final.get('action'),effective=final.get('effective'),violations=verdict.get('violations',[]),
            warnings=verdict.get('warnings',[]),tool=t.get('space') or {},reviewed=bool(obs),
            execution_ms=(t.get('runner') or {}).get('duration_ms'),selected=choice['selected']==n))
    if len(designs)>len(statuses):
        pos,call=designs[-1]
        try:code=digest(core.public_code(call['public_response']).encode())
        except core.Stopped:code=None
        statuses.append(dict(attempt=len(designs),status=job['status'],sha=None,mesh=None,code=code,
            sent=digest((folder/f'call-{pos}.json').read_bytes()),error=str(job.get('error',''))[-500:],
            raw=False,met=False,outcome='unverified',misses=['no_ifc'],authority=dict(reasons=[],forbidden=[]),
            purpose=dict(state='unverified',reason='no_ifc'),tool=(job.get('delivery')or[{}])[-1].get('tool',{}),
            selected=False))
    for prev,cur in zip(statuses,statuses[1:]):
        cur['same_code']=prev['code']==cur['code']
        for field in ('sha','mesh'):
            cur['same_'+field]=cur[field]==prev[field] if cur[field] and prev[field] else None
    first=(statuses or [{}])[0]
    valid=[r for r in statuses if r['sha']]
    good=any(r['met']for r in statuses)
    selected=next((r for r in statuses if r['selected']),{})
    raw=bool(selected.get('raw'))
    chosen=bool(selected.get('met'))
    normal=choice['normal']
    if normal:
        assert job['status']=='candidate_only' and selected['sha']==choice['candidate_id']
        assert selected['action']==selected['effective']=='finish' and selected['attempt']==len(designs)
        b=job['attempts'][selected['attempt']-1]['self_observations'][-1]['binding']
        assert b['passed'] and not b['warnings'] and not b['violations'] and b['candidate']==selected['sha']
    first_met=bool(first.get('met'))
    more=good and not first_met
    cost=costs(job)
    common={}
    if arm!='W':
        shared=job['shared']
        root=LAB/'shared'/shared['uid']
        snapshot=read(root/'state.json')
        assert fingerprint(snapshot)==shared['hash']
        shared_job=read(root/'result.json')
        assert all(shared_job.get(k)==job.get(k)for k in ('intent','input_sha256','request','selected_ids','seed'))
        assert snapshot['calls']==shared['calls'] and shared_job['calls']==calls[:shared['calls']]
        common=costs(dict(shared_job,duration_ms=shared['elapsed_ms'],lookups=snapshot['attrs']['lookups']))
    block=job['reachability']
    cause,notes=reason(job,statuses,chosen,good,normal,normal and not chosen)
    return dict(**spec,cohort={'fresh':'fresh','unseen':'exposed'}.get(spec['subset'],'regression'),
        request=job['request'],source=job['input_sha256'],selection=job['selected_ids'],status=job['status'],
        reason=cause,blockers=notes,blocked=block['blocked'],reachability=block,
        no_submission=not designs,first_met=first_met,first_valid_met=bool(valid and valid[0]['met']),
        ever_valid=bool(valid),ever_met=good,selected_met=chosen,selected=choice['selected'],sha=choice['candidate_id'],
        raw_first=bool(first.get('raw')),raw_ever=any(x['raw']for x in statuses),raw_selected=raw,
        loss=good and not chosen,withheld=chosen and not normal,normal=normal,
        normal_met=normal and chosen,normal_bad=normal and not chosen,
        forbidden_normal=bool(normal and selected['authority']['forbidden']),
        purpose=(selected.get('purpose')or{}).get('state'),attempts=statuses,
        retried=len(designs)>1 and not first_met,followups=max(len(designs)-1,0) if not first_met else 0,
        extra_met=more,from_invalid=more and not first.get('sha'),from_valid=more and bool(first.get('sha')),
        created_valid_after_invalid=bool(valid and not first.get('sha')),
        proposed=any(t['tool'].get('proposed')for t in statuses),
        used=any(t['tool'].get('used')for t in statuses),
        accepted=any(t['tool'].get('accepted')for t in statuses),
        after_tool_met=any(t['tool'].get('used') and t['met']for t in statuses),
        cost=cost,common=common,prefix=job.get('shared'),delivery=job.get('delivery',[]))


def run():
    plan=protocol()
    seal=read(LAB/'sealed.json')
    assert all(digest((LAB/p).read_bytes())==v for p,v in seal['shared'].items())
    rows=[join(item,subject(LAB,item,plan))for item in plan['order']]
    for i in range(0,len(rows),3):
        wg={t['arm']:t for t in rows[i:i+3]}
        assert wg['G']['prefix']==wg['T']['prefix'] and wg['G']['common']==wg['T']['common']
        assert all(len({fingerprint(t[k]) for t in wg.values()})==1 for k in ('source','selection','seed','request'))
    data=dict(main=rows,repair=read(LAB/'repair/summary.json')['rows'],
              comparison=read(LAB/'comparison/summary.json')['rows'])
    summary=recount(data)
    write(OUT/'data.json',data)
    write(OUT/'counts.json',summary)
    for k,table in data.items():
        raw=export(table)
        if isinstance(raw,str):raw=raw.encode('utf8')
        target=OUT/(k+'.csv')
        if target.exists():assert target.read_bytes()==raw
        else:target.write_bytes(raw)
    print(summary['physical'])


if __name__=='__main__':run()
