"""Offline checks for the independent intervals and human controls."""
import unittest
from unittest.mock import patch

import controls11
import truth11


class Intervals(unittest.TestCase):
    def test_domain_and_distinct_pairs(self):
        table = truth11.table()
        self.assertEqual(set(table), set("123456"))
        for pair in table.values():
            a, b = pair["a"], pair["b"]
            self.assertEqual(a["start"], b["start"])
            self.assertNotEqual(a["x"], b["x"])
            for rows in pair.values():
                self.assertEqual(tuple(rows), truth11.ORDER)
                self.assertNotIn("bad", rows)
                self.assertNotIn("far", rows)
                self.assertEqual(len({tuple(r["inputs"].items()) for r in rows.values()}), 8)

    def test_physical_spans(self):
        for family, pair in truth11.table().items():
            for rows in pair.values():
                for row in rows.values():
                    _, v = row["inputs"].values()
                    width = (v, 60, v, v, v+40, 2*v)[int(family)-1]
                    self.assertAlmostEqual(row["hi"] - row["lo"], width, delta=1e-9)

    def test_hand_check_rejects_single_bad_endpoint(self):
        original = truth11.occupancy

        def corrupted(family, intent, p):
            cells = original(family, intent, p)
            if family == 5 and intent == "b" and p == dict(H=793, T=150):
                cells["o"][1][2] -= 40  # mistaking the interior shoulder for the roof
            return cells

        with patch.object(truth11, "occupancy", corrupted):
            with self.assertRaisesRegex(ValueError, "hand check"):
                truth11.table()


class HumanControls(unittest.TestCase):
    def test_exact_mutation_states(self):
        result = controls11.check()
        self.assertEqual(result["cases"], 208)
        self.assertEqual(result["accepted"], 100)
        self.assertEqual(result["comparisons"], 2704)
        for key, wrong in result["mismatches"].items():
            variant = key.split("-")[0]
            if variant in ("normal", "equivalent", "constant_valid"):
                self.assertEqual(wrong, [], key)
            elif variant in ("other_intent", "fixed"):
                self.assertNotIn("start", wrong, key)
                self.assertIn(wrong[0], ("x", "xy"), key)
            elif variant == "fixed_size":
                self.assertEqual(wrong[0], "xy", key)
            else:
                self.assertEqual(wrong, list(truth11.ORDER), key)

    def test_parse_failure_is_not_detection(self):
        with patch.dict(controls11.DIRECT, {(1, "a"): dict(start="W[0]", size="K")}):
            with self.assertRaisesRegex(ValueError, "incomplete control"):
                controls11.check()


if __name__ == "__main__":
    unittest.main()
