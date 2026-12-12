"""Bounded independent paired IFC observations, never an approval decision."""
from hashlib import sha256
import json
import math
from pathlib import Path
import re

from backend import autonomous_agent as core, sandbox_runner as vm


QUERY_HELP = """Optional trusted candidate measurements, list up to 4 JSON objects, world m.
Use a GlobalId, 'selected' or 'new' (unique non-feature). Use:
{"op":"pair","a":id,"b":id} XY gap, overlap, volumes, center vector a to b.
{"op":"projection","a":id,"axis":"x"|"y"|"z"} plane normal.
{"op":"section","a":id,"axis":"x"|"y"|"z","at":number} world cut.
{"op":"path","floor":id or "floor","start":[x,y],"end":[x,y],"width":m} walking disk, optional headroom m.
Optional expect on pair: clear/intersect/inside (a in b XY)/adjacent (also give max_distance m);
path: connected/disconnected. These express your proposal, not additional user constraints."""

_ID = re.compile(r"[0-3][0-9A-Za-z_$]{21}")
_HERE = Path(__file__).resolve().parent


def _number(x, positive=False):
    return type(x) in (float,int) and abs(x)<=1e7 and math.isfinite(x) and (not positive or x>0)


def _query(q):
    if type(q) is not dict:
        return False
    op=q.get("op")
    keys=set(q)
    def ref(k):
        x=q.get(k)
        return type(x) is str and (x in ("selected","new","floor") or bool(_ID.fullmatch(x)))
    if op=="path":
        return (not keys-{"op","floor","start","end","width","headroom","expect"}
                and ref("floor") and _number(q.get("width"),True)
                and ("headroom" not in q or _number(q["headroom"],True))
                and q.get("expect") in (None,"connected","disconnected")
                and all(type(q.get(k)) is list and len(q[k])==2 and all(_number(x) for x in q[k])
                        for k in ("start","end")))
    if op=="pair":
        return (not keys-{"op","a","b","expect","max_distance"} and ref("a") and ref("b")
                and q.get("expect") in (None,"clear","intersect","inside","adjacent")
                and ("max_distance" not in q or _number(q["max_distance"],True))
                and (q.get("expect")!="adjacent" or "max_distance" in q))
    if op in ("section","projection"):
        return (ref("a") and q.get("axis") in ("x","y","z")
                and (keys=={"op","a","axis"} if op=="projection" else
                     keys=={"op","a","axis","at"} and _number(q["at"])))
    return False


def _probe(raw, options, callback):
    # A literal containing validated JSON is the sole variable in this code.
    # All IFC traversal, sectioning, projections and intersection run inside the guest.
    prefix=(_HERE.parents[1]/"backend/quality_probes/open_delta.py").read_text("utf8")
    prefix=prefix.split("def pose_and_vertices(",1)[0]
    payload=repr(json.dumps(options,ensure_ascii=True,allow_nan=False,separators=(",",":")))
    code=prefix+"\noptions=json.loads("+payload+")\n"+(_HERE/"physics_guest.py").read_text("utf8")
    if callback is not None:
        callback()
    core.check_isolation()
    result=vm.run_code(code,raw)
    uid=result["job_id"]
    if (result["status"]!="succeeded" or result["verification"]["status"]!="passed" or
            result["resource_violation"] or vm.read_artifact(uid,"candidate.ifc")!=raw):
        raise RuntimeError("No trusted measurement "+uid+" "+str(result.get("stderr") or
                           result.get("error") or result["verification"]["detail"])[-360:])
    try:
        data=json.loads(result["stdout"])
        json.dumps(data,allow_nan=False)
    except (ValueError,RecursionError) as exc:
        raise RuntimeError("Measurement incomplete "+uid) from exc
    if (type(data) is not dict or data.get("sha256")!=sha256(raw).hexdigest()
            or type(data.get("roots")) is not dict or not all(_ID.fullmatch(k) for k in data["roots"])):
        raise RuntimeError("Measurement identity mismatch "+uid)
    data.update(job_id=uid,duration_ms=result["duration_ms"],program_sha256=sha256(code.encode()).hexdigest(),
                warnings=result["warnings"])
    return data


