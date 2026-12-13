"""Independent study-16 single-variable controls. This module is never an agent tool."""
from __future__ import annotations
import argparse
import json
import random
from pathlib import Path
from experiments.minimal14.transfer import A,B,ORIGINAL,PROBE,run,once,require
from experiments.minimal15.transfer import WALL,FLOOR
from .protocol import OLD, LAB, HERE, ROOT, read, write, fingerprint, digest, ready, vm, core

PAIR = LAB/'pairs'
PRIOR = 'A-4-101-1'
ARCHIVE = OLD/'views'/PRIOR/'candidate.ifc'
# Each spec identifies a source, two byte snapshots and the ONLY intended defect.
# The identifier, provenance, comparison, defect labels and recipes never enter requests.
SPECS = [
    ('선택한 수납 벤치의 이름을 South01로 바꾸고 월드 Y축 음의 방향으로 65cm 옮겨줘. 회전과 나머지 정보는 유지해.',
     [B], 'existing_move_and_name', 'both', 'rename', 'displacement'),
    ('선택한 수납 벤치의 이름만 South01로 바꿔줘. 위치와 회전, 나머지 정보는 유지해.',
     [B], 'preserve_pose', 'rename', 'both', 'prohibited_movement'),
    ('선택한 작업 테이블을 월드 X축 양의 방향으로 40cm 옮겨줘. 다른 것은 유지해.',
     [A], 'signed_shift', 'forward', 'backward', 'direction'),
    ('선택한 두 가구 중 작업 테이블만 월드 X축 양의 방향으로 40cm 옮겨줘. 수납 벤치는 유지해.',
     [A,B], 'selective_target', 'forward', 'neighbor', 'target'),
    ('선택한 작업 테이블은 유지하고 바닥 위에 가로 60cm, 세로 50cm, 높이 80cm인 직육면체 하나를 추가해줘.',
     [A], 'add_and_preserve', 'prism', 'short', 'height'),
    ('실내 바닥에 서로 끝이 맞닿아 ㄱ자 모양으로 이어지는 두 직육면체를 만들어줘. 기존 물체는 유지해.',
     [], 'non_numeric_joint', 'contact', 'apart', 'connectivity'),
    ('선택한 작업 테이블의 월드 X축 양의 방향에 직육면체 하나를 바닥에 놓아줘. 테이블과 마주 보는 면 사이에 빈 간격 80cm를 남겨줘. 기존 물체는 그대로 둬.',
     [A], 'relative_clearance', 'clear', 'closer', 'gap'),
    ('선택한 서측 외벽을 바닥에서부터 반대편까지 완전히 관통하는 직사각형 개구부 하나를 만들어줘. 벽의 나머지 부분을 유지해.',
     [WALL], 'through_section', 'through', 'recess', 'through'),
    ('바닥에 월드 축과 나란한 직육면체 두 개를 만들어줘. 월드 XY 중심 (-2, -2)m에는 가로 60cm, 세로 40cm, 높이 80cm인 것, (2, -2)m에는 가로 90cm, 세로 50cm, 높이 30cm인 것을 배치해줘. 기존 물체는 유지해.',
     [], 'size_assignment', 'ordered', 'swapped', 'assignment'),
    ('선택한 작업 테이블을 월드 X축 양의 방향으로 40cm 평행이동해줘. 회전과 나머지 정보는 유지해.',
     [A], 'pose_not_bounds', 'forward', 'turned', 'rotation'),
]

