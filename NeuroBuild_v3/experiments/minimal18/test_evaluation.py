"""No VM or geometry. Use evaluate_parity for actual archive cases."""
from itertools import permutations
import unittest
from .evaluate import schedule, summarize
from .purpose import classify, brief, historical_brief


def product(*kinds, roles=(), schema="IFC4", **kwargs):
    return dict(dict(schema=schema, classes=kinds, roles=list(roles),
                     load_bearing=None, predefined=None, selected_void=False), **kwargs)


class TestPostScoring(unittest.TestCase):
    def test_identical_name_different_use(self):
        rule = historical_brief(5)
        p = product("IfcColumn", name="Display Stand 1")
        self.assertEqual(classify(rule, p)[0], "contradicted")
        self.assertEqual(classify(brief("column"), p)[0], "aligned")
        self.assertEqual(classify(rule, product("IfcBuildingElementProxy", name="Display Stand 1"))[0], "unverified")
        self.assertEqual(classify(rule, product("IfcBuildingElementProxy", roles=["DISPLAY"]))[0], "aligned")
        self.assertEqual(classify(rule, product("IfcFurnishingElement", roles=["exhibit"]))[0], "aligned")
        self.assertEqual(classify(rule, product("IfcFurnishingElement", roles=["exhibit"],
                                               schema="IFC2X3"))[0], "unverified")
        self.assertEqual(classify(brief(ifc="IfcWall"), p)[0], "contradicted")
        self.assertEqual(classify(historical_brief("N5"), p)[0], "not_applicable")

    def test_semantics_and_relation(self):
        self.assertEqual(classify(brief("seating"), product("IfcFurnishingElement", predefined="DESK"))[0],
                         "contradicted")
        self.assertEqual(classify(brief("opening"), product("IfcOpeningElement"))[0], "contradicted")
        self.assertEqual(classify(brief("opening"), product("IfcOpeningElement", selected_void=True))[0], "aligned")
        self.assertEqual(classify(brief("partition"), product("IfcWall",load_bearing=True))[0], "contradicted")

    def test_missing_semantics_does_not_overwrite_numeric_verdict(self):
        before = dict(sha256="candidate", scene_sha256="scene", duration_ms=2, job_id="a")
        required = dict(required=True, state="unverified")
        verdict = dict(job_id="b", duration_ms=3, purpose=required, grade=dict(
            verdict="met", facts={}, common={"protected_mesh": True}, request_proxies={}, study_assumptions={}))
        result = summarize(5, before, verdict)
        self.assertEqual(result["outcome"], "met")
        self.assertFalse(result["audited_met"])
        self.assertEqual(result["probe_ms"], 5)
        required["state"] = "aligned"
        self.assertTrue(summarize(5, before, verdict)["audited_met"])

    def test_schedule(self):
        cases = [(i,s,"main") for i in range(1,6) for s in (101,202,303)]
        for prefix, n, seed, subset in (("N",8,404,"new"),("D",6,606,"transfer"),
                                        ("E",6,707,"unseen"),("F",12,808,"fresh")):
            cases.extend((prefix+str(i),seed,subset) for i in range(1,n+1))
        seq = tuple(permutations("WGT"))
        order = [dict(key=f"{arm}-{case}-{seed}", case=case, seed=seed, arm=arm, subset=subset,
                      job_id=f"{i*3+j:032x}") for i,(case,seed,subset) in enumerate(cases)
                 for j,arm in enumerate(seq[i%6])]
        schedule(order)
        with self.assertRaises(ValueError):
            schedule(order[1:]+order[:1])
        with self.assertRaises(ValueError):
            schedule(order[:-1]+[order[0]])
        with self.assertRaises(ValueError):
            schedule([dict(o, seed=999) if o["case"]=="D4" else o for o in order])


if __name__ == "__main__":
    unittest.main()
