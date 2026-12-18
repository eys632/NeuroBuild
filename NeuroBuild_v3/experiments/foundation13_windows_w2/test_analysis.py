"""Synthetic W2 scoring and byte-for-byte export tests. No real study traffic."""
import csv
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import analysis_w2 as a


def controls():
    return a.score.mock_responses()


def edit(data, key, content, **fields):
    body = json.loads(data[key])
    body["message"]["content"] = content
    body.update(fields)
    data[key] = a.encode(body)


def export_control(dest):
    replies = controls()
    return a.analyze(replies, dict.fromkeys(replies), dest)


class AnalysisTest(unittest.TestCase):
    def setUp(self):
        a.safe(a.LAB, inside=False).mkdir(parents=True, exist_ok=True)
        self.tmp = TemporaryDirectory(dir=a.LAB, prefix="offline-test-")
        self.dir = Path(self.tmp.name).resolve()
        self.assertEqual(self.dir.parent, a.LAB)
        self.addCleanup(self.tmp.cleanup)
        self.dest = self.dir / "grade"

    def table(self, name):
        with (self.dest / (name+".csv")).open(encoding="utf-8-sig", newline="") as stream:
            return list(csv.DictReader(stream))

    def test_public_w1_control_and_separate_process(self):
        hashes = export_control(self.dest)
        self.assertEqual(hashes["result.json"],
                         "e7d80f58f11fad9e715941c90d46896a8008993548c05723d74d2ce29d58705b")
        code = ("import sys;from pathlib import Path;sys.path.insert(0,sys.argv[1]);"
                "import test_analysis as t;print(t.json.dumps(t.export_control(Path(sys.argv[2]))))")
        other = self.dir / "other"
        raw = subprocess.check_output([sys.executable, "-I", "-B", "-c", code,
                                       str(a.HERE), str(other)], timeout=90)
        self.assertEqual(hashes, json.loads(raw))
        for path in (self.dest, other):
            self.assertEqual({f.name: a.sha(f.read_bytes()) for f in path.iterdir()}, hashes)
        for name, n in dict(trials=288, common_d=288, pairs=36, states=4896,
                            arms=12, failures=0, contrasts=576).items():
            self.assertEqual(len(self.table(name)), n)
        self.assertEqual({(r["n"], r["pairs"]) for r in self.table("arms")}, {("72", "36")})
        self.assertTrue(json.loads((self.dest/"viewer.json").read_bytes())["mock"])

    def test_diagnostics_do_not_repair_scores(self):
        replies = controls()
        # Rejected menu, quoting, loss at edit, intact points with opposite gap and truncation.
        replies["f1-a-101-A"] = replies["f1-a-101-D"]
        edit(replies, "f1-a-202-A", '{"base":"frame.min","align":"min","offset":180+U}')
        replies["f1-a-303-D"] = replies["f1-b-303-D"]
        obj = json.loads(json.loads(replies["f1-a-202-D"])["message"]["content"])
        obj["offset"] = -a.score.scene_data()["specs"]["1"]["a"]["offset"]
        edit(replies, "f1-a-202-D", json.dumps(obj))
        edit(replies, "f1-a-101-C", "incomplete", done_reason="length")
        a.analyze(replies, dict.fromkeys(replies), self.dest)
        evidence = json.loads((self.dest / "summary.json").read_bytes())
        self.assertEqual(evidence["diagnostics"]["A"]["flags"]["matching_recovered"], 1)
        self.assertEqual(evidence["diagnostics"]["D"]["flags"]["official_both_opposite"], 1)
        self.assertEqual(evidence["summary"]["official"]["arms"]["D"]["edit_loss"], 1)
        self.assertEqual(evidence["summary"]["official"]["arms"]["A"]["pairs"], 34)
        self.assertEqual(evidence["summary"]["quoted"]["arms"]["A"]["pairs"], 35)
        self.assertEqual(evidence["common_menu"]["audit"]["expanded"]["arms"]["A"]["pairs"], 35)
        rejected = [r for r in self.table("states") if r["key"] == "f1-a-101-A"]
        self.assertTrue(all(r["official_lo"] == "" and r["expanded_ok"] == "True" for r in rejected))
        browser = json.loads((self.dest / "viewer.json").read_bytes())
        item = next(r for r in browser["rows"] if r["key"] == "f1-a-101-C")
        self.assertEqual((item["verbatim"], item["raw"]), ("incomplete", ""))

    def test_technical_hold_never_publishes_contrast(self):
        data = controls()
        prefix = dict(list(data.items())[:7])
        for invalid in (prefix, dict(reversed(data.items()))):
            with self.assertRaises(ValueError):
                a.analyze(invalid, dict.fromkeys(invalid), self.dest)
            self.assertFalse(self.dest.exists())
        for block in (prefix, data):
            current = self.dir / str(len(block))
            hashes = a.describe_partial(block, dict.fromkeys(block), current)
            self.assertNotIn("contrasts.csv", hashes)
            view = json.loads((current/"viewer.json").read_bytes())
            self.assertIsNone(view["summary"])
            self.assertFalse(view["complete"])
            self.assertEqual(len(view["rows"]), len(block))
            with self.assertRaises(FileExistsError):
                a.describe_partial(prefix, dict.fromkeys(prefix), current)


if __name__ == "__main__":
    unittest.main()
