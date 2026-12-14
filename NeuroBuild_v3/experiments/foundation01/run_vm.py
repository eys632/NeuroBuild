"""Fixed, synthetic IFC-only trial. All geometry and IFC I/O occur in the Phase 1 guest."""
import datetime as dt
import hashlib
import json
import os
from pathlib import Path

here = Path(__file__).resolve().parent
root = here.parents[1]
lab = root / "runtime/foundations/01"

CREATE = """
from pathlib import Path
import math
wall=dict(id=ifcopenshell.guid.new(),kind="wall",name="W",x=3.,y=.1,z=0.,width=6.,depth=.2,height=3.)
raw=generate("Synthetic wall",[wall])
if ROTATE:
    f=_parse(raw)
    placement=np.array([[0.,-1.,0.,0.],[1.,0.,0.,0.],[0.,0.,1.,0.],[0.,0.,0.,1.]])
    ifcopenshell.api.geometry.edit_object_placement(f,product=f.by_guid(wall["id"]),matrix=placement,is_si=True)
    raw=f.to_string().encode()
win=dict(id=ifcopenshell.guid.new(),host_id=wall["id"],kind="window",name="F",
         x=-.1 if ROTATE else 3.,y=3. if ROTATE else .1,z=.9,width=1.,depth=.1,height=1.,
         rotation=math.pi/2 if ROTATE else 0.)
new,_=add_windows(raw,[(wall,win)])
Path("/work/candidate.ifc").write_bytes(new)
import json
print(json.dumps(dict(wall=wall["id"],window=win["id"],opening=ifcopenshell.guid.compress(uuid5(NAMESPACE_URL,win["id"]+"/opening").hex))))
"""

SIGN = """
s=Scene(ifcopenshell.file.from_string(generate("Synthetic columns",[]).decode()))
s.product("IfcColumn","Left",s.box(.2,.2,3.),pose(-.1,-.1,0.))
s.product("IfcColumn","Right",s.box(.2,.2,3.),pose(5.9,-.1,0.))
s.product("IfcBuildingElementProxy","Sign",s.box(.6,.04,.2),pose(.5,-.02,1.8))
s.model.write("/work/candidate.ifc")
"""
POSITION = """
items={z.Name:z for z in model.by_type("IfcElement")}
space.place(items["Sign"],ref=items["Right"],offset=(-3.,None,None),axes="X")
"""
MOVE = """
items={z.Name:z for z in model.by_type("IfcElement")}
space.place(items["Right"],shift=(4.,None,None),axes="X")
"""


def save(path, obj):
    with path.open("x", encoding="utf8") as out:
        json.dump(obj, out, indent=2, ensure_ascii=False, allow_nan=False)


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def run():
    stamp = dt.datetime.now().strftime("%Y%m%d-%H%M%S-%f")
    folder = lab / ("vm-" + stamp)
    folder.mkdir(parents=True)
    print(folder, flush=True)
    os.environ["NEUROBUILD_RUNTIME_DIR"]=str(folder/"db")
    from backend import sandbox_runner as vm, autonomous_agent as agent
    from backend.code_agent import preflight
    from scripts.agent.autonomous import isolate
    from experiments.minimal18 import space
    # The inherited research imports set agent.DATA. Override before the first write.
    agent.DATA=folder
    assert agent.DATA.is_relative_to(lab)
    ready=agent.check_isolation
    stage="preflight"
    try:
        save(folder/"preflight.json",preflight())
        stage="isolate"
        isolate()
        stage="check_isolation"
        ready()
    except Exception as exc:
        save(folder/"blocked.json",dict(stage=stage,error=str(exc),
             timestamp=dt.datetime.now().astimezone().isoformat(),study_ifc_submitted=False))
        raise
    lib=(root/"backend/ifc.py").read_text("utf8")
    probes=(here/"guest_read.py").read_text("utf8")
    save(folder/"plan.json",dict(unit="m",schema="IFC4",docs=["Wall_0","Wall_90","Sign"],
         expected_engine="IfcOpenShell 0.8.4",protocol=sha((here/"protocol.md").read_bytes()),
         ifc=sha(lib.encode()),probe=sha(probes.encode()),space=space.LINK_SHA,
         sign_test="Diagnostic separate from A/B. Apply relative X offset -3 from Right, write and reopen. "
                   "Only shift Right by +4. A live offset would move the sign to 7, a snapshot stays at 3."))
    ver="""import ifcopenshell,json
from pathlib import Path
raw=Path('/job/input.ifc').read_bytes()
print(json.dumps(dict(engine=ifcopenshell.version)))
Path('/work/candidate.ifc').write_bytes(raw)
"""
    def submit(label, program, source=None):
        ready()
        job=vm.run_code(program,source)
        save(folder/(label+".json"),dict(job=job,program_sha=sha(program.encode()),
             source_sha=sha(source) if source else None))
        if job["status"]!="succeeded" or job["verification"]["status"]!="passed" or job["resource_violation"]:
            raise RuntimeError(label+" "+str(job.get("stderr") or job["verification"])[-550:])
        result=vm.read_artifact(job["job_id"],"candidate.ifc")
        # read_artifact checks the internal hash before returning the bytes.
        saved=folder/(label+".ifc")
        saved.write_bytes(result)
        assert sha(saved.read_bytes())==sha(result)
        return result,job["stdout"]

    key=json.loads((folder/"isolation.json").read_bytes())["file"]
    smoke=json.loads((vm.SANDBOX_ROOT/key).read_bytes())
    seed=vm.read_artifact(smoke["createIfc"]["job_id"],"candidate.ifc")
    copy,meta=submit("version",ver,seed)
    assert copy==seed and json.loads(meta)["engine"]=="0.8.4"
    summary={}
    from backend import autonomous_web
    for angle in (0,90):
        name=f"wall{angle}"
        raw,ids=submit(name,f"ROTATE={bool(angle)}\n"+lib+"\n"+CREATE)
        expected=json.loads(ids)
        ready()
        scene=autonomous_web.verify_import(raw)
        summary[name]={"imported":len(scene["objects"]),"sha":sha(raw)}
        check,stdout=submit(name+"-read",'PROBE="wall"\n'+probes,raw)
        assert check==raw
        row=json.loads(stdout)
        assert row["opening"]["axis"]==("Y" if angle else "X")
        for k,entity in [("wall","IfcWall"),("window","IfcWindow"),("opening","IfcOpeningElement")]:
            assert row["ids"][entity]==expected[k]
        summary[name].update(row)
        save(folder/(name+"-observation.json"),summary[name])
        print(name,summary[name],flush=True)
    kit=(root/"backend/agent_probes/bimkit.py").read_text("utf8")
    raw,_=submit("columns",lib+"\n"+kit+"\n"+SIGN)
    for label,src in [("offset",POSITION),("only_move",MOVE)]:
        raw,events=submit(label,space.wrap(src),raw)
        assert '"state":"closed"' in events
        check,stdout=submit(label+"-read",'PROBE="sign"\n'+probes,raw)
        assert raw==check
        summary[label]=json.loads(stdout)
        print(label,summary[label],flush=True)
    save(folder/"after.json",ready())
    save(folder/"observations.json",summary)


if __name__=="__main__":
    run()
