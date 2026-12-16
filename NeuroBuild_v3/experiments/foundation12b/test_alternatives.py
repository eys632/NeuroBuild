"""Synthetic intervals and submissions only."""
from copy import deepcopy
import json
import unittest

import alternatives as alt
from grade12 import grade, ORDER


def scene():
    states = {}
    for k in ORDER:
        s = 12 + (-17 if k.endswith("m17") else 29 if k.endswith("p29") else 0)
        w = 36 if k.startswith("x") else 30
        q = 6 if k == "y" else 4
        states[k] = dict(inputs=dict(S=s, W=w, Q=q), lo=s+w, hi=s+w+q)
    return states


def submit(states, arm="C", base="frame.max", align="min", offset=0, size="Q"):
    text = json.dumps(dict(base=base, align=align, offset=offset, size=size))
    r = grade(text, arm, "X", states)
    return dict(r, arm=arm, axis="X", available17=all(s["lo"] is not None for s in r["states"].values()))


def by_key(row, targets):
    results = alt.enumerate_one(row, targets)
    key = {(r["kind"], r["value"]): r for r in results}
    if len(results) != len(key):
        raise ValueError("duplicate alternative")
    return key


class OneAtATime(unittest.TestCase):
    def test_fixed_options_width_and_unchanged_zero(self):
        t = scene()
        for arm, base in zip("ABC", ("S+W", "W", "frame.max")):
            r = submit(t, arm, base, align="center")
            before = deepcopy((r, t))
            a = by_key(r, t)
            self.assertEqual((r, t), before)
            self.assertEqual(len(a), 6 if arm == "C" else 3)
            self.assertTrue(a["sign", "negate"]["unchanged"])
            self.assertEqual(a["sign", "negate"]["states"], r["states"])
            self.assertEqual([k for k, x in a.items() if x["all17"]], [("align", "min")])
            for v in ("min", "max"):
                check = a["align", v]["point_check"]
                self.assertTrue(check["agrees"])
                self.assertEqual(check["all17"], v == "min")
                self.assertTrue(all(item["size_ok"] for item in check["states"].values()))
                self.assertEqual(tuple(check["states"]), ORDER)

    def test_negate_complete_expression_and_no_combination(self):
        t = scene()
        for state in t.values():
            delta = state["inputs"]["W"] - 31
            state["lo"] += delta
            state["hi"] += delta
        # Both signs occur over the states. Use all sixteen arithmetic operations.
        for arm, base in zip("ABC", ("S+W", "W", "frame.max")):
            r = submit(t, arm, base, offset="31-W"+"+0"*15)
            a = by_key(r, t)
            signed = a["sign", "negate"]
            self.assertTrue(signed["all17"])
            self.assertFalse(signed["unchanged"])
            self.assertEqual(signed["states"]["x"]["offset"], 5)
            self.assertEqual(signed["states"]["start"]["offset"], -1)
            double = submit(t, arm, base, offset="31-W", align="max")
            self.assertFalse(any(x["all17"] for x in alt.enumerate_one(double, t)))

    def test_named_anchor_alternatives_and_overlap(self):
        t = scene()
        r = submit(t, base="frame.min")
        a = by_key(r, t)
        self.assertEqual({v for k, v in a if k == "base"}, {"world.zero", "frame.center", "frame.max"})
        self.assertTrue(a["base", "frame.max"]["all17"])
        self.assertNotEqual(a["base", "frame.max"]["states"]["start"]["base"],
                            a["base", "frame.max"]["states"]["x_p29"]["base"])
        # Equal intervals from two different single changes. Neither is discarded.
        r = submit(t, align="max", offset="Q/2+Q/2", base="frame.max")
        self.assertEqual(alt.enumerate_one(r, t), [])
        for v in t.values():
            v.update(lo=v["inputs"]["S"]-2, hi=v["inputs"]["S"]+2)
        a = by_key(submit(t, base="frame.min", align="min", offset=2, size=4), t)
        self.assertTrue(a["align", "max"]["all17"])
        self.assertTrue(a["sign", "negate"]["all17"])

    def test_statewise_selection_forbidden(self):
        t = scene()
        for k in alt.MOVED:
            t[k]["lo"] -= 4
            t[k]["hi"] -= 4
        a = by_key(submit(t, align="center"), t)
        for v in ("min", "max"):
            result = a["align", v]
            self.assertEqual(result["final"], v == "min")
            self.assertEqual(result["moved"], v == "max")
            self.assertTrue(result["point_check"]["agrees"])
            self.assertFalse(result["all17"])

    def test_ineligible_and_unavailable(self):
        t = scene()
        for r in (submit(t), submit(t, size=0), submit(t, size="Q[0]")):
            self.assertEqual(alt.enumerate_one(r, t), [])
        # The new high endpoint can be outside the frozen numeric domain.
        a = by_key(submit(t, "A", 1000000, align="max"), t)
        self.assertFalse(a["align", "min"]["available17"])
        self.assertFalse(a["align", "min"]["all17"])
        self.assertIsNone(a["align", "min"]["states"]["start"]["lo"])

    def test_boundary_discrepancy_saved_without_rescoring(self):
        t = scene()
        for v in t.values():
            v.update(lo=0, hi=4)
        a = by_key(submit(t, "A", 9e-10, align="max", size=4-1.8e-9), t)
        changed = a["align", "min"]
        self.assertTrue(changed["all17"])
        check = changed["point_check"]
        self.assertFalse(check["all17"])
        self.assertFalse(check["agrees"])
        self.assertTrue(check["states"]["start"]["point_ok"])
        self.assertFalse(check["states"]["start"]["size_ok"])
        self.assertEqual(len(check["differences"]), 17)
