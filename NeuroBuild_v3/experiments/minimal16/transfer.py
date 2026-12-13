"""Experiment 16 independent transfer stimuli and post-seal adjudication only."""
from __future__ import annotations

import argparse
import json
from math import prod
import re

from experiments.minimal14 import transfer as origin
from experiments.minimal14.transfer import require, center, near, once
from experiments.minimal15 import transfer as prior
from .protocol import LAB, OLD, ROOT, HERE, read, write, digest, ready, vm, core

T = LAB/"transfer"
TYPE = tuple(f'N{k}' for k in range(1,9)) + tuple(f'D{k}' for k in range(1,7))
TABLE, BENCH, PANEL, FLOOR = prior.TABLE, prior.BENCH, prior.PANEL, prior.FLOOR
TARGET = {PANEL: [-.9,2.135,0.], TABLE: [2.5,1.4,0.], BENCH: [-3.5,1.1,0.]}
NEW = "scene-rearranged.ifc"
TOL = 1e-4

# Evaluation-only material. No dimensions, labels or checker rules go to the agent beyond the request.
SPECS = (
    ([PANEL,TABLE],
     "선택한 실내 칸막이는 보존하고 작업 테이블의 IFC Name을 Draft로 바꿔줘. 그 테이블만 {} X축 양의 방향으로 240 mm 평행이동해줘. 회전과 다른 정보 및 모든 나머지 객체는 그대로 둬.",
     ("초기 로컬", "월드")),
    ([],
     "바닥에 층 소속이 있는 꽉 찬 직육면체 받침 두 개를 별도 객체로 만들어줘. 바닥면 중심은 월드 XY (-2.8, -2.5) m와 (2.8, -2.5) m이고, 그 순서대로 월드 XYZ 크기는 {}야. 기존 물체는 하나도 변경하지 마.",
     ("0.8 × 0.5 × 0.4 m와 0.4 × 0.3 × 0.9 m", "0.4 × 0.3 × 0.9 m와 0.8 × 0.5 × 0.4 m")),
    ([TABLE,BENCH],
     "선택한 두 가구 중 {} 윗면 한가운데에 완전히 맞닿는 꽉 찬 직육면체 표찰 한 개를 올려줘. 월드 X·Y·Z 크기는 160 × 120 × 20 mm이고 같은 층에 속해야 해. 두 가구를 포함한 기존 객체를 전부 보존해.",
     ("작업 테이블","수납 벤치")),
)


def stimuli():
    h=digest((T/NEW).read_bytes())
    jobs=[row for row in read(OLD/"transfer/inputs.json")["jobs"] if row["key"].startswith('N')]
    for n,(ids,prompt,labels) in enumerate(SPECS):
        for j,label in enumerate(labels):
            jobs.append(dict(request=prompt.format(label),selected_ids=ids,filename=NEW,sha256=h,
                             revision="transfer@"+h[:16],key=f'D{2*n+j+1}'))
    require(tuple(j["key"] for j in jobs)==TYPE,"missing transfer stimuli")
    for j in jobs:
        require(digest((T/j["filename"]).read_bytes())==j["sha256"],"stimulus bytes")
    return jobs


def targets(key,items):
    floor=items[FLOOR]["max"][2]
    if key in ("D3","D4"):
        sizes=([.8,.5,.4],[.4,.3,.9])
        if key=="D4":sizes=sizes[::-1]
        return [dict(support=FLOOR,xyz=sz,xy=[x,-2.5],z=floor)
                for x,sz in zip((-2.8,2.8),sizes,strict=True)]
    if key in ("D5","D6"):
        host=TABLE if key=="D5" else BENCH
        return [dict(support=host,xyz=[.16,.12,.02],xy=center(items[host])[:2],z=items[host]["max"][2])]
    return []


def edits(key):
    if key.startswith('N'):return prior.edits(key)
    return {TABLE:dict(delta=[1,0,0],rotation_deg=0,name=True)} if key in ('D1','D2') else {}


def expected_permissions():
    earlier=read(OLD/"transfer/truth.json")
    rows={k:earlier[k] for k in [*(str(n) for n in range(1,6)),*TYPE[:8]]}
    items=base("D3")["items"]
    def fact(s,k,v,u="m",f="world"):
        return dict(subject=s,kind=k,value=v,unit=u,frame=f)
    for key in TYPE[8:]:
        allowed={TABLE:["move","name"]} if key in ('D1','D2') else {}
        if allowed:
            refs=[PANEL]
            facts=[fact(TABLE,'delta',[.24,0.,0.],f=('initial_local' if key=='D1' else 'world')),
                   fact(TABLE,'name','Draft',None,None)]
        else:
            conditions=targets(key,items)
            refs=[] if len(conditions)==2 else [conditions[0]['support']]
            facts=[]
            for num,c in enumerate(conditions,1):
                subject='new'+str(num) if len(conditions)==2 else 'new'
                facts.append(fact(subject,'dimensions',c['xyz']))
                if not refs:facts.append(fact(subject,'xy',c['xy']))
                facts.append(fact(subject,'support',c['support'],None,None))
        rows[key]=dict(allowed=allowed,reference=refs,new=not bool(allowed),ask=False,
                       protected=sorted(set(items)-set(allowed)),facts=facts)
    return rows