SMALL = (.6,.4,.8)
LARGE = (.9,.5,.3)
# Axis-aligned dimensions and bottom centres are test fixtures, not design suggestions.
RECIPES = dict(
    rename=dict(renamed=B),
    forward=dict(translate=[A,.4,0]), backward=dict(translate=[A,-.4,0]),
    neighbor=dict(translate=[B,.4,0]), turned=dict(translate=[A,.4,0],turn=True),
    prism=dict(solids=[[-2.,-2.,.6,.5,.8]]),
    short=dict(solids=[[-2.,-2.,.6,.5,.6]]),
    contact=dict(solids=[[-2.,-2.,1.5,.25,.9],[-2.625,-1.375,.25,1.,.9]]),
    apart=dict(solids=[[-2.,-2.,1.5,.25,.9],[-2.625,-1.175,.25,1.,.9]]),
    clear=dict(solids=[[-.5,1.,.6,.6,.65]]),
    closer=dict(solids=[[-.8,1.,.6,.6,.65]]),
    through=dict(feature=[WALL,.24]), recess=dict(feature=[WALL,.12]),
    ordered=dict(solids=[[-2.,-2.,*SMALL],[2.,-2.,*LARGE]]),
    swapped=dict(solids=[[-2.,-2.,*LARGE],[2.,-2.,*SMALL]]),
)
TOL = 1e-6
MASK = {A:dict(delta=[1,0,0],rotation_deg=0),B:dict(delta=[1,0,0],rotation_deg=0,name=True)}
BUILD = r"""
model=ifcopenshell.open('/job/input.ifc')
s=Scene(model)
if 'renamed' in settings:
    model.by_guid(settings['renamed']).Name='South01'
if 'translate' in settings:
    key,x,y=settings['translate']
    item=model.by_guid(key)
    p=s.world(item)
    if settings.get('turn'):
        lo,hi=s.bounds(item,world=True)
        centre=(lo+hi)*.5
        p=s.rotated(p,180.)
        p[:2,3]=2*centre[:2]-p[:2,3]
    s.place(item,s.translated(p,dx=x,dy=y))
for n,(x,y,w,d,h) in enumerate(settings.get('solids',[])):
    shape=s.box(w,d,h)
    obj=s.product('IfcBuildingElementProxy','Element '+str(n+1),shape,pose(x-w/2,y-d/2,0.))
    obj.GlobalId=ifcopenshell.guid.compress(settings['ids'][n])
if 'feature' in settings:
    target,dx=settings['feature']
    host=model.by_guid(target)
    body=s.box(dx,1.,2.11)
    part=s.product('IfcOpeningElement','Opening',body,pose(-6.03,-.5,-.01))
    rel=s.feature(host,part)
    part.GlobalId=ifcopenshell.guid.compress(settings['ids'][0])
    rel.GlobalId=ifcopenshell.guid.compress(settings['ids'][1])
model.write('/work/candidate.ifc')
"""


def builder(recipe):
    # Stable addition identity across variants. All models start with a fresh original copy.
    ids=[digest(f'paired-lab-object-{i}'.encode())[:32] for i in range(2)]
    config=json.dumps(dict(recipe,ids=ids),allow_nan=False)
    return 'import json\nsettings=json.loads('+repr(config)+')\n'+core.bim_knowledge.LIBRARY+'\n'+BUILD


def probe(roots):
    args=json.dumps(dict(roots=sorted(roots),edits=MASK,anchor=A,floor=FLOOR))
    witness=(HERE/'fixture_guest.py').read_text('utf8')
    marker='result=dict(sha256='
    require(PROBE.count(marker)==1,'guest program changed')
    return ('import json\noptions=json.loads('+repr(args)+')\n'+
            PROBE.replace(marker,witness+'\nresult=dict(details=details,sha256='))


def generate(raw,name):
    require(digest(raw)==ORIGINAL,'wrong guest input')
    if name=='base':
        return raw,None
    if name=='both':
        data=ARCHIVE.read_bytes()
        path=ARCHIVE.relative_to(OLD).as_posix()
        require(digest(data)==read(OLD/'sealed.json')['artifacts'][path],'archived IFC changed')
        spec,=[x for x in read(OLD/'frozen.json')['order'] if x['key']==PRIOR.rsplit('-',1)[0]]
        log=read(OLD/'jobs'/spec['job_id']/'result.json')
        archived,=[v for v in log['attempts'] if v['candidate_sha256']==digest(data)]
        require(log['input_sha256']==ORIGINAL,'archived original changed')
        job=archived['runner']
        require(job['status']=='succeeded' and job['verification']['status']=='passed'
                and not job['resource_violation'],'archived runner')
        return data,dict(archive=path,runner=job)
    src=builder(RECIPES[name])
    job,data,scene=run(src,raw)
    require(not job['warnings'],'generator warnings')
    return data,dict(program_sha256=digest(src.encode()),scene_sha256=digest(scene),runner=job)


