"""Codex-authored controls. Used for calibration / scoring only."""
from pairs7 import FAMILY,TASKS,NEW,PAIR
from common7 import *
import standards as old
import targets

R={
 'margin':[200],'fraction':['(L-w-200)/3'],
 'quarter':['L/4'],'tangent':['150+r'],
 'overlap':['W/2'],'flank':['W-1.25*H'],
 'local':['L/2',100],'world':['300*cos(a)+100*sin(a)','100*cos(a)-300*sin(a)'],
 'inset':['W-H/2','600-H/2'],'scale':['W*0.75',400],
 'clearance':['2*r'],'pitch':['600-R-r']}
G={
 'aisle':[['free',['-','@L','@w']],['test',['>=','@free',500]],['a',['rect',[0,0,0],100,300]],
          ['o',['extrude','@a',[0,0,480]]],['offset',['-','@L',100]],['k',['translate','@o',['@offset',0,0]]],
          ['x',['+',100,'@d']],['b',['rect',['@x',0,0],'@w',300]],['j',['extrude','@b',[0,0,480]]]],
 'perforation':[['needed',['*',5,'@r']],['test',['>','@L','@needed']],
          ['a',['rect',[0,0,0],'@L',600]],['b',['extrude','@a',[0,0,80]]],
          ['c',['circle',['@d',300,-10],[0,0,1],'@r']],['tool',['extrude','@c',[0,0,100]]],
          ['o',['cut','@b','@tool']]],
 'rib':[['a',['rect',[0,0,0],'@W',500]],['b',['extrude','@a',[0,0,90]]],
        ['c',['rect',[0,0,0],'@d',500]],['u1',['extrude','@c',[0,0,'@H']]],['o',['union','@b','@u1']]],
 'basis':[['half',['/','@L',2]],['x',['-','@d','@half']],['y',['-','@e',50]],
          ['p',['rect',['@x','@y',0],'@L',100]],['b',['extrude','@p',[0,0,160]]],
          ['spin',['rotate','@b',[0,0,0],[0,0,1],'@a']],['o',['translate','@spin',[500,400,0]]]],
 'taper':[['m',['/','@W',-2]],['x',['/','@d',-2]],['y',['/','@e',-2]],
          ['a',['rect',['@m',-300,0],'@W',600]],['b',['rect',['@x','@y','@H'],'@d','@e']],
          ['o',['loft','@a','@b']]],
 'coupling':[['a',['circle',[125,-240,0],[0,0,1],'@R']],['o',['extrude','@a',[0,0,520]]],
             ['v',['+','@R','@r']],['c',['+','@v','@d']],['y',['-','@c',240]],
             ['b',['circle',[125,'@y',0],[0,0,1],'@r']],['j',['extrude','@b',[0,0,370]]]]}

def ref_r(case):
    return encode(dict(zip('de',R[case]))).decode() if case in R else old.relation_text(case)
def ref_g(group):
    return lang.emit('F2',G[group]) if group in G else old.geometry_text(group)

EDITS=dict(aisle=(1100,552,1467,705),perforation=(921,168,1319,211),
           rib=(693,437,968,273),basis=(747,41,526,-34),taper=(718,517,877,341),
           coupling=(283,163,151,91))

def allowed(case,p):
    if FAMILY[case]=='aisle': return p['L']-p['w']>=500
    if FAMILY[case]=='perforation': return p['L']>5*p['r']
    return targets.allowed(case,p) if case not in NEW else True

def boundaries(case):
    if FAMILY[case]=='aisle':
        yield 'near','start','w',700,[701,728]
        yield 'wide','x','w',600,[601,680]
    elif FAMILY[case]=='perforation':
        yield 'near','start','r',199,[200,216]
        yield 'wide','x','r',184,[185,203]
    elif case not in NEW:
        yield from targets.boundaries(case)

def sequence(case,p):
    if case not in NEW:
        return targets.sequence(case,p)
    a,b=p
    x,y,m,n=EDITS[FAMILY[case]]
    return [('start',None,{}),('x','start',{a:x}),('xy','x',{b:y}),('xy_y0','xy',{b:p[b]}),
        ('xy_back','xy_y0',{a:p[a]}),('y','start',{b:y}),('yx','y',{a:x}),('yx_x0','yx',{a:p[a]}),
        ('yx_back','yx_x0',{b:p[b]}),('extra_x','start',{a:m}),('extra','extra_x',{b:n})]+[
        (s,parent,{key:v}) for s,parent,key,v,_ in boundaries(case)]
