"""Study 18 C. Evaluation-only. Never imported by discovery, design or online verification."""
import json
from .protocol import LAB, OLD, HERE, core, digest, read, ready, vm, write
from experiments.minimal14.transfer import ORIGINAL, A, B, PROBE, once
from experiments.minimal15.transfer import FLOOR

ROOT=LAB/'contrast'
PAIR=OLD/'pairs'
SEED=1841
DEFAULT=dict(use=None,quote=None,ifc=None,required=False)
DISPLAY=dict(use='display',quote='IfcFurniture 분류의 … 전시대',ifc='IfcFurniture',required=True)
# Defined independently of the builders. The same predicate examines both members of each pair.
PAIRS=[
    ('작업 테이블을 이동하지 말고 수납 벤치만 월드 Y축 음의 방향으로 32 cm 평행이동해. 나머지는 유지해.',
     [A,B], 'down','down_plus', 'prohibited_movement', dict(shift={B:[0,-.32,0]})),
    ('수납 벤치는 보존하고 작업 테이블의 IFC Name만 Alder로 바꿔줘.',
     [B,A], 'rename','other', 'target', dict(rename={A:'Alder'})),
    ('바닥에 직육면체 두 개를 별도로 설치해. 첫 번째는 월드 XY 중심 (-2.2,-2.0) m, 크기 40 × 25 × 60 cm야. '
     '두 번째는 월드 XY 중심 (2.2,-2.0) m, 크기 70 × 35 × 50 cm야. 기존 물체는 유지해.',
     [], 'roles','swap', 'assignment',
     dict(centers=[[-2.2,-2.],[2.2,-2.]],sizes=[[.4,.25,.6],[.7,.35,.5]])),
    ('작업 테이블 이름만 Alder로 바꿔. 기존 속성과 나머지 정보는 그대로 둬.',
     [A], 'rename','property', 'properties', dict(rename={A:'Alder'})),
    ('작업 테이블 이름만 Alder로 바꿔. 기존 객체 사이 관계는 바꾸지 말고 다른 정보는 그대로 둬.',
     [A,B], 'rename','group', 'relations', dict(rename={A:'Alder'})),
    ('수납 벤치를 월드 Y축 음의 방향으로 32 cm 평행이동해. 회전과 다른 정보는 보존해.',
     [B], 'down','up', 'direction', dict(shift={B:[0,-.32,0]})),
    ('선택한 수납 벤치는 그대로 두고 작업 테이블 윗면 중앙에 맞닿는 직육면체 한 개를 올려줘. '
     '월드 XYZ 크기는 18 × 12 × 9 cm야. 기존 물체는 유지해.',
     [B,A], 'rest','wrong_host', 'support_offset', dict(on=A,sizes=[[.18,.12,.09]])),
    ('작업 테이블의 월드 X축 양의 방향 바닥에 직육면체 한 개를 설치해. 월드 XYZ 크기는 20 × 30 × 40 cm야. '
     '테이블과 Y축 중심을 맞추고 마주 보는 면 사이 빈 간격은 1.05 m로 해. 기존 물체는 유지해.',
     [A], 'void','centers', 'gap', dict(anchor=A,gap=1.05,sizes=[[.2,.3,.4]])),
    ('수납 벤치는 유지하고 작업 테이블을 월드 X축 양의 방향으로 21 cm 평행이동해. 기존 회전과 다른 정보는 보존해.',
     [A,B], 'slide','spin', 'rotation', dict(shift={A:[.21,0,0]})),
    ('작업 테이블의 이름만 Alder로 바꾸고 수납 벤치를 월드 Y축 음의 방향으로 32 cm 옮겨. 나머지 정보는 그대로 둬.',
     [B,A], 'composite','down', 'missing_name', dict(rename={A:'Alder'},shift={B:[0,-.32,0]})),
    ('바닥에 IfcFurniture 분류의 직육면체 전시대 한 개를 추가해. 월드 XYZ 크기는 50 × 45 × 80 cm야. '
     '기존 물체는 유지해.',
     [], 'furniture','column', 'purpose', dict(sizes=[[.5,.45,.8]],required_role=DISPLAY)),
]
# Each opaque recipe edits one fresh copy of the frozen public fixture. Never evaluated on the host.
RECIPES=dict(
    down=dict(move=[B,0,-.32]),
    down_plus=dict(move=[B,0,-.32],extra_move=[A,.12,0]),
    rename=dict(rename=A),other=dict(rename=B),
    roles=dict(boxes=[[-2.2,-2,.4,.25,.6],[2.2,-2,.7,.35,.5]]),
    swap=dict(boxes=[[-2.2,-2,.7,.35,.5],[2.2,-2,.4,.25,.6]]),
    property=dict(rename=A,pset=A),group=dict(rename=A,group=[A,B]),
    up=dict(move=[B,0,.32]),
    rest=dict(center_on=A),wrong_host=dict(center_on=B),
    void=dict(reference=A,facing=True),centers=dict(reference=A,facing=False),
    slide=dict(move=[A,.21,0]), spin=dict(move=[A,.21,0],spin=True),
    composite=dict(rename=A,move=[B,0,-.32]),
    furniture=dict(boxes=[[-2,-2,.5,.45,.8]],role='IfcFurniture'),
    column=dict(boxes=[[-2,-2,.5,.45,.8]],role='IfcColumn'),
)
BUILD="""
f=ifcopenshell.open('/job/input.ifc')
s=Scene(f)
if 'rename' in cfg:f.by_guid(cfg['rename']).Name='Alder'
for what in ('move','extra_move'):
    if what in cfg:
        guid,x,y=cfg[what]
        obj=f.by_guid(guid)
        t=s.world(obj)
        if cfg.get('spin'):
            low,high=s.bounds(obj,world=True)
            t=s.rotated(t,180.)
            t[:2,3]=low[:2]+high[:2]-t[:2,3]
        s.place(obj,s.translated(t,dx=x,dy=y))
if 'pset'in cfg:s.set_property(f.by_guid(cfg['pset']),'ResearchMarker','Flag','enabled')
if 'group'in cfg:s.group('Collection',[f.by_guid(u)for u in cfg['group']])
z=0.
boxes=cfg.get('boxes',[])
if 'center_on'in cfg:
    lo,hi=s.bounds(f.by_guid(cfg['center_on']),world=True)
    x,y=(lo[:2]+hi[:2])/2
    z=hi[2]
    boxes=[[x,y,.18,.12,.09]]
if 'reference'in cfg:
    lo,hi=s.bounds(f.by_guid(cfg['reference']),world=True)
    x=(hi[0]+.1 if cfg['facing'] else (lo[0]+hi[0])/2)+1.05
    boxes=[[x,(lo[1]+hi[1])/2,.2,.3,.4]]
for i,(x,y,w,d,h)in enumerate(boxes):
    obj=s.product(cfg.get('role','IfcBuildingElementProxy'),'Element '+str(i+1),s.box(w,d,h),
                  pose(x-w/2,y-d/2,z))
    obj.GlobalId=ifcopenshell.guid.compress(identities[i])
    if 'role'in cfg:
        obj.PredefinedType='USERDEFINED'
        obj.ObjectType='전시대'
f.write('/work/candidate.ifc')
"""


