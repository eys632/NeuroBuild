"""Restricted decision/answer state machine. No rubric, trial keys, coordinates, names or generator."""
from __future__ import annotations

import json
import re
from uuid import uuid4
from backend.web_contract import fields, TEXT
from .protocol import digest, fingerprint, utc

PROMPT="""사용자가 아직 정하지 않은 결정 하나를 자신이 하겠다고 유보했거나 먼저 질문하도록 요청했습니다.
그 결정만 묻는 짧은 한국어 의문문 하나를 써 주세요. 문장은 물음표 하나로 끝내세요.
도면으로 확인할 수 있는 기존 정보와 사용자가 정할 새 값은 다릅니다. 이미 주어진 조건, 원본의
기존 상태와 위임한 선택은 다시 묻지 마세요. 코드·계획·선택지·결과 주장을 포함하지 마세요."""
OPEN="""설계 작업을 시작하기 전의 확인입니다. 사용자만 결정할 새 값이 비어 있거나 질문 후 대기를
명시했다면 바로 그 한 가지를 묻는 짧은 한국어 의문문 하나를 반환하세요. 문장 끝에는 물음표를 붙이세요.
그 밖에는 GO를 반환하세요. 기존 위치·이름은 원본에서 조사할 수 있습니다. 주어진 새 정보와
위임한 설계 조건은 다시 묻지 마세요. 과거 질문을 인용한 문장은 새 질문 지시가 아닙니다.
코드·계획·해설을 쓰지 마세요."""
SCHEMA=fields(next=TEXT)
ASK=fields(question=TEXT)
QUOTE=re.compile(r"""‘[^’]*’|“[^”]*”|"[^"]*"|'[^']*'|「[^」]*」""")
PAST=r'과거|이전에|지난번|기록에|(?:했|했었|하셨|물었|요청했)(?:지만|어|었|다|고|는데)|인용'
CUES={
    'ask':r'물어|물으|물은|여쭤|묻|질문',
    'wait':r'기다|대기|멈춰|멈추',
    'reserved':r'(?:내가|나한테|제가|저는|나는|직접).{0,23}?(?:정할|결정할|고를|선택할|알려줄|정하겠|결정하겠|정하려|고르겠|지정할)',
    'delegate':r'네가|너에게|네게|직접\s*정해|맡기|맡길|맡긴|위임|알아서',
    'answered':r'정했|골랐|결정했|이미\s*정|선택했|알려줬|정해졌|제시했',
}
NEG=r'^(?:(?:리|릴|려|해|보|마|물|하|어|라|고|시|자|지|기|로|을|를|은|할|려|도|는|수|하지|하지는|\s)){0,14}?(?:말|마|않|필요\s*없|없는|안\s*돼|불필요|되지|돼|필요는\s*없|없이)'
PROTECT=r'유지|지켜|건드리지|보존|그대로|바꾸지'
DO=r'옮겨|옮기고|이동해|생성|설치|추가|만들|바꿔|바꾸고|변경해|배치해|회전해|두어'
CODE=re.compile(r'(?:[\r\n{};]|'+chr(96)+r'|\bimport\s+|print\(|ifcopenshell|^\s*def\s|NEED_INFO:|[a-zA-Z]:[\\/])',re.I)
SLOTS={
    'destination':r'목적지|어디로|어디에|어느\s*(?:곳|위치)|새\s*(?:위치|좌표)',
    'direction':r'방향|어느\s*쪽|부호|어느\s*편',
    'target':r'대상|어느.{0,22}(?:고르|고를|선택|바꿀|변경)|무엇을.{0,16}(?:선택|고르)',
    'name':r'새\s*(?:이름|명칭)|명칭|이름',
}
class InvalidTurn(ValueError):
    """Stop before an uncertain or unbound decision could affect a design."""


def require(expr,why):
    if not expr:
        raise InvalidTurn(why)


def fingerprint_text(s):
    return digest(s.encode('utf8'))


def clauses(text):
    """Keep Unicode offsets. Language quoted about a past turn has no imperative force."""
    visible=QUOTE.sub(lambda m:' '*len(m[0]),text)
    out=[]
    for m in re.finditer(r'.+?(?:[.!?。](?=\s|$)|\n+|$)',visible,re.S):
        raw=text[m.start():m.end()].strip()
        if not raw:
            continue
        start=text.index(raw,m.start(),m.end())
        q=visible[start:start+len(raw)]
        signals=[]
        history=bool((QUOTE.search(raw) and re.search(PAST,q)) or
                     re.search(r'(?:과거|예전|지난번|이전에).{0,30}(?:물었|질문했|묻곤|물어봤)',q))
        for kind,p in CUES.items():
            for hit in re.finditer(p,q):
                i,j=start+hit.start(),start+hit.end()
                state='asserted'
                if history and not re.search(r'이번|지금|지금부터',q[0:hit.start()]):
                    state='past'
                elif re.search(NEG,q[hit.end():]) or re.search(r'(?:말고|없이|필요\s*없|안)\s*$',q[:hit.start()]):
                    state='negated'
                signals.append(dict(kind=kind,state=state,span=[i,j],quote=text[i:j]))
        cues={s['kind'] for s in signals if s['state']=='asserted'}
        if 'delegate' in cues:
            cues.discard('reserved')
        workflow=bool({'ask','reserved','wait'} & cues)
        out.append(dict(text=raw,span=[start,start+len(raw)],signals=signals,
             workflow=workflow,history=history,protected=bool(re.search(PROTECT,q))))
    return out


