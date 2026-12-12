"""Reopen all archived IFCs in separate jobs. Only structured numeric evidence returns."""
from trial import ROOT, HERE, LAB, core, vm, save, digest, preflight, json, utc, PROTOCOL

def main():
    prefix=(ROOT/"backend/quality_probes/open_delta.py").read_text("utf8").split("def pose_and_vertices",1)[0]
    body=(HERE/"geometry.vm.py").read_text("utf8")
    meta=dict(start=utc(),source=digest(body.encode()),prefix=digest(prefix.encode()),safety=preflight())
    folder=LAB/"views"
    rows={}
    original={}
    for d in sorted((p for p in folder.iterdir() if p.is_dir()),key=lambda p:(p.name!="base",p.name)):
        raw=(d/"candidate.ifc").read_bytes()
        if d.name=="base":assert digest(raw)==PROTOCOL["cases"][0]["input_sha256"]
        code=prefix+"\noriginal="+repr(original)+"\n"+body
        core.check_isolation()
        r=vm.run_code(code,raw)
        print(d.name,r["job_id"],r["status"],r["stderr"][-700:],flush=True)
        assert r["status"]=="succeeded" and r["verification"]["status"]=="passed"
        candidate=vm.read_artifact(r["job_id"],"candidate.ifc")
        assert candidate==raw
        scene=vm.read_artifact(r["job_id"],"scene.json")
        assert json.loads(scene)==json.loads((d/"scene.json").read_bytes())
        data=json.loads(r["stdout"])
        assert data["sha256"]==digest(raw)
        if not original:
            original=data["roots"]
            base=data
        evidence=dict(job_id=r["job_id"],ms=r["duration_ms"],program=digest(code.encode()),
                    scene=digest(scene),graph_equal=base["original_graph"]==data["original_graph"],
                    changed_old_mesh=[k for k,v in base["items"].items() if
                      v.get("triangle_hash")!=data["items"].get(k,{}).get("triangle_hash")],
                    **data)
        out=d/"measured.json"
        if out.exists():
            print("measurement copy already exists")
            assert all(evidence[k]==v for k,v in json.loads(out.read_bytes()).items() if k not in ("job_id","ms"))
        else:save(out,evidence)
        rows[d.name]=dict(id=r["job_id"],sha=digest(raw),record=digest(out.read_bytes()))
    with (LAB/"measurements.json").open("x",encoding="utf8") as f:
        json.dump(dict(meta,results=rows,end=utc()),f,indent=2)

if __name__=="__main__":main()
