"""Offline arithmetic and boundary tests using unrelated synthetic inputs."""
import json
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import grade11 as g


def point(a, b):
    return dict(inputs=dict(A=a, B=b), lo=a-b/2, hi=a+b/2)


STATES = {"start": point(7, 4), "move": point(-4, 4),
          "resize": point(-4, 2), "restore": point(7, 4)}
DIRECT = dict(start="A-B/2", size="@B")
RELATION = dict(base="@A", align="center", offset=0, size="B")


def score(obj, arm, axis="Y", states=STATES):
    return g.grade(json.dumps(obj), arm, axis, states)


class Grade(unittest.TestCase):
    def test_one_compile_reuse_all_states_and_real_place(self):
        states = dict(start=point(7, 4), **{f"edit{i}": point(i, i+2) for i in range(12)})
        for arm in "ABCD":
            for axis in "XYZ":
                obj = DIRECT if arm in "AC" else RELATION
                with self.subTest(arm=arm, axis=axis), \
                     patch.object(g, "_decode", wraps=g._decode) as decode, \
                     patch.object(g.axis10, "compile_axis", wraps=g.axis10.compile_axis) as compile_axis, \
                     patch.object(g.axis10, "inspect_edit", wraps=g.axis10.inspect_edit) as inspect:
                    r = score(obj, arm, axis, states)
                    self.assertTrue(r["format_ok"] and r["initial"] and r["final"])
                    self.assertEqual(r["expression"], obj)
                    self.assertEqual(len(r["states"]), 13)
                    self.assertIsNone(r["first"])
                    self.assertIsNone(r["reason"])
                    decode.assert_called_once()
                    compile_axis.assert_called_once()
                    self.assertEqual(inspect.call_count, 13)
                    program, trace = inspect.call_args.args[:2]
                    self.assertTrue(all(call.args[0] is program for call in inspect.call_args_list))
                    self.assertTrue(all(row[1][0] in g.axis10.lang.MATH for row in program))
                    if arm in "AC":
                        self.assertFalse(trace["placements"])
                    else:
                        item, = trace["placements"]
                        self.assertEqual((item["raw"]["op"], item["raw"]["axis"]), ("place", axis))
                        self.assertEqual(r["states"]["edit3"]["base"], 3)

    def test_equivalent_relations_and_signed_distances(self):
        for obj in [dict(RELATION, base="A-B/2", align="min"),
                    dict(RELATION, base="A+B", offset="-B/2", align="max"),
                    dict(RELATION, base="A+1", offset="-sin(90)"),
                    dict(RELATION, base="A*cos(0)", size="B + 1e-2 - .01")]:
            self.assertTrue(score(obj, "D")["final"])

    def test_edit_evidence_and_restore(self):
        fixed = score(dict(start=5, size=4), "C")
        self.assertTrue(fixed["initial"])
        self.assertFalse(fixed["final"])
        self.assertEqual(fixed["first"], "move")
        self.assertTrue(fixed["states"]["restore"]["ok"])
        self.assertTrue(fixed["states"]["move"]["size_ok"])
        self.assertFalse(fixed["states"]["move"]["lo_ok"])
        wrong_size = score(dict(DIRECT, size="B+1"), "A")
        self.assertEqual((wrong_size["first"], wrong_size["reason"]), ("start", "hi"))
        self.assertFalse(wrong_size["states"]["move"]["size_ok"])
        self.assertTrue(wrong_size["states"]["move"]["lo_ok"])
        self.assertEqual(score(dict(start="A-B/2-1", size="B+1"), "A")["reason"], "lo")

    def test_absolute_tolerance_on_both_endpoints_only(self):
        states = dict(start=point(1, 2))
        self.assertTrue(score(dict(start=1e-9, size=2-1e-9), "A", states=states)["final"])
        self.assertFalse(score(dict(start=1.01e-9, size=2), "A", states=states)["final"])
        both = score(dict(start=9e-10, size=2-1.8e-9), "A", states=states)
        self.assertTrue(both["final"])
        self.assertFalse(both["states"]["start"]["size_ok"])
        states = dict(start=point(900000, 10))
        self.assertFalse(score(dict(start=899995.000001, size=10), "A", states=states)["final"])
        self.assertTrue(score(DIRECT, "A", states=dict(start=point(900000, .001)))["final"])

    def test_dynamic_domain_failures_do_not_short_circuit_restores(self):
        for expr in ("2*B-4", "4/(B-2)+2", "B+(B-4)*500000"):
            for arm, obj in (("A", DIRECT), ("B", RELATION)):
                with self.subTest(arm=arm, expr=expr):
                    r = score(dict(obj, size=expr), arm)
                    self.assertTrue(r["format_ok"] and r["initial"])
                    self.assertEqual(r["first"], "resize")
                    self.assertTrue(r["reason"].startswith("range:"))
                    self.assertTrue(r["states"]["restore"]["ok"])
                    self.assertIsNone(r["states"]["resize"]["hi"])

    def test_numeric_domain(self):
        for size in (0, -1, "-A", "1/0", "B*300000"):
            for arm, obj in (("A", DIRECT), ("D", dict(RELATION, align="min"))):
                with self.subTest(size=size, arm=arm):
                    r = score(dict(obj, size=size), arm)
                    self.assertTrue(r["format_ok"])
                    self.assertFalse(r["initial"] or r["final"])
                    self.assertTrue(r["reason"].startswith("range:"))
        self.assertIsNone(score(dict(start=1000000, size=2), "C")["states"]["start"]["hi"])

    def test_reject_schema_duplicate_nonfinite_and_encoding(self):
        for text in (None, b'{}', '[]', '{}', 'null', '{"start":1,"size":2,"axis":"Y"}',
                     '{"start":1,"start":2,"size":2}', '{"start":1,"size":NaN}',
                     '{"start":Infinity,"size":2}', '{"start":1e309,"size":2}',
                     '{"start":1,"size":"\\ud800"}', '{"start":1,"size":2} trailing',
                     ' ' * 24577 + '{}', '[' * 2000 + ']' * 2000):
            with self.subTest(text=str(text)[:40]):
                r = g.grade(text, "A", "X", STATES)
                self.assertFalse(r["format_ok"] or r["initial"] or r["final"])
                self.assertEqual(set(r["states"]), set(STATES))
                json.dumps(r, ensure_ascii=False, allow_nan=False).encode()
        for obj in [DIRECT, dict(RELATION, axis="X"), dict(RELATION, op="place"),
                    dict(RELATION, align="MIN"), dict(RELATION, align=[])]:
            self.assertFalse(score(obj, "B")["format_ok"])
        self.assertFalse(score(RELATION, "A")["format_ok"])

    def test_forbidden_expressions_and_generated_references(self):
        for bad in (True, None, [], {}, 1000001, "1e309", "1**2", "A = 1", "B[0]",
                    "__import__('os')", "A + " + "1" * 197, "@@A", "2A", "A // 2",
                    "max(A,B)", "@u", "start", "base", "@slotbase", "@slotstart",
                    "slotbase+1", "@tmpG0", "tmpG0 + @A", "A" + "+0"*17):
            for arm, obj in (("C", DIRECT), ("B", dict(RELATION, base="A+1"))):
                with self.subTest(bad=bad, arm=arm):
                    r = score(dict(obj, size=bad), arm)
                    self.assertFalse(r["format_ok"])
                    self.assertTrue(all(not s["ok"] for s in r["states"].values()))

    def test_same_per_scalar_budget_even_with_place_expansion(self):
        direct = dict(start="A-B/2" + "+0"*14, size="B" + "+0"*16)
        relation = dict(RELATION, base="A" + "+0"*16, offset="0" + "+0"*16,
                        size=direct["size"])
        for arm, obj in (("A", direct), ("D", relation)):
            self.assertTrue(score(obj, arm)["final"])
            self.assertFalse(score(dict(obj, size=obj["size"] + "+0"), arm)["format_ok"])


if __name__ == "__main__":
    unittest.main()