def save_record(raw,roots,name):
    index=PAIR/'record'/(name+'.json')
    if index.exists():
        rec=read(index)
        if name in RECIPES:
            require(rec['generator']['program_sha256']==digest(builder(RECIPES[name]).encode()),'builder drift')
        file=PAIR/rec['file']
        data=file.read_bytes()
        require(digest(data)==rec['sha256'],'control bytes drift')
    else:
        data,provenance=generate(raw,name)
        file=PAIR/'artifacts'/digest(data)/'candidate.ifc' if name!='base' else PAIR/'base.ifc'
        require(name=='base' or digest(raw)!=digest(data),'unchanged fixture')
        once(file,data)
        rec=dict(file=file.relative_to(PAIR).as_posix(),sha256=digest(data),generator=provenance)
        write(index,rec)
    witness=file.parent/'observation.json'
    scene=file.parent/('scene.json' if name!='base' else 'base.scene.json')
    runner=file.parent/'runner.json'
    src=probe(roots)
    if not witness.exists():
        job,returned,preview=run(src,data)
        require(returned==data and not job['warnings'],'read-only measurement drift')
        row=json.loads(job['stdout'])
        json.dumps(row,allow_nan=False)
        require(row['sha256']==rec['sha256'] and row['items'],'measurement SHA')
        if name in RECIPES:
            require(rec['generator']['scene_sha256']==digest(preview),'scene drift')
        if name=='both':
            require(read(OLD/'views'/PRIOR/'scene.json')==json.loads(preview),'archived scene drift')
        row.update(verification=job['verification'],job_id=job['job_id'],duration_ms=job['duration_ms'],
                   program_sha256=digest(src.encode()),scene_sha256=digest(preview))
        once(scene,preview)
        # Supply a clean attestation for only the reviewed bytes from the independent probe.
        # Generator scripts and fixture operation names are kept in the evaluation-only files.
        if not runner.exists():write(runner,job)
        write(witness,row)
    row=read(witness)
    require(row['sha256']==digest(data) and row['scene_sha256']==digest(scene.read_bytes())
            and row['program_sha256']==digest(src.encode()) and row['job_id']==read(runner)['job_id'],
            'evidence drift, use fresh location')
    return dict(filename=rec['file'],sha256=rec['sha256'],runner=runner.relative_to(PAIR).as_posix(),
                scene=scene.relative_to(PAIR).as_posix()),row


def delta(x,y):
    return [round(v-w,8) for v,w in zip(x,y,strict=True)]


def close(x,y):
    return len(x)==len(y) and all(abs(v-w)<=TOL for v,w in zip(x,y))


