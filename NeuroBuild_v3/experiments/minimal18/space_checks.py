"""Bounded guest fixtures. No imports or execution of guest sources in this process."""
from .protocol import (LAB, HERE, OLD, digest, ready, vm, utc, write)
from . import space
from experiments.root_cause_11 import minimal
from experiments.minimal12 import api
import json

SEED = """
s.place(s.storey,pose(1,2,.4,31))
plate=s.product('IfcSlab','check_support',s.box(9,7,.25),pose(18,18,6))
ref=s.product('IfcFurniture','check_anchor',s.box(.8,.6,.9),pose(21,21,6.25,30))
m=s.product('IfcFurniture','check_move',s.box(.2,.4,.6),pose(23,20,6.25,-30))
s.set_property(m,'Spec','Protected','unchanged')
print('CHECK|'+__import__('json').dumps({e.Name:e.GlobalId for e in (plate,ref,m)}))
"""

COMMON = """
items={o.Name:o for o in model.by_type('IfcElement')}
plate=items['check_support']
ref=items['check_anchor']
m=items['check_move']
"""
DESIGN = COMMON + """
a=s.product('IfcFurniture','check_box',s.box(.3,.4,.6),pose(angle_deg=15))
b=s.product('IfcFurniture','check_round',s.extrude(s.disk(.1),.45),pose())
c=s.product('IfcFurniture','check_triangle',s.extrude(s.polygon([(0,0),(.6,0),(0,.3)]),.4),pose())
d=s.product('IfcFurniture','check_gap',s.box(.2,.4,.4),pose(angle_deg=30))
space.solve([
    dict(obj=b,ref=a,offset=(750,0,None),unit='mm',support=plate),
    dict(obj=c,ref=b,offset=(0,.8,None),support=plate),
    dict(obj=a,bottom=(20,23,None),support=plate)])
space.place(d,ref=ref,frame=ref,align='Y',gap=('X',-170),unit='mm',support=plate)
s.place(m,s.translated(s.world(m),.15,0,0))
space.place(m,axes='X',shift=(.6,None,None))
e=s.product('IfcFurniture','check_touch',s.box(.2,.4,.4),pose(angle_deg=30))
space.place(e,ref=ref,frame=ref,align='Y',gap=('+X',0),support=plate)
"""

# No Scene, linked space library, target computations or shared geometry helpers in this probe.
REOPEN = """
from pathlib import Path
import json,math
import numpy as np
import ifcopenshell as ifc, ifcopenshell.geom, ifcopenshell.util.element, ifcopenshell.util.unit
import ifcopenshell.util.placement
src='/job/input.ifc'
model=ifc.open(src)
scale=ifc.util.unit.calculate_unit_scale(model)
assert abs(scale-expected_unit)<1e-10
elems={o.Name:o for o in model.by_type('IfcElement')}
def near(a,b):
    assert np.allclose(a,b,atol=.000001,rtol=0),(a,b)
def obj(suffix):
    return elems['check_'+suffix]
def transform(suffix,angle,xyz):
    item=obj(suffix)
    assert item.ObjectPlacement.PlacementRelTo is not None
    parent=item.ObjectPlacement.PlacementRelTo
    parent_pose=ifc.util.placement.get_local_placement(parent)
    near(parent_pose[0,0],math.cos(math.radians(31)))
    t=ifc.util.placement.get_local_placement(item.ObjectPlacement)
    near(t[:3,3]*scale,xyz)
    near(t[:2,0],[math.cos(math.radians(angle)),math.sin(math.radians(angle))])
    assert ifc.util.element.get_container(item).is_a("IfcBuildingStorey")
for name,key in ids.items():assert elems[name].GlobalId==key
assert ifc.util.element.get_pset(obj('move'),'Spec','Protected')=='unchanged'
transform('anchor',30,[21,21,6.25])
transform('move',-30,[23.6,20,6.25])
transform('support',0,[18,18,6])
transform('round',0,[20.75,23,6.25])
transform('triangle',0,[20.55,23.7,6.25])
t=math.radians(15)
transform('box',15,[20-.15*math.cos(t)+.2*math.sin(t),23-.15*math.sin(t)-.2*math.cos(t),6.25])
settings=ifc.geom.settings()
settings.set('use-world-coords',True)
def points(key):
    sh=ifc.geom.create_shape(settings,obj(key))
    return np.asarray(sh.geometry.verts).reshape(-1,3)
top=points('support')[:,2].max()
for name in ['box','round','gap','touch','move','triangle','anchor']:
    q=points(name)
    near(q[:,2].min(),top)
    assert (q[:,:2] >= [18,18]).all() and (q[:,:2] <= [27,25]).all()
x=np.array([math.sqrt(3)/2,.5,0])
y=np.array([-.5,math.sqrt(3)/2,0])
def middle(v):
    return (v.min()+v.max())/2
near(middle(points('gap')@y),middle(points('anchor')@y))
distance=(points('anchor')@x).min()-(points('gap')@x).max()
near(distance,.17)
near((points('touch')@x).min(),(points('anchor')@x).max())
print('CHECK|'+json.dumps(dict(native_m=scale,negative_local_gap_m=float(distance),
      transformed_parent=True,rotation_and_uncontrolled_axes=True,guids_and_property=True,
      support_top=float(top),round_center=True,triangular_centroid=True,transported_reference=True)))
Path('/work/candidate.ifc').write_bytes(Path(src).read_bytes())
"""

