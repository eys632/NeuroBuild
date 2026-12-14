"""Closed, non-executable data language. No evaluator or interpreter of model text."""
import json
import math
import operator
import re

# operation, output type, named roles and types (n scalar, v vector, w wire, s solid, b guard)
MATH = {'+':operator.add,'-':operator.sub,'*':operator.mul,'/':operator.truediv}
GUARD = {'>':operator.gt,'>=':operator.ge,'<':operator.lt,'<=':operator.le}
SPECS = {
    **{k:('n','left right','nn') for k in MATH},
    **{k:('b','left right','nn') for k in GUARD},
    'sin':('n','angle','n'), 'cos':('n','angle','n'),
    'rect':('w','origin width depth','vnn'),
    'circle':('w','center normal radius','vvn'),
    'extrude':('s','profile vector','wv'),
    'revolve':('s','profile center axis angle','wvvn'),
    'loft':('s','bottom top','ww'),
    'cut':('s','base tool','ss'),
    'union':('s','left right','ss'),
    'intersect':('s','left right','ss'),
    'translate':('s','shape vector','sv'),
    'rotate':('s','shape center axis angle','svvn'),
}
ID=r'[a-zA-Z][a-zA-Z0-9_]{0,31}'
NUM=r'-?(?:0|[1-9][0-9]*)(?:\.[0-9]+)?(?:[eE][+-]?[0-9]+)?'
FORMATS=('F1','F2','F3')


class Problem(ValueError):
    def __init__(self,stage,reason):
        self.stage=stage
        super().__init__(reason)


def require(ok,reason,stage='syntax'):
    if not ok:
        raise Problem(stage,reason)


def unique(items):
    result={}
    for key,value in items:
        require(key not in result,'duplicate key '+key)
        result[key]=value
    return result


def one_line(line):
    """Recursive descent restricted to a single infix expression or a single call."""
    m=re.fullmatch(r'\s*('+ID+r')\s*=\s*(.+?)\s*',line)
    require(m,'assignment required')
    name,expr=m.groups()
    pos=0

    def take(pattern):
        nonlocal pos
        hit=re.match(r'\s*('+pattern+r')',expr[pos:])
        if hit:
            pos+=hit.end()
            return hit[1]

    def value(vector=True):
        key=take(ID)
        if key:
            return '@'+key
        num=take(NUM)
        if num:
            return json.loads(num)
        if vector and take(r'\['):
            items=[value(False)]
            while take(','):
                require(len(items)<3,'vector length')
                items.append(value(False))
            require(take(r'\]'),'vector bracket')
            return items
        raise Problem('syntax','expected literal or name near '+expr[pos:pos+30])

    fn=take(ID)
    if fn and take(r'\('):
        op=fn
        args=[value()]
        while take(','):
            require(len(args)<6,'argument count')
            args.append(value())
        require(take(r'\)'),'call bracket or nested operation')
    else:
        pos=0
        left=value()
        op=take(r'>=|<=|>|<|\+|-|\*|/')
        require(op,'operator required')
        args=[left,value()]
    require(not expr[pos:].strip(),'trailing or nested expression')
    return [name,[op,*args]]


def parse(fmt,text):
    require(isinstance(text,str) and len(text.encode('utf8'))<=24576,'response limit')
    text=text.strip()
    fenced=re.fullmatch(r'```[a-zA-Z0-9_-]*[ \t]*\r?\n([\s\S]*?)\r?\n```',text)
    if fenced:
        text=fenced[1].strip()
    require(fmt in FORMATS and text,'empty submission')
    try:
        if fmt=='F3':
            source=[one_line(x) for x in text.splitlines() if x.strip()]
        else:
            source=json.loads(text,object_pairs_hook=unique)
        require(type(source) is list and 1<=len(source)<=64,'expected 1..64 commands')
        rows=[]
        for row in source:
            if fmt=='F2':
                require(type(row) is dict and set(row)>={'id','op'},'object fields id,op')
                name,op=row['id'],row['op']
                require(type(op) is str and op in SPECS,'unknown operation '+str(op)[:50])
                fields=SPECS[op][1].split()
                require(set(row)=={'id','op',*fields},'argument fields '+op+' expected '+str(fields))
                args=[row[k] for k in fields]
            else:
                require(type(row) is list and len(row)==2 and type(row[1]) is list and row[1],'command array')
                name,(op,*args)=row
                require(type(op) is str and op in SPECS,'unknown operation '+str(op)[:50])
            require(type(name) is str and re.fullmatch(ID,name),'identifier')
            require(len(args)==len(SPECS[op][2]),'arity '+op)
            rows.append([name,[op,*args]])
        return rows
    except Problem:
        raise
    except (ValueError,TypeError,RecursionError,OverflowError) as exc:
        raise Problem('syntax',str(exc)[:120]) from None


