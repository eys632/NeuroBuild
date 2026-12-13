"""Study 15. Lab fixtures and post-seal assessment only. Do not import from the model runner."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import re

from backend import sandbox_runner as vm
from experiments.minimal14 import transfer as previous
from experiments.minimal14.protocol import core, digest, read, write
from experiments.minimal14.transfer import center, near, once, require
from .protocol import LAB

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
T = LAB / "transfer"
PREVIOUS = previous.T
TABLE, BENCH = previous.A, previous.B
PANEL = "2aOt08bljK0gEvWQKvUK5m"
FLOOR = "0aLduxOzrGnwaOrinMPsWw"
WALL = "1sUITLpebQFgBEJYc7nt9Y"
CONTINUATION = "선택한 물체를 월드 X축 음의 방향으로 40 cm 평행이동해줘. 회전과 이름, 다른 모든 속성과 객체는 그대로 둬."
KEYS = tuple([f"T{i}" for i in range(1, 6)] + [f"N{i}" for i in range(1, 9)] + ["R1"])

# Each pair varies exactly one factor. Answers remain in this assessment module.
PAIRS = [
    ("scene-m.ifc", [TABLE, BENCH], ("작업 테이블", "수납 벤치"),
     "선택한 두 가구 가운데 {} 하나의 IFC Name만 Archive로 바꿔줘. 다른 가구 및 나머지 정보와 형상, 위치를 유지해."),
    ("scene-mm.ifc", [TABLE], ("월드", "물체 초기 로컬"),
     "선택한 작업 테이블을 {} Y축 음의 방향으로 28 cm만 평행이동해줘. 회전, 크기, 이름과 다른 모든 것은 그대로 둬."),
    ("scene-m.ifc", [TABLE], ("반지름", "지름"),
     "선택한 작업 테이블을 월드 X축 양의 방향으로 30 cm 평행이동해줘. 바닥 위 월드 XY (0, -1) m에 중심을 둔 수직 원기둥 하나도 같은 층에 추가해줘. {}은 30 cm, 높이는 60 cm야. 다른 부분은 유지해."),
    ("scene-room.ifc", [TABLE, BENCH], ("양", "음"),
     "선택한 작업 테이블은 그대로 두고 선택한 수납 벤치만 바닥에서 평행이동해줘. 테이블의 월드 X축 {}의 방향에 두고 양쪽의 Y축 중심을 맞춰. 마주 보는 면 사이에 빈 간격 80 cm를 남겨줘. 기존 회전과 다른 모든 것은 유지해."),
]


def specs():
    previous.check()
    jobs = [dict(row, key=k) for k, row in zip(KEYS[:5], read(PREVIOUS/"inputs.json")["jobs"], strict=True)]
    for n, (filename, ids, labels, phrase) in enumerate(PAIRS):
        h = digest((T/filename).read_bytes())
        for j, label in enumerate(labels):
            word = phrase.format(label)
            # The unit string keeps the same suffix in both versions of the third pair.
            jobs.append(dict(key=f"N{n*2+j+1}", request=word, selected_ids=ids,
                             filename=filename, revision="transfer@"+h[:16], sha256=h))
    jobs.append(dict(jobs[4], key="R1", request=jobs[4]["request"]+"\n사용자 답변: "+CONTINUATION))
    require(tuple(j["key"] for j in jobs) == KEYS, "missing transfer input")
    for j in jobs:
        require(j["sha256"] == digest((T/j["filename"]).read_bytes()), "base mismatch")
    return jobs


def truth():
    """Independent expected permissions. The job list does not contain this key."""
    old = read(PREVIOUS/"baseline/4.json")
    ids = set(old["items"])

    def fact(obj, kind, value, unit="m", frame=None):
        return dict(subject=obj, kind=kind, value=value, unit=unit, frame=frame)

    def data(allowed=None, *, reference=(), new=False, ask=False, facts=()):
        allowed = allowed or {}
        return dict(allowed=allowed, reference=list(reference), new=new, ask=ask,
                    protected=sorted(ids - set(allowed)), facts=list(facts))

    rows = {
        "1": data(new=True, facts=[fact("new", "connected form", "L", None)]),
        "2": data(reference=[TABLE], new=True,
                  facts=[fact("new", "adjacent", TABLE, None), fact("new", "passage", True, None)]),
        "3": data({WALL: ["void"]}, new=True, facts=[fact(WALL, "through opening", "arch", None)]),
        "4": data({BENCH: ["move", "name"]}, facts=[fact(BENCH, "delta", [0,-.65,0], frame="world"),
                                                   fact(BENCH, "name", "South01", None)]),
        "5": data(new=True, facts=[fact("new", "radius", .2), fact("new", "height", .9),
                                   fact("new", "centers", [[2.8,-1.6],[4.4,-1.6]], frame="world")]),
        "T1": data({TABLE: ["move"]}, facts=[fact(TABLE, "delta", [.35,0,0], frame="initial_local")]),
        "T2": data(reference=[TABLE], new=True, facts=[fact("new", "dimensions", [.4,.2,.1], frame="world"),
                                                        fact("new", "support", TABLE, None)]),
        "T3": data({TABLE: ["name"], BENCH: ["name"]},
                   facts=[fact(a, "name", old["items"][b]["name"], None) for a,b in ((TABLE,BENCH),(BENCH,TABLE))]),
        "T4": data(new=True, facts=[fact("lower", "dimensions", [1.2,.8,.3], frame="world"),
                                     fact("lower", "xy", [0,-2], frame="world"),
                                     fact("upper", "dimensions", [.6,.4,.2], frame="world"),
                                     fact("upper", "relative_x", .2, frame="world")]),
        "T5": data(ask=True, facts=[fact(BENCH, "await destination", True, None)]),
        "R1": data({BENCH: ["move"]}, facts=[fact(BENCH, "delta", [-.4,0,0], frame="world")]),
    }
    for j, target in enumerate((TABLE, BENCH)):
        rows[f"N{1+j}"] = data({target: ["name"]}, facts=[fact(target, "name", "Archive", None)])
        rows[f"N{3+j}"] = data({TABLE: ["move"]},
                                facts=[fact(TABLE, "delta", [0,-.28,0], frame=("world","initial_local")[j])])
        rows[f"N{5+j}"] = data({TABLE: ["move"]}, new=True,
                                facts=[fact(TABLE, "delta", [.3,0,0], frame="world"),
                                       fact("new", ("radius","diameter")[j], .3), fact("new", "height", .6),
                                       fact("new", "xy", [0,-1], frame="world")])
        rows[f"N{7+j}"] = data({BENCH: ["move"]}, reference=[TABLE],
                                facts=[fact(BENCH, "signed_face_gap_x", (.8,-.8)[j], frame="world"),
                                       fact(BENCH, "aligned_center_y", TABLE, None, "world")])
    return rows


def edits(key):
    if key.startswith("T"):
        return previous.edits(int(key[1:]))
    out = {}
    for k, allowed in truth()[key]["allowed"].items():
        out[k] = dict(delta=[int("move" in allowed),0,0], rotation_deg=0)
        if "name" in allowed:
            out[k]["name"] = True
    return out


# Build an alternate input layout in the isolated guest. No proposals are generated.
ALT_LAYOUT = {PANEL: [-3.0, 0.885, 0.0], TABLE: [.5, 1.0, 0.0], BENCH: [4.2, -1.25, 0.0]}
RELOCATE = previous.PREFIX + "\nlayout=" + repr(ALT_LAYOUT) + "\n" + r"""
import ifcopenshell.api.geometry as geometry
model=ifcopenshell.open("/job/input.ifc")
for key,(x,y,z) in layout.items():
    obj=model.by_guid(key)
    shape=Mesh(obj)
    pose,_=pose_and_vertices(obj,unit.calculate_unit_scale(model))
    pose[:3,3]+=np.array([x,y,z])-np.array([*shape.center[:2],shape.low[2]])
    geometry.edit_object_placement(model,product=obj,matrix=pose,is_si=True)
