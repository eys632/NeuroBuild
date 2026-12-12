"""Additional descriptive data from sealed evaluations. All generation and choices are already final."""
from pathlib import Path
from statistics import mean,median
from collections import Counter
import json,csv,sys
X=Path(__file__).resolve().parents[2]/"runtime/generalization/experiment13"
read=lambda p:json.loads(p.read_bytes())
fixed=read(X/'frozen.json')
S=X/'summary/ABCDE-75'
rows=read(S/'jobs.json')
index={j['key']:j for j in fixed['order']}
assert len(rows)==75 and len(index)==75
traces=[]
collated=[]
for j in rows:
    name=j['key']
    job=X/'jobs'/index[name]['job_id']
    result=read(job/'result.json')
    assess=read(X/'evaluation'/(name+'.json'))
    path=X/'diagnostic'/name/'logs.json'
    extra_ms=additional=0
    if path.exists():
        old=read(path)
        assert old['failed']['job_id'] in result['error']
        extra_ms=old['failed']['duration_ms']+old['previous']['duration_ms']
        additional=2
    if result['status']=='infrastructure_failed':assert additional
    calls=result['calls']
    subset=[a for a in assess['attempts'] if a['view']]
    last=(subset[-1]['outcome'] if subset else 'absent')
    r=dict(key=name,arm=j['arm'],case=j['case'],seed=j['seed'],last_valid=last,last_valid_met=last=='met',
           met_then_worse_ifc=j['ever_met'] and last!='met',missed_valid=j['ever_met'] and not j['selected_met'],
           invalid_trailing=j['ever_met'] and last=='met' and not j['submitted_met'],
           vm_jobs_corrected=j['vm_jobs']+additional,vm_ms_corrected=j['vm_ms']+extra_ms,
           measured_ms_corrected=j['measurement_ms']+extra_ms,unattached_ms=extra_ms,
           generation_ms=sum(c['eval_duration'] for c in calls)/1e6,
           blocked_reinspect=0,inspect_to_repair=0,inspect_to_budget=0,inspect_to_investigate=0,
           candidates_not_seen=sum(not a['self_review'] for a in subset),repeated_diagnostic=0,
           model_coverage_entries=sum(len(e.get('coverage',[])) for t in subset for e in t['self_review']),
           repeat_static=0,repeat_runtime=0,repeat_ifc=0,repeat_source=int(j["duplicate"]),excerpt=0)
    prior={}
    for entry in result.get('history',[]):
        if entry.get('occurrences',0)>1 and entry['status'] in ('static_error','python_failed','ifc_failed'):
            r[dict(static_error='repeat_static',python_failed='repeat_runtime',ifc_failed='repeat_ifc')[entry['status']]]+=1
    lookups=0
    for n,call in enumerate(calls,1):
        payload=json.loads(read(job/f'call-{n}.json')['messages'][1]['content'])
        assert result['request'] in read(job/f'call-{n}.json')['messages'][1]['content']
        if call['stage']=='investigate':lookups+=1
        if call['stage']=='repair' and call['attempt']>1:
            code=job/('code-%s.py'%(call['attempt']-1))
            if code.exists() and payload['previous'].get('code_tail')!=code.read_text('utf8'):r['excerpt']+=1
        if call['stage']!='observe':continue
        action=json.loads(call['public_response'])['action']
        following=calls[n]['stage'] if n<len(calls) else result['status']
        if action.startswith('inspect_'):
            if following=='investigate':r['inspect_to_investigate']+=1
            else:
                r['blocked_reinspect']+=1
                if following in ('repair','budget'):r['inspect_to_'+following]+=1
            if following=='investigate' and n+1==len(calls) and result['status']=='duplicate_diagnostic':r['repeated_diagnostic']+=1
        traces.append(dict(key=name,call=n,attempt=call['attempt'],requested=action,followed_by=following,
               investigations_so_far=lookups,end_of_calls=n==len(calls),verdict=assess['attempts'][call['attempt']-1]['outcome']))
    collated.append(r)
def save(label,data):
    path=S/(label+'.json')
    if path.exists():
        assert read(path)==data
        return
    with path.open('x',encoding='utf8') as out: json.dump(data,out,ensure_ascii=False,indent=2)
    with (S/(label+'.csv')).open('x',encoding='utf-8-sig',newline='') as out:
        writer=csv.DictWriter(out,fieldnames=list(data[0]))
        writer.writeheader()
        writer.writerows(data)
save('review_chain',traces)
save('audit',collated)
for a in 'ABCDE':
    sample=[v for v in collated if v['arm']==a]
    print(a,{k:sum(v[k] for v in sample) for k in sample[0] if k not in ('key','arm','case','seed','last_valid')})