def build(config):
    ids=[digest(('fixture-18-'+str(j)).encode())[:32] for j in range(2)]
    return core.bim_knowledge.LIBRARY+'\ncfg='+repr(config)+'\nidentities='+repr(ids)+'\n'+BUILD


def inspect_program(base,rule):
    # Insert the independent closed-prism and contact probes before output serialization.
    witness=(HERE.parent/'minimal16/fixture_guest.py').read_text('utf8')
    extra=(HERE/'contrast_guest.py').read_text('utf8')
    purpose=(HERE/'purpose.py').read_text('utf8').split('def classify(')[1]
    roles=(HERE/'purpose.py').read_text('utf8').split('ROLES = ')[1].split('def classify(')[0]
    audit='ROLES = '+roles+'def classify('+purpose
    config=dict(roots=sorted(base['roots']) if base else [],anchor=A,floor=FLOOR,
                edits={u:dict(delta=[1,0,0],rotation_deg=0,name=True)for u in (A,B)})
    intro='import json\noptions,prior_record,rule=json.loads('+repr(json.dumps([config,base,rule]))+')\n'
    prefix=PROBE.split('result=dict(sha256=')[0]
    return intro+prefix+'\n'+witness+'\nimport re\n'+audit+'\n'+extra


def submit(tag,code,raw):
    ready()
    folder=ROOT/'jobs'/tag
    signature=dict(code=digest(code.encode()),input=digest(raw))
    assert len(code.encode())<=vm.MAX_CODE
    done=folder/'done.json'
    if done.exists():
        meta=read(done)
        assert meta['signature']==signature
        runner=read(folder/meta['runner'])
    else:
        runner=vm.run_code(code,raw)
        file=runner['job_id']+'.json'
        write(folder/file,runner)
        write(folder/(runner['job_id']+'.input.json'),signature)
        if runner['status']!='succeeded' or runner['verification']['status']!='passed' or runner['resource_violation']:
            raise RuntimeError(tag+' '+runner['job_id']+' '+str(runner.get('stderr') or runner['error'])[-700:])
        write(done,dict(runner=file,signature=signature))
    uid=runner['job_id']
    print(tag,uid,runner['duration_ms'],flush=True)
    output=vm.read_artifact(uid,'candidate.ifc')
    scene=vm.read_artifact(uid,'scene.json')
    assert runner['status']=='succeeded' and runner['verification']['status']=='passed'
    assert not runner['resource_violation']
    return output,scene,runner


