"""Numerical rubric regressions only. Hand-made observations do not count as design trials."""
from copy import deepcopy
import unittest

from experiments.minimal15 import transfer as t
from experiments.minimal15.transfer import BENCH, TABLE, FLOOR


def sample():
    def box(name,x,y,width,depth,height,bottom=0):
        return dict(name=name,kind="IfcElement",storey=["s"],min=[x-width/2,y-depth/2,bottom],
                    max=[x+width/2,y+depth/2,bottom+height],local=name,world=name,closed=True,
                    volume=height*width*depth,matrix=[[1,0,0,x],[0,1,0,y],[0,0,1,bottom],[0,0,0,1]])
    items={TABLE:box("table",0,0,2,.8,.76),BENCH:box("bench",3,1,1,.4,.5),
           FLOOR:box("floor",0,0,10,8,.2,-.2)}
    return dict(scale=1,schema="IFC4",items=items,roots={k:v["kind"] for k,v in items.items()},
                graph=dict(roots={},resources="a"),scope="s",warnings=[],prior_links=[],corrected_prior_links=[])


def shift(old,key,delta):
    after=deepcopy(old)
    obj=after["items"][key]
    for i,d in enumerate(delta):
        obj["min"][i]+=d
        obj["max"][i]+=d
        obj["matrix"][i][3]+=d
    obj["world"]="moved"
    return after


