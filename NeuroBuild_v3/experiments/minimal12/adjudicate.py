"""Offline independent measurement. Separate process after model submission; never imported by the agent."""
from study import LAB, ROOT, OLD, SNAP, vm, core, once, read, digest, utc, confirm
import json
import sys

# Only this observer receives the frozen evaluator's reference frame and assumptions.
EXTRA="""
edited={id_to_compare:dict(name=True,delta=[0,-.65,0],rotation_deg=0)}
summary["edited_scope_graph"]=protected_graph(m,keys,edited)
summary["relations"]=[]
for rel in m.by_type("IfcRelationship"):
    if rel.GlobalId not in keys: continue
    links={}
    for n,v in enumerate(rel):
        if rel.attribute_name(n).startswith(("Relating","Related")):
            links[rel.attribute_name(n)]=[getattr(x,"GlobalId",None) for x in (v if isinstance(v,tuple) else [v])]
    summary["relations"].append([rel.is_a(),links])
if id_to_compare in solids:
    g=solids[id_to_compare]
    summary["target_vertices"]=rounded(g.points[np.lexsort(g.points.T[::-1])])
    summary["target_overlap"]=sum(plan[id_to_compare].intersection(plan[b]).area
        for b in solids if b not in {id_to_compare,floor} and
        min(g.high[2],solids[b].high[2])-max(g.low[2],solids[b].low[2])>1e-5)
    summary["target_matrix"]=rounded(placement.get_local_placement(elements[id_to_compare].ObjectPlacement))
if added:
    summary["profiles"]={}
    for k in added:
        g=solids[k]
        z=float(g.low[2]+0.473*g.size[2])
        p=section(g,z)
        ring=coords(p)
        center=(g.low[:2]+g.high[:2])/2
        pts=np.asarray(ring[0]) if len(ring)==1 else None
        summary["profiles"][k]=dict(at=z,regions=len(ring),area=p.area,
            center=center.tolist(),nodes=(len(pts)-1 if pts is not None else None),
            radius_range=([float(np.min(np.linalg.norm(pts-center,axis=1))),
                           float(np.max(np.linalg.norm(pts-center,axis=1)))] if pts is not None else None))
    summary["faces"]=[]
    for z,poly in slabs.items():
        parts=getattr(poly,'geoms',[poly])
        for part in parts:
            r=part.minimum_rotated_rectangle
            if r.geom_type!='Polygon': continue
            a,b,c,d=part.bounds
            dims=np.linalg.norm(np.diff(np.asarray(r.exterior.coords),axis=0),axis=1)
            post=plan[ref_id] if ref_id in plan else None
            alongside=(max(0.,max(min(c,post.bounds[2])-max(a,post.bounds[0]),min(d,post.bounds[3])-max(b,post.bounds[1])))
                      if post is not None else None)
            summary["faces"].append(dict(z=z,width=max(dims),depth=min(dims),fill_ratio=part.area/r.area,alongside=alongside))
"""
def measure(data,original):
    common=(ROOT/"backend/quality_probes/open_delta.py").read_text("utf8").split("def pose_and_vertices(",1)[0]
    body=(OLD/"geometry.vm.py").read_text("utf8")
    jobs=read(LAB/"inputs.json")["jobs"]
    bindings=dict(original=original,id_to_compare=jobs[3]["selected_ids"][0],ref_id=jobs[1]["selected_ids"][0])
    source=common+"\n"+"\n".join(k+"="+repr(v) for k,v in bindings.items())+"\n"
    source+=body.replace("summary.update(elevations=cross)","summary.update(elevations=cross)\n"+EXTRA)
    core.check_isolation()
    result=vm.run_code(source,data)
    job=result["job_id"]
    if result["status"]!="succeeded" or result["verification"]["status"]!="passed":
        raise ValueError(f'{job} {result["stderr"][-400:]}')
    if vm.read_artifact(job,"candidate.ifc")!=data:raise ValueError("Byte mismatch")
    details=json.loads(result["stdout"])
    if details["sha256"]!=digest(data):raise ValueError("Wrong hash")
    details.update(job_id=job,program=digest(source.encode()),duration_ms=result["duration_ms"],
                   warnings=result["warnings"])
    return details,vm.read_artifact(job,"scene.json")

def observe():
    confirm()
    folder=LAB/"views"
    folder.mkdir(exist_ok=True)
    b=folder/"base"
    if not b.exists():
        data=(SNAP/"base.ifc").read_bytes()
        facts,scene=measure(data,{})
        b.mkdir()
        (b/"candidate.ifc").write_bytes(data)
        (b/"scene.json").write_bytes(scene)
        once(b/"measured.json",facts)
    base=read(b/"measured.json")
    for p in sorted(folder.glob("*/candidate.ifc")):
        if p.parent==b:continue
        out=p.with_name("measured.json")
        if out.exists():
            if read(out)["sha256"]!=digest(p.read_bytes()):raise ValueError("Archived evidence changed")
            continue
        try:
            record,scene=measure(p.read_bytes(),base["roots"])
            if json.loads(scene)!=read(p.with_name("scene.json")):raise ValueError("Scene mismatch")
            record.update(changed_mesh=[k for k,v in base["items"].items()
                        if v["triangle_hash"]!=record["items"].get(k,{}).get("triangle_hash")],
                          graph_match=base["original_graph"]==record["original_graph"],
                          scoped_graph_match=base["edited_scope_graph"]==record["edited_scope_graph"])
            once(out,record)
            print(p.parent.name,record["job_id"],record["changed_mesh"],record["new_solids"],flush=True)
        except Exception as exc:
            once(p.with_name("unverified-"+str(int(__import__('time').time()))+".json"),
                 dict(utc=utc(),error=str(exc)))
            print(p.parent.name,"unverified",exc,flush=True)

if __name__=="__main__":observe()
