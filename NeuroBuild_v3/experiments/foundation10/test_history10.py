"""Small in-memory tests for the historical joins. No historical records needed."""
import unittest
from unittest.mock import Mock

import history10 as h


class HistoryTests(unittest.TestCase):
    def test_union_counts_rows_once_and_keeps_other_overlaps(self):
        rows = []
        for labels, arm, g, r in [
            ([h.REF, h.CENTER, "extra"], "D", "one", "a"),
            ([h.CENTER], "D", "one", "b"),
            (["extra", h.REF], "C", "two", "a"),
            (["other"], "A", "three", ""),
        ]:
            rows.append(dict(group="g", arm=arm, G=g, R=r, **h.annotation("|".join(labels))))
        out = h.summarize_tags(rows)
        self.assertEqual(out["union"]["n"], 3)
        self.assertEqual(out["union"]["distinct_g"], 2)
        self.assertEqual(out["union"]["shared_c_d_r"], 1)
        self.assertEqual(out["intersection"]["n"], 1)
        self.assertEqual(out["multiple"]["n"], 2)
        self.assertEqual(out["all"]["n"], 4)

    def test_no_duplicate_ids_or_tags(self):
        for token in ("", "x|x", "|x"):
            with self.assertRaises(ValueError):
                h.annotation(token)
        with self.assertRaises(ValueError):
            h.index([dict(key="one"), dict(key="one")])

    def test_no_submission_is_different_from_no_observation(self):
        self.assertEqual(h.observation(False, False, False), "G_not_sent")
        self.assertEqual(h.observation(True, False, False), "G_not_executable")
        self.assertEqual(h.observation(True, True, False), "not_measured")
        self.assertEqual(h.observation(True, True, True), "measured")
        for triple in ((False, True, False), (True, False, True)):
            with self.assertRaises(ValueError):
                h.observation(*triple)

    def test_pair_cannot_cross_seeds(self):
        def sample(seed, side):
            passed = (seed == 1 and side == "a") or (seed == 2 and side == "b")
            return dict(seed=seed, group="g", side=side, A=passed, B=False, B_prime=seed == 2)
        data = [sample(seed, side) for seed in (1, 2) for side in "ab"]
        self.assertEqual(h.contrast(data)["A"], 2)
        result = h.contrast(h.compare_pairs(data))
        self.assertEqual((result["A"], result["B_prime_only"], result["n"]), (0, 1, 2))
        for invalid in (data[:-1], data+[data[0]]):
            with self.assertRaises(ValueError):
                h.compare_pairs(invalid)

    def test_supplement_does_not_rewrite_saved_b(self):
        old = dict(key="x", group="g", case="sample", arm="B", side="a", seed="1",
                   cad="", initial="", valid="", first="", reason="no submission", accepted_steps="",
                   G="geometry", R="relation", r_receipt="prior", stage="definition")
        master = dict(stage="edit", success=False, proof="proof", counts={}, g_key="geometry")
        src = Mock()
        src.proof.return_value = dict(cad=True, initial=True, valid=False, first="y", reason="mismatch")
        joined = h.row_detail(src, old, master, "new", "added", None)
        self.assertEqual((joined["stage"], joined["first"], joined["reason"]), ("edit", "y", "mismatch"))
        self.assertEqual((joined["g_source"], joined["r_source"]), ("09b", "09"))
        self.assertEqual(old["stage"], "definition")
        with self.assertRaises(ValueError):
            h.row_detail(src, dict(old, stage="cad"), master, "new", "added", None)

    def test_bad_json_is_evidence_without_execution(self):
        old = dict(key="x", group="g", case="sample", arm="B", side="a", seed="1",
                   cad="", initial="", valid="", first="", reason="", accepted_steps="",
                   G="geometry", R="relation", r_receipt="prior", stage="definition")
        row = h.row_detail(None, old, dict(stage="syntax", success=False, counts={}, g_key="geometry"),
                           "new", "added", dict(geometry="["))
        self.assertTrue(row["reason"].startswith("JSON "))
        self.assertEqual(row["observation"], "G_not_executable")

    def test_ordered_and_sorted_fingerprints(self):
        a, b = {"x": 1, "y": 2}, {"y": 2, "x": 1}
        self.assertNotEqual(h.fingerprint(a), h.fingerprint(b))
        self.assertEqual(h.fingerprint(a, sort=True), h.fingerprint(b, sort=True))

    def test_refuse_output_inside_old_source(self):
        with self.assertRaises(ValueError):
            h.run(h.LAB/"09"/"review")


if __name__ == "__main__":
    unittest.main()
