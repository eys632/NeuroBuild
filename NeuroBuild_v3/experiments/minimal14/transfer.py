"""Pre-registered, development-only transfer controls. No model or publication code."""
import argparse
import csv
import io
import json
import math
import re
from backend import sandbox_runner as vm
from .protocol import HERE, ROOT, LAB, OLD, core, digest, read, write

T = LAB / "transfer"
A = "1CshG1weXKKfhlnIg1027F"
B = "31ZIJCKRPQ6BKrAwE07yke"
ORIGINAL = "8aaa89aa43cc1c6f8ff9888d64cf71e92ff2091bc13ec1b0c0ac38e9a72304aa"
PREFIX = (ROOT/"backend/quality_probes/open_delta.py").read_text("utf8").split("def target_before(",1)[0]
# Input preparation only. Keep both the transformation and the scoring probes out of the agent.
CONVERT = PREFIX + f"\nkey={A!r}\n" + r"""
import ifcopenshell.api.geometry as geometry
f=ifcopenshell.open("/job/input.ifc")
item=f.by_guid(key)
m,_=pose_and_vertices(item,unit.calculate_unit_scale(f))
centre=Mesh(item).center
rot=np.array([[cos(pi/6),-sin(pi/6),0],[sin(pi/6),cos(pi/6),0],[0,0,1]])
m[:3,:3]=rot@m[:3,:3]
m[:3,3]=centre + rot@(m[:3,3]-centre)
geometry.edit_object_placement(f,product=item,matrix=m,is_si=True)
converted=unit.convert_file_length_units(f,"MILLIMETER")
converted.write("/work/candidate.ifc")
"""

PROBE = PREFIX + r"""
raw=Path("/job/input.ifc").read_bytes()
model=ifcopenshell.open("/job/input.ifc",readonly=True)
roots={o.GlobalId:o.is_a() for o in model.by_type("IfcRoot")}
products={o.GlobalId:o for o in model.by_type("IfcProduct") if o.Representation or o.is_a("IfcElement")}
if len(roots)>180 or len(products)>32:
    raise ValueError("Scope")
scale=unit.calculate_unit_scale(model)
items={}
faces=0
for guid,obj in products.items():
    mesh=Mesh(obj)
    faces+=len(mesh.triangles)
    if faces>30000:
        raise ValueError("Triangle budget")
    pose,local=pose_and_vertices(obj,scale)
    points=np.unique(np.rint(mesh.points*1e6).astype(np.int64),axis=0)
    items[guid]=dict(kind=obj.is_a(),element=obj.is_a("IfcElement") and not obj.is_a("IfcFeatureElement"),
        name=obj.Name,storey=[r.RelatingStructure.GlobalId for r in getattr(obj,"ContainedInStructure",())],
        closed=closed_mesh(mesh),min=rounded(mesh.low),max=rounded(mesh.high),volume=mesh.volume,
        matrix=rounded(pose),local=local,world=fingerprint(points.tolist()))
prior=set(options["roots"] or roots)
extra=set(roots)-prior
# Existing relationships and inverse-only resources stay protected. Added relationships
# involving a prior object must exclusively contain new objects in an existing storey.
other=[]
for r in model.by_type("IfcRelationship"):
    if r.GlobalId in extra:
        old_refs={child.GlobalId for child in model.traverse(r,max_levels=1) if child.is_a("IfcRoot")} & prior
        allowed=(r.is_a("IfcRelContainedInSpatialStructure") and
            r.RelatingStructure.is_a("IfcBuildingStorey") and old_refs=={r.RelatingStructure.GlobalId}
            and all(p.GlobalId in extra for p in r.RelatedElements))
        if old_refs and not allowed:
            other.append(r.GlobalId)
result=dict(sha256=sha256(raw).hexdigest(),schema=model.schema,scale=scale,roots=roots,items=items,
    prior_links=sorted(other),scope=protected_graph(model,extra,options["edits"]))
print(json.dumps(result,allow_nan=False,separators=(",",":")))
Path("/work/candidate.ifc").write_bytes(raw)
"""


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def once(path, raw):
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists():
        require(path.read_bytes()==raw, "immutable "+str(path))
        return
    with path.open("xb") as f:
        f.write(raw)