def obligation(text):
    parts=clauses(text)
    active=[p for p in parts if p['workflow']]
    signals=[s for p in parts for s in p['signals'] if s['state']=='asserted']
    kinds={s['kind'] for s in signals}
    reserved=bool(active) and ('ask' in kinds or 'reserved' in kinds or 'wait' in kinds)
    # A name-only order without a requested value, or an unsigned axial displacement,
    # can still be missing a user decision even without an explicit wait.
    implicit=False
    if not reserved and not kinds.intersection({'answered','delegate'}):
        implicit=bool(re.search(r'(?:이름|명칭)(?:만|을|를)?\s*(?:바꿔|변경해)',text)
                     and not re.search(r'(?:으)?로\s*(?:바꿔|바꾸|해줘|변경해)',text))
        if re.search(r'축을\s*따라.{0,18}(?:이동|옮겨)',text) and not re.search(r'(?:양|음)의\s*방향|[+\-]',text):
            implicit=True
    active_text=' '.join(p['text'] for p in active) or (' '.join(p['text'] for p in parts if not p['history']) if implicit else '')
    topics=[k for k,p in SLOTS.items() if re.search(p,active_text)]
    if 'target' in topics and 'name' in topics and re.search(r'어느.{0,25}(고를|바꿀|선택)',active_text):
        if not re.search(r'새\s*이름.{0,6}(?:내가|정할|고를)',active_text):
            topics.remove('name')
    pending=reserved or implicit
    return dict(pending=pending,explicit=reserved,implicit=implicit,decision=topics[0] if len(topics)==1 else
                'uncertain' if pending else None, owner='user' if pending else
                'delegated' if 'delegate' in kinds else 'none',
                stop_before='investigation_and_design' if pending else None, clauses=parts,
                signals=signals, ambiguity=bool(len(topics)>1))


def normalize(raw):
    """A single interrogative or explicit request for a choice may lack punctuation."""
    require(isinstance(raw,str),'question was not text')
    q=raw.strip()
    require(4<=len(q)<=160 and re.search('[가-힣]',q) and not CODE.search(q),'invalid question form')
    require(not re.search(r'[?？!。](?=.)|(?<![0-9])\.(?=.)|\.(?![0-9])(?=.)',q),'several utterances')
    require(not re.search(r'(?:그리고|또한|동시에|아울러|추가로|및|또는).{0,14}(무엇|어느|어떤|어디|얼마|누구)',q)
            and len(re.findall(r'무엇|어느|어떤|어디|얼마|누구|몇|어떻게',q))<=1,
            'multiple requested decisions')
    unpunctuated=q.rstrip('.?？。').rstrip()
    require(not re.search(r'(?:정했|정했습니다|선택했습니다|변경합니다|이동합니다|그대로입니다|입니다|이다)$',
                          unpunctuated),'statement')
    question_form=re.search(r'(?:까요|나요|습니까|입니까|인가요|하실지요|어때요|할래요|뭐야|어디야|실래요|인가|인지요|해줄래)$',
                            unpunctuated)
    choice_form=re.search(r'(?:알려|정해|정하여|결정해|말해|골라|지정해|선택해)\s*주?세?요?$',unpunctuated)
    interrogative=re.search(r'어느|어떤|무엇|어디|누구|얼마|몇|무슨|어떻게|뭐|어디로|어느\s*것',unpunctuated)
    require(question_form or choice_form or (q.endswith(('?','？')) and interrogative and
            not re.search(r"(?:요|다|죠|하십시오|세요|함|음)$",unpunctuated)),"not a question")
    require(interrogative or (choice_form and re.search(r'이름|대상|위치|방향|목적지|부호|결정',q)),
            'no missing decision identified')
    return unpunctuated+'?'


