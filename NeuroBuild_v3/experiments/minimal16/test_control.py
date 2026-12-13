"""Read-only archive checks. Deliberate mutations and fabricated replies exist in memory only."""
from copy import deepcopy
import json
import unittest
from experiments.minimal14 import flow
from experiments.minimal16 import agent, boundary, compare, intent, observations, verifier
from experiments.minimal16.invariants import validate
from experiments.minimal16.protocol import LAB, OLD, read

PAIR=LAB/"pairs"


def claim(op,clause="Q0",subject="S0"):
    return dict(subject=subject,op=op,clause=clause,mode="required")


class SyntheticEntry(unittest.TestCase):
    def test_reserved_decision(self):
        s=dict(request="먼저 위치를 물어봐. 답변을 기다려.",selected_ids=["id"],input_sha256="source")
        def answer(text):
            return lambda *args:json.dumps(dict(next=text))
        for bad in ("GO","어디? 언제?","print(1) 어디?","어디"):
            with self.assertRaises(agent.Stopped):intent.enter(answer(bad),s)
        waiting=intent.enter(answer("어디에 둘까요?"),s)
        self.assertEqual(waiting["choice"],"wait")
        resumed=intent.enter(answer("GO"),s,dict(question=waiting["question"],answer="중앙"))
        self.assertEqual((resumed["choice"],resumed["version"]),("inspect_original",2))
        self.assertEqual(resumed["selection_hash"],waiting["selection_hash"])

    def test_negation_cannot_grant_a_right(self):
        q="위치는 이동하지 마. 이름만 Oak로 바꿔줘."
        found,_,declined,_=intent.scan(q,intent.parts(q),{"x":{"name":"desk"}},{"S0":"x"},{})
        self.assertEqual([x["op"] for x in found],["name"])
        self.assertIn(["Q0","move"],declined)

    def test_competing_and_permissive_phrasing(self):
        for text in ("월드 Y축 음의 방향으로 65cm 옮겨줘. 이동은 금지야.",
                     "이름을 Birch로 바꿔도 돼.","65cm 옮겨도 돼."):
            with self.assertRaises(ValueError):boundary.enforce(text)
        self.assertTrue(boundary.enforce("이름만 Birch로 바꿔줘. 위치와 회전은 유지해."))


@unittest.skipUnless((OLD/"sealed.json").exists(),"local 15 evidence required")
class ActualArchive(unittest.TestCase):
    def test_actual_contradictory_plans_and_bound_measurements(self):
        from experiments.minimal15.evaluate import protocol
        total=contradictions=0
        for j in protocol()["order"]:
            log=read(OLD/"jobs"/j["job_id"]/"result.json")
            for rec in log["attempts"]:
                if rec.get("measurement"):
                    validate(rec["measurement"],source=log["input_sha256"],
                             candidate=rec["candidate_sha256"],selected=log["selected_ids"])
                    total+=1
            if j["arm"] not in "BC" or j["case"] not in (1,2):continue
            raw=json.loads(next(c["public_response"] for c in log["calls"] if c["stage"]=="lookup"))
            self.assertEqual(raw["additions"],"no")
            self.assertEqual(log["intent"]["additions"],"no")
            self.assertTrue(intent.match(intent.SIGNS["create"],raw["plan"]))
            self.assertTrue(agent.classification("B",log)["blocked"])
            contradictions+=1
        self.assertEqual((total,contradictions),(51,12))


