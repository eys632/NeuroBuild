"""Extra control only. Built after the study policy seal. No model or benchmark prompts here."""
import json
from . import repair as r
from .protocol import LAB, HERE, OLD, ROOT, ready, write, read, digest, core, vm, utc
from experiments.root_cause_11 import minimal
from experiments.minimal12 import api

ROOTDIR=r.WORK/'synthetic'
NAME='회전 모듈'
U='서쪽 표식'
V='동쪽 표식'
PLATE='실험 지지판'
FIXTURE="""
slab=s.product('IfcSlab','실험 지지판',s.box(9,7,.2),pose(14,12,4))
mov=s.product('IfcFurniture','회전 모듈',
    s.extrude(s.polygon([(.16,-.08),(.96,-.08),(.96,.32),(.16,.32)]),.65),pose(18,15,4.2,31))
s.set_property(mov,'Specs','Finish','brushed')
s.product('IfcFurniture','서쪽 표식',s.box(.5,.6,.7),pose(15,13,4.2,15))
s.product('IfcFurniture','동쪽 표식',s.box(.7,.4,.5),pose(21,17,4.2,-18))
"""
OPEN="""items={q.Name:q for q in model.by_type('IfcElement')}
obj=items['회전 모듈']
start=s.world(obj)
"""
KEEP=' 기존 회전, 지지판과의 접촉, 그 외 모든 정보와 물체는 그대로 둬.'
# Deliberate errors are defined before measuring the fixture. No corrected program is supplied.
TRIALS=[
    ('선택한 회전 모듈만 초기 로컬 X축 양의 방향으로 440 mm 평행이동해줘.'+KEEP,[NAME],
     's.place(obj,s.translated(start,.44,0,0))','local displacement treated as world'),
    ('선택한 회전 모듈만 월드 Y축 음의 방향으로 38 cm 평행이동해줘.'+KEEP,[NAME],
     's.place(obj,start@pose(0,-.38,0))','world displacement treated as local'),
    ('선택한 회전 모듈을 평행이동해 바닥면 중심을 월드 XY (17.3, 16.4) m에 놓아줘.'+KEEP,[NAME],
     'start[:2,3]=[17.3,16.4]\ns.place(obj,start)','placement origin confused with bottom centroid'),
    ('선택한 회전 모듈만 평행이동해줘. 회전 모듈의 월드 X축 중심은 서쪽 표식의 중심에 맞춰. '
     '회전 모듈의 월드 Y축 중심은 동쪽 표식의 중심에 맞춰.'+KEEP,[V,NAME,U],
     "start[0,3]=s.world(items['서쪽 표식'])[0,3]\nstart[1,3]=s.world(items['동쪽 표식'])[1,3]\ns.place(obj,start)",
     'origins instead of centers for two distinct references')]

# This read-only online diagnostic is distinct from the independent post-score program.
SURVEY="""
import json
from pathlib import Path
model=ifcopenshell.open('/job/input.ifc')
s=Scene(model)
results={}
for ob in model.by_type('IfcElement'):
    lo,hi=s.bounds(ob,world=True)
    results[ob.Name]=dict(guid=ob.GlobalId,type=ob.is_a(),name=ob.Name,min=lo.tolist(),max=hi.tolist(),
       matrix=s.world(ob).tolist(),center=[*(lo[:2]+hi[:2])/2,lo[2]])
print(json.dumps(dict(objects=results,schema=model.schema,scale=s.scale,level=s.storey.Name)))
Path('/work/candidate.ifc').write_bytes(Path('/job/input.ifc').read_bytes())
"""

# Signed residuals for these already known, intentionally wrong attempts only.
FEEDBACK="""
import json, numpy as np
from pathlib import Path
a=original['회전 모듈']
b=failed['회전 모듈']
now=np.array(b['matrix'])
start=np.array(a['matrix'])
shift=now[:3,3]-start[:3,3]
d=b['center']
if mode=='initial_local':
    actual=start[:3,:3].T @ shift
    goal=[.44,0,0]
elif mode=='world':
    actual=shift
    goal=[0,-.38,0]
else:
    actual=d[:2]
    goal=[17.3,16.4] if mode=='bottom' else [original['서쪽 표식']['center'][0],original['동쪽 표식']['center'][1]]
err=np.asarray(actual)-goal
assert np.linalg.norm(err)>1e-4 and np.allclose(now[:3,:3],start[:3,:3])
assert abs(b['min'][2]-failed['실험 지지판']['max'][2])<1e-6
print(json.dumps(dict(id=b['guid'], prior_pose=now.tolist(),prior_bottom_center_m=d,
  basis=mode+' displacement XYZ' if mode in ('initial_local','world') else 'world bottom center XY',
  measured_m=np.round(actual,8).tolist(),requested_m=np.round(goal,8).tolist(),
  error_m=np.round(err,8).tolist(),correction_m=np.round(-err,8).tolist(),
  confirmed=['rotation unchanged','bottom coplanar with support'],
  warning='Use the original, preserve rotation. Post-run graph and contact checks are separate.')))
Path('/work/candidate.ifc').write_bytes(Path('/job/input.ifc').read_bytes())
"""


