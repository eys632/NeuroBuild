"""Two reviewers x two presentations, on identical unique paired measurements.
Consumes no rubric outputs, trial answers or future proposals. Individual public answers sealed before scoring.
"""
from .protocol import *
from . import proof
from experiments.minimal13 import evidence,decision,agent as previous

OUT=LAB/'blind'

def samples():
    groups={}
    for view,folder,j,t in archived():
        k=fingerprint([j['request'],j['selected_ids'],j['input_sha256'],t['candidate_sha256']])
        if k in groups:
            groups[k][-1].append(view)
            continue
        measurement=read(LAB/'measurements'/(t['candidate_sha256']+'.json'))
        assert measurement['candidate_sha256']==t['candidate_sha256'] and measurement['input_sha256']==j['input_sha256']
        bound={a:t[a] for a in ('attempt','runner','candidate_sha256','code_sha256','input_sha256')}
        bound.update(measurement=measurement,attempt=1)
        e,packet=proof.make(j['request'],j['selected_ids'],bound)
        assert not measurement['details']['candidate']['queries']
        groups[k]=(packet,e,measurement,[view])
    assert len(groups)==93 and sum(len(t[-1]) for t in groups.values())==110
    return groups

def body(model,linked,packet):
    system=proof.REVIEW if linked else evidence.REVIEW+previous.ASK_CHECKS
    schema=proof.schema(packet) if linked else decision.CHECKS
    msg=core.compact(packet)
    request=dict(model=model.identity['name'],stream=False,keep_alive='15m',
        options=dict(core.OPTIONS,seed=101,num_predict=770),format=schema,
        messages=[dict(role='system',content=system),dict(role='user',content=msg)])
    if 'thinking' in model.identity['capabilities']:
        request['think']=False
        request['messages'][0]['content']+='\n/no_think'
    assert len(msg.encode())+len(system.encode())+1026<=core.OPTIONS['num_ctx']
    return request

def policy(answer,linked,packet,e,measurement):
    raw=answer.get('parsed')
    if not raw or raw.get('action') not in proof.ACTIONS:
        return dict(effective='hold',reason='unusable output')
    if linked:return proof.resolve(e,packet,measurement,raw)
    return dict(effective=decision.act(e,raw),coverage=decision.checks(e,raw))

def main():
    core.check_isolation()
    data=samples()
    queue=[]
    models={n:identity(n) for n in MODELS}
    for n in reversed(MODELS):
        model=models[n]
        for i,k in enumerate(sorted(data)):
            packet,e,m,views=data[k]
            for link in ([True,False] if i%2 else [False,True]):
                b=body(model,link,packet)
                queue.append((k,link,n,b))
    order=[dict(sample=k,linked=l,model=n,prompt=fingerprint(b),payload=digest(b['messages'][1]['content'].encode())) for k,l,n,b in queue]
    write(OUT/'protocol.json',dict(code={f:digest((HERE/f).read_bytes()) for f in
        ['protocol.py','blind.py','proof.py','physics.py','physics_guest.py']},order=order,
        measurements={k:fingerprint(v[2]) for k,v in data.items()},groups={k:v[-1] for k,v in data.items()}))
    seal={}
    for n,(k,link,model,b) in enumerate(queue,1):
        path=OUT/'decisions'/f'{n:03d}.json'
        if not path.exists():
            packet,e,m,views=data[k]
            rec=invoke(models[model],b)
            rec['system']=policy(rec,link,packet,e,m)
            write(path,rec)
        r=read(path)
        assert r['input_hash']==fingerprint(b) and r['body']==b
        seal[path.name]=digest(path.read_bytes())
        print(utc(),n,len(queue),model,link,r['action'],r['system']['effective'],r['duration_ms'],r.get('error',''),flush=True)
    write(OUT/'sealed.json',dict(protocol=digest((OUT/'protocol.json').read_bytes()),responses=seal))
if __name__=='__main__':main()
