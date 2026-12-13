"""Frozen decision sensitivity, no design, inference or substitution of responses."""
from .protocol import LAB,OLD,read,write,digest
from .forensic import samples,reconstruct,once,export
from . import agent,verifier
from experiments.minimal16 import agent as old

def run():
    rows=[]
    for key,path,log,a in samples():
        t=log['intent']
        e,sent,raw,d,original=reconstruct(log,a,path)
        strict=verifier.reinforce(t,a['measurement'],e,d)
        safer=old.control(raw,t,sent,strict)
        both=agent.control(raw,t,sent,strict)
        rows.append(dict(key=key,request=log['request'],base=e['base'],candidate=e['id'],
           role=raw['role'],expected=original['binding']['authorized_role'],action=raw['action'],
           passed=d['passed'],old=original['before_budget_gate']=='finish',proof_only=safer['effective']=='finish',
           combined=both['effective']=='finish',proof=strict['object_proof'],reasons=both['warnings']+both['violations']))
    root=LAB/'replay'
    write(root/'prior-policy.json',rows)
    write(root/'commitment.json',dict(hash=digest((root/'prior-policy.json').read_bytes())))
    truth={x['key']:x['met']for x in read(LAB/'forensic/reconstruction.json')}
    for r in rows:r.update(met=truth[r['key']])
    write(root/'rows.json',rows);once(root/'rows.csv',export(rows))
    summary={}
    for paired in (False,True):
        part=[r for r in rows if r['key'].startswith('V-P')==paired]
        result={k:[sum(r[k]and r['met']==b for r in part)for b in (True,False)]for k in ('old','proof_only','combined')}
        summary['pairs' if paired else 'live']=result
    write(root/'summary.json',summary)
    print(summary)
if __name__=='__main__':run()
