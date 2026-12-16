"""Independent state invariants, mutation coverage and error sensitivity."""
import unittest
from unittest.mock import patch

import controls12
import truth12
import truth11


class Intervals(unittest.TestCase):
    def test_primary_unchanged_and_inputs_distinct(self):
        new, previous = truth12.table(), truth11.table()
        self.assertEqual(set(new), set("123456"))
        for f, pair in new.items():
            self.assertEqual(pair["a"]["start"], pair["b"]["start"])
            self.assertNotEqual(pair["a"]["x"], pair["b"]["x"])
            for i, rows in pair.items():
                self.assertEqual(tuple(rows), truth12.ORDER)
                primary = {}
                for name in truth12.PRIMARY:
                    p = rows[name]["inputs"].copy()
                    self.assertEqual(p.pop("S"), truth12.ORIGINS[int(f)])
                    primary[name] = dict(rows[name], inputs=p)
                self.assertEqual(primary, previous[f][i])
                self.assertEqual(len({tuple(s["inputs"].items()) for s in primary.values()}), 8)

    def test_shift_and_fixed_floor(self):
        for f, pair in truth12.table().items():
            for i, rows in pair.items():
                for moved, (parent, delta) in truth12.SHIFTS.items():
                    old, new = rows[parent], rows[moved]
                    self.assertEqual(dict(old["inputs"], S=old["inputs"]["S"]+delta), new["inputs"])
                    for k in ("lo", "hi"):
                        self.assertAlmostEqual(new[k] - old[k], 0 if f+i == "5b" else delta, delta=1e-9)
                    if f+i == "5b":
                        self.assertEqual((new["lo"], new["hi"]), (230, 420))

    def test_geometry_and_invalid_input(self):
        for f, pair in truth12.table().items():
            family = int(f)
            for i, rows in pair.items():
                for row in rows.values():
                    _, v, _ = row["inputs"].values()
                    length = (v, 60, v, v, v+40, 2*v)[family-1]
                    self.assertAlmostEqual(row["hi"]-row["lo"], length, delta=1e-9)
                for name in ("bad", "far"):
                    p = truth11.states(family)[name]["inputs"]
                    with self.assertRaises(ValueError):
                        truth12._physical(family, i, dict(p, S=truth12.ORIGINS[family]))
        with self.assertRaisesRegex(ValueError, "invalid physical"):
            truth12._physical(5, "b", dict(S=240, H=720, T=150))

    def test_hand_table_catches_world_motion(self):
        with patch.dict(truth12.HAND, {"5b": truth12.HAND["5a"]}):
            with self.assertRaisesRegex(ValueError, "hand check"):
                truth12.table()

    def test_study11_catches_noninitial_drift(self):
        original = truth12._physical

        def damaged(family, intent, p):
            lo, hi = original(family, intent, p)
            if family == 4 and p["D"] == 399:
                lo += 0.01
            return lo, hi

        with patch.object(truth12, "_physical", damaged):
            with self.assertRaisesRegex(ValueError, "cell mismatch"):
                truth12.table()


class HumanControls(unittest.TestCase):
    def test_mutations_scored_on_changed_states_only(self):
        result = controls12.check()
        self.assertEqual(result["cases"], 360)
        self.assertEqual(result["comparisons"], 6120)
        self.assertEqual(result["accepted"], 78)
        for label, mistakes in result["mismatches"].items():
            kind, name, arm = label.split("-")
            if kind in ("normal", "alternative") or (kind == "fixed_size" and name[0] == "2"):
                self.assertEqual(mistakes, [])
            elif kind == "fixed_size":
                self.assertEqual(set(mistakes), {"xy", "y", "yx", "uy", "extra2", "edge", "near"})
            elif kind in ("ignore_motion", "follow_wall"):
                self.assertEqual(tuple(mistakes), truth12.MOVED)
                self.assertEqual(kind == "follow_wall", name == "5b")
            elif kind == "other_intent":
                self.assertNotIn("start", mistakes)
                self.assertEqual(mistakes[0], "x")
                self.assertEqual("start_p29" in mistakes, name[0] == "5")
            else:
                self.assertEqual(tuple(mistakes), truth12.ORDER)

    def test_parser_failure_is_not_fault_detection(self):
        with patch.dict(controls12.CASES, {"1a": ("frame.min", "max", 0, "K[1]", "K")}):
            with self.assertRaisesRegex(ValueError, "incomplete control"):
                controls12.check()
