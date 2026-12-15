"""Small synthetic checks for the offline initial-measurement review."""

import unittest
from pathlib import Path
from unittest.mock import patch

if __package__:
    from . import initial09b as review
else:
    import initial09b as review


class InitialReviewTests(unittest.TestCase):
    def test_field_integrity(self):
        row = dict(key="dummy", position="2", label="length", unit="mm", actual="3.6",
                   target="4", tolerance="0.05")
        self.assertEqual(str(review.discrepancy(row)["delta"]), "-0.4")
        self.assertEqual(str(review.discrepancy(row)["abs_error"]), "0.4")
        self.assertEqual(review.discrepancy(dict(row, actual="측정 불가"))["delta"], "")
        with self.assertRaises(ValueError):
            review.discrepancy(dict(row, actual="3.95"))

    def test_keys_and_paths(self):
        with self.assertRaises(ValueError):
            review.unique([{"key": "x"}, {"key": "x"}], "key")
        with self.assertRaises(ValueError):
            review.checked(Path(__file__).parent / ".." / "escape")
        with self.assertRaises(ValueError):
            review.run(Path(__file__).parent, Path(__file__).parent / "overlap")

    def test_unsupported_commands_are_not_evaluated(self):
        terms = review.Terms({"inputs": {}, "commands": [["x", ["text", 2, 3]]]})
        with self.assertRaises(ValueError):
            terms.scalar("@x")

    def test_only_output_path_used_and_overlap_is_explicit(self):
        doc = {"inputs": {"a": 9}, "commands": [
            ["unrelated", ["rect", [2, 0, 0], 1, 1]],
            ["x", ["-", "@a", 1]], ["used", ["rect", ["@x", 2, 0], 4, 2]],
            ["tool", ["extrude", "@used", [0, 0, 1]]], ["o", ["cut", "@base", "@tool"]]]}
        obs = {"targets": [[0, 3, 7, 10], [0, 2, 4, 6]],
               "material": {"sections": [{"y": 3, "z": 0.5, "material": [[0, 8]]}]}}
        command, _, tags, _, unresolved = review.slot(review.Terms(doc), obs)
        self.assertIn("8~12", command)
        self.assertEqual(set(tags), {review.CENTER, review.REF, review.CUT})
        self.assertTrue(unresolved)
        obs["material"]["sections"][0]["material"] = [[0, 7]]
        with self.assertRaises(ValueError):
            review.slot(review.Terms(doc), obs)

    def test_funnel_selection_skips_other_loss_stages(self):
        tables = {"verdicts": [], "edits": [], "measurements": [], "funnel": []}
        for arm, stage in zip("ABCD", ("initial", "cad", "edit", "invalid")):
            key = f"toy-101-{arm}a"
            fields = dict(key=key, cohort="new", arm=arm, group="toy", case="t", seed="101", side="a")
            saved, passed = stage != "cad", stage in ("edit", "invalid")
            tables["funnel"].append(dict(arm=arm, cohort="new", assigned="1",
                                          first_saved=int(saved), initial=int(passed)))
            tables["verdicts"].append(dict(fields, success="False", stage=stage, first="start",
                                            cad=str(saved), initial=str(passed)))
            tables["edits"].append(dict(fields, step="start", invalid="False", readback=str(saved),
                                        status=stage, ok=str(passed), preserved="True", differences="1"))
            tables["measurements"].append(dict(key=key, step="start", position="1", ok="False"))
        with patch.object(review, "table", lambda source, name: tables[name]):
            lost, _, _ = review.select(None)
            self.assertEqual(list(lost), ["toy-101-Aa"])
            tables["funnel"][0]["initial"] = 1
            with self.assertRaises(ValueError):
                review.select(None)

    def test_observation_and_table_are_both_checked(self):
        doc = dict(inputs={"n": 5}, commands=[])
        raw = review.compact(doc).encode()
        row = dict(key="dummy", case="sample")
        item = dict(label="test", actual=3, target=5, unit="mm", tolerance=0, ok=False)
        csv_item = {k: str(v) for k, v in item.items()}
        csv_item["invalid"] = "False"
        obs = {"pass": False, "objects": {}, "metrics": [item]}
        grade = dict(case="sample", stage="initial", initial=False, canonical=review.digest(raw),
                     steps={"start": dict(status="initial", preserved=True, ok=False,
                                          input_hash=review.digest(raw), p=doc["inputs"], observer="0"*32)},
                     evidence={"states": {"start": {"observation":
                               review.digest(review.compact(obs).encode())}}})

        def check():
            data = {"document.json": raw, "result.json": review.compact(grade).encode(),
                    "observation.json": review.compact(obs).encode()}
            with patch.object(Path, "read_bytes", lambda file: data[file.name]):
                return review.evidence(Path(__file__).parent, row, [csv_item])

        self.assertEqual(check()[0], doc)
        csv_item["actual"] = "4"
        with self.assertRaises(ValueError):
            check()
        item["actual"] = 4
        with self.assertRaises(ValueError):
            check()


if __name__ == "__main__":
    unittest.main()
