"""Only the existing reference calibration and its hand controls are read."""
import copy
import re
import unittest

import viewdata09 as review


class ProjectionContract(unittest.TestCase):
    def test_formula_round_trip_and_closed_alphabet(self):
        for case, task in review.TASKS.items():
            ref = review.reference(case)
            for root in ref["trees"].values():
                tree = review._tree(root, task["inputs"])
                formula = review._formula(tree)
                self.assertEqual(review.interface.parse_expr(formula, task["inputs"]), tree)
        for bad in ("@filename", ["open", 1], True, float("inf")):
            with self.assertRaises(ValueError):
                review._tree(bad, {})

    def test_rejected_definition_never_becomes_geometry(self):
        task = review.TASKS["slotmid"]
        field = {"from":"왼쪽", "to":"새용어", "axis":"+X", "unit":"mm"}
        def record():
            return dict(stage="ok", text=review.encode(dict(definitions={"d":field},
                                                             expressions={"d":"W/2"})).decode())
        shown = review._rejected(record(), task)
        self.assertEqual(shown["words"], ["새용어"])
        self.assertEqual(shown["entries"][0]["expression"], "W / 2")
        self.assertNotIn("dimensions", shown)
        field["to"] = "<script>"
        self.assertIsNone(review._rejected(record(), task))
        self.assertNotIn("name", review._issue("duplicate or reserved name"))

    def test_outside_id_refused(self):
        for rid in ("", ".", "..", "/tmp", "../run", "x/y", "x" * 65):
            with self.assertRaises(ValueError):
                review.build(rid)

    def test_unreached_assignments_keep_all_boundaries(self):
        for case in review.TASKS:
            steps = list(review._steps(case, None, None, {}, {}, None))
            self.assertEqual([s["id"] for s in steps if s["kind"] == "valid"],
                             [name for name, *_ in review.sequence(case, review.TASKS[case]["inputs"])])
            self.assertEqual(sum(s["kind"] == "invalid" for s in steps),
                             sum(len(bad) for *_, bad in review.boundaries(case)))
            for s in steps:
                self.assertFalse(s["success"] or s["reached"] or s["meshes"] or s["metrics"])
                self.assertEqual(s["actual"], {"처리": "미도달"} if s["kind"] == "invalid" else {})
                self.assertIsNone(s["preserved"])


@unittest.skipUnless((review.REF / "proof.json").is_file(), "requires local ref03 measurements")
class ReferenceEvidence(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = review.references()
        cls.arms = {c["id"]: c["arms"]["ref"] for c in cls.data["cases"]}

    def test_real_state_count_and_measurements(self):
        self.assertEqual(len(self.arms), 24)
        valid = invalid = 0
        for case, ref in self.arms.items():
            self.assertTrue(ref["success"])
            steps = {s["id"]: s for s in ref["steps"]}
            for s in steps.values():
                self.assertTrue(s["success"] and s["reached"] and s["preserved"])
                if s["kind"] == "invalid":
                    invalid += 1
                    self.assertTrue(any(flag["flipped"] and not flag["ok"] for flag in s["comparisons"]))
                    self.assertEqual(s["actual"]["처리"], "정상 거부")
                    self.assertFalse(s["meshes"] or s["metrics"])
                    continue
                valid += 1
                self.assertEqual(set(s["meshes"]), set(review.TASKS[case]["outputs"]))
                self.assertTrue(s["actual"] and s["expected"] and s["metrics"])
                self.assertTrue(all(m["ok"] for m in s["metrics"]))
                for label, x in s["actual"].items():
                    self.assertAlmostEqual(x, s["expected"][label], delta=.05)
            for restored in ("xy_back", "yx_back"):
                self.assertEqual(steps["start"]["meshes"], steps[restored]["meshes"])
            self.assertEqual(steps["xy"]["meshes"], steps["yx"]["meshes"])
        self.assertEqual((valid, invalid), (280, 32))

    def test_distinct_intents_keep_the_same_coordinate_system(self):
        for a, b in review.PAIR.values():
            x, y = ({s["id"]: s for s in self.arms[case]["steps"]} for case in (a, b))
            self.assertEqual(x["start"]["meshes"], y["start"]["meshes"])
            self.assertTrue(any(x[k]["meshes"] != y[k]["meshes"] for k in ("x", "y")))
        ids = self.arms["freegap"]["steps"][0]["meshes"]
        for name, lo, hi in (("o", 300, 500), ("j", 800, 900)):
            mesh = self.data["meshes"][ids[name]]
            xs = mesh["vertices"][::3]
            self.assertEqual((min(xs), max(xs)), (lo, hi))
        for mesh in self.data["meshes"].values():
            self.assertTrue(mesh["vertices"] and mesh["indices"])
            self.assertEqual(len(mesh["vertices"]) % 3, 0)
            self.assertEqual(len(mesh["indices"]) % 3, 0)
            self.assertEqual(set(mesh["indices"]), set(range(len(mesh["vertices"]) // 3)))

    def test_hand_defects_are_not_replaced_by_references(self):
        for name in ("fixed", "half", "axis", "equality", "film", "localfilm", "flipped"):
            folder = review.REF / name
            record = review._read_json(folder / "result.json")
            review._verify_design(record, {"doc": review._read_json(folder / "submission.json")})
            ref = self.arms[record["case"]]
            steps = list(review._steps(record["case"], folder, record, {}, {}, ref))
            failed = next(step for step in steps if step["id"] == record["first"])
            self.assertFalse(failed["success"])
            self.assertTrue(failed["expected"])
            if name in ("axis", "equality"):
                self.assertFalse(failed["meshes"])
            else:
                self.assertTrue(failed["meshes"] and any(not m["ok"] for m in failed["metrics"]))
            if name == "flipped":
                self.assertEqual(failed["actual"]["윗부재 중심 X (mm)"], 600)
                self.assertEqual(failed["expected"]["윗부재 중심 X (mm)"], 200)
            if name == "fixed":
                self.assertTrue(steps[0]["success"])

    def test_evidence_integrity_and_redaction(self):
        raw = review.encode(self.data).decode()
        for secret in ("GPU-", "/home/", "127.0.0.1", ".json", ".brep", '"pid"', '"worker"',
                       '"observer"', '"commands"', '"sha256"', '"response"', '"doc"', '"trace"', "</script"):
            self.assertNotIn(secret, raw)
        self.assertIsNone(re.search(r"[a-f0-9]{32}", raw))
        record = review._read_json(review.REF / "slotmid/result.json")
        altered = copy.deepcopy(record)
        altered["steps"]["start"]["ok"] = False
        with self.assertRaises(ValueError):
            review._verify_design(altered, review.reference("slotmid"))
        altered = copy.deepcopy(record)
        altered["evidence"]["states"]["start"]["observation"] = "changed"
        with self.assertRaises(ValueError):
            review._observation(review.REF / "slotmid", altered, "start", altered["steps"]["start"])


if __name__ == "__main__":
    unittest.main()
