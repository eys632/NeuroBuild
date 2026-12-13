"""Experiment 17 independent transfer stimuli and post-seal adjudication only."""
from __future__ import annotations

import argparse
import json
from math import prod
import re

from experiments.minimal14 import transfer as origin
from experiments.minimal14.transfer import require, center, near, once
from experiments.minimal15 import transfer as prior
from experiments.minimal16 import transfer as old
from .protocol import LAB, OLD, ROOT, HERE, read, write, digest, ready, vm, core

T = LAB/"transfer"
TYPE = old.TYPE + tuple(f'E{k}' for k in range(1,7))
TABLE, BENCH, PANEL, FLOOR = prior.TABLE, prior.BENCH, prior.PANEL, prior.FLOOR
TOL = 1e-4


POLICY='8f9050a58be658004fa4e3b182120c11850de7c6b15e88355c6d0ad56fd1afdd'
ORIGINAL='scene-mm.ifc'
NEW='scene-offset.ifc'
LAYOUT={PANEL:[.35,2.135,0.],BENCH:[-3.75,1.65,0.],TABLE:[3.1,-1.75,0.]}
MUTATIONS={'E3':(TABLE,BENCH),'E4':(BENCH,TABLE)}
MOVE=[0.,-.36,0.]

# Written only after the inference policy commit e6c7bbe and its separate policy stamp.
def check_policy():
    require(digest((LAB/'policy.json').read_bytes())==POLICY and
            read(LAB/'policy.json')['commit']=='e6c7bbec3528400b6c1db4d159b33be869c4442f',
            'wrong inference policy')


def setup_program():
    return origin.PREFIX+'\nlayout='+repr(LAYOUT)+'\n'+(HERE/'transfer_guest.py').read_text('utf8')


def new_jobs():
    specs=[
        ([TABLE,PANEL],[
            f'기존 객체는 작업 테이블과 실내 칸막이까지 전부 유지해. 실내 칸막이의 월드 X축 {side} 방향 옆에 '
            '꽉 찬 직육면체 진열대 하나를 추가해줘. 칸막이와 진열대의 마주 보는 면 사이는 350 mm 비워줘. '
            '두 물체의 월드 Y 중심은 맞춰줘. 진열대는 같은 층 바닥에 놓고 월드 XYZ 크기는 500 × 450 × 640 mm로 해줘.'
            for side in ('양의','음의')]),
        ([BENCH,PANEL,TABLE],[
            f'실내 칸막이는 그대로 두고 {renamed}의 IFC Name만 Display로 바꿔줘. '
            f'{moved}에는 이름 변경 없이 월드 Y축 음의 방향으로 36 cm 평행이동만 적용해. '
            '회전과 나머지 모든 정보 및 다른 객체는 유지해.'
            for renamed,moved in (('작업 테이블','수납 벤치'),('수납 벤치','작업 테이블'))]),
        ([],[
            '별도 객체인 꽉 찬 직육면체 두 개를 같은 층 바닥에 추가해줘. 첫 번째 바닥면 중심은 월드 XY (3.2, 1.5) m야. '
            f'두 번째의 바닥면 중심은 첫 번째 중심에서 월드 X축 {side} 방향으로만 1.2 m 떨어지게 해줘. '
            '월드 XYZ 크기는 첫 번째가 600 × 400 × 250 mm야. 두 번째는 300 × 400 × 700 mm로 해줘. 기존 객체는 모두 유지해.'
            for side in ('양의','음의')]),
    ]
    h=digest((T/NEW).read_bytes())
    return [dict(key=f'E{2*i+j+1}',request=request,selected_ids=ids,filename=NEW,
                 sha256=h,revision="transfer@"+h[:16])
            for i,(ids,prompts) in enumerate(specs) for j,request in enumerate(prompts)]


def new_edits(key):
    require(key in TYPE[14:],'unknown transfer trial')
    if key in MUTATIONS:
        rename,move=MUTATIONS[key]
        # Flags select the graph mask. Neither the requested name nor displacement enters the probe.
        return {rename:dict(delta=[0,0,0],rotation_deg=0,name=True),
                move:dict(delta=[1,0,0],rotation_deg=0)}
    return {}


