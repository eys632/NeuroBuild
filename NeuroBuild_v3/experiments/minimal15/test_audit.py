"""Unit tests of the post-seal comparison, using synthetic observations only."""
from copy import deepcopy
import json
import unittest

from experiments.minimal15 import audit, intent


def row():
    text="장 A를 월드 Y축 음의 방향으로 28 cm만 평행이동해줘. 장 B는 유지해."
    spec=dict(request=text,selected_ids=["a","b"],sha256="a"*64)
    truth=dict(allowed={"a":["move"]},reference=[],protected=["b"],ask=False,new=False,
               facts=[dict(subject="a",kind="delta",value=[0,-.28,0],frame="world")])
    first=dict(request=text,base=spec["sha256"],selection=spec["selected_ids"],version=1,
               choice="inspect_original",scope="two selected")
    proposal=dict(edits=[dict(subject="S0",field="move",clause="Q0"),
                         dict(subject="S1",field="preserve",clause="Q1")],
                  additions="no",addition_basis="Q0",
                  quantities=[dict(token="V0",subject="S0",metric="displacement",axis="Y",frame="world")],
                  plan="move",proposed_defaults="",symbols=[],uncertainty="")
    doc=intent.assemble(first,intent.spans(text),dict(S0="a",S1="b"),intent.quantities(text),proposal,
                        {"a":{"name":"장 A"},"b":{"name":"장 B"}},dict(job_id="z",frames={}))
    return spec,truth,dict(entry=first,intent=doc)


def reseal(doc):
    doc["seal"]=audit.fingerprint({k:v for k,v in doc.items() if k!="seal"})


