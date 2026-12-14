"""Hand changes on public study 6 controls. Only the altered G is submitted for review."""
from common7 import *
import standards
from copy import deepcopy

def variants():
    def make(group):
        return deepcopy(standards.G[group])
    rect=['p',['rect',[0,0,0],'@w',240]]
    top=['a',['rect',['@d',0,'@h'],'@w',240]]
    origin=['p',['circle',[0,0,0],[0,0,1],80]]
    # Two valid alternatives, then six single geometric faults.
    yield 'loft','incline',[rect,top,['o',['loft','@p','@a']]]
    yield 'move','ray',[origin,['s',['extrude','@p',[0,0,500]]],
                        ['o',['translate','@s',['@d','@e',0]]]]
    yield 'fixed','incline',[rect,['o',['extrude','@p',[300,0,'@h']]]]
    yield 'axis','incline',[rect,['o',['extrude','@p',[0,'@d','@h']]]]
    yield 'cancel','incline',[rect,['shift',['-','@d','@d']],['o',['extrude','@p',['@shift',0,'@h']]]]
    a=make('stack')
    a[2]=['z',['+','@h',120]]
    a.append(['guard',['>','@d',0]])
    yield 'comparison','stack',a
    a=make('stack')
    a[3][1][1][2]='@h'
    a.append(['moved',['translate','@j',[0,0,'@d']]])
    yield 'tail','stack',a
    a=make('wall')
    next(expr for key,expr in a if key=='q')[3]=155
    yield 'blocked','wall',a

def fixtures():
    return {k:(g,dict(stage='ok',text=lang.emit('F2',rows),seconds=0)) for k,g,rows in variants()}

def checks():
    a=deepcopy(standards.G['bore'])
    a[0][1][0]='>'
    b=deepcopy(standards.G['incline'])
    b[1][1][1]='@gone'
    c=deepcopy(standards.G['ray'])
    c[-1][1][1]='@d'
    return [('strict','bore',lang.emit('F2',a)),('unknown','incline',lang.emit('F2',b)),
            ('wrongtype','ray',lang.emit('F2',c)),('json','wall',standards.geometry_text('wall')[:-1])]