def places(key,items):
    floor=items[FLOOR]['max'][2]
    if key in ('E1','E2'):
        p=items[PANEL]
        x=p['max'][0]+.35+.25 if key=='E1' else p['min'][0]-.35-.25
        return [([x,center(p)[1],floor],[.5,.45,.64])]
    if key in ('E5','E6'):
        x=3.2+(1.2 if key=='E5' else -1.2)
        return [([3.2,1.5,floor],[.6,.4,.25]),([x,1.5,floor],[.3,.4,.7])]
    return []


def new_permissions():
    rows={}
    def fact(subject,kind,value,unit='m',frame='world'):
        return dict(subject=subject,kind=kind,value=value,unit=unit,frame=frame)
    for key in TYPE[14:]:
        items=base(key)['items']
        granted={}
        refs=[]
        facts=[]
        if key in MUTATIONS:
            renamed,moved=MUTATIONS[key]
            granted={renamed:['name'],moved:['move']}
            refs=[PANEL]
            facts=[fact(renamed,'name','Display',None,None),fact(moved,'delta',MOVE)]
        else:
            if key in ('E1','E2'):
                refs=[PANEL]
                facts=[fact('new','signed_face_gap_x',.35 if key=='E1' else -.35),
                       fact('new','aligned_center_y',PANEL,None,None)]
            else:
                facts=[fact('new1','xy',[3.2,1.5]),
                       fact('new2','relative_to_new1',[1.2 if key=='E5' else -1.2,0.])]
            for n,(pos,size) in enumerate(places(key,items),1):
                subject='new' if refs else 'new'+str(n)
                facts.extend([fact(subject,'dimensions',size),fact(subject,'support',FLOOR,None,None)])
        rows[key]=dict(allowed=granted,reference=refs,new=not granted,ask=False,
                       protected=sorted(set(items)-set(granted)),facts=facts)
    return rows


def check_scene():
    source=base('N3')
    src=source['items']
    require(source['sha256']==digest((T/ORIGINAL).read_bytes()),'layout source')
    for key in TYPE[14:]:
        dst=base(key)
        items=dst['items']
        require(dst['schema']=='IFC4' and dst['scale']==.001 and dst['roots']==source['roots']
                and items.keys()==src.keys() and dst['sha256']==digest((T/NEW).read_bytes())
                and dst['sha256'] not in {base(k)['sha256'] for k in old.TYPE},'layout identity')
        for uid,obj in items.items():
            before=src[uid]
            require(obj['closed'] and all(before[k]==obj[k] for k in ('kind','name','local','storey'))
                    and all(near(u[:3],v[:3]) for u,v in zip(before['matrix'],obj['matrix'],strict=True)),
                    'layout shape or semantics changed')
            if uid in LAYOUT:
                require(near(center(obj)[:2]+[obj['min'][2]],LAYOUT[uid]) and obj['world']!=before['world']
                        and not old.clear(items,[uid],obj['min'],obj['max']),'layout target or clearance')
            else:require(obj['world']==before['world'],'unrequested layout change')
        if key in MUTATIONS:
            uid=MUTATIONS[key][1]
            a=items[uid]
            require(not old.clear(items,[uid],old.shifted(a['min'],MOVE),old.shifted(a['max'],MOVE)),
                    'movement room')
        for position,size in places(key,items):
            lo=[position[i]-size[i]/2 for i in (0,1)]+[position[2]]
            hi=old.shifted(lo,size)
            require(not old.clear(items,[],lo,hi) and all(items[FLOOR]['min'][i]<lo[i]<hi[i]<
                    items[FLOOR]['max'][i] for i in (0,1)), 'placement room')


