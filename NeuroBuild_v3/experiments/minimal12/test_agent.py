"""Tests for scope binding, diagnostics, experiment identity and guards."""
from copy import deepcopy
from pathlib import Path
import json
import unittest

from experiments.minimal12 import agent
from experiments.minimal12.rubric import measure_checks

LAB=Path(__file__).resolve().parents[2]/"runtime/generalization"
def read(name):
    return json.loads((LAB/name).read_bytes())

class Controls(unittest.TestCase):
    def test_exit_guard(self):
        self.assertEqual(agent.next_action("finish",["inconsistent"]),"repair")
        self.assertEqual(agent.next_action("finish",[]),"finish")
        self.assertEqual(agent.next_action("ask",["inconsistent"]),"ask")

    def test_no_synthetic_claim(self):
        check=dict(unknown=[],contradictions=[],details=dict(original=dict(items={}),
                   candidate=dict(items={}),delta=dict(deleted=["abc"],modified=[])))
        claim=dict(observation="original_elements_preserved",quote="preserve")
        agent.check_assertions("request",[],[claim],check)
        self.assertFalse(check["contradictions"])
        self.assertTrue(check["unknown"])
        agent.check_assertions("please preserve all",[],[claim],check)
        self.assertIn("abc",check["contradictions"][0])

    def test_history_on_real_error(self):
        p=LAB/"experiment11/B/web-jobs/4d4ed5ee4bb340cca9630c369c267d77"
        actual=json.loads((p/"result.json").read_bytes())
        item=dict(actual["attempts"][0],input_sha256=actual["input_sha256"])
        hist=agent.history_entry(item,(p/"code-1.py").read_text(encoding="utf8"),{})
        self.assertIn("s.extrude",hist["actual_call"])
        self.assertIn("TypeError",hist["kind"])
        self.assertEqual(hist["source"],item["code_sha256"])

    def test_original_controls(self):
        base=read("experiment12/checks/base.json")
        inputs=read("experiment12/inputs.json")
        for tag,expected in (("C-1-1","met"),("C-2-1","met"),("C-3-1","met"),
                             ("B-2-3","partial"),("B-3-1","failed")):
            n=int(tag[2])
            obs=read("experiment12/checks/"+tag+".json")
            outcome=measure_checks(n,base,obs,inputs["jobs"][n-1]["selected_ids"])
            self.assertEqual(outcome["verdict"],expected)
            fake=deepcopy(obs)
            fake["original_graph"]="wrong"
            self.assertEqual(measure_checks(n,base,fake,inputs["jobs"][n-1]["selected_ids"])["verdict"],"failed")
        for n in (4,5):
            self.assertEqual(measure_checks(n,base,base,inputs["jobs"][n-1]["selected_ids"])["verdict"],"failed")

    def test_stale_reference(self):
        survey={"world_bounds":[dict(guid="a")]}
        q=agent.query_schema(survey,{"changed":[dict(guid="b")]})
        self.assertNotIn("stale",str(q))
        keys=q["properties"]["queries"]["items"]["anyOf"][0]["properties"]["a"]["enum"]
        self.assertIn("a",keys)
        self.assertIn("b",keys)
        self.assertNotIn("stale",keys)
