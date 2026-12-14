"""Scoring-only human controls. Never import this from prompt or CAD workers."""
from copy import deepcopy
from pathlib import Path
import sys


def prior(case):
    # Load the local, versioned human authoring library only for calibration.
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
    try:
        from experiments.foundation03.author import describe
    finally:
        sys.path.pop(0)
    doc, _ = describe(case)
    names = {ref[1:]:label for label,ref in doc['outputs'].items() if label!='u'}

    def rewrite(value):
        if isinstance(value,list):
            return [rewrite(item) for item in value]
        if isinstance(value,str) and value.startswith('@'):
            return '@'+names.get(value[1:],value[1:])
        return value

    out = []
    for name, command in doc['commands']:
        if name in ('protectedP','protected'):
            continue
        if command[0]=='loft':
            command = ['loft',*command[1]]
        out.append([names.get(name,name),rewrite(command)])
    for name, op, left, right in doc['limits']:
        out.append([name, [op, rewrite(left), rewrite(right)]])
    if case=='tube':
        out.append(['minimum',['>=','@a',70]])
    return out


def rows(case):
    """Return a fresh canonical sequence with only editable dimension references."""
    if case in ('edge','mid','tube','kit','frame','notch','loft'):
        return prior(case)
    center = [0,0,0]
    z = [0,0,1]
    if case=='pilot':
        return [
            ['radius',['/','@s',3]],
            ['disc',['circle',center,z,'@radius']],
            ['o',['extrude','@disc',[0,0,'@z']]],
        ]
    if case in ('flush','center'):
        return [
            ['base',['circle',center,z,'@R']],
            ['o',['extrude','@base',[0,0,400]]],
            ['left',['-',0,'@R'] if case=='flush' else ['/','@w',-2]],
            ['top',['rect',['@left',-100,400],'@w',200]],
            ['j',['extrude','@top',[0,0,60]]],
        ]
    if case=='tee':
        return [
            ['level',['-','@H',100]],
            ['start',['/','@W',-2]],
            ['web',['rect',[-90,0,0],180,300]],
            ['lower',['extrude','@web',[0,0,'@level']]],
            ['flange',['rect',['@start',0,'@level'],'@W',300]],
            ['upper',['extrude','@flange',[0,0,100]]],
            ['o',['union','@lower','@upper']],
        ]
    if case=='sleeve':
        return [
            ['inside',['-','@R',60]],
            ['minimum',['>=','@inside',195]],
            ['outer',['circle',center,z,'@R']],
            ['stock',['extrude','@outer',[0,0,'@h']]],
            ['inner',['circle',[0,0,90],z,'@inside']],
            ['tool',['extrude','@inner',[0,0,'@h']]],
            ['o',['cut','@stock','@tool']],
        ]
    if case=='steps':
        return [
            ['twice',['*','@h',2]],
            ['thrice',['*','@h',3]],
            ['far',['*','@w',2]],
            ['first',['rect',center,'@w',600]],
            ['second',['rect',['@w',0,0],'@w',600]],
            ['third',['rect',['@far',0,0],'@w',600]],
            ['o',['extrude','@first',[0,0,'@h']]],
            ['j',['extrude','@second',[0,0,'@twice']]],
            ['k',['extrude','@third',[0,0,'@thrice']]],
        ]
    raise KeyError(case)


def negative():
    fixed = rows('mid')
    dict(fixed)['left'][:] = ['+',1000,0]
    swap = rows('kit')
    dict(swap)['j'][1], dict(swap)['k'][1] = '@o','@fixed'
    film = rows('edge')
    dict(film)['cutterP'][3] = 219.75  # Y=-20 through 199.75, leaving 0.25 mm.
    missing = [row for row in rows('tube') if row[0]!='minimum']
    strict = deepcopy(rows('tube'))
    dict(strict)['minimum'][0] = '>'
    return {'fixed':('mid',fixed), 'swap':('kit',swap), 'film':('edge',film),
            'missing':('tube',missing), 'strict':('tube',strict)}
