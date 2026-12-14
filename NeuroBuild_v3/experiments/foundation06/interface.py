"""Frozen interchange. R is data, G and direct use the original F2 grammar."""
import sys
import re
import json
import math
from pathlib import Path

HERE=Path(__file__).resolve().parent
ROOT=HERE.parents[1]
LAB=ROOT/'runtime/foundations/06'
F5=HERE.parent/'foundation05'
F4=HERE.parent/'foundation04'
sys.path.insert(0,str(F5))
from core import lang,spec,read,save,encode,digest
from language import Problem,require

def sha(path):
    return digest(path.read_bytes())

R_PROMPT="""편집 가능한 설계의 치수 관계만 식으로 작성한다. 바뀔 수 있는 원래 입력은 이름 그대로 쓰고 고정량은 숫자를 쓴다. 길이는 mm, 각도는 도다.
요청한 각 중간 치수 이름을 키로, 그 값을 계산하는 식을 문자열 또는 수로 하는 JSON 객체 하나만 출력해라. 식은 공개 입력 이름, 십진수, + - * /, 괄호, sin 또는 cos만 사용한다. 함수의 인수는 도 단위다. 대입·단위·설명·다른 출력 참조 금지. 기호 곱셈은 *로 쓴다. 각 식은 200자, 16연산 이내다.
독립적인 표기 예시. 입력 t의 세 배를 q로 답하면 {"q":"t*3"}이다. 예시의 이름이나 값을 복사하지 마라."""
G_NOTE="""추가로 제공한 중간 치수는 이미 정의된 서로 독립적인 수치 입력이다. 원래 입력에서 계산하거나 초기값을 가정하지 말고 주어진 이름을 같은 방식으로 @ 참조해라. 중간 치수의 정의를 그대로 형상에 반영한다."""

def messages(mode,t,dims,common):
    if mode=='D':
        return spec.prompt('F2',t)
    context='\n'.join(k+' = '+definition for k,definition in dims.items())
    if mode=='R':
        return [dict(role='system',content=R_PROMPT),dict(role='user',content=t['request']+
            '\n공개 입력과 현재 값 '+encode(t['inputs']).decode()+'\n구할 중간 치수\n'+context)]
    assert mode=='G'
    packet=spec.prompt('F2',dict(t,request=common))
    packet[0]['content']+='\n'+G_NOTE
    packet[1]['content']+='\n독립적인 추가 입력\n'+context
    return packet

def parse_expr(src,inputs):
    if type(src) in (int,float):
        src=str(src)
    require(type(src) is str and 0<len(src)<=200,'expression length/type')
    decimal=r'(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)(?:[eE][+-]?[0-9]+)?'
    lex=re.compile('(?:'+lang.ID+'|'+decimal+r'|[()+*/-])')
    compact=src.strip()
    toks=lex.findall(compact)
    require(0<len(toks)<=75 and ''.join(toks)==re.sub(r'\s','',compact),'unexpected symbol')
    pos=0
    count=0
    def take(w):
        nonlocal pos
        if pos<len(toks) and toks[pos]==w:
            pos+=1
            return True
        return False
    def node(op,*terms):
        nonlocal count
        count+=1
        require(count<=16,'expression operation limit')
        return (op,*terms)
    def primary(depth):
        nonlocal pos
        require(depth<=16 and pos<len(toks),'incomplete or deep')
        if take('-'):
            return node('-',0,primary(depth+1))
        if take('+'):
            return primary(depth+1)
        if take('('):
            x=add(depth+1)
            require(take(')'),'parenthesis')
            return x
        name=toks[pos]
        pos+=1
        if name in ('sin','cos') and take('('):
            x=add(depth+1)
            require(take(')'),'function')
            return node(name,x)
        if name in inputs:
            return '@'+name
        require(re.fullmatch(decimal,name),'invalid input '+name,'types')
        v=int(name) if name.isdigit() else float(name)
        require(abs(v)<=1e6 and math.isfinite(v),'range','range')
        return v
    def mul(depth):
        v=primary(depth)
        while pos<len(toks) and toks[pos] in ('*','/'):
            op=toks[pos]
            take(op)
            v=node(op,v,primary(depth))
        return v
    def add(depth):
        v=mul(depth)
        while pos<len(toks) and toks[pos] in ('+','-'):
            op=toks[pos]
            take(op)
            v=node(op,v,mul(depth))
        return v
    root=add(0)
    require(pos==len(toks),'trailing token')
    return root

def relation(text,t,dims):
    require(isinstance(text,str) and len(text)<=4096,'R object size')
    try:
        o=json.loads(text,object_pairs_hook=lang.unique)
    except (ValueError,OverflowError,RecursionError):
        raise Problem('syntax','R object') from None
    require(type(o) is dict and o.keys()==dims.keys(),'R keys')
    return {k:parse_expr(o[k],t['inputs']) for k in dims}

def calculate(trees,p):
    def walk(a):
        if type(a) is str:
            return p[a[1:]]
        if type(a) is not tuple:
            return a
        k,*values=a
        x=walk(values[0])
        if k in ('sin','cos'):
            y=(math.sin if k=='sin' else math.cos)(math.radians(x))
        else:
            z=walk(values[1])
            y=x+z if k=='+' else x-z if k=='-' else x*z if k=='*' else x/z
        if not math.isfinite(y) or abs(y)>1e6:
            raise ArithmeticError('magnitude')
        return y
    return {k:walk(v) for k,v in trees.items()}

def geometry(text,t,dims):
    rows=lang.parse('F2',text)
    return lang.bind(rows,{**t['inputs'],**dims},t['outputs'])

def compose(t,trees,rows):
    reserved={*t['inputs'],*trees,*(name for name,expr in rows)}
    prefix=[]
    def materialize(v):
        if type(v) is not tuple:
            return v
        op,*args=v
        args=[materialize(x) for x in args]
        i=len(prefix)
        while 'tmpR'+str(i) in reserved:
            i+=1
        name='tmpR'+str(i)
        reserved.add(name)
        prefix.append([name,[op,*args]])
        return '@'+name
    aliases={('@'+k):materialize(v) for k,v in trees.items()}
    def linked(x):
        if type(x) is list:
            return [linked(v) for v in x]
        return aliases.get(x,x)
    full=prefix+[[name,[op,*linked(args)]] for name,(op,*args) in rows]
    text=lang.emit('F2',full)
    assert lang.bind(lang.parse('F2',text),t['inputs'],t['outputs'])==full
    return text,aliases
