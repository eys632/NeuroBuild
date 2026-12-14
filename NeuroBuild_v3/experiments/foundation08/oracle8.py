"""Calibration controls and edit schedule. The separate BREP reader does not import these."""
from pairs8 import FAMILY, TASKS, NEW, PAIR
from base8 import encode, lang, oracle7

R = {
    'fixedtop': [730], 'fixbase': ['230+H'],
    'elevation': [200], 'balance': ['H/2-r'],
    'freegap': ['(L-w-100)/3+w/2', 'L-50-(L-w-100)/3'],
    'facemid': ['L/3', 'L-350'],
    'hollow': ['L/2'], 'skin': ['2*H+100'],
    'crown': [400], 'rim': ['2*(R-H/5)'],
    'plumb': [100, -50], 'slant': ['W/4', '-H/12'],
}
G = {
    'level': [['under', ['-', '@d', '@H']],
              ['a', ['circle', [120,30,'@under'], [0,0,1], '@r']],
              ['o', ['extrude', '@a', [0,0,'@H']]]],
    'crossbar': [['minimum', ['*', 4, '@r']], ['test', ['>', '@H', '@minimum']],
                 ['z', ['+', '@d', '@r']],
                 ['a', ['circle', [-100,0,'@z'], [1,0,0], '@r']],
                 ['o', ['extrude', '@a', [800,0,0]]]],
    'pairgap': [['half', ['/', '@w', 2]], ['x1', ['-', '@d', '@half']],
                ['x2', ['-', '@e', 50]],
                ['a', ['rect', ['@x1',0,0], '@w', 90]],
                ['b', ['rect', ['@x2',0,0], 100, 90]],
                ['o', ['extrude', '@a', [0,0,350]]],
                ['j', ['extrude', '@b', [0,0,350]]]],
    'recess': [['required', ['/', '@L', 8]], ['test', ['>=', '@H', '@required']],
               ['a', ['rect', [0,0,0], '@L', 500]],
               ['box', ['extrude', '@a', [0,0,'@H']]],
               ['x', ['-', '@d', 100]], ['z', ['-', '@H', 60]],
               ['b', ['rect', ['@x',120,'@z'], 200, 260]],
               ['tool', ['extrude', '@b', [0,0,70]]],
               ['o', ['cut', '@box', '@tool']]],
    'capring': [['a', ['circle', [0,0,0], [0,0,1], '@R']],
                ['foot', ['extrude', '@a', [0,0,100]]],
                ['offset', ['/', '@d', -2]],
                ['b', ['rect', ['@offset','@offset',100], '@d', '@d']],
                ['height', ['-', '@H', 100]],
                ['top', ['extrude', '@b', [0,0,'@height']]],
                ['o', ['union', '@foot', '@top']]],
    'shear': [['a', ['rect', [0,0,0], '@W', 220]],
              ['o', ['extrude', '@a', ['@d','@e','@H']]]],
}
EDITS = dict(level=(152,419,87,632), crossbar=(520,122,776,167),
             pairgap=(1451,241,1084,152), recess=(1120,172,933,219),
             capring=(311,627,294,548), shear=(517,714,283,881))


def ref_r(case):
    return encode(dict(zip('de', R[case]))).decode() if case in R else oracle7.ref_r(case)


def ref_g(group):
    return lang.emit('F2', G[group]) if group in G else oracle7.ref_g(group)


def allowed(case, p):
    if case not in NEW:
        return oracle7.allowed(case, p)
    if FAMILY[case] == 'crossbar':
        return p['H'] > 4*p['r']
    if FAMILY[case] == 'recess':
        return p['H']*8 >= p['L']
    return True


def boundaries(case):
    if case not in NEW:
        yield from oracle7.boundaries(case)
    elif FAMILY[case] == 'crossbar':
        yield 'near', 'start', 'r', 149, [150,172]
        yield 'wide', 'x', 'r', 129, [130,159]
    elif FAMILY[case] == 'recess':
        yield 'near', 'start', 'H', 125, [124,104]
        yield 'wide', 'x', 'H', 140, [139,116]


def sequence(case, p):
    if case not in NEW:
        return oracle7.sequence(case, p)
    a, b = p
    x, y, m, n = EDITS[FAMILY[case]]
    return [('start',None,{}), ('x','start',{a:x}), ('xy','x',{b:y}), ('xy_y0','xy',{b:p[b]}),
            ('xy_back','xy_y0',{a:p[a]}), ('y','start',{b:y}), ('yx','y',{a:x}),
            ('yx_x0','yx',{a:p[a]}), ('yx_back','yx_x0',{b:p[b]}), ('extra_x','start',{a:m}),
            ('extra','extra_x',{b:n})] + [(s,parent,{k:v}) for s,parent,k,v,_ in boundaries(case)]


def check():
    """Non-CAD checks on controls, edit graph, varied probes and guard boundaries."""
    from base8 import trials, calculate, compose, geometry, relation
    from pairs8 import DIMS, SENSORS
    assert len(PAIR)==18 and len(NEW)==12
    for group in G:
        dims = DIMS[group]
        runs = []
        for case in PAIR[group]:
            task = TASKS[case]
            src = task['inputs']
            r = relation(ref_r(case),task,dims)
            g = geometry(ref_g(group),task,dims)
            doc, _ = compose(task,r,g)
            compiled = lang.bind(lang.parse('F2',doc),src,task['outputs'])
            states = {}
            for step, parent, delta in sequence(case,src):
                p = dict(states[parent] if parent else src, **delta)
                states[step] = p
                assert allowed(case,p)
                assert all(x['ok'] for x in lang.inspect_values(compiled,p).values())
            for _, parent, key, _, bad in boundaries(case):
                for v in bad:
                    p = dict(states[parent],**{key:v})
                    assert not allowed(case,p)
                    assert any(not x['ok'] for x in lang.inspect_values(compiled,p).values())
            for probe in trials.points(dims,SENSORS[group]):
                assert all(x['ok'] for x in lang.inspect_values(g,dict(src,**probe)).values())
            runs.append([calculate(r,p) for p in states.values()])
        assert runs[0][0] == runs[1][0] and runs[0] != runs[1], group


if __name__ == '__main__':
    check()