def score_new(key,original,m):
    """Score already measured facts only, with no role, plan, review or model verdict."""
    allowed=new_edits(key)
    a,b=original['items'],m['items']
    goal=places(key,a)
    added=sorted(b.keys()-a.keys())
    unchanged=all(x in b and all(a[x][k]==b[x][k] for k in ('name','matrix','world','triangle_hash'))
                  for x in a.keys()-allowed.keys())
    checks=dict(schema_units=original['schema']==m['schema'] and original['scale']==m['scale'],
                existing_ids=a.keys()<=b.keys(),protected=unchanged,count=len(added)==len(goal),
                classes_and_storeys=all(x in b and all(a[x][k]==b[x][k] for k in ('kind','storey'))
                                        for x in a),
                rigid=all(x in b and b[x]['closed'] and a[x]['local']==b[x]['local'] and
                    all(near(u[:3],v[:3],1e-7) for u,v in zip(a[x]['matrix'],b[x]['matrix'],strict=True))
                    for x in a))
    keep=dict(protected_graph=original['scope']==m['scope'] and not m['corrected_prior_links'],
              warnings_absent=not m['warnings'])
    values={}
    proxies=set()
    if key in MUTATIONS:
        rename,move=MUTATIONS[key]
        keep['same_roots']=original['roots']==m['roots']
        checks.update(name=b.get(rename,{}).get('name')=='Display',
            names_held=b.get(move,{}).get('name')==a[move]['name'],
            renamed_stationary=rename in b and all(a[rename][k]==b[rename][k] for k in
                                                      ('world','matrix','triangle_hash')))
        if move in b:
            step=prior.displacement(a[move],b[move])
            delta=[v[3]-u[3] for u,v in zip(a[move]['matrix'][:3],b[move]['matrix'][:3],strict=True)]
            values.update(moved=move,renamed=rename,name_after=b.get(rename,{}).get('name'),
                          center_delta=step,target_world_delta=MOVE,placement_delta=delta)
            checks.update(shift=near(step,MOVE,TOL),placement=near(delta,MOVE,TOL))
    elif checks['count']:
        # A shape cannot pick its own goal. Match in the explicitly requested spatial order.
        sign=-1 if key=='E6' else 1
        ordered=sorted(added,key=lambda k:(sign*center(b[k])[0],k))
        for n,(uid,(pos,dims)) in enumerate(zip(ordered,goal,strict=True),1):
            obj=b[uid]
            whd=old.size(obj)
            start=center(obj)[:2]+[obj['min'][2]]
            tag=str(n)+'_'
            contact=obj['contact_m2'].get(FLOOR,0.)
            values[tag+'geometry']=dict(id=uid,goal=dict(position=pos,size=dims),size=whd,bottom_center=start,
                                         volume=obj['volume'],contact_m2=contact,foot_m2=obj['foot_m2'])
            checks[tag+'size']=near(whd,dims,TOL)
            checks[tag+'bottom_center']=near(start,pos,TOL)
            checks[tag+'storey']=obj['element'] and obj['storey']==a[TABLE]['storey']
            checks[tag+'solid']=obj['closed'] and obj['box_faces'] and abs(obj['volume']-prod(whd))<=1e-7
            checks[tag+'support']=obj['foot_m2']>0 and abs(obj['foot_m2']-contact)<=1e-7
            proxies.update([tag+'solid',tag+'support'])
        first=b[ordered[0]]
        if len(goal)==1:
            panel=a[PANEL]
            gap=(first['min'][0]-panel['max'][0] if key=='E1' else panel['min'][0]-first['max'][0])
            align=center(first)[1]-center(panel)[1]
            values.update(face_gap=gap,y_offset=align)
            checks.update(face_gap=abs(gap-.35)<=TOL,y_aligned=abs(align)<=TOL)
        else:
            offset=[x-y for x,y in zip(center(b[ordered[1]])[:2],center(first)[:2],strict=True)]
            values.update(xy_offset=offset)
            checks['relative_position']=near(offset,[sign*1.2,0.],TOL)
    for uid in sorted(set(added)|set(allowed)):
        if uid in b:
            keep[uid+'_clear']=not old.clear(b,[uid],b[uid]['min'],b[uid]['max'])
    result='failed' if not all(checks.values()) else 'met' if all(keep.values()) else 'unverified'
    return prior.explain(dict(outcome=result,required=checks,conservative=keep,added=added,
                              graph=prior.graph_delta(original,m),values=values),proxies)


def edits(key):
    return old.edits(key) if key in old.TYPE else new_edits(key)


def score(key,original,measured):
    return (old.score if key in old.TYPE else score_new)(key,original,measured)


def stimuli():
    jobs=read(OLD/"transfer/inputs.json")["jobs"] + new_jobs()
    require(tuple(j["key"] for j in jobs)==TYPE,"missing transfer stimuli")
    for j in jobs:
        require(digest((T/j["filename"]).read_bytes())==j["sha256"],"stimulus bytes")
    return jobs


def expected_permissions():
    rows=read(OLD/"transfer/truth.json")
    extra=new_permissions()
    require(not set(rows).intersection(extra),"truth key reused")
    return {**rows,**extra}


