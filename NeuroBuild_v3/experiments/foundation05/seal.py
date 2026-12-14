"""Pre-registered schedule and exposure checks. No public payload is sourced from results."""
from collections import Counter
from itertools import permutations
from pathlib import Path
import json
import re
import sys
from core import (HERE,OLD,LAB,packet,wire,read,save,encode,digest,lang)
from designs import TASKS,PREVIOUS,NEW
import checks,diagnostics,reading,fixtures

OLD_LAB=LAB.parent/'04'
SEEDS=(101,202,303)


def sha(p):
    return digest(p.read_bytes())


def sources():
    files=['core.py','collect.py','probes.py','contract.md','controls.py','cad.py','designs.py',
           'checks.py','diagnostics.py','readback.py','fixtures.py','seal.py','links.py','reading.md','metrology.md','protocol.md']
    files+=['../foundation04/'+s+'.py' for s in
            ('tasks','reading','language','wire','spec','reference','process','bench','worker','criteria','observe')]
    files+=['../foundation03/engine.py','../foundation03/author.py']
    return {f:sha(HERE/f) for f in files}


def schedule():
    plan={}
    orders=list(permutations('ABC'))
    for i,seed in enumerate(SEEDS):
        for collection in (PREVIOUS,NEW):
            for j,case in enumerate(collection):
                order=orders[j%6]
                for g in order[i:]+order[:i]:
                    plan[f'{case}-{seed}-{g}']=dict(case=case,group=g,seed=seed)
    assert len(plan)==162
    for collection in (PREVIOUS,NEW):
        groups=[x['group'] for x in plan.values() if x['case'] in collection]
        counts=Counter(tuple(groups[i:i+3]) for i in range(0,len(groups),3))
        assert set(counts)==set(orders) and len(set(counts.values()))==1
    for j,case in enumerate(reading.READ):
        for k in range(4):
            n=1+(j+k)%4
            plan[f'read-{case}-{n}']=dict(case=case,condition=n)
    return plan


def check_prompts(plan):
    report={}
    references=[''.join(lang.emit('F2',fixtures.rows(k)).split()) for k in TASKS]
    for key,it in plan.items():
        k=it['case']
        if 'condition' in it:
            body=wire.payload(diagnostics.messages(k,it['condition']),101)
            if it['condition']==1:
                assert encode(body)==(OLD_LAB/'batch/requests'/f'read-{k}-101-F2.json').read_bytes()
            report[key]=dict(payload=digest(encode(body)),previous=it['condition']==1)
            continue
        t=TASKS[k]
        s=it['seed']
        a,b,c=[packet(g,t,[],s,2048) for g in 'ABC']
        assert b=={name:v for name,v in c.items() if name!='format'}
        if k in PREVIOUS:
            assert encode(a)==(OLD_LAB/'batch/requests'/f'main-{k}-{s}-F2.json').read_bytes()
        body={'A':a,'B':b,'C':c}[it['group']]
        assert body['messages'][1]['content'].startswith(a['messages'][1]['content'])
        assert len(body['messages'])==2
        text='\n'.join(m['content'] for m in body['messages'])
        assert not any(x in ''.join(text.split()) for x in references)
        hidden={v for _,_,edit in checks.sequence(k,t['inputs']) for name,v in edit.items()
                if t['inputs'][name]!=v}
        hidden.update(v for *_,items in checks.boundaries(k) for v in items)
        numbers={float(x) for x in re.findall(r'[0-9]+(?:\.[0-9]+)?',text)}
        common=sorted(numbers&hidden)
        assert common==([70] if k=='tube' else []),(key,common)
        report[key]=dict(payload=digest(encode(body)),messages=digest(encode(body['messages'])),
                         previous=it['group']=='A' and k in PREVIOUS,public_boundary=common)
    return report


def seal(base,controls):
    assert base.is_relative_to(LAB) and not base.exists()
    protocol=sources()
    plan=schedule()
    pre=read(controls/'passed.json')
    assert pre['groups']==54 and pre['evidence']==sha(controls/'summary.json')
    public=check_prompts(plan)
    save(base/'checks.json',dict(controls=pre,reading=diagnostics.verify(),initial=public))
    frozen=dict(sources=protocol,identity=wire.identity(),options=wire.OPTIONS,timeout=wire.TIMEOUT,
                plan=plan,checks=sha(base/'checks.json'))
    assert sources()==protocol
    save(base/'frozen.json',frozen)
    print(sha(base/'frozen.json'),len(plan),'attempts incl reading')


def confirm(base):
    data=read(base/'frozen.json')
    assert base.is_relative_to(LAB) and data['sources']==sources() and data['plan']==schedule()
    assert data['checks']==sha(base/'checks.json')
    return data


if __name__=='__main__':
    seal(*[Path(s).resolve() for s in sys.argv[1:]])