def improved(ask,subject,trace):
    report=obligation(subject['request'])
    trace.update(obligation=report,normalized=False,raw_question=None)
    data=dict(request=subject['request'],selected=subject['selected_ids'])
    explicit=report['pending']
    raw=ask('intent',PROMPT if explicit else OPEN,data,220,ASK if explicit else SCHEMA)
    require(raw,'empty entry')
    obj=json.loads(raw)
    val=obj['question' if explicit else 'next']
    require(isinstance(val,str) and set(obj)==({'question'} if explicit else {'next'}),'entry schema drift')
    go=not explicit and val=='GO'
    q=''
    if not go:
        trace['raw_question']=val
        q=normalize(val)
        trace['normalized']=val!=q
        trace['normalized_question']=q
    return dict(choice='inspect_original' if go else 'wait',question=q,request=subject['request'],
          base=subject['input_sha256'],selection=subject['selected_ids'],selection_hash=fingerprint(subject['selected_ids']),
          version=1,parent=None)


def new_event(chain,kind,payload):
    prev=chain[-1]['stamp'] if chain else None
    event=dict(n=len(chain)+1,at=utc(),kind=kind,payload=payload,prev=prev)
    event.update(stamp=fingerprint(event))
    chain.append(event)
    return event


def validate_events(chain,kinds):
    require([x['kind']for x in chain]==list(kinds),'action order')
    for i,row in enumerate(chain):
        require(row['stamp']==fingerprint({k:v for k,v in row.items() if k!='stamp'})
                and row['n']==i+1 and row['prev']==(chain[i-1]['stamp'] if i else None)
                and (not i or chain[i-1]['at']<=row['at']),'invalid event chain')
    return chain[-1]['stamp']


def ticket(spec,cid=None):
    return dict(conversation_id=cid or uuid4().hex,revision=spec['revision'],version=1,base=spec['sha256'],
                selection_hash=fingerprint(spec['selected_ids']),request_hash=fingerprint_text(spec['request']))


def bind(initial,source,prior,reply):
    check=ticket(source,initial['conversation_id'])
    require(check==initial['ticket'] and check['base']==initial['input_sha256'] and
            check['selection_hash']==fingerprint(initial['selected_ids']) and
            check['request_hash']==fingerprint_text(initial['request']) and
            check['revision']==initial['revision'],'original, revision or selection drift')
    require(initial['status']=='needs_info' and initial['waiting'] and initial['entry']['choice']=='wait'
            and initial['entry']['version']==1 and initial['question'] and
            initial['question']==initial['entry']['question'] and not initial['entry']['parent'] and
            initial['entry']['selection_hash']==check['selection_hash']==initial['selection_hash'] and
            initial['entry']['selection']==source['selected_ids'] and initial['entry']['request']==source['request']
            and initial['entry']['base']==check['base'],'not waiting')
    require(not initial.get('attempts') and not initial.get('investigations') and len(initial['calls'])==1 and
            initial['calls'][0]['stage']=='intent','execution before answer')
    events=initial['events']
    last=validate_events(events,['request','entry_response','question','waiting'])
    require(events[0]['payload']==check and events[2]['payload']=={'question':initial['question']} and
            events[1]['payload']==dict(raw=initial['calls'][0]['public_response']) and
            events[3]['payload']==dict(version=1,owner='user'),'invalid waiting record')
    require({k:v for k,v in reply.items()if k!='text'}==dict(check,prior=prior,waiting=last,
            question_hash=fingerprint_text(initial['question'])),'foreign or stale answer')
    require(isinstance(reply.get('text'),str) and len(reply['text'].strip())>1 and len(reply['text'])<280
            and not CODE.search(reply['text']),'empty or malformed answer')
    return check

AXIS=r'월드\s*([XYZ])축'
ORIENT=AXIS+r'\s*(양|음)의\s*방향으로'
LITERAL=r'([A-Za-z가-힣][A-Za-z0-9가-힣_.-]{0,38}?)'
NAME=r'(?:이름|명칭)(?:만|을|를)?'
VERB=r'(?:바꿔줘|바꾸고|변경해줘)'
NUMBER=r'(\d+(?:\.\d+)?)\s*(mm|cm|m)'
PERIOD=r'[.!。]?'


def substitute(text,pattern,repl):
    matches=list(re.finditer(pattern,text))
    require(len(matches)==1,'answer must update exactly one existing slot')
    m=matches[0]
    return (text[:m.start()]+repl+text[m.end():],
            dict(before=m[0],span=list(m.span()),after=repl))


