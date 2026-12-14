"""Reference expressions and geometry, authored for this diagnostic by Codex."""
from interface import lang,encode
R={
 'lean':[300], 'ratio':['h/2'], 'flush':['-R'], 'center':['-w/2'],
 'edge':['1000+w/2','L-1500'], 'mid':['(L-3000)/2','(L+3000)/2'],
 'total':['1200-h-t'], 'clear':['h/2'], 'radial':['R-R/4'], 'axial':['R-h/6'],
 'orbit':['L*cos(a)','L*sin(a)'], 'plane':['L','L*sin(a)/cos(a)']
}
def relation_text(case):
    return encode(dict(zip('de',R[case]))).decode()

G={
 'incline':[['p',['rect',[0,0,0],'@w',240]],['o',['extrude','@p',['@d',0,'@h']]]],
 'support':[['p',['circle',[0,0,0],[0,0,1],'@R']],['o',['extrude','@p',[0,0,400]]],
            ['a',['rect',['@d',-100,400],'@w',200]],['j',['extrude','@a',[0,0,60]]]],
 'wall':[
     ['half',['/','@w',2]],['lo',['-','@d','@half']],['hi',['+','@d','@half']],
     ['other',['-','@e',500]],['end',['+','@e',500]],
     ['left',['>','@lo',0]],['inside',['>','@other','@hi']],['right',['<','@end','@L']],
     ['p',['rect',[0,0,0],'@L',200]],['base',['extrude','@p',[0,0,3000]]],
     ['q',['rect',['@lo',-20,-20],'@w',240]],['a',['extrude','@q',[0,0,2120]]],
     ['r',['rect',['@other',-20,-20],1000,240]],['b',['extrude','@r',[0,0,2120]]],
     ['first',['cut','@base','@a']],['o',['cut','@first','@b']]],
 'stack':[['p',['rect',[0,0,0],520,360]],['o',['extrude','@p',[0,0,'@h']]],
          ['z',['+','@h','@d']],['q',['rect',[0,0,'@z'],520,360]],['j',['extrude','@q',[0,0,'@t']]]],
 'bore':[['fit',['>=','@h','@R']],['p',['circle',[0,0,0],[0,0,1],'@R']],
         ['outer',['extrude','@p',[0,0,'@h']]],['q',['circle',[0,0,-20],[0,0,1],'@d']],
         ['rise',['+','@h',40]],['tool',['extrude','@q',[0,0,'@rise']]],['o',['cut','@outer','@tool']]],
 'ray':[['p',['circle',['@d','@e',0],[0,0,1],80]],['o',['extrude','@p',[0,0,500]]]]
}

def geometry_text(pair):
    return lang.emit('F2',G[pair])