def task(folder,src,raw,read_only=False):
    path=folder/'record.json'
    ready()
    if not path.exists():
        out=vm.run_code(src,raw)
        r.require(out['status']=='succeeded' and out['verification']['status']=='passed'
                  and not out['resource_violation'],str((out['job_id'],out['stderr'],out['verification'])))
        value=vm.read_artifact(out['job_id'],'candidate.ifc')
        r.store(folder/'candidate.ifc',value)
        r.store(folder/'scene.json',vm.read_artifact(out['job_id'],'scene.json'))
        write(path,dict(code=digest(src.encode()),input=digest(raw),output=digest(value),runner=out))
    rec=read(path)
    value=(folder/'candidate.ifc').read_bytes()
    r.require(rec['code']==digest(src.encode()) and rec['input']==digest(raw) and rec['output']==digest(value)
              and (not read_only or raw==value),'wrong synthetic task binding')
    return value,rec['runner']['stdout']


def prepare():
    from .evaluate_guest import bindings
    policy=read(LAB/'policy.json')
    r.check(ROOT,policy['sources'])
    raw=(OLD/'transfer/scene-mm.ifc').read_bytes()
    write(ROOTDIR/'rules.json',dict(policy_sha256=r.sha(LAB/'policy.json'),input=digest(raw),
        fixture=FIXTURE,rules=TRIALS,previous_header=OPEN,error_threshold_m=.0001,
        require='sole target rigid, all else fixed including graph, contact full, no overlaps, 1mm per axis'))
    fixture,_=task(ROOTDIR/'base',minimal.wrap(FIXTURE),raw)
    survey=core.bim_knowledge.LIBRARY+'\n'+SURVEY
    _,info=task(ROOTDIR/'original',survey,fixture,True)
    info=json.loads(info)
    objs=info['objects']
    if not (ROOTDIR/'catalog.json').exists():write(ROOTDIR/'catalog.json',api.catalog(fixture))
    catalog=read(ROOTDIR/'catalog.json')
    r.require(catalog['input_sha256']==digest(fixture),'wrong catalog')
    for i,(text,names,source,why) in enumerate(TRIALS):
        code=OPEN+source+'\n'
        key='R'+str(i+1)
        folder=ROOTDIR/key
        failed,_=task(folder/'failure',minimal.wrap(code),fixture)
        _,facts=task(folder/'observed',survey,failed,True)
        mode=['initial_local','world','bottom','references'][i]
        packet='import base64,json,zlib\n'+bindings(original=objs,failed=json.loads(facts)['objects'],mode=mode)+FEEDBACK
        _,observed=task(folder/'prior',packet,failed,True)
        ids=[objs[n]['guid'] for n in names]
        msg=dict(request=text,revision='copy@'+digest(fixture)[:12],selected_guids=ids,schema=info['schema'],
                 metres_per_unit=info['scale'],levels=[info['level']],original_hash=digest(fixture),
                 world_bounds=[{k:v for k,v in ob.items() if k not in ('matrix','center')} for ob in objs.values()],
                 api=api.context(catalog,ids,max_bytes=2400))
        p=dict(case=key,origin=key,seed=909,candidate_only_ids=[],payload=msg,increment=json.loads(observed),
               input_sha256=digest(fixture),candidate_sha256=digest(failed),code_sha256=digest(code.encode()))
        yield key,'new',p,fixture,failed,code.encode()


