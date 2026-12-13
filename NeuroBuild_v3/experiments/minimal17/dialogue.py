"""Dedicated entry comparison. Neither question policy is installed in the main experiment.

Run audit, prepare, questions, review, resume and score. Summarize rechecks the saved
measurements without contacting Ollama or booting a VM. See dialogue.md for protocol.
"""
from __future__ import annotations

import argparse
import csv
import io
import json
from uuid import uuid4

from .protocol import (HERE, LAB, OLD, ROOT, core, digest, fingerprint, identity, read, ready, utc, write)
from .dialogue_state import (InvalidTurn, improved, new_event, validate_events, require, ticket,
                             fingerprint_text, apply_reply, normalize, obligation)
from experiments.minimal16 import intent as baseline, phrasing

OUT=LAB/'dialogue'
SOURCE=OLD/'phrasing'
SEED=101


def h(p):
    return digest(p.read_bytes())


def immutable(path,raw):
    path.parent.mkdir(parents=True,exist_ok=True)
    if path.exists():
        require(path.read_bytes()==raw,'immutable bytes drift '+path.name)
    else:
        with path.open('xb') as f:
            f.write(raw)


def hashes(base):
    return {p.relative_to(OUT).as_posix():h(p) for p in sorted(base.rglob('*')) if p.is_file()}


def source_files():
    # Only dialogue implementation, dependent solver and trusted measuring code.
    files=[HERE/(n+'.py') for n in ('dialogue','dialogue_cases','dialogue_score','dialogue_state',
                           'protocol','agent','intent','verifier','test_dialogue')]
    files+=[LAB/'policy.json']
    files+=[HERE.parent/f for f in ('minimal16/study.py','minimal16/intent.py','minimal16/phrasing.py','minimal16/agent.py',
        'minimal16/verifier.py','minimal16/boundary.py','minimal15/transfer.py','minimal14/transfer.py')]
    files+=[ROOT/'backend'/f for f in ('quality_probes/open_delta.py','autonomous_agent.py','code_agent.py',
                                       'sandbox_runner.py')]
    files+=[OUT/f for f in ('base.ifc','inputs.json','replies.json','truth.json','history.json')]
    files+=[OLD/'views/base/measured.json',OLD/'frozen.json',SOURCE/'inputs.sealed.json']
    actual={p.relative_to(ROOT).as_posix():h(p) for p in files}
    policy=read(LAB/'policy.json')
    require(all(actual.get(name,sha)==sha for name,sha in policy['sources'].items()),'solver policy drift')
    return actual


def audit():
    from .dialogue_cases import audit as replay
    report=replay()
    write(OUT/'history.json',report)
    for r in report['rows']:
        print(r['key'],r['initial']['raw'],r['initial']['error'],r['diagnostic']['raw'],
              r['diagnostic']['status'],flush=True)


def prepare():
    from .dialogue_cases import registered_inputs
    from .dialogue_score import TOLERANCE
    require(not (OUT/'frozen.json').exists(),'already registered')
    audit()
    cases,replies,truth=registered_inputs()
    write(OUT/'inputs.json',dict(jobs=cases))
    write(OUT/'replies.json',replies)
    write(OUT/'truth.json',truth)
    immutable(OUT/'base.ifc',(SOURCE/'base.ifc').read_bytes())
    require({r['sha256'] for r in cases}=={h(OUT/'base.ifc')} and
            read(OLD/'views/base/measured.json')['sha256']==h(OUT/'base.ifc'),'wrong scene')
    files=source_files()
    order=[a+'-'+s['key'] for i,s in enumerate(cases) for a in ('VW' if i%2==0 else 'WV')]
    fixed=dict(created=utc(),files=files,seed=SEED,order=order,model=identity().identity,
        budget=core.LIMITS,options=core.OPTIONS,isolation=ready(),tolerance=TOLERANCE,
        entry='One intent call only, 220 generated tokens max. V 16.enter, W single undecided user slot or GO.',
        coding='No investigation at entry. After a public wait and one sealed answer resume the same frozen W '
               'once per conversation. Report entry and resumed budget separately. No score-based reruns.',
        gate='One concise Korean question about precisely the reserved future decision, no invention, '
             'no repeated known fact, code or prior investigation. Review before opening the reply. '
             'Count GO vs waiting vs invalid format separately. GO is not executed in this entry-only test.',
        metric='Any and selected fit by fresh guest graph and mesh measurements on every resumed IFC after seal. '
               'Delivery additionally requires selected IFC, effective model finish and candidate_only. '
               'All required and actually resumed denominators, immediate controls separate. No IFC if unverified.',
        exclusions='None. Wrong questions remain failures, never resumed. Missing or invalid answers stop.',
        phase='separate development dialogue only, not part of the main 70')
    write(OUT/'frozen.json',fixed)
    immutable(OUT/'frozen.sha256',h(OUT/'frozen.json').encode())
    print('dialogue registered',len(order),h(OUT/'frozen.json'),flush=True)


