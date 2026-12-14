"""Measurement goals constructed independently of the expression compiler and fixtures."""
from interface import F5
from cases import NEW,FAMILY
import math
import checks

LABELS={
 'incline':['윗면의 X 이동량'], 'support':['상판 왼쪽 X'], 'wall':['왼쪽 중심','오른쪽 중심'],
 'stack':['두 부재 순거리'], 'bore':['내부 반경'], 'ray':['중심 X','중심 Y']}
def labels(group):
    return dict(zip('de',LABELS[group]))

def goals(case,p):
    x,y=p.values()
    if case=='lean': return dict(d=300)
    if case=='ratio': return dict(d=x*.5)
    if case=='flush': return dict(d=0-x)
    if case=='center': return dict(d=-.5*y)
    if case=='edge': return dict(d=(1000+(1000+y))*.5,e=((x-2000)+(x-1000))*.5)
    if case=='mid': return dict(d=x*.5-1500,e=x*.5+1500)
    if case=='total': return dict(d=(1200-y)-x)
    if case=='clear': return dict(d=1.5*x-x)
    if case=='radial': return dict(d=.75*x)
    if case=='axial': return dict(d=(6*x-y)/6)
    slope=math.tan(math.radians(y))
    at=x/math.hypot(1,slope) if case=='orbit' else x
    return dict(d=at,e=at*slope)

def allowed(case,p):
    if case in ('radial','axial'):
        return p['h']>=p['R']
    return checks.allowed(case,p)

def boundaries(case):
    if case in ('radial','axial'):
        yield 'near','start','h',400,[399,378]
        yield 'wide','x','h',491,[490,447]
    else:
        yield from checks.boundaries(case)

def sequence(case,p):
    if case not in NEW:
        return checks.sequence(case,p)
    x,y=p
    a,b,c,d={'stack':(681,197,439,257),'bore':(491,738,364,821),'ray':(857,39,711,-27)}[FAMILY[case]]
    rows=[('start',None,{}),('x','start',{x:a}),('xy','x',{y:b}),('xy_y0','xy',{y:p[y]}),
          ('xy_back','xy_y0',{x:p[x]}),('y','start',{y:b}),('yx','y',{x:a}),
          ('yx_x0','yx',{x:p[x]}),('yx_back','yx_x0',{y:p[y]}),('extra_x','start',{x:c}),('extra','extra_x',{y:d})]
    return rows+[(s,parent,{k:n}) for s,parent,k,n,_ in boundaries(case)]

def states(case,p):
    ps={}
    for step,parent,edit in sequence(case,p):
        ps[step]=dict(ps[parent] if parent else p,**edit)
        assert allowed(case,ps[step])
    return ps

def probes(case,p):
    z=goals(case,p)
    return [z]+[dict(z,**{k:v+delta}) for k,v in z.items() for delta in (-43,57)]