@unittest.skipUnless((LAB/"rules/sealed.json").exists(),"local 16 fixture evidence required")
class SealedMeasurements(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        compare.check()
        protected=read(LAB/"rules/sealed.json")
        for path,sha in protected.items():
            if compare.h(LAB/"rules"/path)!=sha:raise ValueError("changed layer 1 record")
        cls.jobs={r["key"]:r for r in read(PAIR/"inputs.json")["jobs"]}
        cls.truth=read(PAIR/"truth.json")
        cls.scopes=read(LAB/"rules/contracts.json")
        cls.results=read(LAB/"rules/decisions.json")

    def record(self,key,side="positive"):
        job=self.jobs[key]
        return observations.record(job,job["variants"][self.truth[key][side]])

    def synthetic(self,key,actions,text=None):
        job=self.jobs[key]
        first=dict(request=text or job["request"],selection=job["selected_ids"],version=1,base=job["sha256"])
        items=self.record(key)["measurement"]["details"]["original"]["items"]
        proposal=dict(actions=actions,plan="",proposed_defaults="",symbols=[],predicates=[])
        return intent.assemble(first,items,observations.catalog(job),proposal)

    def test_all_measured_pairs_reproduce_exact_decisions(self):
        self.assertEqual(len(self.jobs),10)
        for key,spec in self.jobs.items():
            for side in ("positive","negative"):
                rec=self.record(key,side)
                validate(rec["measurement"],selected=spec["selected_ids"],source=spec["sha256"],
                         candidate=rec["candidate_sha256"])
                verdict=verifier.assess(self.scopes[key],rec)[-1]
                self.assertEqual(verdict,self.results[key][self.truth[key][side]])
                self.assertEqual(verdict["passed"],side=="positive")
                if side=="negative":
                    self.assertTrue(verdict["violations"])

    def test_same_candidate_opposite_authority(self):
        self.assertEqual(self.record("P1")["candidate_sha256"],self.record("P2","negative")["candidate_sha256"])
        for key,reason in (("P1","missing required move"),("P2","outside scope move"),
                           ("P4","outside scope move"),("P6","connected assembly"),("P8","through "),
                           ("P9","assignment has no complete match"),("P10","outside scope rotation")):
            bad=verifier.assess(self.scopes[key],self.record(key,"negative"))[-1]
            self.assertTrue(any(reason in x for x in bad["violations"]))

    def test_synthetic_excess_proposal_requires_unchanged_witness(self):
        scope=self.synthetic("P2",[claim("name"),claim("move")])
        self.assertEqual([r["role"] for r in scope["permissions"]],["name"])
        ok=self.record("P2")
        good=verifier.assess(scope,ok)[-1]
        self.assertTrue(good["passed"])
        self.assertEqual(good["rights"]["discharged"][0]["jobs"],ok["measurement"]["job_ids"])
        changed=self.record("P2","negative")
        unknown=deepcopy(ok)
        unknown["measurement"]["extra"]["scoped_graph_unchanged"]=False
        for bad in (changed,unknown):
            verdict=verifier.assess(scope,bad)[-1]
            self.assertFalse(verdict["passed"])
            self.assertFalse(verdict["rights"]["discharged"])

    def test_synthetic_optional_motion_and_inherited_numeric_veto(self):
        text="선택한 수납 벤치의 이름을 South01로 바꿔줘. 필요하면 월드 Y축 음의 방향으로 65cm 옮겨줘."
        scope=self.synthetic("P2",[claim("name"),claim("move","Q1")],text)
        self.assertEqual([p["mode"] for p in scope["permissions"]],["required","optional"])
        verdict=verifier.assess(scope,self.record("P2"))[-1]
        self.assertFalse(verdict["rights"]["violations"])
        self.assertTrue(any(x["observed"].get("not_exercised") for x in verdict["checks"]))
        # Known false rejection in the frozen policy. This does not count as an agent success.
        self.assertFalse(verdict["passed"])
        self.assertTrue(any("world bbox delta Y" in x for x in verdict["violations"]))

    def test_mixed_summaries_reproduce_frozen_gap_and_are_stopped(self):
        for key in ("P5","P6","P8","P9"):
            bad=self.record(key,"negative")
            e,packet,before=verifier.assess(self.scopes[key],bad)
            self.assertFalse(before["passed"])
            m=bad["measurement"]
            m["extra"]=self.record(key)["measurement"]["extra"]
            # The frozen decision alone trusts its derived supplement. Never persist this mutation.
            self.assertTrue(verifier.decide(self.scopes[key],e,packet,m)["passed"])
            with self.assertRaises(ValueError):validate(m)

    def test_source_candidate_selection_and_probe_substitution(self):
        r=self.record("P1")
        m=r["measurement"]
        for kwargs in (dict(source=r["candidate_sha256"]),dict(candidate=r["input_sha256"]),dict(selected=[])):
            with self.assertRaises(ValueError):validate(m,**kwargs)
        for field in ("original","candidate"):
            other=deepcopy(m)
            other["details"][field]["job_id"]=self.record("P5")["measurement"]["job_ids"][0]
            with self.assertRaises(ValueError):validate(other)
        m["details"]["candidate"]["job_id"]=m["job_ids"][1]=m["job_ids"][0]
        with self.assertRaises(ValueError):validate(m)

    def test_synthetic_secondary_query_chain(self):
        from experiments.minimal16.measure import _compare
        m=self.record("P3")["measurement"]
        extra=deepcopy(m)
        for n,k in enumerate(("original","candidate")):
            extra["details"][k]["job_id"]=extra["job_ids"][n]=f"00000000-0000-4000-9000-{n:012d}"
        extra["details"]["candidate"]["queries"]=[dict(query=dict(op="test"),unknown="synthetic")]
        detail=extra["details"]
        detail["delta"]=_compare(detail["original"],detail["candidate"],[])
        extra["unknown"]=detail["delta"]["unknown"]
        flow.combine(m,extra)
        self.assertTrue(validate(m))
        m["details"]["candidate"]["queries"]=[]
        with self.assertRaises(ValueError):validate(m)

    def test_stale_review_on_same_bytes_and_changed_request(self):
        r=self.record("P3")
        request=self.jobs["P3"]["request"].replace("40cm","45cm")
        scope=self.synthetic("P3",[claim("move")],request)
        current=verifier.assess(scope,r)[-1]
        previous=verifier.assess(self.scopes["P3"],r)[-1]
        self.assertFalse(current["passed"])
        self.assertTrue(previous["passed"])
        fake=dict(binding=previous,effective="finish",action="finish",violations=[])
        with self.assertRaises(ValueError):
            boundary.link(scope,request,scope["selection"],r,fake)
        replaced=deepcopy(scope)
        replaced["requirements"][0]["expected"]=[.40]
        with self.assertRaises(ValueError):verifier.assess(replaced,r)


if __name__=="__main__":
    unittest.main()
