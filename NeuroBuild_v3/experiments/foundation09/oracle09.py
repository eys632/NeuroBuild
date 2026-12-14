"""Reference designs for calibration only. Never imported by the collector or observation script."""
from aids09 import FAMILY, PAIR, TASKS, DIMS
from compat09 import oracle8, encode, lang, interface
from contract09 import OLD, assemble

R = dict(slotmid=['W/2'], slotland=['W-200-w/2'], tiergap=['t+180'], tierair=['H/2'],
         padaxis=['W/4','D/2'], padcross=['2*D/5','5*W/16'], cornersquare=['B/2','B/2'],
         cornerlegs=['L/3','B-240'], sleevewall=['R-40'], sleevebore=['L/5'],
         wingtop=['H/2-t','3*H/4-t'], wingfloor=[240,400])


def box(origin,w,d,h):
    return ['extrude',dict(op='rect',origin=origin,width=w,depth=d),[0,0,h]]


def cylinder(y,r,l):
    return ['extrude',dict(op='circle',center=[-80,y,160],normal=[0,1,0],radius=r),[0,l,0]]


G = {
    'slot': [['space',['>=','W-w',300]],['plate',box([0,0,0],'@W',320,70)],
             ['tool',box(['d-w/2',80,-1],'@w',160,72)],['o',['cut','@plate','@tool']]],
    'tiers': [['space',['>','@H','3*t']],['o',box([0,0,0],440,290,'@t')],
              ['j',box([0,0,'@d'],440,290,'@t')]],
    'pad': [['base',box([0,0,0],'@W','@D',60)],['pad',box(['d-60','e-40',60],120,80,140)],
            ['o',['union','@base','@pad']]],
    'corner': [['board',box([0,0,0],'@L','@B',95)],
               ['tool',box(['L-d','B-e',-1],'d+1','e+1',97)],['o',['cut','@board','@tool']]],
    'sleeve': [['shell',cylinder(-100,'@R','@L')],['tool',cylinder(-101,'@d','L+2')],
               ['o',['cut','@shell','@tool']]],
    'wings': [['column',box([-60,0,0],120,180,'@H')],['left',box([-260,0,'@d'],200,180,'@t')],
              ['right',box([60,0,'@e'],320,180,'@t')],['part',['union','@column','@left']],
              ['o',['union','@part','@right']]],
}
EDITS = dict(slot=(740,237,818,414),tiers=(660,149,779,178),pad=(919,538,751,467),
             corner=(829,567,675,501),sleeve=(141,433,113,346),wings=(721,101,583,66))


def allowed(case,p):
    g = FAMILY[case]
    if g in OLD:
        return oracle8.allowed(case,p)
    if g == 'slot':
        return p['W'] >= p['w']+300
    if g == 'tiers':
        return p['H'] > 3*p['t']
    return True


def boundaries(case):
    g = FAMILY[case]
    if g in OLD:
        yield from oracle8.boundaries(case)
    elif g == 'slot':
        yield 'near','start','w',400,[401,490]
        yield 'wide','x','w',440,[441,507]
    elif g == 'tiers':
        yield 'near','start','t',199,[200,221]
        yield 'wide','x','t',219,[220,257]


def sequence(case,p):
    g = FAMILY[case]
    if g in OLD:
        return oracle8.sequence(case,p)
    a,b = p
    x,y,m,n = EDITS[g]
    return [('start',None,{}), ('x','start',{a:x}), ('xy','x',{b:y}), ('xy_y0','xy',{b:p[b]}),
            ('xy_back','xy_y0',{a:p[a]}), ('y','start',{b:y}), ('yx','y',{a:x}),
            ('yx_x0','yx',{a:p[a]}), ('yx_back','yx_x0',{b:p[b]}), ('extra_x','start',{a:m}),
            ('extra','extra_x',{b:n})] + [(s,parent,{k:v}) for s,parent,k,v,_ in boundaries(case)]


def reference(case):
    g = FAMILY[case]
    if g in OLD:
        r,shape = oracle8.ref_r(case), oracle8.ref_g(g)
    else:
        r = encode(dict(zip(DIMS[g],R[case],strict=True))).decode()
        shape = lang.emit('F2',G[g])
    answer = assemble('C', TASKS[case], dict(stage='ok',text=r), dict(stage='ok',text=shape), DIMS[g])
    assert answer['doc'], (case,answer['errors'])
    return answer


def check():
    assert len(PAIR)==12 and len(TASKS)==24
    result = {}
    for g,pair in PAIR.items():
        params = TASKS[pair[0]]['inputs']
        assert params==TASKS[pair[1]]['inputs']
        per_case = []
        for case in pair:
            answer = reference(case)
            rows = lang.parse('F2',answer['doc'])
            states,probes = {},[]
            for name,parent,delta in sequence(case,params):
                p = states[name] = dict(states[parent] if parent else params,**delta)
                assert allowed(case,p) and all(v['ok'] for v in lang.inspect_values(rows,p).values())
                probes.append(interface.calculate(answer['trees'],p))
            for near,parent,k,good,bad in boundaries(case):
                for v in bad:
                    p = dict(states[parent],**{k:v})
                    assert not allowed(case,p) and any(not f['ok'] for f in lang.inspect_values(rows,p).values())
            per_case.append(probes)
        assert per_case[0][0]==per_case[1][0] and per_case[0][1:3]!=per_case[1][1:3],g
        result[g] = per_case
    return result


if __name__ == '__main__':
    print('Static checks:',len(check()),'pairs')
