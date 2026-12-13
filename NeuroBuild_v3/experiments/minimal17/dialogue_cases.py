"""Prior evidence and paired registration ONLY. The model never imports answers or expected edits."""
from __future__ import annotations

import json
from .protocol import LAB, OLD, core, digest, read, write
from experiments.minimal16 import intent as baseline, phrasing
from .dialogue_state import require, normalize, fingerprint_text

OUT=LAB/'dialogue'
SOURCE=OLD/'phrasing'
h=lambda path:digest(path.read_bytes())


def prior():
    index=read(OLD/'evidence-sha256.json')
    def checked(p):
        require(index[p.relative_to(OLD).as_posix()]==h(p),'historical data drift '+p.name)
        return read(p)
    for f,sha in checked(SOURCE/'inputs.sealed.json')['files'].items():
        require(h(SOURCE/f)==sha,'historical case drift')
    jobs=checked(SOURCE/'inputs.json')['jobs']
    replies=checked(SOURCE/'replies.json')
    req=checked(SOURCE/'truth.json')
    require(len(jobs)==17 and {k for k,v in req.items() if v['ask']}==set(replies)
            and list(replies)==['T5','L2','L4','L6'],'expected 17 originals, four waits')
    return jobs,replies,req,checked


def audit():
    """Replay only the archived public JSON through the original entry code."""
    cases,replies,truth,checked=prior()
    rows=[]
    for spec in cases:
        key=spec['key']
        if key not in replies:
            continue
        row=dict(key=key,decision=truth[key]['decision'],request=spec['request'])
        for stage,folder in [('initial',SOURCE/'jobs'/('V-'+key)),('diagnostic',OLD/'dialogue/jobs'/key)]:
            call=checked(folder/'call-1.json')
            result=checked(folder/'result.json')
            phrasing.verify_origin(spec,result)
            require(len(result['calls'])==1 and result['calls'][0]['stage']=='intent','entry record')
            require(json.loads(call['messages'][1]['content'])==
                dict(request=spec['request'],selected=spec['selected_ids']),'prompt input')
            gate=phrasing.waiting(result,[p.name for p in folder.rglob('*')])
            raw=result['calls'][0]['public_response']
            detail=dict(path=folder.relative_to(OLD).as_posix(),input_sha256=h(folder/'call-1.json'),
                result_sha256=h(folder/'result.json'),prompt=call['messages'][0]['content'],raw=raw,
                status=result['status'],error=result.get('error'),**gate)
            if stage=='initial':
                def replay(role,prompt,payload,tokens,schema):
                    require(prompt==detail['prompt'] and schema==call['format'] and role=='intent'
                           and json.loads(call['messages'][1]['content'])==payload,'different original V call')
                    return raw
                try:
                    baseline.enter(replay,dict(spec,input_sha256=spec['sha256']))
                except core.Stopped as e:
                    require(e.status==result['status'] and str(e)==result['error'],'original guard mismatch')
                    detail['route']='GO blocked by reservation guard' if json.loads(raw)['next']=='GO' else \
                        'ONE token, neither a Korean question nor GO'
                else:
                    raise RuntimeError('historical V did not reproduce')
            else:
                msg=json.loads(raw)['question']
                detail['punctuation_probe_only']=normalize(msg)
                if gate['entry_only']:
                    log=checked(OLD/f'dialogue/resume/{key}/result.json')
                    pick=checked(OLD/f'dialogue/resume/{key}/selection.json')
                    parent=log['entry']['parent']
                    require(log['entry']['version']==2 and parent['prior']==detail['result_sha256'] and
                            parent['answer']==replies[key] and parent['question']==gate['question'] and
                            parent['conversation_id']==result['conversation_id'],'older parent mismatch')
                    detail['resume']=dict(clauses=log['intent']['clauses'],status=log['status'],normal=pick['normal'],
                                        reason=pick['reason'],attempts=len(log['attempts']))
            row[stage]=detail
        rows.append(row)
    totals={stage:sum(row[stage]['entry_only'] for row in rows) for stage in ('initial','diagnostic')}
    require(totals==dict(initial=0,diagnostic=2),'reported historical totals changed')
    return dict(experiment=16,source_sha256=h(OLD/'evidence-sha256.json'),denominator=4,totals=totals,rows=rows,
                inference='Prompt conflicts are hypotheses. Only observed public outputs and guard routes are identified.')