def _proposal(payload,contradictions,unknown):
    q=payload["query"]
    if "unknown" in payload:
        unknown.append(q["op"]+" "+payload["unknown"])
        return
    r=payload["result"]
    expect=q.get("expect")
    if not expect:
        return
    ok=None
    if q["op"]=="pair":
        volume=r.get("intersection_m3")
        if expect=="inside":
            ok=r["a_in_b_xy"]
        elif expect=="adjacent":
            if r["distance_xy"]>q["max_distance"]+1e-6:
                ok=False
            elif volume is not None:
                ok=volume<1e-9
        elif volume is not None:
            ok=(volume>1e-9) == (expect=="intersect")
    if q["op"]=="path":
        ok=r["connected"]==(expect=="connected")
    if ok is None:
        unknown.append("Cannot certify proposed "+expect)
    elif not ok:
        contradictions.append("Measured "+q["op"]+" disagrees with model proposal "+expect)


def _round(v):
    if isinstance(v,dict):
        return {k:_round(x) for k,x in v.items()}
    if isinstance(v,list):
        return [_round(x) for x in v]
    return round(v,6) if type(v) is float else v


def _short(data):
    return len(json.dumps(data,ensure_ascii=False,separators=(",",":")).encode())


def _compare(before,after,issues):
    prev,cur=before["items"],after["items"]
    add=sorted(set(cur)-set(prev))
    delete=sorted(set(prev)-set(cur))
    modified=sorted(k for k in set(prev)&set(cur) if prev[k]!=cur[k])
    graph_ok=before["graph"]==after["graph"]
    new_roots=sorted(set(after["roots"])-set(before["roots"]))
    removed_roots=sorted(set(before["roots"])-set(after["roots"]))
    gaps=[]
    changes=[]
    failures=[]
    unknown=list(issues)
    if before["warnings"] or after["warnings"]:
        unknown.append("Some products missing from viewer mesh")
    if before["schema"]!=after["schema"] or before["scale"]!=after["scale"]:
        failures.append("Schema or unit scale changed")
    if not (add or delete or modified or new_roots or removed_roots or not graph_ok):
        failures.append("No measured object, attribute or relation change")
    if not graph_ok and not modified and not delete:
        unknown.append("Prior root graph changed beyond element records; verify properties and links")
    elif not graph_ok:
        unknown.append("Prior root graph differs; compare authorized edits separately")
    for key in add+modified:
        entity=cur[key]
        row={"id":key,"type":entity["kind"]}
        if not entity.get("closed"):
            unknown.append("No measured closed solid for "+key)
        if "mesh" in entity:
            row.update(min=entity["min"],max=entity["max"],volume=entity["volume_m3"],
                       surface=entity["surface_m2"],level=entity["storey"])
        measured=after["observations"].get(key,{})
        if "slab_projection" in measured:
            row["slab_projection"]=measured["slab_projection"]
        if "xy" in measured:
            row["xy_m2"]=measured["xy"]["area"]
            row["xy_corners"]=measured["xy"]["corners"]
        if key in prev:
            x=prev[key]
            row["changed_fields"]=[n for n in set(x)|set(entity) if x.get(n)!=entity.get(n)]
            row["changed_fields"].sort()
            if entity.get("closed") and x.get("closed"):
                row["volume_delta"]=entity["volume_m3"]-x["volume_m3"]
                row["projected_area_delta"]=[a-b for a,b in zip(entity["projection_m2"],x["projection_m2"])]
                row["projected_gaps_m2"]=entity["projected_gaps_m2"]
        changes.append(row)
    old_links={(x["host"],x["feature"]) for x in before["voids"]}
    links={(x["host"],x["feature"]) for x in after["voids"]}
    for key in add:
        if cur[key]["kind"] in ("IfcOpeningElement","IfcOpeningStandardCase") and not any(k==key for h,k in links):
            failures.append("New void has no host relation "+key)
    for link in after["voids"]:
        h,k=link["host"],link["feature"]
        if (h,k) in old_links and k not in modified:
            continue
        gap=dict(host=h,feature=k,aabb_overlap=link.get("aabb_overlap"))
        gaps.append(gap)
        if "aabb_overlap" in link and min(link["aabb_overlap"])<=1e-7:
            failures.append("Void and host bounds do not intersect in 3D "+h)
        if h not in prev or not prev[h].get("closed") or not cur.get(h,{}).get("closed"):
            unknown.append("Cannot compare void host volume "+h)
            continue
        gap.update(removed_volume=prev[h]["volume_m3"]-cur[h]["volume_m3"],
                   projected_loss=[a-b for a,b in zip(prev[h]["projection_m2"],cur[h]["projection_m2"])])
        if (h,k) not in old_links and prev[h]["mesh"]==cur[h]["mesh"]:
            failures.append("New void relation left host mesh unchanged "+h)
        elif gap["removed_volume"]<=1e-9:
            unknown.append("No net volume loss on void host "+h)
    for q in after["queries"]:
        _proposal(q,failures,unknown)
    return dict(added=add,deleted=delete,modified=modified,changes=changes,
                same_original_roots=graph_ok,new_roots=new_roots,removed_roots=removed_roots,
                void_changes=gaps,contradictions=failures,unknown=unknown)


