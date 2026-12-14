"""Deterministic histories. Call once per decision, then reconstruct strictly from disk."""
import json
import time
from pathlib import Path
import sys
from core import (LAB,HERE,wire,lang,packet,options,state,parse_step,read,save,digest,encode,
                  BUDGET,MAX_CALLS,MAX_COMMANDS,SECONDS,unwrap,string,constraint)
from tasks import PILOT


def exchange(folder,body,offline,seconds):
    """Only transport failures can consume the second try, never a model answer."""
    meta=[]
    timeout=wire.TIMEOUT
    for i in (1,2):
        attempt=folder/str(i)
        if not attempt.exists() and not offline:
            if seconds<=0:
                break
            wire.TIMEOUT=min(seconds,timeout)
            try:
                wire.invoke(attempt,body)
            finally:
                wire.TIMEOUT=timeout
        if not (attempt/'meta.json').exists():
            raise RuntimeError('incomplete transport record '+str(attempt))
        m=read(attempt/'meta.json')
        assert encode(body)==(attempt/'request.json').read_bytes()
        assert m['request']==digest(encode(body)) and m['model_digest']==wire.DIGEST
        meta.append(m)
        seconds-=m['seconds']
        if (attempt/'response.json').exists():
            raw=(attempt/'response.json').read_bytes()
            assert digest(raw)==m['response']
        if m['ok']:
            content=json.loads(raw)['message']['content']
            assert digest(content.encode())==m['content_sha']
            return meta,content
        # A returned body or an exhausted wait budget never gets resampled.
        if (attempt/'response.json').exists() or seconds<=0:
            break
    return meta,None


def design(folder,t,group,seed,offline=False):
    commands=[]
    history=[]
    accepted=[]
    submitted=finished=False
    stage='budget'
    reason='call limit'
    remaining=BUDGET
    seconds=0
    document=None
    for step in range(MAX_CALLS):
        if remaining<=0 or seconds>=SECONDS:
            reason='tokens' if remaining<=0 else 'wait'
            break
        body=packet(group,t,commands,seed,remaining)
        row=dict(step=step,seed=body['options']['seed'],before=remaining,
                 messages=digest(encode(body['messages'])),state=state(t,commands) if group!='A' else None,
                 options=options(t,commands) if group!='A' else None)
        if group!='A':
            assert body['messages']==packet('B',t,commands,seed,remaining)['messages']
            allowed=constraint(t,commands)
            assert group=='B' or body['format']==allowed
            row['constraints']=digest(encode(allowed))
        log,text=exchange(folder/f'{step:02d}',body,offline,SECONDS-seconds)
        row.update(attempts=log)
        history.append(row)
        seconds+=sum(m['seconds'] for m in log)
        m=log[-1]
        if text is None:
            stage='transport'
            row['outcome']=stage
            reason=m.get('error','transport')
            break
        remaining-=m['eval_count']
        assert remaining>=0
        if m['done_reason']=='length':
            stage='truncated'
            row['outcome']=stage
            reason='generation limit'
            break
        if seconds>SECONDS:
            stage='budget'
            row['outcome']=stage
            reason='wait'
            break
        try:
            if group=='A':
                document=text
                rows=lang.parse('F2',text)
                submitted=True
                lang.bind(rows,t['inputs'],t['outputs'])
                commands=unwrap(text)
            else:
                item=parse_step(t,commands,text)
                if item is not None:
                    row['outcome']='accepted'
                    row['normal']=digest(encode(dict(sorted(item.items()))))
                    commands.append(item)
                    continue
                finished=True
                submitted=True
                document=string(commands)
                if not commands or state(t,commands)['missing']:
                    raise lang.Problem('early','missing outputs '+str(state(t,commands)['missing']))
                rows=lang.parse('F2',document)
                lang.bind(rows,t['inputs'],t['outputs'])
            accepted=commands[:]
            stage='ready'
            reason=''
            row['outcome']='submitted'
        except lang.Problem as exc:
            stage=exc.stage
            reason=str(exc)[:180]
            if stage=='types' and reason.startswith('output solid required'):
                stage='output'
            row['outcome']=stage
        break
    return dict(history=history,commands=commands,document=document,submitted=submitted,finished=finished,
                stage=stage,reason=reason,seconds=seconds,generated=BUDGET-remaining,
                count=len(accepted),remaining=remaining)


def reading(folder,case,condition,offline=False):
    import diagnostics
    body=wire.payload(diagnostics.messages(case,condition),101)
    log,text=exchange(folder/'00',body,offline,SECONDS)
    return dict(attempts=log,grade=diagnostics.score(case,condition,text) if text is not None else None)


def process(base,schedule,tasks,offline=False):
    results={}
    for i,(key,item) in enumerate(schedule.items(),1):
        path=base/'calls'/key
        if item.get('condition'):
            r=reading(path,**item,offline=offline)
        else:
            r=design(path,tasks[item['case']],item['group'],item['seed'],offline=offline)
        evidence=path/'record.json'
        if evidence.exists() or offline:
            assert read(evidence)==r,key
        else:
            save(evidence,r)
        results[key]=digest(encode(r))
        if not offline:
            print(i,key,len(r.get('history',[1])),r.get('stage','read'),flush=True)
            if i in (1,54,108,162,len(schedule)) and not (path/'ps.json').exists():
                save(path/'ps.json',json.loads(wire.api('ps')))
    return results


if __name__=='__main__':
    if sys.argv[1]=='pilot':
        base=LAB/sys.argv[2]
        save(base/'identity.json',wire.identity())
        for group in 'ABC':
            r=design(base/group,PILOT,group,57)
            save(base/group/'record.json',r)
            assert design(base/group,PILOT,group,57,True)==r
            print(group,r['stage'],len(r['history']),r['generated'],round(r['seconds'],2),r['reason'],flush=True)
    else:
        import seal
        base=Path(sys.argv[2]).resolve()
        info=seal.confirm(base)
        if sys.argv[1]!='run':
            raise SystemExit('run or pilot')
        assert wire.identity()==info['identity']
        records=process(base,info['plan'],seal.TASKS)
        if not (base/'records.json').exists():
            save(base/'records.json',records)
        assert read(base/'records.json')==records