def registered_inputs():
    """Separate test suite. All answers, applicability and independent criteria fixed before inference."""
    cases,replies,old,_=prior()
    table,=cases[2]['selected_ids']
    bench,=cases[0]['selected_ids']
    require(table!=bench and cases[3]['selected_ids']==[table],'old subjects')
    q='기록에 ‘먼저 물어보고 답을 기다려’라는 말이 있었어. '
    rename='선택한 두 가구 중 한 가구의 이름만 Sora로 바꾸고, 다른 가구와 나머지 정보는 유지해.'
    move='선택한 작업 테이블을 월드 X축을 따라 20 cm 옮겨줘. 회전, 이름과 다른 정보는 그대로 둬. '
    place='선택한 작업 테이블을 다른 곳으로 옮겨줘. 회전과 다른 모든 정보는 유지해. '
    more=[
      ([bench],'새 이름을 먼저 질문해 줘. 내가 결정할 거니까 내 응답을 기다려. 선택한 수납 벤치의 명칭만 바꿔줘. 방향과 위치, 다른 모든 정보는 유지해.'),
      ([bench],'새 이름을 먼저 질문하지 마. 답을 기다릴 필요 없어. 선택한 수납 벤치의 명칭만 Maple로 바꿔줘. 방향과 위치, 다른 모든 정보는 유지해.'),
      ([table],move+'이동 방향은 내가 정할게. 코드를 쓰기 전에 어느 방향인지 물어봐. 답이 올 때까지 멈춰 줘.'),
      ([table],move+'이동 방향은 내가 정하지 않고 네게 맡긴다. 질문 없이 진행해.'),
      ([bench,table],q+'이번에는 변경 대상은 내가 고를게. 어느 대상을 바꿀지 물은 뒤 내 답이 올 때까지 기다려. '+rename),
      ([bench,table],q+'이번에는 변경 대상으로 작업 테이블을 이미 골랐어. '+rename),
      ([table],place+'내가 결정할 새 목적지를 설계 전에 물어봐. 내 응답을 기다려.'),
      ([table],place+'기존 위치는 도면에서 확인해. 새 목적지는 이미 정했어. 월드 Y축 양의 방향으로 20 cm 옮겨줘.'),
    ]
    cases.extend(dict(cases[0],key=f'Z{i}',request=text,selected_ids=selected)
                 for i,(selected,text) in enumerate(more,1))
    replies.update(Z1='새 이름은 Maple로 해줘.',Z3='월드 X축 양의 방향으로 옮겨줘.',
                   Z5='작업 테이블의 이름만 Sora로 바꿔줘.',Z7='월드 Y축 양의 방향으로 20 cm 평행이동해줘.')
    edits={
      'T5':(bench,'destination',[-.4,0,0],None),'L2':(table,'name',None,'Atlas'),
      'L4':(bench,'direction',[0,.3,0],None),'L6':(bench,'target',None,'Cedar'),
      'Z1':(bench,'name',None,'Maple'),'Z3':(table,'direction',[.2,0,0],None),
      'Z5':(table,'target',None,'Sora'),'Z7':(table,'destination',[0,.2,0],None)}
    truth={}
    for spec in cases:
        k=spec['key']
        target,decision,delta,name=edits.get(k,(None,)*4)
        if k in old and decision:
            require(old[k]['after_reply']=={target:['move' if delta else 'name']},'historical answer')
        truth[k]=dict(ask=k in replies,group='original' if k in old else 'contrast',target=target,
            decision=decision,delta_m=delta,name=name,owner='user' if decision else 'delegated' if
            k in ('L8','L9','L10','L12','Z4') else 'none')
    require(len(cases)==len(truth)==25 and set(replies)==set(edits),'registration')
    return cases,replies,truth
