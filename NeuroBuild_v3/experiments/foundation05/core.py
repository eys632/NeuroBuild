"""Study 5 data protocol. Reuse the pinned study 4 parser and local client."""
from pathlib import Path
import json
import sys
import re

HERE=Path(__file__).resolve().parent
ROOT=HERE.parents[1]
OLD=HERE.parent/'foundation04'
LAB=ROOT/'runtime/foundations/05'
sys.path[:0]=[str(OLD),str(ROOT)]
import language as lang
import spec
import wire
from wire import digest,encode,save,read
wire.URL='http://127.0.0.1:11505/api/'
FMT='F2'
FINISH={'finish':True}
BUDGET=2048
MAX_COMMANDS=64
MAX_CALLS=65
SECONDS=180
TYPE={'w':'단면','s':'입체','n':'수치','b':'비교'}
FORMAT=spec.FORMAT[FMT]
STEP="""설계 문서를 여러 번에 나눠 작성한다. 이번 응답은 배열 없이 JSON 객체 딱 하나다. 다음 명령 하나만 써라. 이미 채택된 명령은 유지되고 다시 쓸 수 없다. 아직 입체를 출력하지 않은 중간 단계도 가능하다. 필요한 계산, 요청한 비교, 출력 입체가 모두 작성되었으면 명령 대신 {"finish":true} 하나로 종료한다. 설명·코드 블록 없이 답한다. 이름 표의 수치, 단면, 입체는 해당 역할에만 참조할 수 있다. 비교 결과는 참조할 수 없다."""


def string(v):
    return encode(v).decode()


def table(t,commands):
    names={k:'n' for k in t['inputs']}
    for command in commands:
        names[command['id']]=lang.SPECS[command['op']][0]
    return names


def state(t,commands):
    names=table(t,commands)
    refs={k:TYPE[v] for k,v in names.items()}
    missing=[k for k in t['outputs'] if names.get(k)!='s']
    return dict(refs=refs,missing=missing)


def messages(t,commands):
    desc=spec.prompt(FMT,t)[1]['content']
    info=state(t,commands)
    prompt=spec.public(FMT).replace('한 번만 작성한다.','순서대로 작성한다.').replace(
        '문서는 JSON 배열 하나다. 각 원소는','완성 문서는 JSON 배열이고 명령 한 개는')
    return [dict(role='system',content=prompt+'\n'+STEP),
            dict(role='user',content=desc+'\n채택된 명령 '+string(commands)+
                 '\n현재 이름과 자료형 '+string(info['refs'])+
                 '\n아직 없는 출력 '+string(info['missing'])+'\n먼저 채택 목록에서 요청한 입체와 필수 비교가 모두 마련됐는지 확인해라. 모두 있으면 지금 {"finish":true}만 출력해라. 부족할 때만 새로운 연산 한 개를 써라. 같은 의미의 계산이나 비교를 이름만 바꿔 반복하지 마라. 입력 범위는 제약으로 추가하지 마라. 인수에 명령을 넣지 말고 앞서 채택된 이름은 @ 참조로만 써라.')]


def options(t,commands):
    names=table(t,commands)
    refs={kind:['@'+k for k,v in names.items() if v==kind] for kind in 'nws'}
    ops={op:roles.split() for op,(_,roles,kinds) in lang.SPECS.items()
         if all(refs[k] for k in kinds if k in 'ws')}
    return dict(refs=refs,ops=ops)


def fresh_pattern(taken):
    """Prefix trie of the complement of a finite set, over the 32-character ID language."""
    alpha='ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz'
    full=alpha+'0123456789_'
    def branch(words,depth):
        end=depth>0 and '' not in words
        if depth==32:
            return '' if end else None
        leads=sorted(set(w[0] for w in words if w))
        choices=[]
        alphabet=full if depth else alpha
        rest=''.join(c for c in alphabet if c not in leads)
        if rest:
            choices.append('['+rest+']'+('[a-zA-Z0-9_]{0,'+str(31-depth)+'}' if depth<31 else ''))
        for c in leads:
            tail=branch([w[1:] for w in words if w.startswith(c)],depth+1)
            if tail is not None:
                choices.append(c+tail)
        if not choices:
            return '' if end else None
        return '('+'|'.join(choices)+')'+('?' if end else '')
    return '^'+branch(sorted(taken),0)+'$'


def constraint(t,commands):
    """Dynamic references. Prefix exclusions and reference enums. Numeric sizes are post-checked."""
    avail=options(t,commands)
    refs=avail['refs']
    scalar={'anyOf':[{'type':'number'},{'enum':refs['n']}]}
    used=set(table(t,commands))|{'u'}
    definitions={'fresh':dict(type='string',pattern=fresh_pattern(used)),
                 'middle':dict(type='string',pattern=fresh_pattern(used|set(t['outputs'])))}
    rules={'n':scalar,'v':dict(type='array',items=scalar,minItems=3,maxItems=3)}
    for k in 'ws':
        if refs[k]:
            rules[k]={'enum':refs[k]}
    branches=[dict(type='object',properties={'finish':{'const':True}},required=['finish'],additionalProperties=False)]
    for op,fields in avail['ops'].items():
        props={'id':{'$ref':'#/definitions/'+('fresh' if lang.SPECS[op][0]=='s' else 'middle')},
               'op':{'const':op}}
        for key,kind in zip(fields,lang.SPECS[op][2],strict=True):
            props[key]=rules[kind]
        branches.append(dict(type='object',properties=props,required=list(props),additionalProperties=False))
    return dict(anyOf=branches,definitions=definitions)


def unwrap(raw):
    lang.require(isinstance(raw,str) and len(raw.encode())<=24576,'response limit')
    text=raw.strip()
    fence=re.fullmatch(r'```[a-zA-Z0-9_-]*[ \t]*\r?\n([\s\S]*?)\r?\n```',text)
    if fence:
        text=fence[1].strip()
    try:
        return json.loads(text,object_pairs_hook=lang.unique)
    except lang.Problem:
        raise
    except (RecursionError,ValueError,OverflowError) as exc:
        raise lang.Problem('syntax',str(exc)[:120]) from None


def parse_step(t,commands,raw):
    obj=unwrap(raw)
    lang.require(type(obj) is dict,'one object only')
    if set(obj)=={'finish'} and obj['finish'] is True:
        return None
    lang.require(len(commands)<MAX_COMMANDS,'command limit','budget')
    try:
        rows=lang.parse(FMT,string([*commands,obj]))
    except (ValueError,TypeError,RecursionError) as exc:
        raise lang.Problem('syntax',str(exc)[:150]) from None
    lang.bind(rows,t['inputs'],[])
    if obj['id'] in t['outputs']:
        lang.require(lang.SPECS[obj['op']][0]=='s','output solid required '+obj['id'],'types')
    return obj


def packet(group,t,commands,seed,remaining):
    if group=='A':
        return wire.payload(spec.prompt(FMT,t),seed)
    body=wire.payload(messages(t,commands),seed+len(commands))
    body['options']['num_predict']=remaining
    if group=='C':
        body['format']=constraint(t,commands)
    return body