def base(key):
    folder=T/'baseline'/key
    row=read(folder/'measured.json')
    require(row['sha256']==digest((folder/'candidate.ifc').read_bytes()) and
            row['scene_sha256']==digest((folder/'scene.json').read_bytes()) and
            row['program_sha256']==digest(prior.guest_source([],edits(key)).encode()),"base mismatch")
    return row


def prepare():
    require(not (LAB/'frozen.json').exists() and not (T/'frozen.json').exists(),"study already frozen")
    require(core.DATA==LAB,"wrong isolation path")
    check_policy()
    old.check()
    ready()
    src=OLD/'transfer'
    for path in sorted(src.glob('scene-*.ifc')):
        once(T/path.name,path.read_bytes())
    for key in old.TYPE:
        folder='baseline/'+key
        for file in ('measured.json','candidate.ifc','scene.json'):
            once(T/folder/file,(src/folder/file).read_bytes())
        require(base(key)==old.base(key),"historical baseline changed")

    raw=(T/ORIGINAL).read_bytes()
    script=setup_program()
    if not (T/NEW).exists():
        out,converted,scene=origin.run(script,raw)
        write(T/'conversion.json',dict(source=digest(raw),output=digest(converted),program=digest(script.encode()),
              job_id=out['job_id'],duration_ms=out['duration_ms'],warnings=out['warnings'],scene=digest(scene)))
        once(T/NEW,converted)
    rec=read(T/'conversion.json')
    require(rec['source']==digest(raw) and rec['output']==digest((T/NEW).read_bytes()) and
            rec['program']==digest(script.encode()) and not rec['warnings'],"conversion binding")
    cache={}
    for spec in new_jobs():
        key=spec['key']
        folder=T/'baseline'/key
        raw=(T/spec['filename']).read_bytes()
        src_hash=digest(prior.guest_source([],edits(key)).encode())
        tag=(spec['sha256'],src_hash)
        if (folder/'measured.json').exists():
            m=base(key)
            scene=(folder/'scene.json').read_bytes()
        elif tag in cache:m,scene=cache[tag]
        else:m,scene=prior.measure(raw,[],edits(key))
        require(not m["warnings"] and (m['sha256'],m['program_sha256'])==tag and
                m['scene_sha256']==digest(scene) and set(spec["selected_ids"])<=m["items"].keys(),"base drift")
        cache[tag]=m,scene
        once(folder/'candidate.ifc',raw)
        once(folder/'scene.json',scene)
        write(folder/'measured.json',m)
        require(rec['scene']==digest(scene),"base scene changed")
    check_scene()
    write(T/'inputs.json',dict(jobs=stimuli()))
    write(T/'truth.json',expected_permissions())
    print('Registered',len(stimuli()),'inputs,',len(cache),'guest originals',rec['output'])


def observe(item,trial,old):
    n=trial["attempt"]
    case=item["case"]
    result=dict(attempt=n,status=trial["status"],candidate_sha256=trial.get("candidate_sha256"),
                reviews=len(trial.get("self_observations",[])))
    if not result["candidate_sha256"]:
        return dict(result,outcome="no_ifc")
    runner=trial["runner"]
    require(runner["verification"]["status"]=="passed" and not runner["resource_violation"],"invalid candidate")
    view=LAB/"views"/f"{item['key']}-{n}"
    raw=(view/"candidate.ifc").read_bytes()
    scene=(view/"scene.json").read_bytes()
    require(digest(raw)==result["candidate_sha256"],"candidate drift")
    file=view/"measured.json"
    failure=view/"probe-error.json"
    if not file.exists() and not failure.exists():
        require(raw==vm.read_artifact(runner["job_id"],"candidate.ifc") and
                scene==vm.read_artifact(runner["job_id"],"scene.json"),"source view mismatch")
        try:
            row,independent=prior.measure(raw,old["roots"],edits(case))
        except ValueError as e:
            core.check_isolation()
            if not re.match(r"^Guest [0-9a-f-]{36}\b",str(e)):
                raise
            uid=str(e).split()[1]
            write(failure,dict(error=str(e)[:800],candidate_sha256=digest(raw),input_sha256=old["sha256"],
                               job_id=uid,duration_ms=vm.get_job(uid)["duration_ms"]))
        else:
            require(json.loads(scene)==json.loads(independent),"independent mesh differs")
            row.update(original_scene_sha256=digest(scene),input_sha256=old["sha256"])
            once(view/"measured.scene.json",independent)
            write(file,row)
    if failure.exists():
        issue=read(failure)
        require(issue["candidate_sha256"]==digest(raw) and
                issue["input_sha256"]==old["sha256"],"unbound probe error")
        write(file,dict(unverified=True,sha256=digest(raw),input_sha256=old["sha256"],
                        job_id=issue["job_id"],duration_ms=issue["duration_ms"],error=issue["error"],
                        original_scene_sha256=digest(scene),scene_sha256=None,items={}))
        return dict(result,outcome="unverified",error=issue["error"],measurement_sha256=digest(file.read_bytes()),
                    probe_ms=issue["duration_ms"],unmet=dict(explicit=[],proxy=[],assumptions=[],unverified=["probe"]))
    row=read(file)
    independent=(view/"measured.scene.json").read_bytes()
    require(row["original_scene_sha256"]==digest(scene) and row["sha256"]==digest(raw)
            and row["scene_sha256"]==digest(independent) and json.loads(scene)==json.loads(independent)
            and row["input_sha256"]==old["sha256"]
            and row["program_sha256"]==digest(prior.guest_source(old["roots"],edits(case)).encode()),"unbound view")
    return dict(result,**score(case,old,row),measurement_sha256=digest(file.read_bytes()),probe_ms=row["duration_ms"])


