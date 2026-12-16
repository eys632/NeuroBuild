"""Physical boundary oracle. Scene labels, hand distances and edit table only."""
import re

from scenes13 import SCENES
from hand13 import HAND

# The a/b labels describe the surfaces in the two quotations, not a required solution.
SURFACES = (
    ('U', ('joint','min',180), ('min','min',560)),
    ('V', ('max','joint',-420), ('max','max',-160)),
    ('U', ('joint','joint',240), ('center','center',590)),
    ('K', ('center','center',-340), ('center','min',-660)),
    ('U', ('joint','max',-140), ('max','max',-1080)),
    ('V', ('min','joint',650), ('min','min',410)),
    ('V', ('joint','joint',-160), ('min','min',-230)),
    ('K', ('max','min',130), ('max','center',360)),
    ('U', ('joint','center',260), ('min','center',1380)),
    ('V', ('floor','joint',1260), ('floor','max',1930)),
    ('U', ('joint','joint',-210), ('max','max',-880)),
    ('K', ('center','max',-280), ('center','center',-620)),
)
CHANGE = dict(S=53,L=-76,U=34,K=62,V=-26)
EDITS = {'start':{}}
for variable, delta in CHANGE.items():
    EDITS[variable] = {variable:delta}
    EDITS['restore_'+variable] = {}
EDITS.update(reverse_U={'U':-27}, reverse_V={'V':39}, UV={'U':19,'V':-37},
             LK={'L':64,'K':-48}, all={'S':-61,'L':83,'U':-42,'K':-56,'V':24}, home={})
ORDER = tuple(EDITS)


def specs():
    def record(faces):
        ref, target, d = faces
        return dict(base='world.zero' if ref=='floor' else 'frame.'+ref, align=target, offset=d)
    return {str(f):dict(edit=x, a=record(a), b=record(b)) for f,(x,a,b) in enumerate(SURFACES,1)}


def physical(values, faces):
    """Find both boundaries from the stated contact and the two remaining segment lengths."""
    s, length, first, width, lower = (values[k] for k in 'SLUKV')
    second, upper = length-first, width-lower
    if min(first,second,lower,upper) <= 0 or first == second or lower == upper:
        raise ValueError('invalid component spans')
    anchor, target, gap = faces
    far = s+first+second
    seam = far-second
    origin = dict(floor=0,min=s,max=far,center=(s+far)/2,joint=seam)[anchor]
    point = origin+gap
    if target=='joint':
        edges = point-lower, point+upper
    elif target=='max':
        edges = point-upper-lower, point
    elif target=='center':
        half = (lower+upper)/2
        edges = point-half, point+half
    else:
        if target!='min':
            raise ValueError('unknown surface')
        edges = point, point+lower+upper
    left, right = edges
    if right-left != width or not left < left+lower == right-upper < right:
        raise ValueError('target boundary')
    return edges


def table():
    result = {}
    if len(ORDER)!=17 or len(SCENES)!=12 or len(SURFACES)!=12:
        raise ValueError('coverage')
    for f, scene in SCENES.items():
        event, a, b = SURFACES[f-1]
        if scene['axis']!='XYZ'[(f-1)//4] or a[2]*b[2]<=0:
            raise ValueError('axis or direction')
        pair = result[str(f)] = {}
        for intent, faces in zip('ab',(a,b)):
            if re.findall(r'\d+',scene[intent]) != [str(abs(faces[2]))]:
                raise ValueError('quoted distance')
            cells = pair[intent] = {}
            for name, edit in EDITS.items():
                inputs = {k:v+edit.get(k,0) for k,v in scene['inputs'].items()}
                if any(not lo<=inputs[k]<=hi for k,(lo,hi) in scene['ranges'].items()):
                    raise ValueError('outside declared bounds')
                lo,hi = physical(inputs,faces)
                if scene['axis']=='Z' and min(inputs['S'],lo)<0:
                    raise ValueError('below floor')
                if name in ('start','S','U','K','V') and (lo,hi)!=HAND[f][intent][name]:
                    raise ValueError(('hand comparison', f,intent,name,lo,hi))
                cells[name] = dict(inputs=inputs,lo=lo,hi=hi)
            expected = 0 if faces[0]=='floor' else CHANGE['S']
            if any(cells['S'][k]-cells['start'][k]!=expected for k in ('lo','hi')):
                raise ValueError('motion')
            if len({tuple(v['inputs'].values()) for v in cells.values()}) != 11:
                raise ValueError('edit tree')
        if pair['a']['start']!=pair['b']['start'] or any(
                pair['a'][event][k]==pair['b'][event][k] for k in ('lo','hi')):
            raise ValueError('intent contrast')
    return result
