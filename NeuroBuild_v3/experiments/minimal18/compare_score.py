"""Positive and single-defect controls. A rejection alone earns no detection."""
from collections import Counter
from experiments.minimal17.pair_score import CONFLICT, audit
from .compare import OUT,PAIR,K,read,write,h,check,seal,specs

MAPPING=dict(CONFLICT,
    assignment=['assignment has no complete match','no joint witness','relative_delta','size','center'],
    properties=['outside scope properties'],
    relations=['outside scope relations'],
    direction=['displacement','relative_delta','relative_side'],
    prohibited_movement=['outside scope move','protected'],
    target=['missing required move','outside scope move','name','missing required name','outside scope name'],
    support_offset=['centered_on','top_support','center','aligned'],
    gap=['gap','clear_facing'],rotation=['outside scope rotation'],
    missing_name=['name','missing required name'],purpose=['IFC role'])


def run():
    f=check()
    stamp=read(OUT/'sealed.json')
    assert seal('jobs',f['order'])==read(OUT/'interpretations.json')
    assert stamp['interpretations']==h(OUT/'interpretations.json')
    assert stamp['reviews']==seal('reviews',[k+'-'+str(i) for k in f['order'] for i in range(2)])
    truth=read(PAIR/'truth.json')
    meta=specs()
    for s in read(K/'inputs.json')['jobs']:
        key=s['case']
        idx=next(i for i,v in enumerate(meta[key]['variants']) if v['sha256']==s['sha256']['positive'])
        truth[key]=dict(positive=idx,negative=1-idx,defect=s['defect'])
    result=[]
    for name in f['order']:
        arm,key=name.split('-')
        base=OUT/'jobs'/name/'result.json'
        first=read(base)
        logs=[read(OUT/'reviews'/(name+'-'+str(i))/'result.json') for i in range(2)]
        assert all(log['prior']==h(base) and log.get('intent')==first.get('intent')
            and log['candidate_sha256']==meta[key]['variants'][i]['sha256'] for i,log in enumerate(logs))
        actual=[audit(log,first.get('intent')) for log in logs]
        label=truth[key]
        p,n=actual[label['positive']],actual[label['negative']]
        defect=label['defect']
        tags=MAPPING[defect] if key.startswith('K') else (
            CONFLICT[defect]+(['no joint witness'] if defect=='assignment' else []))
        reasons=[s for s in n['violations'] if any(s==x or s.startswith(x+' ') for x in tags)]
        calls=[c for z in [first]+logs for c in z['calls']]
        result.append(dict(key=key,arm=arm,defect=defect,positive=p['pass_control'],negative=n['pass_control'],
            hit=bool(reasons and not n['pass_control']),matches=reasons,positive_index=label['positive'],
            status=first['status'],reason=actual,request=first['request'],selection=first['selected_ids'],
            hashes=[log['candidate_sha256'] for log in logs],scope=(first.get('intent') or {}).get('seal'),
            calls=len(calls),elapsed_ms=sum(z['duration_ms'] for z in [first]+logs),
            inference_ms=sum(x['duration_ms']for x in calls),generated=sum(x['eval_count'] for x in calls),
            input_tokens=sum(x['prompt_tokens']for x in calls)))
    write(OUT/'summary.json',dict(rows=result))
    for a in 'WG':
        for prefix in ('PJ','K'):
            rows=[x for x in result if x['arm']==a and x['key'][0] in prefix]
            print(a,prefix,Counter((x['positive'],x['negative'])for x in rows),sum(x['hit'] for x in rows))


if __name__=='__main__':run()
