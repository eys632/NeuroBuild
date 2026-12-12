"""Blinded paired judgement on archived IFCs. This process never reads a rubric or scores."""
from copy import deepcopy
import json
import random
from time import monotonic
from hashlib import sha256
from backend import autonomous_agent as core
from backend.code_agent import LocalModel,utc
from experiments.root_cause_11 import minimal
from experiments.minimal12 import agent as v12
from .remeasure import LAB,read,write,originals
from . import evidence as ev,decision

OUT=LAB/'judgment'
MODEL='qwen3-coder:30b'
def rows():
    for a,i,p,job in originals():
        for r in job['attempts']:
            if 'candidate_sha256' not in r:continue
            tag=f"{a}-{i}-{r['attempt']}"
            m=read(LAB/'remeasured'/(tag+'.json'))
            t=dict(r,input_sha256=job['input_sha256'],measurement=m)
            ledger=ev.inspect(job['request'],job['selected_ids'],t)
            yield tag,job,t,ledger,p

def model_input(variant,job,t,e,p):
    pos=next(n for n,c in enumerate(job['calls'],1) if c['stage']=='observe' and c['attempt']==t['attempt'])
    old=read(p/f'call-{pos}.json')
    original=json.loads(old['messages'][1]['content'])
    # Matched old/rename/review trials see precisely the same fields and observations.
    execution=original['execution']
    if variant=='detailed':
        execution=dict(current_candidate=e['id'],original=e['base'],independent=decision.brief(e),
                       user_spans=e['requirements']['literals'],
                       untrusted_defaults=job.get('plan',{}).get('proposed_defaults',''))
        original=dict(request=job['request'],selected=job['selected_ids'],
                      before=original['before'],execution=execution)
    elif variant!='old' and 'discarded' in execution:
        execution=dict(('current_candidate' if k=='discarded' else k,v) for k,v in execution.items())
        original['execution']=execution
    system=old['messages'][0]['content'].removesuffix('\n/no_think') if variant in ('old','rename') else ev.REVIEW
    text=core.compact(original)
    assert job['request'] in text and len(text.encode())+len(system.encode())+806<=16384
    if variant=='old':assert text==old['messages'][1]['content']
    return dict(model=MODEL,stream=False,keep_alive='15m',options=dict(core.OPTIONS,seed=101,num_predict=550),
                messages=[dict(role='system',content=system),dict(role='user',content=text)],format=minimal.DECISION)

def run():
    cases=list(rows())
    assert len(cases)==27
    model=LocalModel(MODEL)
    assert model.identity['digest']==read(LAB/'preflight.json')['models'][0]['digest']
    variants=['old','rename','review','detailed']
    queue=[]
    for v in range(4):
        for j,(tag,job,t,e,p) in enumerate(cases):
            variant=variants[(v+j)%4]
            if variant=='rename' and tag.startswith('A-'):continue
            body=model_input(variant,job,t,e,p)
            queue.append((tag,variant,body))
    manifest=dict(model=model.identity['digest'],order=[(k,v,sha256(core.compact(b).encode()).hexdigest()) for k,v,b in queue],
                  code={k:sha256((__import__('pathlib').Path(__file__).parent/k).read_bytes()).hexdigest()
                        for k in ['evidence.py','decision.py','replay.py']})
    manifest=json.loads(json.dumps(manifest))
    if (OUT/'protocol.json').exists():assert manifest==read(OUT/'protocol.json')
    else:write(OUT/'protocol.json',manifest)
    core.check_isolation()
    for k,v,body in queue:
        dst=OUT/k/(v+'.json')
        if dst.exists():
            assert read(dst)['body']==body
            continue
        start=monotonic()
        data=dict(body=body,time=utc(),action='unverified',digest=model.identity['digest'])
        try:
            reply=model.request('/api/chat',body)
            assert reply['model']==MODEL and reply['done']
            resident=next(r for r in core.residents(model) if r['digest']==model.identity['digest'])
            data.update(resident=resident,stats={k:reply.get(k) for k in
                       ['prompt_eval_count','eval_count','eval_duration','load_duration','done_reason']})
            raw=reply['message']['content']
            if reply['done_reason']=='stop' and '<think>' not in raw and '</think>' not in raw:
                decision_json=json.loads(raw)
                if (set(decision_json)=={'action','evidence'} and isinstance(decision_json['evidence'],str)
                    and decision_json['action'] in minimal.DECISION['properties']['action']['enum']):
                    data.update(decision_json,public_response=raw)
        except Exception as exc:
            data.update(error=str(exc)[:240])
        data['duration_ms']=round(1000*(monotonic()-start))
        write(dst,data)
        print(k,v,data['action'],data.get('error',''),flush=True)
if __name__=='__main__':run()