def check():
    require((OUT/'frozen.sha256').read_text('ascii').strip()==h(OUT/'frozen.json'),'registration drift')
    fixed=read(OUT/'frozen.json')
    require(fixed['files']==source_files() and fixed['options']==core.OPTIONS and fixed['budget']==core.LIMITS
            and fixed['seed']==SEED and core.DATA==LAB,'protocol drift')
    cases={j['key']:j for j in read(OUT/'inputs.json')['jobs']}
    require(len(cases)==25 and len(fixed['order'])==50 and
            set(fixed['order'])=={a+'-'+k for k in cases for a in 'VW'},'incomplete protocol')
    return fixed,cases


def model_for(fixed):
    m=identity()
    require(m.identity['digest']==fixed['model']['digest'],'model drift')
    iso=ready()
    require(all(iso.get(k)==v for k,v in fixed['isolation'].items() if k!='checked_at'),'isolation drift')
    return m


def subject(s):
    raw=(OUT/'base.ifc').read_bytes()
    require(digest(raw)==s['sha256'],'source substitution')
    return dict(request=s['request'],selected_ids=s['selected_ids'],revision=s['revision'],input_ifc=raw,
                input_sha256=s['sha256'],previous=[],conditions='Respect existing project units, objects and storeys.')


def entry(name,case,model):
    arm,key=name.split('-')
    job_spec=subject(case)
    ready_state=ready()
    model.identity['options']=dict(core.OPTIONS,seed=SEED)
    job=core.Job(job_spec,OUT/'jobs',model,SEED,job_id=name,library=True,attempts=3)
    link=ticket(case)
    events=[]
    trace={}
    log=job.result
    log.update(ticket=link,conversation_id=link['conversation_id'],selection_hash=link['selection_hash'],
            readiness=ready_state,events=events,trace=trace,waiting=False)
    new_event(events,'request',link)
    job.persist()
    def ask(*args):
        require(not log['calls'] and args[0]=='intent','only one entry call')
        val=job.ask(job.designer,*args)
        new_event(events,'entry_response',dict(raw=val))
        return val
    try:
        first=baseline.enter(ask,job_spec) if arm=='V' else improved(ask,job_spec,trace)
        write(job.path/'entry.json',first)
        log.update(entry=first,status=first['choice'])
        if first['choice']=='wait':
            log.update(status='needs_info',question=first['question'],waiting=True)
            new_event(events,'question',dict(question=first['question']))
            new_event(events,'waiting',dict(version=1,owner='user'))
        else:
            new_event(events,'inspect_allowed',dict(version=1))
    except core.Stopped as e:
        log.update(status=e.status,error=str(e))
    except (InvalidTurn,KeyError,ValueError,TypeError) as e:
        log.update(status='format_error',error=str(e))
    except Exception as e:
        log.update(status='infrastructure_failed',error=repr(e))
    if len(events)<3:
        new_event(events,'blocked',dict(status=log['status'],error=log['error']))
    log.update(finished_at=utc(),duration_ms=job.elapsed())
    job.persist()


def questions():
    fixed,cases=check()
    model=model_for(fixed)
    for name in fixed['order']:
        folder=OUT/'jobs'/name
        if not folder.exists():
            entry(name,cases[name.split('-')[1]],model)
        log=read(folder/'result.json')
        require(log['status']!='running','interrupted entry, no rerun')
        print(name,log['status'],log.get('question',''),log.get('error',''),flush=True)
    write(OUT/'questions.json',hashes(OUT/'jobs'))
    inspect()


