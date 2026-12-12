"""Guest-only library smoke test. No designer model, private IFC, web routes or acceptance tests."""
import json
import math
import sys
from pathlib import Path
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from backend import autonomous_agent, bim_knowledge, sandbox_runner as vm
from backend.code_agent import digest

# Two different closed shells with intentionally inconsistent face loops.
PROGRAM = """
m=ifcopenshell.open('/job/input.ifc')
s=Scene(m)
a=[[0,0,0],[2,0,0],[0,1,0],[0,0,1.2]]
b=[[x,y,z] for z in [0,1.3] for x,y in [(0,0),(1,0),(1.5,.5),(0,.5)]]
one=s.product('IfcBuildingElementProxy','control-one',s.mesh(a,[[0,1,2],[0,1,3],[1,2,3],[2,3,0]]),
              pose(angle_deg=37),world_min=[50,0,1])
assert np.allclose(s.bounds(one,world=True)[0],[50,0,1])
two=s.product('IfcBuildingElementProxy','control-two',s.mesh([[x-2,y+3,z] for x,y,z in b],
              [[0,1,2,3],[4,5,6,7],[4,5,1,0],[1,2,6,5],[2,3,7,6],[3,0,4,7]]),world_min=[55,0,1])
assert np.allclose(s.bounds(two,world=True)[0],[55,0,1])
single=[[0,1,2]]
assert _oriented_shell(a,single)==single
m.write('/work/candidate.ifc')
"""


def signed_volume(mesh):
    xyz, indices = mesh["vertices"], mesh["indices"]
    volume = 0
    for i in range(0,len(indices),3):
        (x,y,z),(a,b,c),(l,m,n) = [xyz[k*3:k*3+3] for k in indices[i:i+3]]
        volume += x*(b*n-c*m)-y*(a*n-c*l)+z*(a*m-b*l)
    return volume/6


if __name__ == "__main__":
    autonomous_agent.check_isolation()
    base = ROOT/"runtime/generalization"
    out = base/("control-shell-"+uuid4().hex)
    out.mkdir()
    source = bim_knowledge.LIBRARY + PROGRAM
    raw = (base/"inputs/imported-mm.ifc").read_bytes()
    rec = vm.run_code(source,raw)
    (out/"run.json").write_text(json.dumps(rec,ensure_ascii=False),encoding="utf8")
    assert rec["status"]=="succeeded" and rec["verification"]["status"]=="passed",out
    scene = json.loads(vm.read_artifact(rec["job_id"],"scene.json"))
    expected = {"control-one":0.4,"control-two":0.8125}
    actual = {obj["name"]:signed_volume(obj["mesh"]) for obj in scene["objects"] if obj["name"] in expected}
    result = dict(job=rec["job_id"],source=digest(source.encode()),base=digest(raw),expected=expected,actual=actual)
    print(out,result)
    (out/"result.json").write_text(json.dumps(result,indent=2),encoding="utf8")
    assert actual.keys()==expected.keys() and all(math.isclose(v,actual[k],abs_tol=1e-5) for k,v in expected.items())