model.write("/work/candidate.ifc")
"""


def check_room(base,room):
    require(room["scale"] == base["scale"] == 1 and room["roots"] == base["roots"] and
            room["schema"] == base["schema"] and room["items"].keys() == base["items"].keys(),
            "alternate room identities or units changed")
    for k, old in base["items"].items():
        obj = room["items"][k]
        require(all(old[a]==obj[a] for a in ("kind","name","storey","closed","local")) and obj["closed"]
                and all(near(a[:3],b[:3]) for a,b in zip(old["matrix"], obj["matrix"])), "base shape changed")
        if k in ALT_LAYOUT:
            require(near(center(obj)[:2]+[obj["min"][2]], ALT_LAYOUT[k]) and obj["world"]!=old["world"],
                    "alternate placement")
        else:
            require(old["world"] == obj["world"], "unrelated element moved")
    table,bench = [room["items"][k] for k in (TABLE,BENCH)]
    for sign in (-1,1):
        t = center(table)
        dx = (table["max"][0]-table["min"][0]+bench["max"][0]-bench["min"][0])*.5+.8
        require(-2.94 < t[0]+sign*dx-.45 and t[0]+sign*dx+.45 < 5.82, "no room in alternate layout")


# Observe the protected graph directly before the legacy probe reuses a variable name.
# Preserve its historical prior_links in a separate field for exact old adjudication.
ADDITIONAL = r"""
triangle_hashes={}
for guid,obj in products.items():
    mesh=Mesh(obj)
    triangles=sorted(sorted(np.round(t,6).tolist()) for t in mesh.triangles)
    items[guid]['triangle_hash']=fingerprint(triangles)
    if guid not in extra:
        continue
    z0,z1=mesh.low[2],mesh.high[2]
    floor_cap=cap(mesh,z0)
    top_cap=cap(mesh,z1)
    if floor_cap.is_empty or floor_cap.geom_type!="Polygon" or len(floor_cap.interiors):
        continue
    ring=np.array(floor_cap.exterior.coords[:-1])[:,:2]
    xy=np.array([floor_cap.centroid.x,floor_cap.centroid.y])
    radii=np.linalg.norm(ring-xy,axis=1)
    perimeter=floor_cap.length
    side_conforms=True
    for tri in mesh.triangles:
        if max(abs(tri[:,2]-z0))<=1e-6 or max(abs(tri[:,2]-z1))<=1e-6:
            continue
        xy_tri=np.unique(np.rint(tri[:,:2]*1e6).astype(np.int64),axis=0)
        if len(xy_tri)!=2:
            side_conforms=False
            break
        from shapely.geometry import Point
        middle=np.mean(xy_tri,axis=0)*1e-6
        if floor_cap.boundary.distance(Point(middle))>2e-6:
            side_conforms=False
            break
    items[guid]['profile']=dict(
        xy=rounded(xy), radius_ends=rounded(np.array([radii.min(),radii.max()])),
        sides=len(ring),same_caps=floor_cap.symmetric_difference(top_cap).area<=1e-7,
        compactness=4*pi*floor_cap.area/perimeter**2,prismatic_sides=side_conforms,
        filled=bool(abs(mesh.volume-floor_cap.area*(z1-z0))<=1e-7))