def setup_program():
    return origin.PREFIX+"\nlayout="+repr(TARGET)+"\n"+(HERE/"transfer_guest.py").read_text("utf8")


def size(o):
    return [b-a for a,b in zip(o['min'],o['max'],strict=True)]


def clear(items,ignore,low,high):
    return [k for k,v in items.items() if k not in ignore and all(
        min(v['max'][d],high[d])-max(v['min'][d],low[d])>TOL for d in range(3))]


def shifted(goal,vector):
    return [a+b for a,b in zip(goal,vector,strict=True)]


def axis_step(key,table):
    return [.24*r[0] for r in table['matrix'][:3]] if key=='D1' else [.24,0.,0.]


def check_scene(src,dst):
    require(src["roots"]==dst["roots"] and src["schema"]==dst["schema"]=="IFC4"
            and src["scale"]==dst["scale"]==.001,"schema, identities or units changed")
    items=dst["items"]
    require(src["items"].keys()==items.keys(),"physical products changed")
    for k,v in items.items():
        prev=src["items"][k]
        require(all(v[a]==prev[a] for a in ('local','kind','name','storey','closed')) and v["closed"]
                and all(near(u[:3],w[:3]) for u,w in zip(v["matrix"],prev["matrix"],strict=True)),
                "shape or semantics drift")
        if k in TARGET:
            require(near(center(v)[:2]+[v['min'][2]],TARGET[k]) and v["world"]!=prev["world"],"new placement")
            require(not clear(items,[k],v['min'],v['max']),"new layout intersects")
        else:require(prev["world"]==v["world"],"unrequested change")
    table=items[TABLE]
    require(not near(axis_step("D1",table),axis_step("D2",table)),"ambiguous frame test")
    for key in ("D1","D2"):
        step=axis_step(key,table)
        require(not clear(items,[TABLE],shifted(table['min'],step),shifted(table['max'],step)),"no movement room")
    for key in TYPE[10:]:
        for c in targets(key,items):
            lo=[u-w/2 for u,w in zip(c['xy'],c['xyz'][:2],strict=True)]+[c['z']]
            hi=shifted(lo,c['xyz'])
            require(not clear(items,[],lo,hi),"no room for fixture")
            support=items[c['support']]
            lim=[min(a-b,d-e) for a,b,d,e in zip(lo[:2],support['min'][:2],support['max'][:2],hi[:2])]
            require(min(lim)>TOL,"insufficient support margins")
            if c['support']==TABLE:
                # The known input is a rotated rectangular prism. Check all footprint corners in its basis.
                from itertools import product
                for pt in product(*zip(lo[:2],hi[:2])):
                    rel=[x-y for x,y in zip(pt,center(table))]
                    for i,width in enumerate([1.6,.8]):
                        require(abs(sum(table['matrix'][j][i]*rel[j] for j in (0,1))) < width/2-TOL,
                                "rotated support")


def base(key):
    folder=T/'baseline'/key
    row=read(folder/'measured.json')
    require(row['sha256']==digest((folder/'candidate.ifc').read_bytes()) and
            row['scene_sha256']==digest((folder/'scene.json').read_bytes()) and
            row['program_sha256']==digest(prior.guest_source([],edits(key)).encode()),"base mismatch")
    return row


def prepare():
    require(not (LAB/'frozen.json').exists(),"experiment already frozen")
    require(core.DATA==LAB,"wrong isolation path")
    ready()
    prior.check()
    src=OLD/'transfer'
    jobs=read(src/'inputs.json')['jobs']
    for name in sorted({r["filename"] for r in jobs if r["key"].startswith("N")}):
        once(T/name,(src/name).read_bytes())
    raw=(T/'scene-mm.ifc').read_bytes()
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
    for spec in stimuli():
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
        if key.startswith("N"):
            prev=prior.base(key)
            require(all(prev[k]==m[k] for k in ('sha256','scope','items','schema','scale','roots','graph')),
                    "historical baseline changed")
        else:require(rec['scene']==digest(scene),"base scene changed")
    check_scene(base('N3'),base('D1'))
    write(T/'inputs.json',dict(jobs=stimuli()))
    write(T/'truth.json',expected_permissions())
    print('Registered',len(stimuli()),'inputs,',len(cache),'guest originals',rec['output'])


