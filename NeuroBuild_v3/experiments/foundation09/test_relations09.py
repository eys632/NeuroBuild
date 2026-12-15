"""Parser and comparison tests with non-task protocol canaries, in memory only."""
import json
import unittest
from unittest.mock import patch

from compat09 import digest, encode
from plan09 import PAIR, plan
from relations09 import inspect, review
from test_contract09 import probe

TASK = dict(inputs={"t": 8}, outputs=["o"])
EDITS = [("start", None, {}), ("x", "start", {"t": 12}), ("back", "x", {"t": 8})]
LABEL = {"d": "시험용 길이, mm"}


def record(text):
    return dict(stage="ok", text=text)


def field(**changes):
    obj = json.loads(probe())
    obj["definitions"]["d"].update(changes)
    return encode(obj).decode()


class TestRelations(unittest.TestCase):
    def test_b_parse_and_isolation(self):
        with self.assertRaises(ValueError):
            inspect("B", record(probe()), TASK, EDITS, dims=LABEL)
        row = inspect("B", record(probe()), TASK, EDITS)
        self.assertTrue(row["definition_ok"])
        self.assertEqual(row["comparison"], "model_defined")
        self.assertEqual(row["r0_stage"], "ok")
        self.assertEqual(len(row["states"]), 3)
        self.assertIsNone(row["all_match"])
        self.assertFalse(any("target" in x for x in row["states"].values()))

    def test_rejected_definition_can_have_readable_arithmetic(self):
        row = inspect("B", record(field(to="별칭", axis="!")), TASK, EDITS)
        self.assertFalse(row["definition_ok"])
        self.assertEqual(row["oov"], ["별칭"])
        self.assertIn("d.axis", row["definition_issues"])
        self.assertEqual(row["r0_stage"], "not_reached")
        self.assertEqual(row["isolated_r0_stage"], "ok")
        self.assertFalse(row["states"])
        row = inspect("B", record(field(to="중심  좌표")), TASK, EDITS)
        self.assertFalse(row["oov"])
        self.assertIn("d.to.spacing", row["definition_issues"])

    def test_review_flags_do_not_override_contract(self):
        info = inspect("B", record(field(to="월드 원점")), TASK, EDITS)
        self.assertTrue(info["definition_ok"])
        self.assertEqual(info["review_flags"], ["d.same_endpoints"])
        malformed = inspect("B", record(probe("unknown_symbol")), TASK, EDITS)
        self.assertTrue(malformed["definition_ok"])
        self.assertEqual(malformed["r0_stage"], "types")
        self.assertEqual(malformed["isolated_r0_stage"], "types")
        self.assertFalse(malformed["states"])

    def test_no_rescue_of_bad_json_or_missing_symbols(self):
        for text in ('{"a":1,"a":2}', '{"definitions":{}}', '""', '['*5000):
            info = inspect("B", record(text), TASK, EDITS)
            self.assertFalse(info["definition_ok"])
            self.assertEqual(info["isolated_r0_stage"], "not_reached")
        for stage in ("truncated", "uncertain", "transport"):
            info = inspect("B", dict(stage=stage, text=probe()), TASK, EDITS)
            self.assertIsNone(info["definition_ok"])
            self.assertEqual(info["r0_stage"], "not_reached")

    def test_every_c_edit_and_no_unsupported_comparison(self):
        original = record('{"d":"t"}')
        targets = [{"d": 8.04}, {"d": 12.06}, {"d": 8.04}]
        row = inspect("C", original, TASK, EDITS, dims=LABEL, targets=targets)
        self.assertTrue(row["initial_match"])
        self.assertFalse(row["all_match"])
        self.assertEqual(row["mismatches"], ["x"])
        self.assertEqual(row["compared"], 3)
        for bad in (None, targets[:1], [{"e": 5}] * 3):
            row = inspect("C", original, TASK, EDITS, dims=LABEL, targets=bad)
            self.assertIsNone(row["all_match"])
            self.assertEqual(row["comparison"], "no_reference")
        row = inspect("C", record('{"d":"1/(t-12)"}'), TASK, EDITS, dims=LABEL, targets=targets)
        self.assertEqual(row["r0_stage"], "ok")
        self.assertEqual(row["calculation_errors"], ["x"])
        self.assertEqual(row["compared"], 2)
        self.assertEqual(row["comparison"], "calculation_error")

    def test_assignment_identity_and_shared_c(self):
        class Offline:
            def summary(self):
                return {"remaining": 0}

            def result(self, key):
                return dict(key=key, text=None, stage="skipped" if "-BG" in key else "transport")

            def request(self, key):
                return key.encode()

        blocks = plan()
        hashes = {k: digest(k.encode()) for b in blocks for k in (b["key"]+"-"+r for r in b["roles"])}
        tasks = dict(pairs=PAIR, dimensions={g: LABEL for g in PAIR},
                     public={c: TASK for pair in PAIR.values() for c in pair},
                     edits={c: EDITS for pair in PAIR.values() for c in pair})
        frozen = dict(tasks=tasks, messages=dict(plan=blocks, packets=hashes))
        rows = review(frozen, Offline())
        self.assertEqual(len(rows), 144)
        self.assertEqual(sum(r["shared_with"] is not None for r in rows.values()), 72)
        self.assertEqual(len({r["r_key"] for r in rows.values()}), 144)
        with patch.object(Offline, "summary", return_value={"remaining": 1}):
            with self.assertRaises(ValueError):
                review(frozen, Offline())


if __name__ == "__main__":
    unittest.main()