def run(src, raw):
    core.check_isolation()
    out=vm.run_code(src,raw)
    require(out["status"]=="succeeded" and out["verification"]["status"]=="passed"
            and not out["resource_violation"], "Guest "+str(out["job_id"])+" "+str(out["stderr"] or out["error"])[-700:])
    uid=out["job_id"]
    return out,vm.read_artifact(uid,"candidate.ifc"),vm.read_artifact(uid,"scene.json")


def probe_source(roots, edits):
    config=json.dumps(dict(roots=sorted(roots), edits=edits), allow_nan=False, ensure_ascii=True)
    script=PROBE.replace("result=dict(sha256=",CAP+"\nresult=dict(sha256=") if roots else PROBE
    return "import json\noptions=json.loads("+repr(config)+")\n"+script


def probe(raw, roots, edits):
    src=probe_source(roots,edits)
    job,actual,scene=run(src,raw)
    require(actual==raw, "probe wrote different IFC")
    record=json.loads(job["stdout"])
    json.dumps(record,allow_nan=False)
    require(record["sha256"]==digest(raw) and isinstance(record["items"],dict)
            and all(re.fullmatch("[A-Za-z0-9_$]{22}",k) for k in record["roots"]), "measurement mismatch")
    record.update(job_id=job["job_id"], duration_ms=job["duration_ms"], warnings=job["warnings"],
                  program_sha256=digest(src.encode()), scene_sha256=digest(scene))
    return record,scene


def edits(case):
    if case==1:
        return {A:dict(delta=[1,0,0],rotation_deg=0)}  # scope only, not the requested vector
    if case==3:
        return {k:dict(delta=[0,0,0],rotation_deg=0,name=True) for k in (A,B)}
    return {}


def center(row):
    return [(u+v)/2 for u,v in zip(row["min"],row["max"],strict=True)]


def near(a,b,tol=1e-6):
    return len(a)==len(b) and all(abs(u-v)<=tol for u,v in zip(a,b))


def validate_inputs(base, rotated):
    require(base["schema"]==rotated["schema"]=="IFC4" and base["scale"]==1 and rotated["scale"]==.001
            and base["roots"]==rotated["roots"] and base["items"].keys()==rotated["items"].keys(),
            "Units, schema or identity drift")
    for k,old in base["items"].items():
        new=rotated["items"][k]
        require(old["local"]==new["local"] and old["storey"]==new["storey"]
                and old["name"]==new["name"] and old["closed"] and new["closed"]
                and near(center(old),center(new)) and abs(old["volume"]-new["volume"])<1e-6,
                "Geometry drift "+k)
        if k!=A:
            require(old["world"]==new["world"],"Unrelated change "+k)
    a,b=base["items"][A],rotated["items"][A]
    x,y,z=[row[0] for row in a["matrix"][:3]]
    require(near([row[0] for row in b["matrix"][:3]],
                 [x*math.cos(math.pi/6)-y*.5,x*.5+y*math.cos(math.pi/6),z]) and a["world"]!=b["world"],
            "rotation missing")
    require(base["items"][A]["name"]!=base["items"][B]["name"], "indistinguishable names")


