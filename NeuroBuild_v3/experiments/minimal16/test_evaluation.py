"""Post-hoc unit controls. No generated design, approval or model score is produced."""
from copy import deepcopy
from math import sqrt
import unittest

from experiments.minimal15.test_transfer import sample, shift
from experiments.minimal16 import aggregate as a, evaluate as e, transfer as t


def synthetic():
    original=sample()
    for row in original["items"].values():
        row["triangle_hash"]=row["name"]
    original["items"][t.TABLE]["matrix"][:2]=[[sqrt(.75),-.5,0.,0.],[.5,sqrt(.75),0.,0.]]
    return original


def solid(x,y,z,w,d,h,host):
    return dict(min=[x-w/2,y-d/2,z],max=[x+w/2,y+d/2,z+h],element=True,storey=["s"],
                volume=w*d*h,closed=True,box_faces=True,foot_m2=w*d,contact_m2={host:w*d})


class AdjudicationTests(unittest.TestCase):
    def test_initial_local_world_and_rename(self):
        before=synthetic()
        for k,other,delta in (("D1","D2",[.24*sqrt(.75),.12,0]),("D2","D1",[.24,0,0])):
            after=shift(before,t.TABLE,delta)
            self.assertIn("name",t.score(k,before,after)["unmet"]["explicit"])
            after["items"][t.TABLE]["name"]="Draft"
            self.assertEqual(t.score(k,before,after)["outcome"],"met")
            self.assertIn("shift",t.score(other,before,after)["unmet"]["explicit"])
            after["items"][t.TABLE]["matrix"][1][3]+=.01
            self.assertIn("placement",t.score(k,before,after)["unmet"]["explicit"])

    def test_addition_correspondence(self):
        before=synthetic()
        for k,other,sign in (("D3","D4",1),("D4","D3",-1)):
            after=deepcopy(before)
            rows=after["items"]
            rows["1"]=solid(2.8*sign,-2.5,0,.4,.3,.9,t.FLOOR)
            rows["2"]=solid(-2.8*sign,-2.5,0,.8,.5,.4,t.FLOOR)
            self.assertEqual(t.score(k,before,after)["outcome"],"met")
            self.assertIn("1_size",t.score(other,before,after)["unmet"]["explicit"])
            rows["1"]["volume"]*=.9
            self.assertEqual(t.score(k,before,after)["outcome"],"failed")
            del rows["1"]
            self.assertIn("count",t.score(k,before,after)["unmet"]["explicit"])

    def test_support_false_contacts_and_preservation(self):
        before=synthetic()
        for k,other,ref,x,y,z in (("D5","D6",t.TABLE,0,0,.76),("D6","D5",t.BENCH,3,1,.5)):
            after=deepcopy(before)
            rows=after["items"]
            rows["plate"]=solid(x,y,z,.16,.12,.02,ref)
            self.assertEqual(t.score(k,before,after)["outcome"],"met")
            self.assertEqual(t.score(other,before,after)["outcome"],"failed")
            after["scope"]="other"
            self.assertEqual(t.score(k,before,after)["outcome"],"unverified")
            rows[ref]["name"]="modified"
            self.assertIn("protected",t.score(k,before,after)["unmet"]["explicit"])
            rows["plate"]["contact_m2"][ref]*=.5
            self.assertIn("1_support",t.score(k,before,after)["unmet"]["proxy"])

    def test_observation_cache_bindings(self):
        if not (t.T/"frozen.json").exists():
            self.skipTest("local experiment 16 transfer archive unavailable")
        rows=t.check()
        self.assertEqual([r["key"] for r in rows],list(t.TYPE))
        self.assertEqual(t.expected_permissions(),t.read(t.T/"truth.json"))
        for x,y in zip(rows[::2],rows[1::2],strict=True):
            self.assertNotEqual(x["request"],y["request"])
            if x["key"].startswith("D"):
                self.assertEqual(x["sha256"],y["sha256"])
                self.assertEqual(x["selected_ids"],y["selected_ids"])
                self.assertEqual(t.score(x["key"],t.base(x["key"]),t.base(x["key"]))["outcome"],"failed")