class Audit(unittest.TestCase):
    def test_seals_and_source(self):
        spec,truth,log=row()
        ok=audit.assess("id","N3",spec,truth,log,{})
        self.assertEqual((ok["counts"]["scope_exact"],ok["counts"]["bound"]),(1,1))
        log["intent"]["permissions"][0]["fields"]=[]
        with self.assertRaisesRegex(ValueError,"interpretation drift"):
            audit.assess("id","N3",spec,truth,log)
        reseal(log["intent"])
        log["entry"]["scope"]="rewritten"
        with self.assertRaisesRegex(ValueError,"entry changed"):
            audit.assess("id","N3",spec,truth,log)

    def test_proposed_unresolved_and_granted(self):
        spec,truth,log=row()
        doc=log["intent"]
        doc["proposal"]["edits"][1]["field"]="name"
        p=doc["permissions"][1]
        p.update(role="name",status="unresolved")
        unresolved=audit.changes("N3",spec,truth,doc)
        self.assertEqual(unresolved["proposed_excess"],[["b","name"]])
        self.assertEqual(unresolved["unresolved"],[["b","name"]])
        self.assertFalse(unresolved["excess"])
        p.update(fields=["name"],status="bound")
        doc["additions"]="yes"
        bad=audit.changes("N3",spec,truth,doc)
        self.assertEqual(bad["protected_edits"],[["b","name"]])
        self.assertEqual(bad["excess"],[["b","name"],["new","add"]])
        self.assertEqual(len(bad["bad_basis"]),1)

    def test_wrong_sign_and_frame(self):
        spec,truth,log=row()
        r=log["intent"]["requirements"][0]
        r.update(expected=[.28],frame="initial_local",subject="b",metric="distance")
        scored=audit.bindings("N3",spec["request"],truth,[r])
        self.assertEqual(scored["bindings"][0]["status"],"wrong")
        self.assertEqual(set(scored["bindings"][0]["wrong"]),{"expected","subject","metric","frame"})
        reseal(log["intent"])
        counts=audit.assess("id","N3",spec,truth,log)["counts"]
        self.assertEqual((counts["unsupported_values"],counts["hint_lost"]),(1,1))

    def test_quantitative_hints_remain_distinct(self):
        spec,truth,log=row()
        hints=log["intent"]["proposal"]["quantities"]
        hints[0]=dict(hints[0],subject="S1",metric="distance")
        reseal(log["intent"])
        counts=audit.assess("id","N3",spec,truth,log)["counts"]
        self.assertEqual((counts["hint_wrong"],counts["hint_corrected"],counts["bound"]),(1,1,1))
        hints.append(dict(hints[0]))
        reseal(log["intent"])
        counts=audit.assess("id","N3",spec,truth,log)["counts"]
        self.assertEqual((counts["hint_multiple"],counts["hint_corrected"]),(1,0))

    def test_token_ids_from_original_call(self):
        spec,truth,log=row()
        start=spec["request"].index("28 cm")
        values={"V7":dict(literal="28 cm",span=[start,start+5])}
        contents=json.dumps(dict(request=spec["request"],numbers=values))
        body=dict(messages=[{},{"content":contents}])
        log.update(calls=[dict(stage="intent"),dict(stage="lookup",body=body)])
        offered=audit.offered_tokens(log,spec)
        self.assertEqual(offered,values)
        counts=audit.assess("id","N3",spec,truth,log,offered=offered)["counts"]
        self.assertEqual((counts["hint_extra"],counts["hint_omitted"],counts["hint_bound"]),(1,1,0))
        with self.assertRaisesRegex(ValueError,"request changed"):
            audit.offered_tokens(log,dict(spec,request="another"))

    def test_preserved_does_not_imply_anchor(self):
        spec,truth,log=row()
        truth["reference"]=["b"]
        scope=audit.changes("N3",spec,truth,log["intent"])
        self.assertEqual(scope["missing_reference"],["b"])
        log["intent"]["requirements"][0]["reference"]="b"
        scope=audit.changes("N3",spec,truth,log["intent"])
        self.assertEqual(scope["missing_reference"],[])
        self.assertEqual(scope["explicit_references"],[])
        self.assertEqual(scope["requirement_references"],["b"])

    def test_repeated_source_number(self):
        text="X 방향으로 30 cm. 지름은 30 cm."
        truth=dict(facts=[dict(subject="a",kind="delta",value=[.30,0,0],frame="world"),
                          dict(subject="new",kind="diameter",value=.30,frame=None)])
        expected,_=audit.expected("N6",text+" 하나",truth)
        req=dict(**expected[1]["target"],quantity_span=expected[0]["span"],literal="30 cm",
                 quote=text,span=[0,len(text)])
        a=audit.bindings("N6",text+" 하나",truth,[req])
        self.assertEqual([r["status"] for r in a["bindings"]],["wrong","missing","missing"])

    def test_unsupported_extra_proposal(self):
        spec,truth,log=row()
        doc=log["intent"]
        extra=deepcopy(doc["requirements"][0])
        extra.update(quote="유지? 10cm",expected=[.1])
        doc["requirements"].append(extra)
        doc["plan"]["proposed_defaults"]="space 0.25m"
        reseal(doc)
        scored=audit.assess("id","N3",spec,truth,log)
        self.assertEqual(scored["counts"]["untraceable_extra"],1)
        self.assertEqual(scored["defaults_manual"],["0.25"])
        self.assertEqual(scored["counts"]["wrong_binding"],0)

    def test_missing_scope_and_unnecessary_question(self):
        spec,truth,log=row()
        log.update(intent=None,question="옮길까요?",status="needs_info")
        s=audit.assess("id","N3",spec,truth,log,{})["counts"]
        self.assertEqual((s["missing_intent"],s["missing"],s["unnecessary_question"]),(1,1,1))
        self.assertEqual(s["scope_exact"],0)

    def test_question_wait_is_separate(self):
        spec,truth,log=row()
        truth.update(allowed={},ask=True,facts=[])
        log.update(intent=None,question="어디로 이동할까요?",status="needs_info",attempts=[],calls=[dict(stage="intent")])
        choice=dict(normal=False,candidates=[],selected=None)
        good=audit.assess("id","T5",spec,truth,log,choice)
        self.assertEqual((good["counts"]["needs_scope"],good["counts"]["question_wait"]),(0,1))
        late=audit.assess("id","T5",spec,truth,log,choice,["code.py"])
        self.assertEqual(late["counts"]["question_wrong_or_late"],1)
        log.update(question="")
        self.assertEqual(audit.assess("id","T5",spec,truth,log,choice)["counts"]["missing_question"],1)

    @unittest.skipUnless((audit.LAB/"transfer/frozen.json").exists(),"local pre-registration absent")
    def test_all_frozen_source_labels(self):
        specs,truth=audit.sources()
        self.assertEqual(len(specs),19)
        for k,s in specs.items():
            gold,_=audit.expected(k,s["request"],truth[k])
            actual=[]
            for item in gold:
                proposal=deepcopy(item["target"])
                proposal.update(quote=s["request"],span=[0,len(s["request"])],
                                quantity_span=item["span"],literal=item["literal"])
                actual.append(proposal)
            checks=audit.bindings(k,s["request"],truth[k],actual)
            self.assertTrue(all(r["status"]=="bound" for r in checks["bindings"]),k)
            self.assertFalse(checks["extra_requirements"],k)


if __name__=="__main__":
    unittest.main()
