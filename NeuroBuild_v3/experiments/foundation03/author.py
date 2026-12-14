"""Human-authored numeric and symbolic descriptions. Never copied to an edit worker."""
import copy
import operator
from pathlib import Path
import json

# Key order is the experiment's X, Y edit order. All lengths are mm.
CASES = {
    'edge': ('벽 ① · 양 끝 여백', '두 출입구의 바깥 모서리는 양 끝에서 각각 1 m 떨어진다.', {'L':(6000,8000),'w':(1000,1400)}),
    'mid': ('벽 ② · 중앙과 간격', '두 중심은 벽 중앙을 기준으로 서로 3 m 떨어진다.', {'L':(6000,8000),'w':(1000,1400)}),
    'tube': ('굽은 관', '경로와 단면이 바뀌어도 네 방향의 두께는 35 mm다.', {'R':(1200,1650),'a':(140,190)}),
    'kit': ('공유 부품과 예외', '첫째와 셋째는 같은 폭이다. 가운데만 폭 500 mm를 유지하고 높이는 모두 같다.', {'w':(500,660),'h':(700,950)}),
    'frame': ('회전한 좌표계', '긴 변은 로컬 X를 따른다. 기준점에서 로컬 Y 거리 100 mm를 유지한다.', {'angle':(30,110),'d':(800,1250)}),
    'notch': ('전이 · 모서리와 원공', '중간에 모서리 절삭을 넣어도 원공은 판 중앙에 남는다.', {'L':(2400,3200),'r':(120,190)}),
    'loft': ('전이 · 두 단면 연결', '위 정사각형은 아래 정사각형의 중심축을 따른다.', {'a':(400,560),'h':(1000,1500)}),
}
START = [0,0,0]
Z = [0,0,1]
OPS = {'+':operator.add, '-':operator.sub, '*':operator.mul, '/':operator.truediv}


def dims(name):
    return CASES['notch' if name=='plain' else name][2]


def initial(name):
    return {k:v[0] for k,v in dims(name).items()}


def describe(name):
    """Return the named, ordered form and the explicit numerical edit sites."""
    rows, limits = [], []
    outputs = {'o':'@result','u':'@protected'}
    def node(key,*values):
        rows.append([key,list(values)])
    def prism(key,xyz,w,t,h):
        node(key+'P','rect',xyz,w,t)
        node(key,'extrude','@'+key+'P',[0,0,h])
    if name in ('edge','mid'):
        if name=='edge':
            node('left','+',1000,0)
            node('right','-','@L',2000)
        else:
            node('axis','/','@L',2)
            node('half','/','@w',2)
            node('west','-','@axis',1500)
            node('left','-','@west','@half')
            node('right','+','@axis',1000)
        node('inside','+','@left','@w')
        node('end','+','@right',1000)
        limits = [['leftMargin','>','@left',0],['gap','>','@right','@inside'],
                  ['rightMargin','>','@L','@end']]
        prism('stock',START,'@L',200,3000)
        prism('cutter',['@left',-20,-10],'@w',240,2110)
        prism('second',['@right',-20,-10],1000,240,2110)
        node('stage','cut','@stock','@cutter')
        node('result','cut','@stage','@second')
        slots = {'L':['stockP',2],'w':['cutterP',2]}
    elif name=='tube':
        node('inner','-','@a',35)
        for label,r in [('first','@a'),('second','@inner')]:
            node(label+'P','circle',['@R',0,0],[0,1,0],r)
            node(label,'revolve','@'+label+'P',START,Z,90)
        node('result','cut','@first','@second')
        slots = {'R':['firstP',1,0],'a':['firstP',3]}
    elif name=='kit':
        prism('result',START,'@w',350,'@h')
        prism('fixed',START,500,350,'@h')
        node('middle','translate','@fixed',[1000,0,0])
        node('last','translate','@result',[2000,0,0])
        outputs.update(j='@middle',k='@last')
        slots = {'w':['resultP',2],'h':['result',2,2]}
    elif name=='frame':
        prism('body',START,480,220,400)
        node('offset','translate','@body',['@d',100,0])
        node('spin','rotate','@offset',START,Z,'@angle')
        node('result','translate','@spin',[1000,800,0])
        slots = {'angle':['spin',4],'d':['offset',2,0]}
    elif name in ('notch','plain'):
        prism('plate',START,'@L',800,120)
        node('center','/','@L',2)
        node('ring','circle',['@center',400,-10],Z,'@r')
        node('tool','extrude','@ring',[0,0,140])
        node('result','cut','@plate','@tool')
        slots = {'L':['plateP',2],'r':['ring',3]}
    elif name=='loft':
        node('slack','-',800,'@a')
        node('inset','/','@slack',2)
        node('low','rect',START,800,800)
        node('high','rect',['@inset','@inset','@h'],'@a','@a')
        node('result','loft',['@low','@high'])
        slots = {'a':['high',2],'h':['high',1,2]}
    else:
        raise KeyError(name)
    prism('protected',[-500,-450,0],200,150,300)
    doc = dict(kind='C',units=['mm','deg'],inputs=initial(name),commands=rows,
               limits=limits,outputs=outputs)
    return splice(doc,True) if name=='notch' else doc, slots


def splice(doc,insert):
    """Structural edit on a copy of the saved plan. Only the downstream stock link changes."""
    doc = copy.deepcopy(doc)
    graph = doc['kind']=='D'
    if graph:
        nodes = doc['graph']
    else:
        nodes = dict(doc['commands'])
    mid = {'slotP':['rect',[0,0,-10],250,180],
           'slot':['extrude','@slotP',[0,0,140]],'trim':['cut','@plate','@slot']}
    nodes['result'][1] = '@trim' if insert else '@plate'
    if insert:
        if graph:
            nodes.update(mid)
        else:
            pos = [key for key,_ in doc['commands']].index('plate')+1
            doc['commands'][pos:pos] = [[k,v] for k,v in mid.items()]
    elif graph:
        for key in mid:
            del nodes[key]
    else:
        doc['commands'] = [row for row in doc['commands'] if row[0] not in mid]
    return doc


def numeric(doc, slots):
    values = dict(doc['inputs'])
    def sub(x):
        if isinstance(x,list):
            return [sub(y) for y in x]
        return values.get(x[1:],x) if isinstance(x,str) and x.startswith('@') else x
    out = []
    for key,(op,*args) in doc['commands']:
        if op in OPS:
            values[key] = OPS[op](*sub(args))
        else:
            out.append([key,[op,*sub(args)]])
    return dict(kind='B',units=doc['units'],inputs=doc['inputs'],outputs=doc['outputs'],
                commands=out,slots=slots)


def graph(doc):
    out = copy.deepcopy(doc)
    out['kind'] = 'D'
    out['graph'] = dict(reversed(out.pop('commands')))
    return out


def build(name):
    c,slots = describe(name)
    a = dict(kind='A',units=c['units'],inputs=c['inputs'],outputs=list(c['outputs']))
    d = graph(c)
    assert equivalent(c,d)
    return dict(A=a,B=numeric(c,slots),C=c,D=d)


def equivalent(c,d):
    return {k:v for k,v in c.items() if k not in ('commands','kind')} == {
        k:v for k,v in d.items() if k not in ('graph','kind')} and dict(c['commands'])==d['graph']


if __name__=='__main__':
    import sys
    dest = Path(sys.argv[1])
    dest.mkdir()
    for name in [*CASES,'plain']:
        for arm,doc in build(name).items():
            (dest/(name+'-'+arm+'.json')).write_text(json.dumps(doc,separators=(',',':')),encoding='utf8')