# Independent, post-seal only. Re-read the candidate, weld projections by triangle and
# inspect every original's geometry and scope. No access to the failed-code diagnostic.
AUDIT="""
from shapely import Polygon
from shapely.ops import unary_union
import numpy as np
import ifcopenshell.geom as geo
before=original['items']
after=m['items']
def unique(name):
    uid,=[k for k,v in before.items() if v['name']==name]
    return uid
target=unique('회전 모듈')
plate=unique('실험 지지판')
west=unique('서쪽 표식')
east=unique('동쪽 표식')
assert target in selected
model=ifcopenshell.open('/job/input.ifc')
opts=geo.settings()
opts.set('use-world-coords',True)
def footprint(guid,high=False):
    sh=geo.create_shape(opts,model.by_guid(guid))
    pts=np.array(sh.geometry.verts).reshape(-1,3)
    tri=pts[np.array(sh.geometry.faces).reshape(-1,3)]
    z=max(pts[:,2]) if high else min(pts[:,2])
    return z,unary_union([Polygon(t[:,:2])for t in tri if max(abs(t[:,2]-z))<1e-6])
checks=dict(identities=set(before)==set(after) and original['roots']==m['roots'],
    rigid=all(k in after and after[k]['local']==v['local'] and after[k]['closed'] and
              np.allclose(np.array(after[k]['matrix'])[:3,:3],np.array(v['matrix'])[:3,:3],rtol=0,atol=1e-7)
              for k,v in before.items()),
    protected_graph=original['scope']==m['scope'] and not m['corrected_prior_links'],
    fields=all(k in after and all(v[x]==after[k][x] for x in ('kind','storey','name'))for k,v in before.items()),
    protected_geometry=all(k in after and v['triangle_hash']==after[k]['triangle_hash'] and v['matrix']==after[k]['matrix']
                      for k,v in before.items() if k!=target),
    units=original['scale']==m['scale'] and original['schema']==m['schema'],warnings_absent=not m['warnings'])
protected=all(checks.values())
values=dict(error_m=None,target_ids=[],axis_labels=[])
checks.update(contact=False,position=False,no_overlap=False)
if target in after and plate in after:
    z,foot=footprint(target)
    top,region=footprint(plate,True)
    full_area=foot.intersection(region).area
    checks['contact']=bool(abs(z-top)<1e-6 and full_area>1e-8 and abs(full_area-foot.area)<=1e-8)
    other=[uid for uid,item in after.items() if uid!=target and
           min(after[target]['max'][2],item['max'][2])-max(z,item['min'][2])>1.e-6]
    checks['no_overlap']=all(foot.intersection(footprint(k)[1]).area<=1e-8 for k in other)
    # All admissible source bodies are rectangular prisms with horizontal bases.
    # Upper/lower face checks also reject changed products through rigid and graph.
    def center(k):
        return (np.array(before[k]['min'])+before[k]['max'])[:2]*.5
    if trial in ('R1','R2'):
        goal=center(target)+(440/1000*np.asarray(before[target]['matrix'])[:2,0]
                 if trial=='R1' else np.array([0,-38/100]))
    elif trial=='R3':
        goal=np.array([17.3,16.4])
    elif trial=='R4':
        goal=np.array([center(west)[0],center(east)[1]])
    else:raise ValueError('foreign synthetic rubric')
    if foot.area>1e-8:
        actual=[foot.centroid.x,foot.centroid.y,float(z)]
        goal=[*goal,before[target]['min'][2]]
        diff=np.asarray(actual)-goal
        checks['position']=bool(max(abs(diff))<=.001)
        values=dict(target_ids=[target],axis_labels=['world_bottom_X','world_bottom_Y','world_bottom_Z'],
                    error_m=np.round(diff,8).tolist(),actual_m=actual,goal_m=goal,contact_m2=full_area)
passed=all(checks.values())
print(json.dumps(dict(required=checks,conservative={},protected=protected,values=values,
                 outcome='met' if passed else 'failed'),allow_nan=False))
Path('/work/candidate.ifc').write_bytes(raw)
"""


def assess(p,raw,blob,folder,base_folder):
    from experiments.minimal15.transfer import guest_source
    from .evaluate_guest import INIT,bindings
    # Scope mask is derived from the immutable sole named target, in both graph measurements.
    table={v['name']:v['guid'] for v in p['payload']['world_bounds']}
    allowed={table[NAME]:dict(delta=[1,0,0],rotation_deg=0)}
    def observe(at,roots,content):
        src=guest_source(roots,allowed)
        _,text=task(at,src,content,True)
        facts=json.loads(text)
        r.require(facts['sha256']==digest(content),'wrong observations')
        meta=read(at/'record.json')['runner']
        facts.update(warnings=meta['warnings'],duration_ms=meta['duration_ms'],job_id=meta['job_id'])
        write(at/'measured.json',facts)
        return facts
    original=observe(base_folder,{},raw)
    m=observe(folder,original['roots'],blob)
    src=INIT+bindings(original=original,m=m,trial=p['case'],selected=p['payload']['selected_guids'])+AUDIT
    _,text=task(folder/'independent',src,blob,True)
    grade=json.loads(text)
    write(folder/'judgment.json',grade)
    duration=m['duration_ms']+read(folder/'independent/record.json')['runner']['duration_ms']
    return dict(candidate_sha256=digest(blob),grade=grade,observations=grade['values'],
                misses=[k for k,v in grade['required'].items() if not v],probe_ms=duration,
                outcome=grade['outcome'],purpose=dict(state='not_applicable',required=False),
                protection=dict(state='pass' if grade['protected'] else 'fail'),audited_met=grade['outcome']=='met')