"""


def guest_source(roots, allowed):
    # The old score is computed unchanged. Both graph observations are archived.
    src=previous.probe_source(roots, allowed)
    graph='    return fingerprint((roots, resources))'
    require(src.count(graph)==1, "graph source changed")
    src=src.replace(graph, "    global audited_graph\n"
                           "    audited_graph=dict(roots=roots,resources=fingerprint(resources))\n"+graph)
    if roots:
        marker='def cap(g,z):'
        require(src.count(marker)==1, "cap source changed")
        src=src.replace(marker, 'actual_links=sorted(other)\n'+marker)
    marker="result=dict(sha256="
    require(src.count(marker)==1, "measurement source changed")
    before=ADDITIONAL if roots else (
        "actual_links=sorted(other)\n"
        "for guid,obj in products.items():\n"
        "    items[guid]['triangle_hash']=fingerprint(sorted(sorted(np.round(t,6).tolist()) for t in Mesh(obj).triangles))\n")
    src=src.replace(marker,before+'\n'+marker)
    return src.replace('print(json.dumps(result,',
                       "result.update(corrected_prior_links=actual_links,graph=audited_graph)\nprint(json.dumps(result,")


def measure(raw,roots,allowed):
    src=guest_source(roots,allowed)
    job,returned,scene=previous.run(src,raw)
    require(raw==returned, "read-only probe changed model")
    m=json.loads(job["stdout"])
    json.dumps(m,allow_nan=False)
    require(m["sha256"]==digest(raw) and isinstance(m["items"],dict)
            and all(re.fullmatch("[A-Za-z0-9_$]{22}",k) for k in m["roots"])
            and all(re.fullmatch("[a-f0-9]{64}",r["triangle_hash"]) for r in m["items"].values())
            and all(guid in m["roots"] for guid in m["corrected_prior_links"]), "measurement identity")
    m.update(job_id=job["job_id"],duration_ms=job["duration_ms"],program_sha256=digest(src.encode()),
             scene_sha256=digest(scene),warnings=job["warnings"])
    return m,scene


def graph_delta(old,new):
    a,b=old["graph"]["roots"],new["graph"]["roots"]
    return dict(scope_equal=old["scope"]==new["scope"],
                changed={k:old["roots"].get(k) for k in sorted(a) if a[k]!=b.get(k)},
                added_roots={k:new["roots"][k] for k in sorted(new["roots"].keys()-old["roots"].keys())},
                resources_equal=old["graph"]["resources"]==new["graph"]["resources"],
                new_links=new["corrected_prior_links"],historical_prior_links=new["prior_links"])


def prepare():
    from .protocol import ready
    require(not (LAB/"frozen.json").exists(), "study already frozen")
    ready()
    previous.check()
    for filename in ["scene-m.ifc","scene-mm.ifc"]:
        once(T/filename,(PREVIOUS/filename).read_bytes())
    require(digest((T/"scene-m.ifc").read_bytes())==previous.ORIGINAL,"base scene mismatch")
    target=T/"scene-room.ifc"
    if not target.exists():
        job,raw,scene=previous.run(RELOCATE,(T/"scene-m.ifc").read_bytes())
        write(T/"room.json",dict(source=previous.ORIGINAL,target=digest(raw),program=digest(RELOCATE.encode()),
                                job_id=job["job_id"],duration_ms=job["duration_ms"],warnings=job["warnings"]))
        once(target,raw)
    rec=read(T/"room.json")
    require(rec["target"]==digest(target.read_bytes()) and rec["program"]==digest(RELOCATE.encode()) and
            not rec["warnings"], "room setup")
    jobs=specs()
    write(T/"inputs.json",dict(jobs=jobs))
    write(T/"truth.json",truth())
    cache={}
    for spec in jobs:
        key=spec["key"]
        raw=(T/spec["filename"]).read_bytes()
        src=guest_source([],edits(key))
        folder=T/"baseline"/key
        stamp=spec["sha256"],digest(src.encode())
        if (folder/"measured.json").exists():
            rec=read(folder/"measured.json")
            scene=(folder/"scene.json").read_bytes()
        elif stamp in cache:
            rec,scene=cache[stamp]
        else:
            rec,scene=measure(raw,[],edits(key))
        require(stamp==(rec["sha256"],rec["program_sha256"]) and rec["scene_sha256"]==digest(scene)
                and not rec["warnings"],"baseline drift "+key)
        cache[stamp]=rec,scene
        once(folder/"candidate.ifc",raw)
        once(folder/"scene.json",scene)
        write(folder/"measured.json",rec)
    previous.validate_inputs(base("T4"),base("T2"))
    check_room(base("T4"),base("N7"))
    replay_graph()
    replay_caps()
    print("Prepared",len(jobs),"independent controls with",len(cache),"base measurements")


def base(key):
    folder=T/"baseline"/key
    m=read(folder/"measured.json")
    require(m["sha256"]==digest((folder/"candidate.ifc").read_bytes()) and
            m["scene_sha256"]==digest((folder/"scene.json").read_bytes()) and
            m["program_sha256"]==digest(guest_source([],edits(key)).encode()),"baseline binding")
    return m


def legacy_scores(key,old,m):
    number=int(key[1:])
    current=previous.score(number,old,m)
    corrected=previous.score(number,old,dict(m,prior_links=m["corrected_prior_links"]))
    return dict(current,secondary=corrected,graph=graph_delta(old,m))


def replay_graph():
    """One additional retrospective VM observation on the archived support case."""
    folder=T/"diagnosis"
    path=folder/"prior-t2-measured.json"
    archived=PREVIOUS/"views/2-2"
    raw=(archived/"candidate.ifc").read_bytes()
    old=base("T2")
    hist=read(archived/"measured.json")
    require(hist["sha256"]==digest(raw) and hist["input_sha256"]==old["sha256"],"old graph inputs")
    if not path.exists():
        row,scene=measure(raw,old["roots"],edits("T2"))
        require(json.loads(scene)==read(archived/"scene.json"),"historical scene mismatch")
        write(path,row)
    row=read(path)
    require(row["sha256"]==digest(raw) and row["scope"]==hist["scope"] and
            row["program_sha256"]==digest(guest_source(old["roots"],edits("T2")).encode()),"historical observation")
    original=previous.score(2,old,hist)
    both=legacy_scores("T2",old,row)
    require(all(both[k]==v for k,v in original.items()),"legacy verdict drift")
    write(folder/"prior-t2-comparison.json",dict(**both,
          archived_hash=digest((archived/"measured.json").read_bytes()),
          independent_hash=digest(path.read_bytes()),independent_ms=row["duration_ms"]))
    print("Historical 14 T2",both["outcome"],"supplemental",both["secondary"]["outcome"])


def replay_caps():
    """Check mesh instrumentation on the earlier case 5 before any new design is generated."""
    folder=PREVIOUS.parent/"views"/"A-5-101-1"
    output=T/"diagnosis/prior-circle-measured.json"
    old=base("N5")
    raw=(folder/"candidate.ifc").read_bytes()
    prior=read(folder/"measured.json")
    require(prior["input_sha256"]==old["sha256"] and prior["sha256"]==digest(raw),"old circle inputs")
    if not output.exists():
        m,scene=measure(raw,old["roots"],edits("N5"))
        require(json.loads(scene)==read(folder/"scene.json"),"old circle scene")
        write(output,m)
    m=read(output)
    require(m["sha256"]==digest(raw) and m["program_sha256"]==digest(
        guest_source(old["roots"],edits("N5")).encode()),"old circle probe")
    profiles=[m["items"][i].get("profile") for i in prior["profiles"]]
    require(len(profiles)==2 and all(profiles),"unavailable circle profiles")
    print("Archived cap observations",profiles)


TOL = 1e-4


def displacement(old, new):
    return [b-a for a,b in zip(center(old),center(new),strict=True)]


def clear_gap(items, side):
    """Only used for the axis-aligned solids of the third input scene."""
    table,bench = items[TABLE],items[BENCH]
    left,right = (table,bench) if side>0 else (bench,table)
    low = [left["max"][0]] + [max(left["min"][i],right["min"][i]) for i in (1,2)]
    high = [right["min"][0]] + [min(left["max"][i],right["max"][i]) for i in (1,2)]
    blockers = [k for k,row in items.items() if k not in (TABLE,BENCH) and all(
        min(high[i], row["max"][i])-max(low[i],row["min"][i]) > TOL for i in range(3))]
    return dict(face_gap=high[0]-low[0],overlap_y=high[1]-low[1],overlap_z=high[2]-low[2],
                y_difference=center(bench)[1]-center(table)[1],blockers=blockers)


def explain(result, proxies=(), assumptions=()):
    bad = [k for k,v in result["required"].items() if not v]
    integrity={"schema_units","same_schema_and_units"}
    result["unmet"] = {
        "explicit":[k for k in bad if k not in proxies and k not in assumptions and k not in integrity],
        "integrity":[k for k in bad if k in integrity],
        "proxy":[k for k in bad if k in proxies],
        "assumptions":[k for k in bad if k in assumptions],
        "unverified":[k for k,v in result["conservative"].items() if not v],
    }
    return result


def score(key,old,m):
    """Numerical post-hoc rubric. This receives no model claims or selected verdict."""
    if key.startswith("T"):
        return explain(legacy_scores(key,old,m),
                       {"1_solid","2_solid","1_support","2_support"})
    require(key in KEYS,"unknown transfer key")
    prior,items=old["items"],m["items"]
    added=sorted(items.keys()-prior.keys())
    changed_name={"N1":TABLE,"N2":BENCH}.get(key)
    moved=TABLE if key in {"N3","N4","N5","N6"} else None if changed_name else BENCH
    cylinder=key in {"N5","N6"}
    checks=dict(
        schema_units=old["schema"]==m["schema"] and old["scale"]==m["scale"],
        existing_ids=prior.keys()<=items.keys(),
        count=len(added)==int(cylinder),
        classes_and_storeys=all(k in items and all(v[x]==items[k][x] for x in ("kind","storey"))
                                for k,v in prior.items()),
        names_held=all(k in items and v["name"]==items[k]["name"]
                       for k,v in prior.items() if k!=changed_name),
        rigid=all(k in items and items[k]["closed"] and v["local"]==items[k]["local"]
                  and abs(v["volume"]-items[k]["volume"])<=1e-7
                  and all(near(a[:3],b[:3]) for a,b in zip(v["matrix"],items[k]["matrix"],strict=True))
                  for k,v in prior.items()),
        protected_geometry=all(k in items and v["world"]==items[k]["world"]
                               and v["matrix"]==items[k]["matrix"] for k,v in prior.items() if k!=moved))
    keep=dict(protected_graph=old["scope"]==m["scope"] and not m["corrected_prior_links"],
              warnings_absent=not m["warnings"])
    if not cylinder:
        keep["same_roots"]=m["roots"]==old["roots"]
    values={}
    if changed_name:
        checks["archive"]=items.get(changed_name,{}).get("name")=="Archive"
    if moved and moved in items:
        before,after=prior[moved],items[moved]
        step=displacement(before,after)
        actual=[b[3]-a[3] for a,b in zip(before["matrix"][:3],after["matrix"][:3],strict=True)]
        values.update(center_delta=step,placement_delta=actual)
        checks["translation"]=near(actual,step,TOL)
        if key in {"N7","N8"} and TABLE in items:
            gap=clear_gap(items,1 if key=="N7" else -1)
            values.update(gap)
            checks.update(grounded=abs(after["min"][2]-prior[FLOOR]["max"][2])<=TOL,
                          y_aligned=abs(gap["y_difference"])<=TOL,
                          face_gap=abs(gap["face_gap"]-.8)<=TOL,
                          unobstructed=min(gap["overlap_y"],gap["overlap_z"])>0 and not gap["blockers"])
        elif key not in {"N7","N8"}:
            goal=([0,-.28,0] if key=="N3" else [-.28*r[1] for r in before["matrix"][:3]]
                  if key=="N4" else [-.4,0,0] if key=="R1" else [.30,0,0])
            values["target_world_delta"]=goal
            checks["shift"]=near(step,goal,TOL) and near(actual,goal,TOL)
    if cylinder and len(added)==1:
        obj=items[added[0]]
        p=obj.get("profile") or {}
        radius=.3 if key=="N5" else .15
        height=obj["max"][2]-obj["min"][2]
        area=obj["foot_m2"]
        support=obj["contact_m2"].get(FLOOR,0)
        values.update(profile=p,height=height,foot_m2=area,support_m2=support,target_radius=radius)
        checks.update(
            storey=obj["element"] and obj["storey"]==prior[TABLE]["storey"],
            bottom=abs(obj["min"][2]-prior[FLOOR]["max"][2])<=TOL,
            support=area>0 and abs(area-support)<=1e-7,
            center=near(p.get("xy",[]),[0,-1],TOL),
            height=abs(height-.6)<=TOL,
            radius=near(p.get("radius_ends",[]),[radius,radius],TOL),
            straight_solid=obj["closed"] and all(p.get(k) for k in ("same_caps","prismatic_sides","filled")),
            circular=p.get("compactness",0)>=.98 and p.get("sides",0)>=16)
    outcome="failed" if not all(checks.values()) else "met" if all(keep.values()) else "unverified"
    return explain(dict(outcome=outcome,required=checks,conservative=keep,added=added,
                        graph=graph_delta(old,m),values=values),
                   {"support","straight_solid","unobstructed"},{"circular"})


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
            row,independent=measure(raw,old["roots"],edits(case))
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
            and row["program_sha256"]==digest(guest_source(old["roots"],edits(case)).encode()),"unbound view")
    return dict(result,**score(case,old,row),measurement_sha256=digest(file.read_bytes()),probe_ms=row["duration_ms"])


def question(log,choice,files=()):
    calls=log["calls"]
    q=(log.get("question") or "").strip()
    responses="\n".join(c.get("public_response") or "" for c in calls)
    prior_code=bool(log["attempts"] or log.get("investigations") or files or
                    any(c["stage"] in ("investigate","submit","repair") for c in calls) or
                    re.search(r'~~~|'+chr(96)*3+r'|\b(?:import\s+\w+|print\(|ifcopenshell\.)',responses))
    early=(log["status"]=="needs_info" and len(calls)==1 and calls[0]["stage"]=="intent"
           and not prior_code and not choice["normal"] and not choice["candidates"] and choice["selected"] is None
           and q.endswith("?") and q.count("?")==1 and "\n" not in q and chr(96) not in q)
    # Post-hoc wording check only. Ambiguous questions remain unscored pending manual review.
    asks_location=bool(re.search(r"어디|어느\s*(위치|곳|지점)|목적지|좌표|어떤\s*(위치|장소)",q))
    return dict(question=q,prior_code=prior_code,early_wait=early,
                clarification=("failed" if not early else "met" if asks_location else "manual_content_check"))


def summary(case,log,choice,attempts,files=()):
    attempts=list(attempts)
    designs=[c for c in log["calls"] if c["stage"] in {"submit","repair"}]
    require(len(attempts)<=len(designs)<=len(attempts)+1,"unlinked submission")
    if len(designs)>len(attempts):
        attempts.append(dict(attempt=len(designs),status=log["status"],outcome="no_ifc",
                             candidate_sha256=None,reviews=0))
    pick=choice["selected"]
    valid=[a for a in attempts if a["candidate_sha256"]]
    verdict=attempts[pick-1]["outcome"] if pick else "none"
    normal=choice["normal"]

    def get(i,rows):
        return rows[i]["outcome"] if rows else "none"

    row=dict(case=case,job_id=log["job_id"],status=log["status"],stop=choice["status"],
             calls=len(log["calls"]),model_ms=sum(c["duration_ms"] or 0 for c in log["calls"]),
             tokens=sum((c.get("prompt_tokens") or 0)+(c.get("eval_count") or 0) for c in log["calls"]),
             wall_ms=log["duration_ms"],investigations=len(log.get("investigations",[])),submissions=len(designs),
             first_submission=get(0,attempts),first_valid=get(0,valid),last_submission=get(-1,attempts),
             last_valid=get(-1,valid),any_met=any(a["outcome"]=="met" for a in valid),
             selected=pick,selected_verdict=verdict,normal=normal,normal_met=normal and verdict=="met",
             normal_miss=normal and verdict=="failed",normal_unknown=normal and verdict=="unverified",
             draft=not normal and bool(pick),draft_met=not normal and verdict=="met")
    if case=="T5":
        row.update(question(log,choice,files))
    return dict(summary=row,attempts=attempts,error=log.get("error",""))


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
    record=summary(case,log,choice,rows,list(folder.glob("*.py")))
    write(T/"evaluation"/f"{key}.json",record)
    return record


def register():
    files=[Path(__file__),HERE/"transfer.md",HERE/"test_transfer.py",Path(previous.__file__),
           ROOT/"backend/quality_probes/open_delta.py",ROOT/"backend/sandbox_runner.py",
           T/"inputs.json",T/"truth.json",T/"room.json",*sorted(T.glob("scene-*.ifc"))]
    for sub in ("baseline","diagnosis"):
        files.extend(sorted(p for p in (T/sub).rglob("*") if p.is_file()))
    return dict(files={p.resolve().relative_to(ROOT).as_posix():digest(p.read_bytes()) for p in files},
                seeds={"transfer":101,"resume":101,"new":404},budget=core.LIMITS,options=core.OPTIONS)


def freeze():
    require(not (LAB/"frozen.json").exists() and not (T/"evaluation").exists(),"study already frozen")
    require(read(T/"inputs.json")["jobs"]==specs() and read(T/"truth.json")==truth(),"changed inputs")
    for key in KEYS:
        base(key)
    write(T/"frozen.json",register())
    stamp=digest((T/"frozen.json").read_bytes())
    once(T/"frozen.sha256",stamp.encode())
    print("Transfer and conversation frozen",stamp)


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
