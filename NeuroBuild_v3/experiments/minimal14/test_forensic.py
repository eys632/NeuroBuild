"""Study 14. Offline regression guards for study 13. Never call a model, VM or parse IFC."""
from unittest import TestCase, skipUnless
from experiments.minimal14 import forensic as f


class FunctionTests(TestCase):
    def test_shape_multiset(self):
        a = {"triangle_hash": "a"}
        b = {"triangle_hash": "b"}
        d = f.unique_shape({"1": a, "2": b})
        self.assertEqual(d, f.unique_shape({"old": b, "new": a}))
        self.assertNotEqual(d, f.unique_shape({"1": a, "2": b, "3": b}))

    def test_invalid_endpoints_do_not_establish_disconnection(self):
        q = {"query": {"op": "path"}}
        self.assertEqual(f.check_path(q), "unknown")
        result = {"connected": False}
        q["result"] = result
        for points, expected in [([True, True], "disconnected"), ([False, False], "both_invalid"),
                                 ([True, False], "one_invalid"), ([True, 0], "unknown")]:
            result["endpoint_access"] = points
            self.assertEqual(f.check_path(q), expected)

    def test_boundary_follows_control_flow(self):
        head = [{"stage": "observe"}]
        self.assertEqual(f.actual_next(head, 1, 4, [], "budget"), "terminal:budget")
        self.assertEqual(f.actual_next(head + [{"stage": "repair"}], 1, 4, [], "budget"), "rewrite")
        self.assertEqual(f.actual_next(head + [{"stage": "investigate"}], 1, 0, [],
                                       "duplicate_diagnostic"), "duplicate_probe")


@skipUnless((f.SOURCE / "frozen.json").exists(), "requires the original private archive")
class ArchiveTests(TestCase):
    @classmethod
    def setUpClass(cls):
        runs, cls.summary, _, _ = f.analyze()
        cls.jobs = {j["key"]: j for j in runs}

    def test_reconciled_evidence(self):
        s = self.summary
        self.assertEqual((s["jobs"], s["attempts"], s["model_calls"]), (75, 164, 685))
        self.assertEqual((s["all"]["candidates"], s["unique_ifc"], s["unique_mesh_sets"]), (110, 93, 64))
        g, = s["repeated_ifc"]
        self.assertEqual((len(g["views"]), g["unique_user_messages"], g["unique_independent"]), (18, 33, 9))
        self.assertEqual((s["first_bd"]["review_calls"], s["later_bd"]["review_calls"]), (109, 0))
        self.assertEqual((s["later_bd"]["unreviewed"], s["later_bd"]["unreviewed_met"]), (13, 7))
        self.assertEqual(s["returned_paths"], {"both_invalid": 59, "connected": 1, "one_invalid": 5})

    def test_inspect_exhaustion(self):
        s = self.summary
        self.assertEqual(s["after_investigation_limit"], {"rewrite": 22, "terminal:budget": 4})
        d = self.jobs["D-2-303"]
        reviews = [c for c in d["calls"] if "review" in c]
        self.assertEqual([(c["call"], c["at_next_boundary"]["calls"]) for c in reviews],
                         [(5, 7), (7, 5), (9, 3), (11, 1)])
        self.assertEqual(reviews[-1]["review"]["effective"], "inspect_candidate")
        self.assertEqual(reviews[-1]["review"]["following"], "rewrite")
        self.assertEqual(d["remaining"]["calls"], 0)
        self.assertEqual(d["candidates"][-1]["review_count"], 0)
        self.assertEqual(d["candidates"][-1]["outcome"], "met")

    def test_counterfactual_is_distinct_from_actual_choice(self):
        s = self.summary
        self.assertEqual(s["raw_coverage_categories"], {"semantic": 302})
        self.assertEqual(s["relabel_changed_actions"], 0)
        self.assertEqual(s["first_d"], {"inspect_candidate": 15})
        self.assertEqual(s["first_e"], {"finish": 14})
        self.assertEqual(s["supported_d_when_forced_finish"],
                         {"finish failed": 2, "finish met": 9, "finish partial": 2, "repair failed": 1})

    def test_overall_call_ordinal_is_not_review_count(self):
        note = f.clarification(self.jobs.values())
        for key, number in [("E-3-101", 6), ("E-3-303", 7)]:
            self.assertIn(f"| {key} | 2 | 1 | {number}/{number} |", note)
            self.assertIn(f"jobs/{self.jobs[key]['job_id']}/call-{number}.json", note)
