"""Explicit local VM checks. Does not run the historical programs being diagnosed."""
import json
from pathlib import Path
import unittest
from uuid import uuid4

from experiments.minimal12 import api

DATA = Path(__file__).resolve().parents[2]/"runtime/generalization"
LAB = DATA/"experiment11"


class InstalledApiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.output=DATA/"experiment12/dev-api"/uuid4().hex
        cls.output.mkdir(parents=True)
        print("API probe evidence",cls.output)
        cls.raw=(LAB/"snapshot/base.ifc").read_bytes()
        cls.catalog=cls.record("catalog",api.catalog(cls.raw))

    @classmethod
    def record(cls,name,value):
        with (cls.output/(name+".json")).open("x",encoding="utf8") as f:
            json.dump(value,f,ensure_ascii=False,allow_nan=False,indent=2)
        return value

    def test_verified_entries_and_bounded_context(self):
        table=self.catalog["symbols"]
        self.assertEqual(self.catalog["unit"],1)
        self.assertEqual(self.catalog["input_sha256"],api.digest(self.raw))
        self.assertNotIn("s.pose",table)
        self.assertIn("ShapeRep",table["s.box"])
        self.assertIn("Matrix4",table["pose"])
        self.assertIn("s.product",self.catalog["examples"])
        self.assertTrue(set(self.catalog["examples"]).issubset(table))
        guid=next(k for k,v in self.catalog["frames"].items() if "local_m" in v)
        summary=api.context(self.catalog,[guid],["Scene.extrude","prism","s.pose"],1900)
        self.assertTrue("s.extrude" in summary["api"] and "s.prism" in summary["api"])
        self.assertTrue(summary["api"]["s.pose"].startswith("No verified entry"))
        self.assertIn("T",summary["frames"][guid])
        self.assertLessEqual(len(api.core.compact(summary).encode()),1900)

    def test_mm_and_rotated_level(self):
        result=self.record("millimetres",api.catalog((DATA/"inputs/imported-mm.ifc").read_bytes()))
        self.assertAlmostEqual(result["unit"],.001)
        frames=list(result["frames"].values())
        self.assertTrue(any(f["T"][0]==[0.,-1.,0.,10.] for f in frames))
        self.assertTrue(any(f.get("local_m",[None,None])[1]==[.4,.4,3.] for f in frames))

    def test_static_check_does_not_execute_source(self):
        source="raise RuntimeError('archived text must never execute')\n"
        source+="s.box(wrong=3)\ns.pose()\nmodel.by_guid('old-guid')\n"
        result=self.record("binding",api.check(self.raw,source,["old-guid"]))
        self.assertEqual([row["symbol"] for row in result["errors"]],["s.box","s.pose","model.by_guid"])
        self.assertIn("Candidate-only",result["errors"][-1]["issue"])
        self.assertEqual(result["source_sha256"],api.digest(source.encode()))

    def test_invalid_syntax(self):
        result=self.record("syntax",api.check(self.raw,"x=1\nif x\n"))
        self.assertEqual(result["errors"][0]["line"],2)

    def test_legal_calls_and_qualified_fallback(self):
        code = """shape, matrix = s.prism([(0,0),(1,0),(0,1)], 0., 1.)
new_matrix=s.translated(matrix, dz=.7)
rep=s.extrude(s.disk(.1),.2)
def local_helper(s):
    return s.pose()
"""
        result=self.record("legal",api.check(self.raw,code))
        self.assertFalse(result["errors"])
        self.assertTrue(result["warnings"])

    def test_historical_submissions_as_data(self):
        # A successful static check does not assert that the design is correct.
        index=json.loads((LAB/"B/run.json").read_bytes())["jobs"]
        checked=flagged=0
        for uid in index.values():
            folder=LAB/"B/web-jobs"/uid
            attempts=json.loads((folder/"result.json").read_bytes())["attempts"]
            for attempt in attempts:
                n=attempt["attempt"]
                source=(folder/f"code-{n}.py").read_bytes().decode("utf8")
                self.assertEqual(attempt["code_sha256"],api.digest(source.encode()))
                r=self.record(f"{uid}-{n}",api.check(self.raw,source))
                self.assertEqual(bool(r["errors"]),attempt["status"]=="python_failed")
                checked+=1
                flagged+=bool(r["errors"])
        self.assertEqual((checked,flagged),(7,5))