class TransferTest(unittest.TestCase):
    def test_mixed_permissions(self):
        old=sample()
        new=deepcopy(old)
        new["items"][BENCH]["name"]="Archive"
        self.assertEqual(t.score("N2",old,new)["outcome"],"met")
        self.assertEqual(t.score("N1",old,new)["outcome"],"failed")
        new["items"][TABLE]["name"]="Archive"
        self.assertIn("names_held",t.score("N2",old,new)["unmet"]["explicit"])

    def test_initial_frame(self):
        old=sample()
        old["items"][TABLE]["matrix"][:2]=[[0,-1,0,0],[1,0,0,0]]
        for key,alt,delta in [("N3","N4",[0,-.28,0]),("N4","N3",[.28,0,0])]:
            new=shift(old,TABLE,delta)
            self.assertEqual(t.score(key,old,new)["outcome"],"met")
            self.assertIn("shift",t.score(alt,old,new)["unmet"]["explicit"])
            new["items"][TABLE]["matrix"][0][3]+=.001
            self.assertFalse(t.score(key,old,new)["required"]["translation"])

    def test_two_physical_quantities(self):
        old=sample()
        new=shift(old,TABLE,[.3,0,0])
        new["items"]["new"]=dict(element=True,storey=["s"],closed=True,min=[-.15,-1.15,0],max=[.15,-.85,.6],
            foot_m2=.07,contact_m2={FLOOR:.07},profile=dict(xy=[0,-1],radius_ends=[.15,.15],
            same_caps=True,prismatic_sides=True,filled=True,compactness=.995,sides=32))
        self.assertEqual(t.score("N6",old,new)["outcome"],"met")
        self.assertIn("radius",t.score("N5",old,new)["unmet"]["explicit"])
        new["items"]["new"]["profile"]["sides"]=8
        self.assertIn("circular",t.score("N6",old,new)["unmet"]["assumptions"])
        new["items"]["new"]["contact_m2"]={}
        self.assertIn("support",t.score("N6",old,new)["unmet"]["proxy"])

    def test_gap_and_other_objects(self):
        old=sample()
        for key,sign in [("N7",1),("N8",-1)]:
            new=shift(old,BENCH,[sign*2.3-3,-1,0])
            self.assertEqual(t.score(key,old,new)["outcome"],"met")
            self.assertFalse(t.score("N7" if sign<0 else "N8",old,new)["required"]["face_gap"])
            new["items"]["blocker"]=dict(min=[-2,-.15,0],max=[2,.15,.2])
            self.assertIn("blocker",t.clear_gap(new["items"],sign)["blockers"])

    def test_resume_conserves_unrelated_properties(self):
        old=sample()
        new=shift(old,BENCH,[-.4,0,0])
        self.assertEqual(t.score("R1",old,new)["outcome"],"met")
        new["scope"]="another"
        self.assertEqual(t.score("R1",old,new)["outcome"],"unverified")
        new["items"][TABLE]["name"]="new"
        self.assertEqual(t.score("R1",old,new)["outcome"],"failed")

    def test_first_question(self):
        c=dict(selected=None,candidates=[],normal=False)
        good=dict(calls=[{"stage":"intent"}],status="needs_info",attempts=[],question="어디로 이동할까요?")
        self.assertEqual(t.question(good,c)["clarification"],"met")
        self.assertEqual(t.question(good,c,["investigate-1.py"])["clarification"],"failed")
        for bad in [dict(attempts=[{}]),dict(investigations=[{}]),dict(question="어디? 몇 개?"),
                    dict(calls=[dict(stage="intent",public_response='print("어디?")')]),
                    dict(calls=[dict(stage="intent"),dict(stage="investigate")])]:
            self.assertEqual(t.question(dict(good,**bad),c)["clarification"],"failed")
        other=dict(good,question="왜 바꾸시나요?")
        self.assertEqual(t.question(other,c)["clarification"],"manual_content_check")

    def test_graph_shadow_preserves_old_verdict(self):
        old=sample()
        new=deepcopy(old)
        new["items"]["new"]=dict(element=True,storey=["s"],min=[-.2,-.1,.76],max=[.2,.1,.86],closed=True,
            volume=.008,box_faces=True,foot_m2=.08,contact_m2={TABLE:.08})
        new["prior_links"]=["matrix","closed"]
        result=t.score("T2",old,new)
        self.assertEqual((result["outcome"],result["secondary"]["outcome"]),("unverified","met"))
        new["corrected_prior_links"]=["relation"]
        self.assertEqual(t.score("T2",old,new)["secondary"]["outcome"],"unverified")

    def test_first_failure_and_unselected_valid(self):
        c=dict(selected=None,candidates=[{"attempt":2}],normal=False,status="review")
        log=dict(job_id="job",duration_ms=50,calls=[dict(stage=x,duration_ms=1) for x in ("submit","repair")],
                 status="budget")
        records=[dict(attempt=1,candidate_sha256=None,outcome="no_ifc"),
                 dict(attempt=2,candidate_sha256="a"*64,outcome="met")]
        row=t.summary("N2",log,c,records)["summary"]
        self.assertEqual((row["first_submission"],row["first_valid"]),("no_ifc","met"))
        self.assertTrue(row["any_met"])
        self.assertFalse(row["normal_met"])

    @unittest.skipUnless((t.T/"inputs.json").exists(),"local audited fixtures are absent")
    def test_measurement_bindings(self):
        inputs=t.read(t.T/"inputs.json")["jobs"]
        self.assertEqual(inputs,t.specs())
        self.assertEqual(t.read(t.T/"truth.json"),t.truth())
        for row in inputs:
            self.assertEqual(t.base(row["key"])["sha256"],row["sha256"])
        for a,b in zip(inputs[5:13:2],inputs[6:13:2],strict=True):
            self.assertEqual(a["sha256"],b["sha256"])
            self.assertEqual(a["selected_ids"],b["selected_ids"])
            self.assertNotEqual(a["request"],b["request"])
        self.assertTrue(inputs[-1]["request"].startswith(inputs[4]["request"]+"\n"))
        t.check_room(t.base("T4"),t.base("N7"))
        old=t.read(t.T/"diagnosis/prior-t2-comparison.json")
        self.assertEqual((old["outcome"],old["secondary"]["outcome"]),("unverified","met"))
        archived=t.read(t.T/"diagnosis/prior-circle-measured.json")
        self.assertEqual(sum(v.get("profile",{}).get("filled",False) for v in archived["items"].values()),2)


if __name__=="__main__":
    unittest.main()