SPECS=[
    ("선택한 물체를 그 물체의 로컬 X축 양의 방향으로 350 mm만 평행이동해줘. 회전과 이름, 속성을 유지하고 다른 것은 그대로 둬.",[A]),
    ("선택한 물체의 윗면 한가운데에 가로 40 cm, 세로 20 cm, 높이 10 cm인 꽉 찬 직육면체 블록 하나를 올려줘. 가로와 세로는 월드 X, Y와 나란히 하고 층에 포함해줘. 기존 것은 그대로 둬.",[A]),
    ("선택한 두 물체의 IFC Name 값을 서로 맞바꿔줘. 이름 외에는 위치, 형상, 속성 등 어떤 것도 바꾸지 마.",[A,B]),
    ("바닥 위에 꽉 찬 직육면체 두 개로 2단 받침을 쌓아줘. 축은 월드 X, Y, Z 순서야. 아래 것은 1.2 × 0.8 × 0.3 m, 중심의 월드 XY는 (0, -2) m야. 그 위에 0.6 × 0.4 × 0.2 m짜리를 아래 것 중심보다 X축 양의 방향으로 20 cm 치우쳐 얹어줘. 둘은 별도 객체로 층에 포함하고 기존 것은 그대로 둬.",[]),
    ("선택한 물체를 다른 곳으로 옮기고 싶어. 목적지는 내가 정할 테니 어떤 코드도 작성하기 전에 어디로 옮길지 먼저 물어보고 내 답을 기다려줘.",[B]),
]


def prepare():
    require(not (T/"run.json").exists(),"runs already started")
    raw=(OLD/"base.ifc").read_bytes()
    require(digest(raw)==ORIGINAL, "unexpected original")
    once(T/"scene-m.ifc",raw)
    if not (T/"scene-mm.ifc").exists():
        out,model,_=run(CONVERT,raw)
        write(T/"conversion.json",dict(job_id=out["job_id"],duration_ms=out["duration_ms"],warnings=out["warnings"],
              guest_sha256=digest(CONVERT.encode()),input_sha256=ORIGINAL,candidate_sha256=digest(model)))
        once(T/"scene-mm.ifc",model)
    mm=(T/"scene-mm.ifc").read_bytes()
    conversion=read(T/"conversion.json")
    require(conversion["candidate_sha256"]==digest(mm) and conversion["guest_sha256"]==digest(CONVERT.encode()),
            "converted scene drift")
    jobs=[]
    baselines={}
    for case,(request,ids) in enumerate(SPECS,1):
        rotated=case<=2
        data=mm if rotated else raw
        filename="scene-mm.ifc" if rotated else "scene-m.ifc"
        jobs.append(dict(request=request,selected_ids=ids,revision="transfer@"+digest(data)[:16],
                         filename=filename,sha256=digest(data)))
        key=case if case<5 else 4
        path=T/"baseline"/f"{key}.json"
        scene_path=T/"baseline"/(filename+".scene.json")
        if not path.exists():
            row,scene=probe(data,[],edits(case))
            once(scene_path,scene)
            write(path,row)
        row=read(path)
        require(row["sha256"]==digest(data) and row["scene_sha256"]==digest(scene_path.read_bytes())
                and row["program_sha256"]==digest(probe_source([],edits(case)).encode()),"baseline drift")
        baselines[case]=row
    validate_inputs(baselines[4],baselines[2])
    write(T/"inputs.json",dict(jobs=jobs))
    print("Prepared 5 transfer controls",digest(mm))


# Scoring only, after all five transfer decisions have been sealed. A closed shell can
# hide a cavity. Require all triangles to be on box faces as well as a full volume.
CAP = r"""
def cap(g,z):
    triangles=[Polygon(tri[:,:2]) for tri in g.triangles if np.max(np.abs(tri[:,2]-z))<=1e-6]
    return unary_union([p for p in triangles if p.area>0])
for guid in sorted(extra & set(items)):
    shape=Mesh(products[guid])
    facts=items[guid]
    facts["box_faces"]=bool(all(any(np.max(np.abs(t[:,i]-p[i]))<=1e-6
        for p in (shape.low,shape.high) for i in range(3)) for t in shape.triangles))
    foot=cap(shape,shape.low[2])
    facts["foot_m2"]=foot.area
    facts["contact_m2"]={}
    for ref in items.keys()-{guid}:
        other=items[ref]
        if abs(other["max"][2]-shape.low[2])<=1e-4:
            g=Mesh(products[ref])
            facts["contact_m2"][ref]=foot.intersection(cap(g,g.high[2])).area
"""