def score(key,old,m):
    if key.startswith("N"):
        return prior.score(key,old,m)
    require(key in TYPE[8:],"invalid transfer key")
    before,items=old["items"],m["items"]
    added=sorted(items.keys()-before.keys())
    expected=targets(key,before)
    mutable={TABLE} if not expected else set()
    checks=dict(
        schema_units=old["schema"]==m["schema"] and old["scale"]==m["scale"],
        existing_ids=before.keys()<=items.keys(),
        count=len(added)==len(expected),
        classes_and_storeys=all(k in items and all(v[x]==items[k][x] for x in ("kind","storey"))
                                for k,v in before.items()),
        rigid=all(k in items and items[k]["closed"] and v["local"]==items[k]["local"]
                  and abs(v["volume"]-items[k]["volume"])<=1e-7
                  and all(near(a[:3],b[:3]) for a,b in zip(v["matrix"],items[k]["matrix"],strict=True))
                  for k,v in before.items()),
        protected=all(k in items and all(v[x]==items[k][x] for x in ("world","matrix","triangle_hash","name"))
                      for k,v in before.items() if k not in mutable))
    keep=dict(protected_graph=old["scope"]==m["scope"] and not m["corrected_prior_links"],
              warnings_absent=not m["warnings"])
    values={}
    proxies=set()
    if mutable:
        keep["same_roots"]=m["roots"]==old["roots"]
        checks["name"]=items.get(TABLE,{}).get("name")=="Draft"
        if TABLE in items:
            a,b=before[TABLE],items[TABLE]
            goal=axis_step(key,a)
            step=prior.displacement(a,b)
            offset=[w[3]-u[3] for u,w in zip(a["matrix"][:3],b["matrix"][:3],strict=True)]
            values.update(center_delta=step,placement_delta=offset,target_world_delta=goal)
            checks.update(shift=near(step,goal,TOL),placement=near(offset,goal,TOL))
    elif checks["count"]:
        ordered=sorted(added,key=lambda k:center(items[k])[0])
        for n,(k,goal) in enumerate(zip(ordered,expected,strict=True),1):
            obj=items[k]
            tag=f"{n}_"
            whd=size(obj)
            pos=center(obj)[:2]+[obj["min"][2]]
            contact=obj["contact_m2"].get(goal["support"],0.)
            values[tag+"geometry"]=dict(goal=goal,id=k,size=whd,bottom_center=pos,
                                         volume=obj["volume"],support=contact,foot_m2=obj["foot_m2"])
            checks[tag+"storey"]=obj["element"] and obj["storey"]==before[TABLE]["storey"]
            checks[tag+"size"]=near(whd,goal["xyz"],TOL)
            checks[tag+"bottom_center"]=near(pos,goal["xy"]+[goal["z"]],TOL)
            checks[tag+"solid"]=obj["closed"] and obj["box_faces"] and abs(obj["volume"]-prod(whd))<=1e-7
            checks[tag+"support"]=obj["foot_m2"]>0 and abs(obj["foot_m2"]-contact)<=1e-7
            proxies.update({tag+"solid",tag+"support"})
    for k in mutable|set(added):
        if k in items:
            keep[k+"_clear"]=not clear(items,[k],items[k]["min"],items[k]["max"])
    outcome="failed" if not all(checks.values()) else "met" if all(keep.values()) else "unverified"
    return prior.explain(dict(outcome=outcome,required=checks,conservative=keep,added=added,
                              graph=prior.graph_delta(old,m),values=values),proxies)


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
    files=[HERE/"transfer.py",HERE/"transfer_guest.py",HERE/"transfer.md",
           ROOT/"experiments/minimal14/transfer.py",ROOT/"experiments/minimal15/transfer.py",
           ROOT/"backend/quality_probes/open_delta.py",ROOT/"backend/sandbox_runner.py",
           T/"inputs.json",T/"truth.json",T/"conversion.json",*sorted(T.glob("scene-*.ifc"))]
    files.extend(sorted(p for p in (T/"baseline").rglob("*") if p.is_file()))
    return dict(files={p.relative_to(ROOT).as_posix():digest(p.read_bytes()) for p in files},
                seeds={"transfer":606,"new":404},budget=core.LIMITS,options=core.OPTIONS)


def freeze():
    require(not (LAB/"frozen.json").exists() and not (T/"evaluation").exists(),"study already frozen")
    require(read(T/"inputs.json")["jobs"]==stimuli() and read(T/"truth.json")==expected_permissions(),
            "changed inputs")
    for key in TYPE:
        base(key)
    check_scene(base("N3"),base("D1"))
    write(T/"frozen.json",register())
    stamp=digest((T/"frozen.json").read_bytes())
    once(T/"frozen.sha256",stamp.encode())
    print("Transfer frozen",stamp)


def check():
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