BAD = {
    'conflict':("space.place(m,bottom=(23,20,6.25),shift=(-1,None,None))","conflicting constraints"),
    'free':("space.place(m,bottom=(None,20,None))","insufficient constraints"),
    'cycle':("space.solve([dict(obj=m,ref=ref,offset=(1,0,0)),dict(obj=ref,ref=m,offset=(-1,0,0))])","insufficient constraints"),
    'tilted':("space.place(m,ref=ref,gap=('X',.5),align='Y',support=plate)","no measurable plane"),
    'contact':("space.place(m,bottom=(18,18,None),support=plate)","insufficient planar support"),
    'clash':("space.place(m,ref=ref,offset=(0,0,0))","possible interference"),
    'side':("space.place(m,ref=ref,gap=('Y',0),align='X',support=plate)","explicit signed axis"),
    'stale':("space.place(m,shift=(.2,0,0))\ns.place(m,pose(21,22,6.25))","earlier placement"),
    'duplicate':("space.place(m,shift=(.2,0,0))\nspace.place(m,shift=(.4,0,0))","duplicate target"),
    'swallowed':("try:space.place(m,bottom=(None,None,5))\nexcept ValueError:pass","contains a refused placement"),
    'blocker':("""
a=s.product('IfcFurniture','check_blocker',s.box(.2,.4,.4),pose(24,20,6.25))
b=s.product('IfcFurniture','check_gap',s.box(.2,.4,.4),pose(24.5,20,6.25))
s.product('IfcFurniture','check_obstacle',s.box(.1,.1,.4),pose(24.3,20,6.25))
space.place(b,ref=a,gap=('X',.5),align='Y',support=plate)
""","possible gap obstruction"),
}

def run():
    group=LAB/'space'/utc().split('+')[0].replace(':','-')
    check=ready()
    write(group/'preflight.json',check)
    index={}
    def submit(name,program,raw,*,source=None,refusal=None):
        check=ready()
        assert len(program.encode())<=vm.MAX_CODE
        job=vm.run_code(program,raw)
        rec=dict(program_sha256=digest(program.encode()),input_sha256=digest(raw),
                 ready=check['checked_at'],job=job)
        if source:rec['telemetry']=space.audit(source,job)
        write(group/(name+'.json'),rec)
        print(name,job['job_id'],job['status'],job['duration_ms'],flush=True)
        assert not job['resource_violation'],job['resource_violation']
        item=dict(status=job['status'],job_id=job['job_id'],record=digest((group/(name+'.json')).read_bytes()))
        index[name]=item
        msg=job['stderr'] or job['error'] or str(job['verification'])
        if refusal is not None:
            assert job['status']=='failed' and refusal in msg and rec['telemetry']['rejected'],msg
            item['expected_refusal']=refusal
            return
        assert job['status']=='succeeded' and job['verification']['status']=='passed',msg
        if source:assert rec['telemetry']['accepted'],rec['telemetry']
        out=vm.read_artifact(job['job_id'],'candidate.ifc')
        item['output_sha256']=digest(out)
        (group/(name+'.ifc')).write_bytes(out)
        evidence=[json.loads(x[6:]) for x in job['stdout'].splitlines() if x.startswith('CHECK|')]
        if evidence:item['evidence']=evidence[0]
        return out
    for unit,scale in [('m',1.),('mm',.001)]:
        path=OLD/'transfer'/('scene-'+unit+'.ifc')
        raw=path.read_bytes()
        fixture=submit('fixture-'+unit,minimal.wrap(SEED),raw)
        ids=index['fixture-'+unit]['evidence']
        check=api.check(fixture,DESIGN,[])
        write(group/('static-'+unit+'.json'),check)
        assert not check['errors'],check['errors']
        with space.linked():
            wrapped=minimal.wrap(DESIGN)
        assert wrapped==space.wrap(DESIGN)
        candidate=submit('design-'+unit,wrapped,fixture,source=DESIGN)
        program='ids='+repr(ids)+'\nexpected_unit='+repr(scale)+'\n'+REOPEN
        assert submit('reopen-'+unit,program,candidate)==candidate
        assert digest(raw)==digest(path.read_bytes())
    for label,(code,reason) in BAD.items():
        src=COMMON+code
        submit(label,space.wrap(src),fixture,source=src,refusal=reason)
    write(group/'summary.json',dict(link_sha256=space.LINK_SHA,ended=ready()['checked_at'],
            checks_sha256=digest((HERE/'space_checks.py').read_bytes()),results=index))
    print('passed',len(index),group.name)

if __name__=='__main__':
    run()