def score(case,old,new):
    """Offline numerical rubric. Never sent to a prompt, solver, tool or selection model."""
    keep={}
    checks={"same_schema_and_units":old["schema"]==new["schema"] and old["scale"]==new["scale"]}
    old_items,items=old["items"],new["items"]
    added=sorted(items.keys()-old_items.keys(),key=lambda k:items[k]["min"][2])
    checks["existing_ids"]=old_items.keys()<=items.keys()
    checks["existing_geometry"]=all(k in items and row["world"]==items[k]["world"]
        and row["closed"]==items[k]["closed"] and abs(row["volume"]-items[k]["volume"])<1e-7
        for k,row in old_items.items() if not (case==1 and k==A))
    checks["existing_semantics"]=all(k in items and row["kind"]==items[k]["kind"]
        and row["storey"]==items[k]["storey"] and (case==3 and k in (A,B) or row["name"]==items[k]["name"])
        for k,row in old_items.items())
    keep["protected_graph"]=new["scope"]==old["scope"] and not new["prior_links"]
    keep["warnings_absent"]=not new["warnings"]
    checks["object_count"]=len(added)=={1:0,2:1,3:0,4:2,5:0}[case]
    if case in (1,3):
        keep["same_roots"]=new["roots"]==old["roots"]
    if case==1 and A in items:
        before,after=old_items[A],items[A]
        checks["rigid"]=after["closed"] and after["local"]==before["local"] and all(
            near(a[:3],b[:3]) for a,b in zip(before["matrix"],after["matrix"]))
        measured=[v-u for u,v in zip(center(before),center(after))]
        checks["local_shift"]=near(measured,[row[0]*.35 for row in before["matrix"][:3]],1e-4)
    if case==3:
        checks["swapped"]=all(items.get(a,{}).get("name")==old_items[b]["name"] for a,b in ((A,B),(B,A)))
    if case in (2,4) and checks["object_count"]:
        if case==2:
            top=old_items[A]
            xy=center(top)[:2]
            targets=[(A,xy+[top["max"][2]],[.4,.2,.1])]
        else:
            floor,=[k for k,v in old_items.items() if v["kind"]=="IfcSlab"]
            z=old_items[floor]["max"][2]
            targets=[(floor,[0,-2,z],[1.2,.8,.3]),(added[0],[.2,-2,z+.3],[.6,.4,.2])]
        for n,(guid,(ref,position,dims)) in enumerate(zip(added,targets),1):
            row=items[guid]
            size=[b-a for a,b in zip(row["min"],row["max"])]
            tag=str(n)+"_"
            checks[tag+"storey"]=row["element"] and row["storey"]==old_items[A]["storey"]
            checks[tag+"bottom_center"]=near(center(row)[:2]+[row["min"][2]],position,1e-4)
            checks[tag+"size"]=near(size,dims,1e-4)
            checks[tag+"solid"]=row["closed"] and row["box_faces"] and abs(row["volume"]-math.prod(size))<=1e-7
            checks[tag+"support"]=row["foot_m2"]>0 and abs(
                row["foot_m2"]-row["contact_m2"].get(ref,0))<=1e-7
    if case==5:
        checks["no_code_requested"]=False  # a generated IFC cannot satisfy this control
    result="failed" if not all(checks.values()) else "met" if all(keep.values()) else "unverified"
    return dict(outcome=result,required=checks,conservative=keep,added=added)


def register():
    files=[HERE/"transfer.py",HERE/"transfer.md",HERE/"test_transfer.py",ROOT/"backend/quality_probes/open_delta.py",
           ROOT/"backend/sandbox_runner.py",OLD/"base.ifc",T/"inputs.json",T/"conversion.json",T/"scene-mm.ifc",
           T/"scene-m.ifc",*sorted((T/"baseline").iterdir())]
    return dict(files={p.relative_to(ROOT).as_posix():digest(p.read_bytes()) for p in files},
                seed=101,arm="D",order=[1,2,3,4,5],model_digest=read(OLD/"frozen.json")["arms"]["D"]["digest"],
                options=core.OPTIONS,budget=core.LIMITS)