def update(request,answer,selected,names):
    """Conservative surface edits. Bind a single unanswered operand and preserve all other clauses.

    This adapter accepts only specific, explicit reply forms. Unsupported answers stay unresolved.
    No design generator, scored properties, target identifiers or trial labels enter here.
    """
    o=obligation(request)
    slot=o['decision']
    require(o['pending'] and slot and slot!='uncertain' and not o['ambiguity'],'no single open decision')
    active=[p for p in o['clauses'] if p['workflow']]
    require(active,'no explicit reserved slot')
    require(all(not p['protected'] and not re.search(DO+'|'+NUMBER,p['text']) for p in active),
            'decision is mixed with a design obligation')
    keep=[p for p in o['clauses'] if not p['workflow']]
    history=[p for p in keep if p['history']]
    require(all(not p['protected'] and not re.search(DO+'|'+NUMBER,QUOTE.sub('',p['text'])) for p in history),
            'historical text mixes current obligations')
    keep=[p for p in keep if not p['history']]
    original=' '.join(p['text'] for p in keep)
    require(original and all(k in names for k in selected) and len(set(selected))==len(selected),'unverified selection')
    sentences=[p['text'] for p in clauses(answer)]
    require(sentences and len(sentences)<=2 and not CODE.search(answer),'one explicit answer required')
    a=sentences[0]
    if slot=='name':
        require(len(selected)==1 and len(sentences)==1,'ambiguous name edit')
        m=re.fullmatch(r'(?:새\s*)?(?:이름|명칭)(?:은|는|을|를)?\s*'+LITERAL+r'(?:으)?로\s*(?:해줘|바꿔줘|정했어)'+PERIOD,a)
        require(m and not re.search(NEG,m[1]),'missing new name or unrequested change')
        expr=r'(?<=(?:이름|명칭))(?:만|을|를)?\s*(?='+VERB+')'
        op=re.search(expr,original)
        require(op,'no open name')
        updated,edit=substitute(original,expr,op[0]+m[1]+'로 ')
    elif slot=='direction':
        require(len(selected)==1 and len(sentences)==1,'ambiguous signed translation')
        m=re.fullmatch(ORIENT+r'\s*(?:옮겨줘|이동해줘|평행이동해줘|해줘)'+PERIOD,a)
        require(m and re.search(NUMBER,original),'direction only requires existing distance')
        updated,edit=substitute(original,r'월드\s*'+re.escape(m[1])+r'축을\s*따라',
                               m[0][:m[0].index('방향으로')+4])
    elif slot=='target':
        require(len(selected)>1 and len(sentences)==1,'ambiguous target edit')
        m=re.fullmatch(r'(.+?)의\s*'+NAME+r'\s*'+LITERAL+r'(?:으)?로\s*'+VERB+PERIOD,a)
        require(m,'missing target')
        targets=[uid for uid in selected if names[uid]==m[1]]
        require(len(targets)==1 and re.fullmatch(r'[\w가-힣 -]{1,54}',m[1]) and not re.search(DO,m[1]),
                'answer must uniquely identify an existing selected object')
        old=re.search(NAME+r'\s*'+LITERAL+r'(?:으)?로\s*'+VERB,original)
        require(old and old[1]==m[2],'target reply changed requested property')
        updated,edit=substitute(original,r'(?<=중\s)한\s+[가-힣]+(?=의\s*'+NAME+')',m[1])
        edit['selected']=targets[0]
    else:
        require(slot=='destination' and len(selected)==1,'no typed answer for decision')
        m=re.fullmatch(r'(?:선택한\s*(?:물체|대상|객체)(?:을|를)\s*)?('+ORIENT+r'\s*'+NUMBER+
                       r'\s*(?:옮겨줘|이동해줘|평행이동해줘))'+PERIOD,a)
        require(m and float(m[4])>0,'one signed world displacement with a unit required')
        updated,edit=substitute(original,r'다른\s*(?:곳|위치)(?:으)?로\s*(?:옮기고\s*싶어|옮겨줘|이동해줘)',m[1])
        if len(sentences)==2:
            extra=sentences[1]
            require(re.search(PROTECT,extra) and not re.search(DO+'|'+NUMBER,extra)
                    and re.fullmatch(r'(?:(?:다른|모든|나머지|회전|이름|명칭|속성|객체|정보|관계|형상|재질)'
                                     r'(?:과|와|은|는|도|을|를)?[ ,]+){1,16}(?:유지해|그대로 둬|보존해)'+PERIOD,extra),
                    'supplemental text can only preserve prior information')
            edit['additional_preservation']=extra
            updated+=' '+extra
    require(all(p['text'] in updated for p in keep if p['protected'] and edit['before'] not in p['text']),
            'lost preservation condition')
    require(not obligation(updated)['pending'],'unresolved after answer')
    return dict(decision=slot,resolved_request=updated,design_before=original,retained=keep,
                resolved_workflow=active,history=history,edit=edit,original_request=request,answer=answer)


def apply_reply(initial,source,prior,reply,names):
    check=bind(initial,source,prior,reply)
    details=update(source['request'],reply['text'],source['selected_ids'],names)
    parent=dict(check,prior=prior,question=initial['question'],answer=reply['text'],waiting=reply['waiting'],
                decision=details['decision'],original_request=source['request'],edits=details['edit'])
    return parent,details