def _brief(delta, after):
    # Return whole numeric records, never text-truncate partial measurements.
    out={k:delta[k][:6] for k in ("added","deleted","modified")}
    out["original_root_attributes_preserved"]=delta["same_original_roots"]
    out["world_units"]="m,m2,m3; projections normal X,Y,Z"
    for k in ("contradictions","unknown","void_changes"):
        if delta[k]:
            out[k]=delta[k][:3]
    for name,records in (("changes",delta["changes"]),("queries",after["queries"]),("near",after["pairs"])):
        out[name]=[]
        for record in records:
            item=_round(record)
            if name=="near":
                item={k:v for k,v in item.items() if k in (
                    "a","b","distance_xy","delta_centers_a_to_b","overlap_xyz_intervals",
                    "intersection_m3","estimated_m3","method")}
            if _short(out)+_short(item)>2350:
                out.setdefault("omitted",[]).append(name)
                break
            out[name].append(item)
    return _round(out)


def measure(raw:bytes,candidate:bytes,selected:list[str],queries:list[dict],*,before_probe=None):
    """Run two fresh jobs. Measurements are observations with limited scope, never success flags."""
    if (type(selected) is not list or len(selected)>32 or
            not all(type(k) is str and _ID.fullmatch(k) for k in selected)):
        raise ValueError("invalid selection")
    valid=[]
    issues=[]
    if type(queries) is not list:
        issues.append("Expected a query list")
    else:
        if len(queries)>4:
            issues.append("Only four queries measured")
        for i,q in enumerate(queries[:4]):
            if _query(q):
                valid.append(q)
            else:
                issues.append("Invalid measurement query "+str(i+1))
    old=_probe(raw,dict(roots=None,selected=selected,queries=[]),before_probe)
    if not set(selected)<=set(old["items"]):
        raise RuntimeError("Selection is absent from original")
    old_mesh={k:v["mesh"] for k,v in old["items"].items() if "mesh" in v}
    new=_probe(candidate,dict(roots=sorted(old["roots"]),old_mesh=old_mesh,
                             selected=selected,queries=valid),before_probe)
    delta=_compare(old,new,issues)
    return dict(input_sha256=old["sha256"],candidate_sha256=new["sha256"],
                job_ids=[old["job_id"],new["job_id"]],feedback=_brief(delta,new),
                contradictions=delta["contradictions"],unknown=delta["unknown"],
                details=dict(original=old,candidate=new,delta=delta))