def cost(log):
    calls=log['calls']
    return dict(model_ms=sum(c.get('duration_ms',0) for c in calls),
                tokens=sum(c.get('eval_count',0)+c.get('prompt_tokens',0) for c in calls))


def observed(fixed,cases):
    require(hashes(OUT/'jobs')==read(OUT/'questions.json'),'initial record drift')
    truth=read(OUT/'truth.json')
    rows=[]
    for name in fixed['order']:
        arm,key=name.split('-')
        spec=cases[key]
        folder=OUT/'jobs'/name
        log=read(folder/'result.json')
        phrasing.verify_origin(spec,log)
        require(log['job_id']==name and log['ticket']==ticket(spec,log['conversation_id']) and
                log['selection_hash']==log['ticket']['selection_hash'],'wrong initial ticket')
        gate=phrasing.waiting(log,[p.name for p in folder.rglob('*')])
        calls=log['calls']
        raw=calls[0]['public_response'] if calls else ''
        events=log['events']
        require(len(calls)<=1 and gate['recorded_wait']==log['waiting'],'entry drift')
        parsed={}
        if calls:
            body=read(folder/'call-1.json')
            require(json.loads(body['messages'][1]['content'])==
                    dict(request=spec['request'],selected=spec['selected_ids']) and
                    calls[0]['digest']==fixed['model']['digest'] and body['options']['seed']==SEED,
                    'different model/input')
            try:
                parsed=json.loads(raw)
            except (TypeError,ValueError):
                pass
        val=parsed.get('question',parsed.get('next','')) if isinstance(parsed,dict) else ''
        if gate['recorded_wait']:
            validate_events(events,['request','entry_response','question','waiting'])
            require(events[1]['payload']==dict(raw=raw) and events[2]['payload']==dict(question=gate['question'])
                    and (normalize(val) if arm=='W' else val.strip())==gate['question'],'public answer drift')
        if arm=='W':
            require(log['trace']['obligation']==obligation(spec['request']),'decision drift')
        gold=truth[key]
        early_runs=len(log.get('attempts') or [])+len(log.get('investigations') or [])
        rows.append(dict(id=name,arm=arm,key=key,group=gold['group'],request=spec['request'],reserved=gold['ask'],
            decision=gold['decision'],owner=gold['owner'],stop_before='investigation_and_design' if gold['ask'] else None,
            detected=log['trace'].get('obligation',{}).get('decision'),raw=raw,
            raw_question='' if val=='GO' else val,normalized=log['trace'].get('normalized',False),
            normalized_question=log['trace'].get('normalized_question'),status=log['status'],error=log.get('error'),
            calls=len(calls),ms=log['duration_ms'],early_runs=early_runs,conversation_id=log['conversation_id'],
            selected_ids=spec['selected_ids'],revision=spec['revision'],base=spec['sha256'],
            selection_hash=log['selection_hash'],initial_sha256=h(folder/'result.json'),timeline=events,
            **cost(log),**gate))
    require(len(set(r['conversation_id'] for r in rows))==len(rows),'reused conversation')
    return rows


def inspect():
    rows=observed(*check())
    for row in rows:
        if row['reserved'] or row['question']:
            print(row['id'],row['decision'],row['raw'],row['question'],row['entry_only'],flush=True)


def reviewed(rows,names,exclusions):
    possible=[r['id'] for r in rows if r['reserved'] and r['entry_only']]
    reasons={}
    for item in exclusions:
        k,_,reason=item.partition('=')
        require(reason.strip() and k not in reasons,'--exclude V-ID=reason')
        reasons[k]=reason
    require(set(names).isdisjoint(reasons) and set(names)|set(reasons)==set(possible) and
            len(set(names))==len(names),'review exactly the actual eligible waits '+str(possible))
    return dict(questions=h(OUT/'questions.json'),match=[n for n in possible if n in names],rejected=reasons)


def review(names,exclusions):
    decision=reviewed(observed(*check()),names,exclusions)
    write(OUT/'decision.json',decision)
    print('frozen semantic review',decision,flush=True)


def reviewed_inputs():
    fixed,cases=check()
    rows=observed(fixed,cases)
    decision=read(OUT/'decision.json')
    require(decision==reviewed(rows,decision['match'],[k+'='+v for k,v in decision['rejected'].items()]),
           'review drift')
    return fixed,cases,rows,decision