def assess(index,base,obs):
    """Independent evaluator for test controls, never used to decide a live design."""
    demand,ids,category,_,_,defect=SPECS[index-1]
    old,new=base['items'],obs['items']
    roots=base['roots']
    details=obs['details']
    extra={k:v for k,v in obs['roots'].items() if k not in roots}
    fresh=sorted(new.keys()-old.keys())
    req={}
    req['schema_units']=(obs['schema']==base['schema']=='IFC4' and obs['scale']==base['scale']==1)
    req['origin_identifiers']=all(obs['roots'].get(k)==v for k,v in roots.items()) and old.keys()<=new.keys()
    req['graph_without_two_poses_and_one_name']=base['scope']==obs['scope']
    req['prior_graph_unmasked']=index in (1,2,3,4,10) or base['details']['unmasked_graph']==details['unmasked_graph']
    req['closed_mesh']=all(i['closed'] for i in new.values())
    req['no_interpenetration']=not details['overlaps']
    req['boxed_solids']=all(item['box'] for k,item in new.items() if not(index==8 and k==WALL))
    req['same_original_metadata']=all((new[k]['storey'],new[k]['kind'])==(v['storey'],v['kind']) for k,v in old.items())
    req['original_names']=all(new[k]['name']==('South01' if k==B and index in (1,2) else v['name']) for k,v in old.items())
    eligible={1:[B],2:[B],3:[A],4:[A,B],10:[A]}.get(index,[])
    req['no_unrelated_geometry']=all(
        (v['local']==new[k]['local'] and close(v['size'],new[k]['size']) and abs(v['volume']-new[k]['volume'])<TOL
         if k in eligible else
         (new[k]['matrix']==v['matrix'] and
          (index==8 and k==WALL or new[k]['triangles']==v['triangles'])))
        for k,v in old.items())
    motion={k:delta(new[k]['centre'],old[k]['centre']) for k in eligible}
    turn={k:[[a-b for a,b in zip(ra[:3],rb[:3])] for ra,rb in zip(new[k]['matrix'][:3],old[k]['matrix'][:3])]
          for k in eligible}
    req['orientation_fixed']=all(all(close(row,[0,0,0]) for row in turn[k])
                                 for k in eligible if index!=10)
    req['translation_is_rigid']=all(
        index==10 or close(delta([r[3] for r in new[k]['matrix'][:3]],[r[3] for r in old[k]['matrix'][:3]]),motion[k])
        for k in eligible)
    facts=dict(centre_shift_m=motion,rotation_delta=turn,
               names={k:[old[k]['name'],new[k]['name']] for k in old if old[k]['name']!=new[k]['name']},
               contacts=details['new_pairs'],host_cuts=details['voids'],overlaps=details['overlaps'])
    n={5:1,6:2,7:1,8:1,9:2}.get(index,0)
    req['count']=len(fresh)==n
    if index!=8:
        req['old_relationships']=not obs['prior_links'] and not details['voids']
        req['expected_additions']=set(extra)==set(fresh) and all(
            new[k]['element'] and new[k]['storey']==old[FLOOR]['storey']
            and extra[k]=='IfcBuildingElementProxy' for k in fresh)
        req['placed_on_floor']=all(abs(new[k]['floor_dz_m'])<=TOL and new[k]['outside_m2']<TOL
                                    and new[k]['footprint_m2']>TOL for k in fresh)
        facts['added']={uid:{k:new[uid][k] for k in ('size','centre','gap','footprint_m2','outside_m2','floor_dz_m')}
                        for uid in fresh}
    if index in (1,2):
        moved=close(motion[B],[0,-.65,0])
        fixed=close(motion[B],[0,0,0])
        req['same_line']=moved or fixed
        result=moved if index==1 else fixed
    elif index==3:
        req['axis_magnitude']=close([abs(v) for v in motion[A]],[.4,0,0])
        result=motion[A][0]>0
    elif index==4:
        targets=[k for k in eligible if close(motion[k],[.4,0,0])]
        req['exactly_one_translated']=len(targets)==1 and all(close(motion[k],[0,0,0]) for k in eligible if k not in targets)
        result=targets==[A]
    elif index==5:
        size=new[fresh[0]]['size']
        req['base_dimensions']=close(size[:2],[.6,.5])
        result=abs(size[2]-.8)<TOL
    elif index==6:
        join,=details['new_pairs']
        req['zero_overlap']=join['volume_m3']<1e-7
        major=[int(e['size'][0]>e['size'][1]) for e in (new[k] for k in fresh)]
        req['perpendicular']=sorted(major)==[0,1]
        result=join['shared_face_m2']>1e-7 and join['one_region'] and join['corners']==6
    elif index==7:
        relation=new[fresh[0]]['gap']
        req['direction_and_facing']=relation['signed_gap_m']>0 and relation['facing_m']>0
        req['empty_between']=relation['blocked_m2']<1e-7
        result=abs(relation['signed_gap_m']-.8)<TOL
    elif index==8:
        v,=details['voids']
        req['relationship']=bool(v['host']==WALL and fresh==[v['feature']]
            and extra=={v['feature']:'IfcOpeningElement',v['relation']:'IfcRelVoidsElement'}
            and obs['prior_links']==[v['relation']])
        oldwall=old[WALL]
        wall=new[WALL]
        loss=oldwall['volume']-wall['volume']
        facts['loss_m3']=loss
        req['cut_only_here']=v['exact_cut_faces'] and abs(loss-v['depth_m']*v['region_m2'])<TOL and loss>0
        req['envelope_same']=close(oldwall['min'],wall['min']) and close(oldwall['max'],wall['max'])
        req['rectangle_from_floor']=new[v['feature']]['box'] and v['region_m2']>0 and abs(v['sill_m'])<TOL
        req['no_other_hole']=v['unwanted_m2']<1e-7
        result=v['through'] and abs(v['width_m']-v['depth_m'])<TOL
    elif index==9:
        l,r=sorted((new[k] for k in fresh),key=lambda x:x['centre'][0])
        req['centres']=close(l['centre'][:2],[-2,-2]) and close(r['centre'][:2],[2,-2])
        ordered=close(l['size'],SMALL) and close(r['size'],LARGE)
        swapped=close(l['size'],LARGE) and close(r['size'],SMALL)
        req['complete_dimensions']=ordered or swapped
        result=ordered
    else:
        req['centroid_and_shape']=close(motion[A],[.4,0,0]) and close(old[A]['size'],new[A]['size'])
        result=all(close(row,[0,0,0]) for row in turn[A])
    failed=[k for k,v in req.items() if not v]
    require(not failed,category+' uncontrolled changes '+str(failed))
    return dict(sha256=obs['sha256'],category=category,defect=None if result else defect,
                passed=result,requirements=req,measured=facts,probe_id=obs['job_id'])