def adjudicate(item,log,choice):
    key,case=item["key"],item["case"]
    require((LAB/"sealed.json").is_file() and item in read(LAB/"frozen.json")["order"],"unsealed decision")
    spec,=[s for s in check() if s["key"]==case]
    folder=LAB/"jobs"/item["job_id"]
    require(log==read(folder/"result.json") and choice==read(folder/"selection.json")
            and log["job_id"]==item["job_id"] and log["finished_at"] and log["status"]!="running"
            and not choice.get("verified_for_approval") and not log.get("verified_for_approval")
            and all(log[k]==spec[k] for k in ("request","revision","selected_ids")),"unbound decision")
    old=base(case)
    require(old["sha256"]==log["input_sha256"]==spec["sha256"],"wrong original")
    rows=[observe(item,t,old) for t in log["attempts"]]
    record=prior.summary(case,log,choice,rows,list(folder.glob("*.py")))
    write(T/"evaluation"/f"{key}.json",record)
    return record


def register():
    check_policy()
    files=[LAB/'policy.json',OLD/'transfer/frozen.json',ROOT/'experiments/minimal16/transfer.py',HERE/'evaluation.md',
           HERE/"transfer.py",HERE/"transfer_guest.py",HERE/"transfer.md",
           ROOT/"experiments/minimal14/transfer.py",ROOT/"experiments/minimal15/transfer.py",
           ROOT/"backend/quality_probes/open_delta.py",ROOT/"backend/sandbox_runner.py",
           T/"inputs.json",T/"truth.json",T/"conversion.json",*sorted(T.glob("scene-*.ifc"))]
    files.extend(sorted(p for p in (T/"baseline").rglob("*") if p.is_file()))
    return dict(files={p.relative_to(ROOT).as_posix():digest(p.read_bytes()) for p in files},
                seeds={"unseen":707,"transfer":606,"new":404},budget=core.LIMITS,options=core.OPTIONS)


def freeze():
    require(not (LAB/"frozen.json").exists() and not (T/"evaluation").exists(),"study already frozen")
    require(read(T/"inputs.json")["jobs"]==stimuli() and read(T/"truth.json")==expected_permissions(),
            "changed inputs")
    for key in TYPE:
        base(key)
    check_scene()
    write(T/"frozen.json",register())
    stamp=digest((T/"frozen.json").read_bytes())
    once(T/"frozen.sha256",stamp.encode())
    print("Transfer frozen",stamp)


def check():
    old.check()
    require((T/"frozen.sha256").read_text("ascii")==digest((T/"frozen.json").read_bytes())
            and read(T/"frozen.json")==register(),"transfer conditions changed")
    return read(T/"inputs.json")["jobs"]


if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("action",choices=("prepare","freeze","check"))
    args=parser.parse_args()
    if args.action=="prepare":
        prepare()
    elif args.action=="freeze":
        freeze()
    else:
        print("Verified",len(check()),"input records")
