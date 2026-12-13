"""Post-run document recovery with fixed review and unrelated citations. No new outcome."""
from copy import deepcopy
from .protocol import LAB,read,write,fingerprint
from . import boundary,agent,verifier
import json

def run():
    cases=[]
    assert (LAB/'sealed.json').exists()
    for spec in read(LAB/'frozen.json')['order']:
        folder=LAB/'jobs'/spec['job_id']
        j=read(folder/'result.json')
        records=[(i,t) for i,t in enumerate(j['calls'],1) if t['stage']=='observe']
        for record in j['attempts']:
            if not record.get('candidate_sha256'):continue
            boundary.enforce(j['request'],record,j['input_sha256'],True,j['selected_ids'])
            if spec['arm']!='V':continue
            scope=j['intent']
            e,packet,p=verifier.assess(scope,record)
            i,call=next((num,value) for num,value in records if value['attempt']==record['attempt'])
            sent=json.loads(read(folder/f'call-{i}.json')['messages'][1]['content'])
            assert sent['candidate']==p['candidate'] and sent['request']==j['request']
            original=record['self_observations'][0]
            boundary.link(scope,j['request'],j['selected_ids'],record,original)
            assert p['explanation']==original['binding']['explanation']
            damaged=deepcopy(json.loads(call['public_response']))
            damaged['evidence']='synthetic invalid value (99999 m)'
            for r in damaged['checks']:r['refs']=['F0']
            recovered=agent.control(damaged,scope,sent,p)
            assert '99999' not in recovered['explanation'] and recovered['explanation']==p['explanation']
            assert recovered['checks']==p['checks'] and recovered['passed']==p['passed']
            measured=[]
            for c in p['checks']:
                obs=c['observed']
                assert obs['candidate']==sent['candidate'] and obs['original']==j['input_sha256']
                assert obs['measurement_id']==fingerprint({k:v for k,v in obs.items()if k!='measurement_id'})
                measured.append({k:obs.get(k) for k in ('observed_id','measurement_id','reference','metric',
                                                       'unit','frame','axis','value','method','jobs')})
            cases.append(dict(key=spec['key'],attempt=record['attempt'],candidate=sent['candidate'],
                              actual=original['effective'],summary=p['explanation'],measurements=measured,
                              synthetic_wrong_summary=True,new_score=False))
    write(LAB/'summary/explanation-recovery.json',cases)
    print(len(cases),sum(len(x['measurements'])for x in cases),'recovered V reports and bound comparisons')
if __name__=='__main__':run()