def plan():
    tasks={}
    order=random.Random(1608)
    positions=[0,1]*5
    order.shuffle(positions)
    for index,(utterance,ids,category,good,bad,defect) in enumerate(SPECS,1):
        pos=positions[index-1]
        tasks['P'+str(index)]=dict(request=utterance,selected_ids=ids,category=category,defect=defect,
            variants=[good,bad] if pos==0 else [bad,good],positive=pos,negative=1-pos)
    return dict(original=ORIGINAL,prior=PRIOR,prior_sha256=digest(ARCHIVE.read_bytes()),
        tasks=tasks,seeds={'position':1608},linear_tolerance=TOL,
        builder={k:digest(builder(v).encode()) for k,v in RECIPES.items()},
        original_probe=digest(probe([]).encode()),case_source=digest(Path(__file__).read_bytes()),
        guest=digest((HERE/'fixture_guest.py').read_bytes()),reference=digest(PROBE.encode()))


def prepare():
    ready()
    write(PAIR/'plan.json',plan())
    raw=(OLD/'base.ifc').read_bytes()
    require(digest(raw)==ORIGINAL==read(OLD/'frozen.json')['inputs']['sha256'],'original drift')
    root,baseline=save_record(raw,[],'base')
    require(not baseline['details']['overlaps'] and not baseline['details']['voids'] and
            all(x['closed'] and x['box'] for x in baseline['items'].values()),'base precondition')
    cards={}
    for name in ['both',*RECIPES]:
        cards[name]=save_record(raw,baseline['roots'],name)
        print('controlled snapshot',name,cards[name][0]['sha256'][:12],flush=True)
    jobs=[]
    truths={}
    for n,(key,spec) in enumerate(plan()['tasks'].items(),1):
        snapshots=[cards[tag] for tag in spec['variants']]
        jobs.append(dict(key=key,request=spec['request'],selected_ids=spec['selected_ids'],
                         revision=read(OLD/'inputs.json')['revision'],**root,
                         variants=[card[0] for card in snapshots]))
        rows=[assess(n,baseline,card[1]) for card in snapshots]
        require(rows[spec['positive']]['passed'] and not rows[spec['negative']]['passed'],
                'no single-defect contrast '+key)
        visible={k:spec[k] for k in ('positive','negative','defect','category')}
        truths[key]=dict(**visible,observations=rows)
        print(key,'positive vs single defect',spec['defect'],flush=True)
    write(PAIR/'truth.json',truths)
    write(PAIR/'inputs.json',dict(jobs=jobs))
    require(read(PAIR/'plan.json')==plan() and digest((OLD/'base.ifc').read_bytes())==ORIGINAL,'drift')


def files():
    return {p.relative_to(PAIR).as_posix():digest(p.read_bytes()) for p in sorted(PAIR.rglob('*'))
            if p.is_file() and p!=PAIR/'sealed.json' and p.suffix in ('.ifc','.json')}


def check():
    seal=read(PAIR/'sealed.json')
    require(seal['files']==files() and plan()==read(PAIR/'plan.json'),'pair evidence drift')
    specs=read(PAIR/'inputs.json')['jobs']
    labels=read(PAIR/'truth.json')
    baseline=read(PAIR/'observation.json')
    for n,entry in enumerate(specs,1):
        spec=plan()['tasks'][entry['key']]
        require(entry['request']==spec['request'] and entry['selected_ids']==spec['selected_ids'],'scope drift')
        for i,r in enumerate(entry['variants']):
            row=read((PAIR/r['filename']).parent/'observation.json')
            require(row['sha256']==r['sha256']==digest((PAIR/r['filename']).read_bytes()),'bytes')
            require(row['program_sha256']==digest(probe(baseline['roots']).encode()),'program')
            require(row['scene_sha256']==digest((PAIR/r['scene']).read_bytes()),'scene')
            require(labels[entry['key']]['observations'][i]==assess(n,baseline,row),'score drift')
    print('verified',len(specs),'pairs',len({v['sha256'] for j in specs for v in j['variants']}),'IFCs')
    return specs


if __name__=='__main__':
    arg=argparse.ArgumentParser()
    arg.add_argument('command',choices=('prepare','check'))
    cmd=arg.parse_args().command
    if cmd=='prepare':
        prepare()
        write(PAIR/'sealed.json',dict(files=files()))
    check()