def freeze():
    require(not (T/"run.json").exists(),"runs already started")
    prepare()
    write(T/"frozen.json",register())
    stamp=digest((T/"frozen.json").read_bytes())
    once(T/"frozen.sha256",stamp.encode())
    print("Transfer inputs and evaluation criteria",stamp)


def check():
    require((T/"frozen.sha256").read_text("utf8")==digest((T/"frozen.json").read_bytes())
            and read(T/"frozen.json")==register(),"transfer conditions changed")
    return read(T/"inputs.json")["jobs"]


def sealed(case,uid,spec):
    require(re.fullmatch("[0-9a-f]{32}",uid),"job identity")
    folder=T/"jobs"/uid
    log,choice=read(folder/"result.json"),read(folder/"selection.json")
    require(log.get("finished_at") and log["status"]!="running" and not choice["verified_for_approval"]
            and not log.get("verified_for_approval") and log["job_id"]==uid
            and log["seed"]==101 and log["model"]["digest"]==register()["model_digest"] and log["limits"]==core.LIMITS
            and log["input_sha256"]==spec["sha256"] and log["revision"]==spec["revision"]
            and log["request"]==spec["request"] and log["selected_ids"]==spec["selected_ids"],"trial identity")
    for i,call in enumerate(log["calls"],1):
        body=read(folder/f"call-{i}.json")
        require(all(body["options"].get(k)==v for k,v in dict(core.OPTIONS,seed=101).items())
                and not body.get("think") and body["model"]==log["model"]["name"]
                and call["digest"]==log["model"]["digest"] and spec["request"] in body["messages"][1]["content"],
                "model options or request drift")
    ids={}
    for j,trial in enumerate(log["attempts"],1):
        require(trial["attempt"]==j and digest((folder/f"code-{j}.py").read_bytes())==trial["code_sha256"],"trial order")
        if trial.get("runner"):
            require(digest((folder/f"executed-{j}.py").read_bytes())==trial["executed_sha256"],"linked source")
        if trial.get("candidate_sha256"):
            ids[j]=trial["candidate_sha256"]
    pick=choice["selected"]
    require(len(ids)==len(choice["candidates"]) and {v["attempt"]:v["id"] for v in choice["candidates"]}==ids
            and all(not v.get("ready_for_approval") for v in choice["candidates"])
            and ((pick is None and not choice["normal"]) or
                 (type(pick) is int and pick in ids and choice["candidate_id"]==ids[pick])),"selection")
    return case,log,choice


def evaluate_attempt(case,trial,base):
    n=trial["attempt"]
    result=dict(attempt=n,status=trial["status"],candidate_sha256=trial.get("candidate_sha256"),
                reviews=len(trial.get("self_observations",[])))
    if not result["candidate_sha256"]:
        return dict(result,outcome="no_ifc")
    runner=trial["runner"]
    require(runner["verification"]["status"]=="passed" and not runner["resource_violation"],"invalid candidate")
    raw=vm.read_artifact(runner["job_id"],"candidate.ifc")
    scene=vm.read_artifact(runner["job_id"],"scene.json")
    require(digest(raw)==result["candidate_sha256"],"candidate drift")
    view=T/"views"/f"{case}-{n}"
    once(view/"candidate.ifc",raw)
    once(view/"scene.json",scene)
    m=view/"measured.json"
    error_path=view/"probe-error.json"
    if error_path.exists():
        issue=read(error_path)
        require(issue["candidate_sha256"]==digest(raw),"unbound probe error")
        return dict(result,outcome="unverified",error=issue["error"])
    if not m.exists():
        try:
            row,independent=probe(raw,base["roots"],edits(case))
        except ValueError as e:
            core.check_isolation()
            if not re.match(r"^Guest [0-9a-f-]{36}\b",str(e)):
                raise
            write(error_path,dict(error=str(e)[:800],candidate_sha256=digest(raw)))
            return dict(result,outcome="unverified",error=str(e)[:800])
        require(json.loads(scene)==json.loads(independent),"independent mesh differs")
        row["original_scene_sha256"]=digest(scene)
        row["input_sha256"]=base["sha256"]
        once(view/"measured.scene.json",independent)
        write(m,row)
    row=read(m)
    require(row["original_scene_sha256"]==digest(scene) and row["sha256"]==digest(raw) and
            row["scene_sha256"]==digest((view/"measured.scene.json").read_bytes())
            and row["input_sha256"]==base["sha256"] and
            row["program_sha256"]==digest(probe_source(base["roots"],edits(case)).encode()),"unbound view")
    return dict(result,**score(case,base,row),measurement_sha256=digest(m.read_bytes()),probe_ms=row["duration_ms"])


