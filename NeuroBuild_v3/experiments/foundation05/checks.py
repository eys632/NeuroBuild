"""Non-public assessment states. Original schedules are called unchanged."""
import core
import criteria as prior
from designs import NEW
EDITS={
 'lean':(947,537,(1114,613)), 'ratio':(947,537,(1114,613)),
 'ring':(513,237,(447,163)), 'pair':(1563,2171,(1933,1391)),
 'turn':(1169,123,(773,72)), 'boss':(253,571,(183,367))
}


def boundaries(case):
    if case=='ring':
        # R=400, r=180 at creation. Cross the cut-off at changed R, not at a fixed radius.
        yield 'near','small','r',251,[252,269]
        yield 'wide','other','r',267,[268,276]
    else:
        yield from prior.boundaries(case)


def allowed(case,p):
    if case=='ring':
        return p['R']-p['r']>=75
    return prior.allowed(case,p)


def sequence(case,initial):
    if case not in NEW:
        return prior.sequence(case,initial)
    x,y=initial
    vx,vy,(hx,hy)=EDITS[case]
    plan=[('start',None,{}),('x','start',{x:vx}),('xy','x',{y:vy}),
          ('xy_y0','xy',{y:initial[y]}),('xy_back','xy_y0',{x:initial[x]}),
          ('y','start',{y:vy}),('yx','y',{x:vx}),('yx_x0','yx',{x:initial[x]}),
          ('yx_back','yx_x0',{y:initial[y]}),('extra_x','start',{x:hx}),('extra','extra_x',{y:hy})]
    if case=='ring':
        plan.extend([('small','start',{'R':326}),('other','start',{'R':342})])
        plan.extend((name,parent,{k:near}) for name,parent,k,near,_ in boundaries(case))
    return plan