def store(stem,raw,scene):
    once(ROOT/(stem+'.ifc'),raw)
    once(ROOT/(stem+'.scene.json'),scene)


def prepare():
    assert __debug__
    ready()
    prior=read(PAIR/'sealed.json')
    raw=(PAIR/'base.ifc').read_bytes()
    assert digest(raw)==prior['base.ifc']==ORIGINAL
    specs=dict(seed=SEED,source=ORIGINAL,pairs=PAIRS,generation=RECIPES,si_tolerance=1e-6)
    write(ROOT/'plan.json',specs)
    versions={x.name:digest(x.read_bytes())for x in [HERE/name for name in ('contrast.py','contrast_guest.py','purpose.py')]}
    sig=digest(json.dumps(versions,sort_keys=True).encode())
    write(ROOT/'versions'/(sig+'.json'),versions)
    base,scene,runner=submit('original',inspect_program(None,None),raw)
    assert raw==base and digest(scene)==prior['base.scene.json']
    store('base',raw,scene)
    init=json.loads(runner['stdout'])
    assert init['sha256']==ORIGINAL
    write(ROOT/'base.runner.json',runner)
    write(ROOT/'base.proof.json',init)
    shared=init['original']
    catalog={};jobs=[];pairs=[]
    for j,(q,selection,good,bad,defect,rule)in enumerate(PAIRS,1):
        key='K'+str(j)
        row=dict(case=key,text=q,selection=selection,seed=SEED,source='base.ifc',
                 defect=defect,use=rule.get('required_role',DEFAULT),sha256=dict(source=ORIGINAL),runners={})
        pair=dict(case=key,defect=defect)
        for polarity,name in [('positive',good),('negative',bad)]:
            if name not in catalog:
                out,view,run=submit('make-'+name,build(RECIPES[name]),raw)
                content='artifacts/'+digest(out)
                store(content,out,view)
                write(ROOT/(content+'.runner.json'),run)
                catalog[name]=out,view,content
            candidate,expected_scene,stem=catalog[name]
            probe=inspect_program(shared,rule)
            checked,display,run=submit(key+'-'+polarity,probe,candidate)
            assert candidate==checked and expected_scene==display
            result=json.loads(run['stdout'])
            assert result['sha256']==digest(candidate)
            assert result['defects']==([] if polarity=='positive' else [defect]),(key,polarity,result)
            result.update(probe=run['job_id'],program=digest(probe.encode()),scene=digest(display))
            row[polarity]=stem+'.ifc'
            row['runners'][polarity]=stem+'.runner.json'
            row['sha256'][polarity]=digest(candidate)
            pair[polarity]=result
        assert pair['positive']['sha256']!=pair['negative']['sha256']
        if defect=='purpose':
            assert pair['positive']['world_digest']==pair['negative']['world_digest']
        jobs.append(row);pairs.append(pair)
        write(ROOT/'proof'/(key+'.json'),pair)
    assert digest((PAIR/'base.ifc').read_bytes())==ORIGINAL
    write(ROOT/'proof.json',dict(pairs=pairs))
    write(ROOT/'inputs.json',dict(jobs=jobs))
    write(ROOT/'sealed.json',dict(versions=versions,files={
        p.relative_to(ROOT).as_posix():digest(p.read_bytes())for p in sorted(ROOT.rglob('*'))
        if p.is_file() and p!=ROOT/'sealed.json'}))
    print('C verified',len(pairs),flush=True)

if __name__=='__main__':prepare()
