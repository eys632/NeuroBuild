"""VM positive controls for the linked module. No model calls or quality credit."""
import json
import sys
from pathlib import Path
from uuid import uuid4

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from backend import agent_evaluation, bim_knowledge as kit, sandbox_runner as runner
from backend.autonomous_agent import DATA, check_isolation, save

CONTROL = """
from bimkit import Scene,pose
model=ifcopenshell.open('/job/input.ifc')
s=Scene(model)
old=pose(4.,-3.,.2,37)
new=s.rotated(old,-22)
np.testing.assert_allclose(new,pose(4.,-3.,.2,15),atol=1e-8)
np.testing.assert_allclose(s.translated(new,2.,-1.,.4),pose(6.,-4.,.6,15),atol=1e-8)
np.testing.assert_allclose(old,pose(4.,-3.,.2,37),atol=1e-8)
world_lo,world_hi=s.bounds(s.storey,world=True)
assert np.all(np.isfinite(world_lo)) and np.all(world_hi>world_lo)
local_lo,local_hi=s.bounds(s.storey)
assert np.all(local_hi>local_lo)
malformed = np.eye(4)
malformed[3,0]=.25
try:
    s.place(s.storey,malformed)
except ValueError as exc:
    assert 'last row' in str(exc)
else:
    raise AssertionError("Invalid matrix accepted")
a=s.product('IfcColumn','calibration',s.extrude(s.disk(.17),1.93),pose(.4,.7,0))
b=s.product('IfcMember','local polygon',s.extrude(s.polygon([(0,0),(.5,0),(.44,.16),(0,.14)]),.25),pose(3,2,0))
m=s.mesh([[0,0,0],[1,0,0],[0,1,0],[0,0,1]],[[0,2,1],[0,1,3],[1,2,3],[2,0,3]])
c=s.product('IfcBuildingElementProxy','geometry',m,pose(1,2,0))
assert s.level(s.storey.Name) == s.storey
s.set_property(a,'Calibration','Enabled',False)
s.set_property(a,'Calibration','Number',4)
assert s.property(a,'Calibration','Enabled') is False and s.property(a,'Calibration','Number') == 4
label=s.group('Control',[a,c])
assert set(label.IsGroupedBy[0].RelatedObjects)=={a,c}
assert _element.get_container(c)==s.storey
shape,frame=s.prism([[-5.,7.],[2.,7.],[1.,8.5]],-.34,.63)
part=s.product('IfcBuildingElementProxy','probe',shape,frame)
np.testing.assert_allclose(s.bounds(part,True),[[-5,7,-.34],[2,8.5,.63]],atol=.0001)
np.testing.assert_allclose(s.bounds(a,True),[[.23,.53,0],[.57,.87,1.93]],atol=.003)
np.testing.assert_allclose(s.bounds(b),[[0,0,0],[.5,.16,.25]],atol=.0001)
np.testing.assert_allclose(s.world(c),pose(1,2,0),atol=.0001)
lo,hi=s.bounds(s.storey,world=True)
assert np.all(lo<=world_lo+.0001) and np.all(hi>=world_hi-.0001)
assert hi[2]>=1.929 and hi[0]>=3.499
model.write('/work/candidate.ifc')
"""


if __name__=="__main__":
    check_isolation()
    cases = agent_evaluation.prepare_cases()
    results = {}
    for key in ("A","C"):
        case = cases[key]
        doc = kit.inspect(case,["IfcElement","IfcFurniture","IfcNonexistent"])
        assert doc["attributes"]["IfcNonexistent"] is None
        run = runner.run_code(kit.LIBRARY+CONTROL,case["input_ifc"])
        results[key] = dict(run=run,doc=doc)
        print(key,run["status"],run["job_id"],run["stderr"][-400:],run["verification"])
    destination = DATA / f"library-{uuid4().hex}.json"
    save(destination,results)
    print(destination)
    assert all(row["run"]["status"]=="succeeded" for row in results.values())
