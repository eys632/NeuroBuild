"""Input guard tests and explicit isolated measurement controls. No model calls."""
from pathlib import Path
import json
import os
import unittest

from experiments.minimal12 import physics


class Arguments(unittest.TestCase):
    def test_finite_strict_queries(self):
        good=dict(op="path",floor="floor",start=[0.,0.],end=[1.,1.],width=.5)
        self.assertTrue(physics._query(good))
        for patch in (dict(extra=3),dict(width=True),dict(width=float("inf")),dict(width=-1),
                      dict(headroom=0),dict(start=["a",2]),dict(end=[4])):
            self.assertFalse(physics._query(dict(good,**patch)))
        for q in (None,1,{},dict(op="pair",a="new",b="invalid"),dict(op="section",a="new",axis="z"),
                  dict(op="pair",a="selected",b="new",expect="adjacent"),
                  dict(op="projection",a="new",axis="x",code="test")):
            self.assertFalse(physics._query(q))

    def test_approximation_does_not_certify_clearance(self):
        payload=dict(query=dict(op="pair",expect="clear"),result=dict(intersection_m3=None,estimated_m3=0))
        errors,unknown=[],[]
        physics._proposal(payload, errors, unknown)
        self.assertTrue(unknown)
        self.assertFalse(errors)

    def test_invalid_selection_is_not_sent(self):
        with self.assertRaises(ValueError):
            physics.measure(b"not input",b"not input",["bad-id"],[])


@unittest.skipUnless(os.getenv("NB_ISOLATED_CONTROLS")=="1", "requires existing VM and lab evidence")
class RealGuest(unittest.TestCase):
    old=Path(__file__).resolve().parents[2]/"runtime/generalization/experiment11"

    def read(self,key,case,queries):
        row=json.loads((self.old/"protocol.json").read_bytes())["cases"][case-1]
        raw=(self.old/"snapshot/base.ifc").read_bytes()
        candidate=(self.old/"views"/key/"candidate.ifc").read_bytes()
        data=physics.measure(raw,candidate,row["selected_ids"],queries)
        self.assertEqual(data["input_sha256"],row["input_sha256"])
        self.assertEqual(len(set(data["job_ids"])),2)
        folder=self.old.parent/"experiment12/dev-physics"
        folder.mkdir(parents=True,exist_ok=True)
        with (folder/(key+"-"+data["job_ids"][1]+".json")).open("x",encoding="utf8") as f:
            json.dump(data,f,indent=2)
        return data

    def test_unmodified(self):
        self.assertTrue(self.read("base",1,[])["contradictions"])

    def test_containment_section_and_interior(self):
        d=self.read("C-1-1",1,[dict(op="section",a="new",axis="z",at=.75),
                              dict(op="pair",a="new",b="floor",expect="inside"),
                              dict(op="section",a="new",axis="z",at=0)])
        self.assertFalse(d["contradictions"])
        results=d["details"]["candidate"]["queries"]
        self.assertEqual(results[0]["result"]["corners"],[6])
        self.assertAlmostEqual(results[0]["result"]["area"],.34)
        self.assertTrue(results[1]["result"]["a_in_b_xy"])
        self.assertIn("unknown",results[2])

    def test_clearance_and_conflicting_proposal(self):
        d=self.read("B-2-3",2,[dict(op="pair",a="selected",b="new",expect="intersect"),
                  dict(op="path",floor="floor",start=[0,-3.55],end=[-.7,-.11],width=.8),
                  dict(op="path",floor="floor",start=[0,-3.55],end=[-2.4,1],width=.8)])
        q=d["details"]["candidate"]["queries"]
        self.assertAlmostEqual(q[0]["result"]["distance_xy"],.3)
        self.assertTrue(q[1]["result"]["connected"])
        self.assertFalse(q[2]["result"]["connected"])
        self.assertEqual(len(d["contradictions"]),1)

    def test_disjoint_void_relation(self):
        d=self.read("B-3-1",3,[])
        self.assertEqual(len(d["contradictions"]),2)
        self.assertEqual(d["feedback"]["void_changes"][0]["removed_volume"],0)
        self.assertTrue(any((p["intersection_m3"] or 0) > 0 for p in d["details"]["candidate"]["pairs"]))

    def test_measured_subtraction(self):
        d=self.read("C-3-1",3,[dict(op="projection",a="selected",axis="x")])
        self.assertFalse(d["contradictions"])
        change=d["feedback"]["void_changes"][0]
        self.assertAlmostEqual(change["projected_loss"][0],2.784579,places=5)
        self.assertAlmostEqual(change["removed_volume"],.501224,places=5)
        self.assertTrue(d["feedback"]["original_root_attributes_preserved"])


if __name__=="__main__":
    unittest.main()