def reply_for(row,spec):
    first=read(OUT/'jobs'/row['id']/'result.json')
    # Answers remain separate from the entry and from the solver. Only the bound text is supplied.
    packet=dict(first['ticket'],prior=row['initial_sha256'],waiting=first['events'][-1]['stamp'],
                question_hash=fingerprint_text(first['question']),text=read(OUT/'replies.json')[spec['key']])
    measured=read(OLD/'views/base/measured.json')
    require(measured['sha256']==spec['sha256']==h(OUT/'base.ifc'),'subject map drift')
    names={uid:item['name'] for uid,item in measured['items'].items()}
    parent,detail=apply_reply(first,spec,row['initial_sha256'],packet,names)
    return dict(packet=packet,parent=parent,update=detail)


def bound(folder):
    return {n:h(folder/n) for n in ('answer.json','timeline.json','result.json','selection.json')}


def first_turn(folder,row,spec):
    # A stale or second answer must not start another design. A partial directory never authorizes retry.
    require(not folder.exists(),'already answered or interrupted '+row['id'])
    answer=reply_for(row,spec)
    folder.mkdir(parents=True,exist_ok=False)
    write(folder/'answer.json',answer)
    chain=list(row['timeline'])
    new_event(chain,'answer',answer['packet'])
    uid=uuid4().hex
    updated=answer['update']['resolved_request']
    new_event(chain,'resume',dict(conversation_id=row['conversation_id'],version=2,job_id=uid,
        original=row['initial_sha256'],answer=h(folder/'answer.json'),request_hash=fingerprint_text(updated),
        selection_hash=row['selection_hash'],base=row['base']))
    write(folder/'starting.json',chain)
    return uid,answer['parent'],updated,chain


def seal():
    return dict(register=h(OUT/'frozen.json'),initial=h(OUT/'questions.json'),
                review=h(OUT/'decision.json'),resumes=hashes(OUT/'resume'))


def resume():
    from .agent import run_policy
    from experiments.minimal16.study import archive
    fixed,cases,rows,decision=reviewed_inputs()
    model=model_for(fixed)
    for row in rows:
        if row['id'] not in decision['match']:
            continue
        folder=OUT/'resume'/row['id']
        if (folder/'bound.json').is_file():
            require(read(folder/'bound.json')==bound(folder),'different resumption')
            continue
        ready()
        check()
        spec=cases[row['key']]
        uid,parent,request,events=first_turn(folder,row,spec)
        case=dict(subject(spec),request=request)
        log,pick=run_policy('W',case,model,SEED,folder,uid,parent)
        write(folder/'result.json',log)
        write(folder/'selection.json',pick)
        new_event(events,'result',dict(job_id=uid,status=log['status'],log=h(folder/'result.json'),
                                    selection=h(folder/'selection.json')))
        write(folder/'timeline.json',events)
        archive(log,dict(job_id=uid),folder)
        write(folder/'bound.json',bound(folder))
        print(row['id'],log['status'],len(log['calls']),len(log['attempts']),pick['normal'],flush=True)
    write(OUT/'sealed.json',seal())


def linked(row,spec,folder):
    answer=read(folder/'answer.json')
    require(read(folder/'bound.json')==bound(folder) and answer==reply_for(row,spec),'different follow-up')
    chain=read(folder/'timeline.json')
    validate_events(chain,['request','entry_response','question','waiting','answer','resume','result'])
    log=read(folder/'result.json')
    updated=answer['update']['resolved_request']
    uid=log['job_id']
    require(chain[:4]==row['timeline'] and chain[:6]==read(folder/'starting.json')
        and chain[4]['payload']==answer['packet'] and chain[5]['payload']==dict(
        conversation_id=row['conversation_id'],version=2,job_id=uid,original=row['initial_sha256'],
        answer=h(folder/'answer.json'),request_hash=fingerprint_text(updated),
        selection_hash=row['selection_hash'],base=row['base']) and chain[6]['payload']==dict(
        job_id=uid,status=log['status'],log=h(folder/'result.json'),selection=h(folder/'selection.json')),
        'event/answer substitution')
    require(chain[5]['at']<=log['created_at']<=chain[6]['at'],'wrong event chronology')
    verify=dict(spec,request=updated)
    phrasing.verify_origin(verify,log,version=2)
    if log.get('entry'):
        require(log['entry']['parent']==answer['parent'],'different question parent')
    if log['calls']:
        msg=read(folder/uid/'call-1.json')['messages'][1]['content']
        incoming=json.loads(msg)
        require(incoming['answer_to']==dict(question=row['question'],answer=answer['packet']['text']) and
                incoming['request']==updated and incoming['selected']==spec['selected_ids'],'standalone call')
    require(log['calls'] or not log.get('attempts'),'unbound design')
    return log,read(folder/'selection.json'),chain,answer


