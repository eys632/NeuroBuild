"""Post-run supplementary summaries only. Never loaded by the study, judge, or model."""
from pathlib import Path
from collections import Counter
from statistics import mean,median
from hashlib import sha256
import sys,json,itertools,csv
X=Path(__file__).resolve().parents[2]/"runtime/generalization/experiment13"
sys.path.insert(0,str(X.parents[2]))
from experiments.minimal13 import agent
read=lambda f:json.loads(f.read_bytes())
digest=lambda f:sha256(f.read_bytes()).hexdigest()
fixed=read(X/'frozen.json')
assert digest(X/'frozen.json')==(X/'frozen.sha256').read_text()
arms='ABCD' if sys.argv[1]=='primary' else 'ABCDE'
directory=X/'summary'/(arms+'-'+str(15*len(arms)))
def dump(name,rows):
    path=directory/(name+'.json')
    if path.exists():
        assert read(path)==rows
        return
    with path.open('x',encoding='utf8') as f:json.dump(rows,f,indent=2,ensure_ascii=False)
    with path.with_suffix('.csv').open('x',encoding='utf-8-sig',newline='') as f:
        writer=csv.DictWriter(f,fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)

details=[]
order={}
for item in fixed['order']:
    key=item['key']
    if key[0] not in arms:continue
    folder=X/'jobs'/item['job_id']
    log=read(folder/'result.json')
    selection=read(folder/'selection.json')
    evaluation=read(X/'evaluation'/(key+'.json'))
    assert evaluation['selection_sha256']==digest(folder/'selection.json')
    assert evaluation['result_sha256']==digest(folder/'result.json')
    assert evaluation['frozen_sha256']==digest(X/'frozen.json')
    # The same binary selector runs both ways on one sealed trajectory. No edits to any choice.
    choices=[agent.finalize(log,retain) for retain in [False,True]]
    assert choices[int(fixed['arms'][key[0]]['selection'])]==selection
    verdict={s['attempt']:s['outcome'] for s in evaluation['attempts'] if s['view']}
    a,b=[verdict.get(c['selected'],'absent') for c in choices]
    first=next((s for s in evaluation['attempts'] if s['outcome']=='met'),None)
    firstms=first['candidate_ms'] if first else None
    later=[c for c in log['calls'] if firstms is not None and c['begin_ms']>=firstms]
    calls=log['calls']
    stages=[c['stage'] for c in calls]
    idx=stages.index('submit') if 'submit' in stages else None
    h=digest(folder/f'call-{idx+1}.json') if idx is not None else None
    response=sha256(calls[idx]['public_response'].encode()).hexdigest() if idx is not None else None
    obs=[d for r in log['attempts'] for d in r.get('self_observations',[])]
    more=sum(d['action'].startswith('inspect_') for d in obs)
    checked=[r for r in log['attempts'] if r.get('measurement')]
    sent=[json.loads(read(folder/f'call-{n}.json')['messages'][1]['content']) for n,c in enumerate(calls,1) if c['stage']=='observe']
    omissions=Counter()
    for message in sent:
        e=message['execution'].get('independent',{}) or {}
        if isinstance(e.get('omitted'),dict):omissions.update(e['omitted'])
    q=[r for check in checked for r in check['measurement']['details']['candidate']['queries']]
    paths=[r['result'] for r in q if r['query']['op']=='path' and 'result'in r]
    row=dict(key=key,arm=key[0],case=item['case'],seed=item['seed'],
        first_input=h,first_answer=response,first_met_ms=firstms,after_first_met_calls=len(later) if first else None,
        after_first_met_ms=log['duration_ms']-firstms if first else None,
        after_first_met_review=sum(c['stage']=='observe' for c in later),
        after_first_met_resubmit=sum(c['stage']=='repair' for c in later),
        last_only=choices[0]['selected'],retain=choices[1]['selected'],last_only_verdict=a,retain_verdict=b,
        retain_gain=a!='met' and b=='met',retain_loss=a=='met' and b!='met',
        added_wrong_focus=a=='absent' and b in ('partial','failed'),no_good_found='met' not in verdict.values(),
        retained_false_normal=choices[1]['normal'] and b in ('partial','failed'),
        inspect_requests=more,observations=len(obs),repeat_inspection=more>1,
        inspect_at_limit=bool(more and len(log.get('investigations',[]))==4),
        followup_received=sum('untrusted_investigation' in m for m in sent),
        omitted_questions=omissions['questions'],omitted_facts=omissions['facts'],omitted_near=omissions['near'],
        pairs=len(selection['comparisons']),same_geometry=sum(c['same_geometry'] for c in selection['comparisons']),
        paths=len(paths),invalid_endpoint=sum(not all(p['endpoint_access']) for p in paths),
        effective_finish=sum(x.get('effective')=='finish' for x in obs),
        status=log['status'],normal=selection['normal'])
    details.append(row)
    order[(key[0],item['case'],item['seed'])]=row
dump('supplement',details)
matched=[]
for left,right in ['AC','BD','AB','CD']:
    for case,seed in itertools.product(range(1,6),fixed['settings']['seeds']):
        a,b=[order[(arm,case,seed)] for arm in [left,right]]
        matched.append(dict(contrast=left+right,case=case,seed=seed,
            same_input=bool(a['first_input'] and a['first_input']==b['first_input']),
            same_answer=bool(a['first_answer'] and a['first_answer']==b['first_answer'])))
dump('first_prompt_pairs',matched)
for arm in arms:
    subset=[r for r in details if r['arm']==arm]
    print(arm,{k:sum(r[k] or 0 for r in subset) for k in ['retain_gain','retain_loss','added_wrong_focus',
        'retained_false_normal','observations','inspect_requests','repeat_inspection','inspect_at_limit',
        'after_first_met_calls','after_first_met_resubmit','paths','invalid_endpoint','same_geometry','pairs']})