class StudyTests(unittest.TestCase):
    @unittest.skipUnless((t.OLD/"sealed.json").exists() and (t.T/"frozen.json").exists(),
                         "requires local sealed 15 and transfer archives")
    def test_replay_read_only_prior_b(self):
        """Check the 23 matched old records. They stay out of the live study."""
        from experiments.minimal16.forensic import classify15
        study=e.prior.protocol()
        raw=e.previous.bound_base(t.OLD)
        rows=[]
        for r in study["order"]:
            if r["arm"]!="B" or r["subset"] not in ("main","new"):
                continue
            files=e.subject(t.OLD,r,study)
            prior=(e.audit(t.OLD,study,r,raw,files) if r["subset"]=="main"
                   else a.transfer_record(t.OLD,r,files))
            job,trials,_,_=a.v15.enrich(prior,files[1],files[0])
            rows.append((classify15(files[1])["state"],a.terminal(job,trials)))
        self.assertEqual(len(rows),23)
        self.assertEqual([sum(x==k for x,y in rows) for k in a.STATES],[7,10,3,3,0])
        self.assertEqual([sum(y==k for x,y in rows) for k in
                          ("pre_design_stop","none_met","selected_withheld","normal_met")],[7,5,10,1])

    def test_alternating_order(self):
        order=[]
        cases=sorted(((str(k),k,s,g) for a,k,s,g in e.expected() if a=="B"))
        for i,(_,case,seed,subset) in enumerate(cases):
            for arm in ("VB" if i%2 else "BV"):
                order.append(dict(arm=arm,case=case,seed=seed,subset=subset,key=f"{arm}-{case}-{seed}",
                                  job_id=f"{len(order):032x}"))
        e.schedule(order)
        with self.assertRaises(ValueError):e.schedule(order[2:])
        order[4:6]=order[4:6][::-1]
        with self.assertRaises(ValueError):e.schedule(order)

    def test_valid_finish_needs_actual_raw_action_and_effective(self):
        choice=dict(selected=1,normal=True,candidate_id="result")
        witness=dict(base="original",candidate="result",effective="finish",warnings=[],violations=[])
        decision=dict(action="finish",effective="finish",binding=witness)
        last=dict(stage="observe",attempt=1,public_response='{"action":"finish"}')
        log=dict(status="candidate_only",attempts=[dict(self_observations=[decision])],calls=[last],
                 input_sha256="original")
        e.check_delivery(log,choice)
        for obj,key,bad in [(last,"attempt",2),(last,"public_response",'{"action":"hold"}'),
                            (log,"status","needs_info"),(decision,"effective","hold"),
                            (witness,"violations",["unapproved"]),(witness,"candidate","other")]:
            old=obj[key]
            obj[key]=bad
            with self.assertRaises(ValueError):e.check_delivery(log,choice)
            obj[key]=old

    def test_disjoint_terminal_classes_and_missing_rates(self):
        j=dict(normal=False,ifcs=0,selected_met=False,ever_met=False)
        self.assertEqual(a.terminal(j,[]),"pre_design_stop")
        self.assertEqual(a.terminal(j,[{"view":None}]),"no_ifc")
        j["ifcs"]=1
        rows=[dict(view="view",outcome="unverified")]
        self.assertEqual(a.terminal(j,rows),"unverified_without_met")
        rows[0]["outcome"]="partial"
        self.assertEqual(a.terminal(j,rows),"none_met")
        j.update(ever_met=True,selected_met=True)
        self.assertEqual(a.terminal(j,rows),"selected_withheld")
        j.update(normal=True,normal_met=False,false_normal=True,normal_unverified=False,selected_met=False)
        self.assertEqual(a.terminal(j,rows),"normal_miss")
        self.assertIsNone(a.ratio(0,0)["rate"])

    def test_matching_first_code_and_actual_ifc_are_distinct(self):
        r=dict(case="D1",seed=606,subset="transfer",request="a",selected_ids=["s"],input_sha256="h",
               entry_state="open",final_class="none_met",revision="r")
        r.update({key:None for key in (*a.PAIRED,*a.CODES)})
        j=dict(r,arm="B",key="B-D1-606",normal_met=False,first_code="a",first_valid_ifc="1")
        k=dict(r,arm="V",key="V-D1-606",normal_met=True,first_code="b",first_valid_ifc="1")
        diffs=a.matched(a.paired_rows([k,j]))["all/BV"]
        self.assertEqual(diffs["normal_met"]["positive"],1)
        self.assertEqual(diffs["first_code_equal"]["different"],1)
        self.assertEqual(diffs["first_valid_ifc_equal"]["same"],1)
        self.assertEqual(diffs["first_submission_ifc_equal"]["missing"],1)
        with self.assertRaises(ValueError):a.paired_rows([j,dict(k,request="b")])


if __name__=="__main__":
    unittest.main()
