"""Offline tests with invented records. Never start workers or submit requests."""
import json
from pathlib import Path
import unittest
from unittest.mock import patch

import boundaries09b as audit


def sample(left, right, passed, *, op=">", status="ok", preserved=True, label="test"):
    q = dict(left=left, right=right, op=op, ok=passed)
    return dict(flags=json.dumps({label: q}), status=status, preserved=str(preserved),
                readback=str(status in ("ok", "edit")))


class Boundaries(unittest.TestCase):
    def test_equality_semantics(self):
        for group, base, good, bad in [
            ("tiers", dict(H=90, t=30), dict(t=29), dict(t=31)),
            ("crossbar", dict(H=80, r=20), dict(r=19), dict(r=21)),
            ("recess", dict(H=40, L=320), dict(H=41), dict(H=39)),
            ("slot", dict(W=520, w=220), dict(w=219), dict(w=221)),
        ]:
            with self.subTest(group=group):
                boundary = audit.rule(group, base)
                self.assertTrue(boundary["equality"])
                self.assertEqual(boundary["allowed"], group in ("recess", "slot"))
                self.assertTrue(audit.rule(group, base | good)["allowed"])
                self.assertFalse(audit.rule(group, base | bad)["allowed"])

    def test_rejection_requires_a_flip_and_preservation(self):
        near = sample(90, 87, True)
        bad = sample(90, 90, False, status="guard")
        self.assertEqual(audit.decision(near, bad), ("rejected", ["test"]))
        for name, change in [("not kept", dict(preserved="False")), ("worker failed", dict(status="cad"))]:
            with self.subTest(name=name):
                self.assertEqual(audit.decision(near, bad | change)[0], "other")
        self.assertEqual(audit.decision(sample(90, 87, True, label="different"), bad),
                         ("other", []))

    def test_acceptance_does_not_require_geometry_match(self):
        near = sample(90, 87, True, op=">=")
        bad = sample(90, 90, True, op=">=", status="edit")
        self.assertEqual(audit.decision(near, bad), ("accepted", []))
        required = audit.rule("tiers", dict(H=90, t=30))
        self.assertTrue(audit.accepts_equality(audit.flags(near), audit.flags(bad), required))
        unrelated = sample(5, 5, True, op=">=")
        self.assertFalse(audit.accepts_equality(audit.flags(near), audit.flags(unrelated), required))

    def test_absence_is_neither_acceptance_nor_rejection(self):
        good = sample(40, 39, True)
        for status in ("blocked", "unreached"):
            record = dict(flags="", status=status, preserved="", readback="False")
            self.assertEqual(audit.decision(good, record), ("unreached", []))

    def test_bad_comparison_and_duplicate_key(self):
        for record in [sample(50, 50, True), sample(20, 18, True, op="?"),
                       sample(float("nan"), 20, False)]:
            with self.assertRaises(ValueError):
                audit.flags(record)
        with self.assertRaises(ValueError):
            audit.index([{"key": "k"}, {"key": "k"}], "key")

    def test_sibling_trials_use_the_same_saved_parent(self):
        tasks = dict(public={"c": dict(inputs={"x": 9, "y": 2})},
                     edits={"c": [("start", None, {}), ("x", "start", {"x": 12}),
                                  ("adjacent", "x", {"y": 3})]},
                     boundaries={"c": [("adjacent", "x", "y", 3, [4, 6])]})
        plan = audit.schedule(tasks, "c")
        self.assertEqual(plan["invalid0"]["values"], {"x": 12, "y": 4})
        self.assertEqual(plan["invalid1"]["parent"], "x")
        self.assertEqual(plan["invalid1"]["near"], "adjacent")
        self.assertEqual(plan["x"]["values"]["y"], 2)

    def test_independent_parent_digest_and_protected_hash(self):
        raw = b"unit test"
        signature = audit.digest(raw)
        parent = dict(worker="a"*32, files={"next.json": signature, "u.brep": "protected"})
        child = dict(input_hash=signature, preserved=True, files={"u.brep": "protected"})
        with patch.object(audit, "read", return_value=raw):
            self.assertEqual(audit.verify_parent(Path("."), parent, [child]), signature)
            for change in [dict(preserved=False), dict(input_hash="other"), dict(files={"u.brep": "other"})]:
                with self.assertRaises(ValueError):
                    audit.verify_parent(Path("."), parent, [child | change])
        with patch.object(audit, "read", return_value=raw+b"changed"):
            with self.assertRaises(ValueError):
                audit.verify_parent(Path("."), parent, [child])

    def test_designs_are_not_trials(self):
        item = dict(compiled=True, first_saved=True, initial=True, valid=True,
                    final=False, stage="invalid", invalid_accepted=2, invalid_assigned=4,
                    invalid_reached=4)
        early = item | dict(initial=False, valid=False, stage="initial")
        funnel, trials = audit.totals([item, early])
        self.assertEqual(funnel["save_to_initial"], 1)
        self.assertEqual(funnel["valid_to_final"], 1)
        self.assertEqual(trials["designs_with_acceptance"], 2)
        self.assertEqual(trials["invalid_accepted"], 4)
        self.assertEqual(trials["edits_accepted_after_valid"], 2)

    def test_never_publish_in_source(self):
        with self.assertRaisesRegex(ValueError, "overlap"):
            audit.run(Path.cwd(), Path.cwd()/"review")


if __name__ == "__main__":
    unittest.main()
