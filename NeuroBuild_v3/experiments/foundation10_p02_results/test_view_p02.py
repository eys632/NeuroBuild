"""Offline fixture checks for the natural-design review. No archive or device is needed."""
import base64
import copy
from hashlib import sha256
import itertools
import json
from pathlib import Path
import re
import unittest
from unittest.mock import Mock, patch
from types import SimpleNamespace

if __package__:
    from . import view_p02 as view
else:
    import view_p02 as view


def comparison_fixture():
    cases, comparisons = {}, []
    for index, (family, intent, seed) in enumerate(itertools.product(range(1, 7), "ab", (101, 202, 303))):
        values = ("both", "lost", "recovered", "neither")
        outcome = values[index % 4]
        pair = dict(family=family, intent=intent, seed=seed)
        keys = []
        for arm, condition in (("direct", "lost"), ("operator", "recovered")):
            key = f"sample-{index}-{arm}"
            keys.append(key)
            stage = "pass" if outcome in ("both", condition) else "edit"
            cases[key] = dict(**pair, arm=arm, row=dict(stage=stage))
        comparisons.append(dict(**pair, keys=keys, outcome=outcome))
    return cases, comparisons, {key: 9 for key in values}


class Review(unittest.TestCase):
    def test_reported_loss_and_recovery_are_bound_to_assignments(self):
        cases, pairs, stats = comparison_fixture()
        view.audit_pairs(cases, pairs, stats)
        with self.assertRaisesRegex(ValueError, "totals"):
            view.audit_pairs(cases, pairs, {**stats, "lost": 0})
        with self.assertRaisesRegex(ValueError, "counterpart"):
            altered = copy.deepcopy(pairs)
            altered[0]["keys"].reverse()
            view.audit_pairs(cases, altered, stats)
        pairs[1]["outcome"] = "recovered"
        with self.assertRaisesRegex(ValueError, "outcome"):
            view.audit_pairs(cases, pairs, stats)

    def test_numeric_only_uses_recorded_steps_and_checks_truth(self):
        relation = dict(axis="X", align="min", base=1, offset=2, size=3)
        numeric = SimpleNamespace(STEPS=("start",), TABLE={i: ("xy", relation, [(8, 9, 1, 2, 3, 3, 6)])
                                                          for i in range(1, 5)})
        pairs, replies, docs, proofs = [], {}, {}, {}
        for f, seed in itertools.product(range(1, 5), (101, 202, 303)):
            names = [f"diagnostic-{f}-single-{seed}-{arm}" for arm in ("direct", "operator")]
            pairs.append(dict(family=f, seed=seed, keys=names, outcome="recovered"))
            for n, key in enumerate(names):
                proofs[key] = key
                replies[key] = dict(state="confirmed", hold=False, stage="ok", text="data")
                state = dict(inputs={"x": 8, "y": 9}, truth=dict(relation, start=3, end=6), start=2+n)
                docs[key] = dict(text_sha=view.digest(b"data"), row=dict(key=key, stage=("initial", "pass")[n]),
                                 states=dict(start=state), response_stage="ok")
        args = Path("."), pairs, replies, {"proofs": proofs}, numeric
        with patch.object(view, "read_json", side_effect=lambda file, key: docs[key]):
            data = view.diagnostics(*args)
            self.assertEqual(len(data), 12)
            self.assertEqual(data[0]["steps"]["start"]["direct"]["start"], 2)
            self.assertEqual(data[0]["steps"]["start"]["operator"]["start"], 3)
            docs[names[0]]["states"]["start"]["truth"]["size"] += 1
            with self.assertRaisesRegex(ValueError, "hand table"):
                view.diagnostics(*args)

    def test_release_and_replay_are_required(self):
        true = dict(returned=True, monitor_ok=True)
        record = dict(equal=96, same_scores=True, same_summary=True, different=[])
        result = dict(mode="live", collection_sha256="response", replay=record, analysis_sha256="a")
        summary = dict(seal=view.SEAL, result=result, release_sha256="b")
        with patch.object(view, "read_json", side_effect=[summary, true, result, record]):
            self.assertEqual(view.completed(Path(".")), result)
        with patch.object(view, "read_json", side_effect=[summary, dict(true, returned=False)]):
            with self.assertRaisesRegex(ValueError, "release"):
                view.completed(Path("."))
        with patch.object(view, "read_json", side_effect=[summary, true, result, dict(record, equal=95)]):
            with self.assertRaisesRegex(ValueError, "reproduction"):
                view.completed(Path("."))
        with patch.object(view, "read_json", return_value=dict(summary, result=dict(result, mode="mock"))):
            with self.assertRaisesRegex(ValueError, "unverified"):
                view.completed(Path("."))

    def test_missing_model_step_never_uses_reference_geometry(self):
        reader = Mock(STEP_KEYS=("start",))
        row = dict(boundary="unreached", passed=False, status="unreached", saved=False)
        reader.state_data.return_value = row.copy()
        family = dict(edits=dict(start=dict(inputs={}, role="initial", targets=dict(a={}))))
        slot = dict(key="x", family=2, intent="a")
        text = "</script>"
        reply = dict(stage="ok", state="confirmed", hold=False, text=text)
        record = dict(row=dict(key="x", stage="submission"), states=dict(start=row),
                      response_stage="ok", text_sha=view.digest(text.encode()))
        finding = dict(**record["row"], states={})
        args = (reader, Path("."), family, slot, record, reply, finding, {})
        result = view.render_case(*args)
        self.assertNotIn("objects", result["states"]["start"])
        self.assertEqual(result["text"], text)
        reader.state_data.return_value["objects"] = {}
        with self.assertRaisesRegex(ValueError, "invented"):
            view.render_case(*args)
        reply["text"] = "new"
        with self.assertRaisesRegex(ValueError, "response differs"):
            view.render_case(*args)

    def test_csp_and_model_text_inert(self):
        bad = '</script><script>alert(1)</script><img src="x" onerror="escape()"> & @@SCRIPT@@'
        page = view.html({"text": bad}).decode()
        self.assertEqual(page.count("</script>"), 2)
        self.assertIn("connect-src 'none'", page)
        self.assertNotIn("innerHTML", page)
        self.assertNotIn("eval(", page)
        self.assertNotIn("node:fs", page)
        self.assertNotIn(bad, page)
        payload, js = re.findall(r"<script[^>]*>(.*?)</script>", page, re.S)
        self.assertEqual(json.loads(payload)["text"], bad)
        token = base64.b64encode(sha256(js.encode()).digest()).decode()
        self.assertIn("script-src 'sha256-" + token + "'", page)
        self.assertIn("function raster(", js)
        self.assertIn("function contours(", js)
        self.assertIn("function editHistory(", js)

    def test_no_untrusted_mesh_parser_or_payload(self):
        with patch.object(view, "read", side_effect=ValueError("changed reader")):
            with self.assertRaisesRegex(ValueError, "changed reader"):
                view.private_reader()
        with self.assertRaises(ValueError):
            view.html({"bad": float("nan")})
        with self.assertRaisesRegex(ValueError, "file changed"):
            view.read(Path(view.__file__).resolve(), "incorrect")


if __name__ == "__main__":
    unittest.main()