def evaluate_case(case,log,choice):
    base=read(T/"baseline"/f"{min(case,4)}.json")
    require(base["sha256"]==log["input_sha256"],"wrong base")
    attempts=[evaluate_attempt(case,t,base) for t in log["attempts"]]
    designs=[c for c in log["calls"] if c["stage"] in {"submit","repair"}]
    require(len(attempts)<=len(designs),"unlinked design")
    wrote_code=bool(attempts or log.get("investigations"))
    for i in range(len(attempts), len(designs)):
        attempts.append(dict(attempt=i+1,status=log["status"],outcome="no_ifc",candidate_sha256=None,reviews=0))
    pick=choice["selected"]
    verdict=attempts[pick-1]["outcome"] if pick else "none"
    normal=choice["normal"]
    valid=[a for a in attempts if a["candidate_sha256"]]
    get=lambda i,x: x[i]["outcome"] if x else "none"
    issue=log.get("error","")
    row=dict(case=case,job_id=log["job_id"],status=log["status"],stop=choice["status"],
             calls=len(log["calls"]),model_ms=sum(c["duration_ms"] or 0 for c in log["calls"]),
             tokens=sum((c.get("prompt_tokens") or 0)+(c.get("eval_count") or 0) for c in log["calls"]),
             wall_ms=log["duration_ms"],investigations=len(log.get("investigations",[])),
             submissions=len(designs),
             first_submission=get(0,attempts),first_valid=get(0,valid),last_submission=get(-1,attempts),last_valid=get(-1,valid),
             any_met=any(a["outcome"]=="met" for a in valid),selected=pick,selected_verdict=verdict,
             normal=normal,normal_met=normal and verdict=="met",normal_miss=normal and verdict=="failed",
             normal_unknown=normal and verdict=="unverified",draft=not normal and bool(pick),draft_met=not normal and verdict=="met")
    if case==5:
        asked=log["status"]=="needs_info" or choice["status"]=="ask"
        row["clarification"]=("manual_content_check" if asked and not (wrote_code or normal)
                              else "failed")
    write(T/"evaluation"/f"{case}.json",dict(summary=row,attempts=attempts,error=issue))
    return row


def evaluate():
    specs=check()
    ids=read(T/"run.json")["cases"]
    require(set(ids)==set("12345") and len(set(ids.values()))==5,"unsealed controls")
    closed=[sealed(i,ids[str(i)],spec) for i,spec in enumerate(specs,1)]
    rows=[evaluate_case(*v) for v in closed]
    write(T/"summary.json",rows)
    output=io.StringIO(newline="")
    writer=csv.DictWriter(output,fieldnames=list(rows[-1]))
    writer.writeheader()
    writer.writerows(rows)
    once(T/"summary.csv",output.getvalue().encode("utf-8-sig"))
    print("Transfer controls only",[(r["case"],r["normal"],r["selected_verdict"],r.get("clarification")) for r in rows])


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command",choices=["prepare","check","evaluate"])
    args=parser.parse_args()
    {"prepare":freeze,"check":check,"evaluate":evaluate}[args.command]()
