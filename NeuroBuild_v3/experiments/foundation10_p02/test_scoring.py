"""Offline fixtures only. Reject real CAD invocation and test against an isolated mock lane."""
import copy
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch

import p02_paths as paths
import assess10
import breakdown
import cad10
import controls10
import design10
import dispatch10
import scoring
import stage10 as st


def _slot(key):
    return next(s for s in design10.schedule() if s["key"] == key)


def _evaluate(slot, text):
    return assess10.evaluate(slot, dict(stage="ok", text=text), Path("."), assess10.simulated)


def _fixtures():
    return {s["key"]: dict(state="confirmed", hold=False,
                           **dispatch10._normalize(scoring.fake_response(s["key"])))
            for s in design10.schedule()}


class Scoring(unittest.TestCase):
    def setUp(self):
        guard = patch.object(cad10, "run", side_effect=AssertionError("CAD prohibited"))
        self.addCleanup(guard.stop)
        self.cad = guard.start()
        folder = tempfile.TemporaryDirectory(dir=paths.ROOT/"runtime/implementation_gpu/tmp")
        self.addCleanup(folder.cleanup)
        for module, name, path in [(st, "LAB", Path(folder.name)), (paths, "P02", Path(folder.name)/"mock")]:
            handle = patch.object(module, name, path)
            handle.start()
            self.addCleanup(handle.stop)
        self.root = paths.P02/"phase1/tmp/demo"
        self.root.mkdir(mode=0o700, parents=True)

    def test_complete_two_pass_mock_with_known_losses_and_nonselection(self):
        rows = _fixtures()
        # A command interval matches the target yet the solid is wrong.
        rows["natural-4-a-101-operator"]["text"] = controls10.answer(4, "a", "alternative").replace(
            '"100-B/2"', '"100-B/3"')
        rows["natural-1-a-101-operator"]["text"] = controls10.answer(1, "a", "fixed")
        rows["natural-2-a-101-operator"]["text"] = controls10.answer(2, "a", "reference")
        rows["natural-5-a-101-operator"].update(stage="truncated", text="", reason="length")
        rows["diagnostic-1-single-101-operator"]["text"] = '{"start":{"op":"place","axis":"Y",' \
            '"align":"center","base":11,"offset":0,"size":10}}'
        read = Mock(side_effect=lambda: copy.deepcopy(rows))
        result = scoring.finish(self.root, rows, lambda: True, mock=True, reread=read)
        self.assertEqual(read.call_count, 2)
        self.cad.assert_not_called()
        self.assertEqual(result["replay"]["equal"], 96)
        self.assertTrue(result["replay"]["same_summary"])
        self.assertEqual((result["paired"]["lost"], result["paired"]["n"]), (3, 18))
        self.assertEqual((result["diagnostic"]["lost"], result["diagnostic"]["n"]), (1, 12))
        data = json.loads((self.root/"analysis.json").read_bytes())
        flags = data["metrics"]["natural"]["arms"]["operator"]["operation"]
        self.assertEqual((flags["selected"], flags["selection_known"], flags["connected"]), (33, 35, 33))
        self.assertEqual(data["exploratory"]["valid_edit_losses"], ["natural-1-a-101-operator"])
        self.assertEqual(data["exploratory"]["assembly_candidates"], ["natural-4-a-101-operator"])
        self.assertEqual(data["exploratory"]["field_differences"]["diagnostic"], {"axis": 1})
        self.assertIn("모의 응답", (self.root/"report.md").read_text())
        self.assertEqual(len(data["comparisons"]["natural"]), 36)
        self.assertEqual(len(data["comparisons"]["diagnostic"]), 12)

    def test_alternative_frame_can_pass_every_state(self):
        slot = _slot("natural-1-a-101-operator")
        raw = json.loads(st.synthetic_response(slot))
        raw[1]["profile"]["origin"][0].update(base="W/2", offset=-405)
        doc = _evaluate(slot, json.dumps(raw))
        states = breakdown._natural(slot, doc)["states"]
        self.assertEqual(doc["row"]["stage"], "pass")
        self.assertTrue(all(s["interval_ok"] for s in states.values()))
        fields = states["start"]["features"][0]["places"][0]["differences"]
        self.assertEqual(set(fields), {"base", "offset", "direction"})

    def test_given_wrong_size_even_when_start_matches(self):
        slot = _slot("diagnostic-3-single-101-operator")
        text = st.synthetic_response(slot).replace('"size":"j+6"', '"size":2')
        doc = _evaluate(slot, text)
        checks = breakdown._diagnostic(slot, doc, {"text": text})
        self.assertEqual(checks["start"]["differences"], ["size"])
        self.assertTrue(checks["start"]["coordinate"])
        self.assertFalse(checks["start"]["copied"])

    def test_blocked_before_scoring(self):
        rows = _fixtures()
        read = Mock()
        with self.assertRaisesRegex(ValueError, "inactive"):
            scoring.finish(self.root, rows, lambda: False, mock=True, reread=read)
        with self.assertRaisesRegex(ValueError, "live scoring folder"):
            scoring.finish(self.root, rows, lambda: True, mock=False, reread=read)
        rows[next(iter(rows))]["hold"] = True
        with self.assertRaises(dispatch10.Hold):
            scoring.finish(self.root, rows, lambda: True, mock=True, reread=read)
        read.assert_not_called()

    def test_replay_source_changed(self):
        rows = _fixtures()
        read = Mock(side_effect=[copy.deepcopy(rows), {}])
        with patch.object(assess10, "score", return_value={"proofs": {}}) as score:
            with self.assertRaisesRegex(ValueError, "changed collection before replay"):
                scoring.finish(self.root, rows, lambda: True, mock=True, reread=read)
        self.assertEqual(score.call_count, 1)
        self.assertTrue((self.root/"primary.json").is_file())
        self.assertFalse((self.root/"replay.json").exists())
        self.assertFalse((self.root/"report.md").exists())