def emit(fmt,rows):
    def inline(x):
        if type(x) is list:
            return '['+', '.join(inline(y) for y in x)+']'
        return x[1:] if type(x) is str else json.dumps(x)
    lines=[]
    for name,(op,*args) in rows:
        if fmt=='F3':
            a=list(map(inline,args))
            expr=f'{a[0]} {op} {a[1]}' if op in MATH or op in GUARD else op+'('+', '.join(a)+')'
            lines.append(name+' = '+expr)
        else:
            obj=[name,[op,*args]] if fmt=='F1' else dict(id=name,op=op,**dict(zip(SPECS[op][1].split(),args,strict=True)))
            lines.append(json.dumps(obj,separators=(',',':'),allow_nan=False))
    return '\n'.join(lines) if fmt=='F3' else '[\n'+',\n'.join(lines)+'\n]'


def bind(rows,inputs,outputs,sort=False):
    """All static errors other than order take precedence over a pure forward reference."""
    names={k:'n' for k in inputs}
    deps={}
    for key,(op,*args) in rows:
        require(key not in names and key!='u','duplicate or reserved '+key,'types')
        names[key]=SPECS[op][0]
    for key in outputs:
        require(names.get(key)=='s','output solid required '+key,'types')

    def check(x,t):
        if t=='v':
            require(type(x) is list and len(x)==3,'expected vector','types')
            for comp in x:
                check(comp,'n')
        elif type(x) is str:
            require(x.startswith('@') and x[1:] in names,'unresolved '+x[:50],'types')
            require(names[x[1:]]==t,'type mismatch '+x,'types')
            deps[key].add(x[1:])
        else:
            require(t=='n' and type(x) in (int,float) and abs(x)<=1000000 and math.isfinite(x),
                    'scalar/type/size','types')

    for key,(op,*args) in rows:
        deps[key]=set()
        for x,t in zip(args,SPECS[op][2],strict=True):
            check(x,t)
    pending=rows[:]
    ready=set(inputs)
    ordered=[]
    while pending:
        pos=next((i for i,(key,_) in enumerate(pending) if deps[key]<=ready),None)
        require(pos is not None,'cycle','types')
        node=pending.pop(pos)
        ready.add(node[0])
        ordered.append(node)
    if ordered!=rows and not sort:
        raise Problem('order','forward reference')
    return ordered


def inspect_values(rows,inputs):
    """Check numeric validity, bounded work and explicit predicates before any CAD call."""
    values=dict(inputs)
    links={}
    def number(x):
        require(type(x) in (int,float) and abs(x)<=1000000 and math.isfinite(x),'finite bounded number','range')
        return x
    def resolve(x):
        if type(x) is list:
            return [resolve(y) for y in x]
        if type(x) is str:
            return values.get(x[1:],x)
        return number(x)
    flags={}
    cost=0
    geometry=[]
    for key,(op,*args) in rows:
        a=resolve(args)
        if op in MATH:
            require(op!='/' or a[1]!=0,'division by zero','range')
            values[key]=number(MATH[op](*a))
        elif op in ('sin','cos'):
            values[key]=number((math.sin if op=='sin' else math.cos)(math.radians(a[0])))
        elif op in GUARD:
            flags[key]=dict(op=op,left=a[0],right=a[1],ok=GUARD[op](*a))
        else:
            for x,t in zip(a,SPECS[op][2]):
                if t in ('v','n'):
                    parts=x if t=='v' else [x]
                    require(all(abs(n)<=50000 for n in parts),'coordinate bounds','range')
            paths=[links[x[1:]] for x,t in zip(a,SPECS[op][2]) if t in 'ws']
            links[key]=1+sum(paths)
            cost+=links[key]
            require(cost<=420 and links[key]<=100 and len(geometry)<38,'expanded operation budget','range')
            if op in ('circle','rotate','revolve','extrude'):
                i=2 if op in ('rotate','revolve') else 1
                require(math.hypot(*a[i])>=1e-4,'null vector','range')
            if op in ('rect','circle'):
                require(min(a[1:] if op=='rect' else a[2:])>=.01,'section size','range')
            if op=='revolve':
                require(.001<=abs(a[3])<=360,'revolution','range')
            geometry.append([key,[op,*args]])
    return flags