def summarize(live=False):
    from .dialogue_score import independently,normal_delivery,totals
    fixed,cases,rows,decision=reviewed_inputs()
    require(seal()==read(OUT/'sealed.json'),'post-seal drift')
    require({p.parent.name for p in (OUT/'resume').glob('*/result.json')}==set(decision['match']),
            'missing or extra jobs')
    uids=set()
    for row in rows:
        row.update(matched=row['id'] in decision['match'],rejection=decision['rejected'].get(row['id']),
            answer=None,resolved_request=None,resumed=False,reasked=False,any_fit=False,fit=False,
            normal=False,delivered=False,resume_calls=0,resume_ms=0,end_status=None,evidence=[])
        if not row['matched']:
            continue
        folder=OUT/'resume'/row['id']
        log,pick,chain,answer=linked(row,cases[row['key']],folder)
        require(log['job_id'] not in uids,'duplicate resume')
        uids.add(log['job_id'])
        gold=read(OUT/'truth.json')[row['key']]
        require(gold['decision']==answer['update']['decision'],'resolver/answer mismatch')
        evidence=independently(OUT/'evaluation'/row['id'],(OUT/'base.ifc').read_bytes(),
                              folder,log,pick,gold,live)
        extra=cost(log)
        row.update(timeline=chain,answer=answer['packet']['text'],resolved_request=log['request'],
               resolved_edit=answer['update']['edit'],resumed=bool(log['calls']),job_id=log['job_id'],
               reasked=bool(log.get('question')),end_status=log['status'],end_error=log.get('error'),
               resume_calls=len(log['calls']),resume_ms=log['duration_ms'],evidence=evidence,
               attempts=len(log['attempts']),selected=pick['selected'],reason=pick['reason'],
               model_ms=row['model_ms']+extra['model_ms'],tokens=row['tokens']+extra['tokens'],
               **normal_delivery(log,pick,evidence))
        print(row['id'],row['end_status'],'selected fit',row['fit'],'normal',row['normal'],flush=True)
    require(seal()==read(OUT/'sealed.json'),'sealed inputs changed during assessment')
    report=dict(seal=h(OUT/'sealed.json'),evaluation=hashes(OUT/'evaluation'),rows=rows,totals=totals(rows))
    write(OUT/'summary.json',report)
    stream=io.StringIO(newline='')
    columns=['arm','key','group','request','reserved','decision','owner','stop_before','raw_question',
        'normalized','question','recorded_wait','status','prior_code','early_runs','matched','answer',
        'resolved_request','resumed','reasked','end_status','any_fit','fit','normal','delivered',
        'calls','resume_calls','ms','resume_ms','model_ms','tokens','conversation_id','initial_sha256']
    csvout=csv.DictWriter(stream,fieldnames=columns,extrasaction='ignore')
    csvout.writeheader()
    for r in rows:
        csvout.writerow({k:"'"+v if isinstance(v,str) and v.lstrip().startswith(('=','+','-','@')) else v
                         for k,v in r.items()})
    immutable(OUT/'summary.csv',stream.getvalue().encode('utf-8-sig'))
    for arm in 'VW':
        print(arm,report['totals'][arm]['all']['all_required'])


if __name__=='__main__':
    cli=argparse.ArgumentParser(description=__doc__)
    cmds=cli.add_subparsers(dest='action',required=True)
    for command in (audit,prepare,questions,inspect,review,resume,summarize):
        sub=cmds.add_parser(command.__name__)
        sub.set_defaults(run=command)
        if command==review:
            sub.add_argument('names',nargs='*')
            sub.add_argument('--exclude',action='append',default=[],dest='exclusions')
    cmds.add_parser('score').set_defaults(run=lambda:summarize(True))
    fields=vars(cli.parse_args())
    run=fields.pop('run')
    fields.pop('action')
    run(**fields)
