"""No live clients, CAD modules or performance observations."""
from copy import deepcopy
import json
from pathlib import Path
import unittest
from unittest.mock import patch

import assess10 as a
import axis10
import briefs10 as b
import cad10
import controls10 as c
import design10
import forms10
import intake10
import mockshape10
import numeric10
import oracle10
import stage10 as stage


class Intake(unittest.TestCase):
    def test_input_identity(self):
        files = intake10.contents()
        self.assertEqual(len(files), 98)
        self.assertEqual(forms10.sha(files["requirements.json"]), stage.REQUIREMENTS)
        self.assertEqual(forms10.sha(intake10.source(intake10.ROOT/"docs/foundations/10_measurement_plan.md")),
                         stage.PLAN)
        self.assertEqual(len({r["sha256"] for r in json.loads(files["requirements.json"])["order"]}), 96)
        pilot, plan = stage.plans()
        self.assertNotIn(pilot[0][1], dict(plan).values())

    def test_paired_truth_and_domains(self):
        data = intake10.design()
        for f, task in data.items():
            self.assertEqual(task["separation"]["start"], 0)
            self.assertGreater(task["separation"]["x"], .05)
            edits = task["edits"]
            self.assertEqual(len(edits), 15)
            self.assertEqual(edits["xy"]["targets"], edits["yx"]["targets"])
            self.assertEqual(edits["home1"]["targets"], edits["start"]["targets"])
            self.assertEqual(edits["home2"]["targets"], edits["start"]["targets"])
            for row in edits.values():
                for target in row["targets"].values():
                    cad10._targets(target)
            pair = b.BRIEFS[f]
            p = dict(zip(pair.names, pair.edge))
            self.assertEqual(oracle10.legal(f, p), pair.inclusive)

    def test_message_mutation_and_template(self):
        real = forms10.natural
        def leak(*args, **kwargs):
            p = real(*args, **kwargs)
            p["messages"][1]["content"] += "\nsecret"
            return p
        with patch.object(forms10, "natural", leak), self.assertRaises(ValueError):
            intake10.packets()

    def test_control_predictions_match(self):
        for f, i, version, wanted in c.calibration():
            with self.subTest(f=f, i=i, version=version):
                arm = "operator" if version == "alternative" else "direct"
                trace = {}
                rows = a.parse(c.answer(f, i, version), f, i, arm, trace)
                first = None
                for name, step in b.states(f).items():
                    p = step["inputs"]
                    flags = axis10.inspect_edit(rows, trace, p)["comparisons"]
                    ok = flags["gate"]["ok"] == (step["role"] != "invalid")
                    if flags["gate"]["ok"] and step["role"] != "invalid":
                        target = oracle10.occupancy(f, i, p)
                        result = mockshape10.cells(rows, p, list(target))
                        ok &= all(max(map(abs, oracle10.differences(result[k], target[k]))) < 1.e-5
                                  for k in target)
                    if not ok and first is None:
                        first = name
                self.assertEqual(wanted, first)

    def test_plain_g2_expansion_and_all_edits_identical(self):
        for f in b.BRIEFS:
            for i in "ab":
                text = c.answer(f, i)
                t1, t2 = {}, {}
                direct = a.parse(text, f, i, "direct", t1)
                operator = a.parse(text, f, i, "operator", t2)
                self.assertEqual(direct, operator)
                self.assertFalse(a.selected(text))
                for step in b.states(f).values():
                    p = step["inputs"]
                    self.assertEqual(axis10.inspect_edit(direct, t1, p), axis10.inspect_edit(operator, t2, p))
                    self.assertEqual(mockshape10.cells(direct, p, list(b.BRIEFS[f].outputs.split())),
                                     mockshape10.cells(operator, p, list(b.BRIEFS[f].outputs.split())))

    def test_diagnostic_intervals_and_wrong_axis(self):
        self.assertEqual(sum(map(len, numeric10.controls().values())), 20)
        for s in design10.schedule()[72:]:
            result = numeric10.diagnose(s["family"], s["arm"], stage.synthetic_response(s))
            self.assertTrue(result["coordinates"])
            for item in result["states"].values():
                self.assertIs(item["copied"], None if s["arm"] == "direct" else True)
        wrong = dict(numeric10.TABLE[1][1], axis="Y", op="place")
        doc = numeric10.diagnose(1, "operator", json.dumps({"start": wrong}))
        self.assertEqual(doc["diagnosis"], "relation")
        self.assertFalse(doc["states"]["start"]["copied"])
        self.assertIsNone(doc["states"]["start"]["coordinate"])

    def test_diagnostic_coordinates_separate_from_copy(self):
        spec = dict(numeric10.TABLE[3][1], op="place", size=1)
        doc = numeric10.diagnose(3, "operator", json.dumps({"start": spec}))
        self.assertTrue(doc["coordinates"])
        self.assertEqual(doc["diagnosis"], "relation")
        self.assertFalse(doc["states"]["restore"]["copied"])


def score(f=1, i="a", text=None, bridge=a.simulated, status="ok"):
    return a.evaluate(dict(key="sample", study="natural", family=f, intent=i, arm="operator"),
                      dict(stage=status, text=text if text is not None else c.answer(f, i)),
                      Path("not-used"), bridge)


class Assessment(unittest.TestCase):
    def test_observation_boundaries(self):
        r = score()["row"]
        self.assertEqual(r["stage"], "pass")
        self.assertEqual(r["adjacent"], ["accepted"])
        self.assertEqual(r["invalid"], ["rejected"]*2)
        self.assertFalse(r["selected"])
        bad = score(3, "b", c.answer(3, "b", "strict"))
        self.assertEqual(bad["row"]["invalid"], ["unreached"]*2)
        self.assertEqual(bad["row"]["adjacent"], ["rejected"])
        self.assertEqual(score(6, "b", c.answer(6, "b", "loose"))["row"]["invalid"],
                         ["accepted", "rejected"])

    def test_guard_initial_and_false_rejections(self):
        obj = json.loads(c.answer(1, "a"))
        obj[0]["op"] = "<"
        bad = score(text=json.dumps(obj))
        self.assertEqual(bad["row"]["stage"], "submission")
        self.assertEqual(bad["states"]["start"]["status"], "guard")
        self.assertEqual(bad["row"]["invalid"], ["unreached"]*2)
        # At invalid W=449 this expression is undefined. A numeric error must not count as rejection.
        obj = json.loads(c.answer(1, "a"))
        obj.insert(0, dict(op="/", id="unused", left=1, right="W-449"))
        r = score(text=json.dumps(obj))
        self.assertEqual(r["states"]["bad"]["status"], "numeric")
        self.assertEqual(r["row"]["invalid"], ["other", "rejected"])

    def test_transport_errors_and_unreadable_submission(self):
        for status in ("unreached", "uncertain", "no_response", "truncated", "submission"):
            row = score(status=status)["row"]
            self.assertEqual(row["stage"], "submission" if status == "truncated" else status)
            self.assertEqual(row["invalid"], ["unreached"]*2)
            self.assertNotIn("selected", row)
        self.assertNotIn("selected", score(text="not-json")["row"])
        doc = json.loads(c.answer(1, "a", "alternative"))
        doc[-2]["profile"]["origin"][0]["size"] = "@missing"
        r = score(text=json.dumps(doc))["row"]
        self.assertTrue(r["selected"])
        self.assertNotIn("connected", r)

    def test_uses_and_size_logging(self):
        alt = json.loads(c.answer(1, "a", "alternative"))
        alt[-2]["profile"]["origin"][0]["size"] = 100
        alt.insert(1, dict(id="ignore", op="+", left=c.relation("X", "min", 0, 0, 5), right=1))
        alt[0]["left"] = c.relation("X", "min", "@W", 0, 2)
        result = score(text=json.dumps(alt))
        self.assertTrue(result["row"]["connected"])
        self.assertEqual([r["connection"] for r in result["trace"]["placements"]],
                         ["comparison_only", "unused", "output"])
        self.assertFalse(result["states"]["xy"]["placements"][-1]["spans"][0]["size_match"])
        self.assertEqual(result["row"]["stage"], "edit")
        other = json.loads(c.answer(1, "a"))
        other[0]["left"] = alt[0]["left"]
        row = score(text=json.dumps(other))["row"]
        self.assertTrue(row["selected"])
        self.assertFalse(row["connected"])
        self.assertEqual(row["stage"], "pass")

    def test_tool_fault_is_not_model_failure(self):
        def tool(*args, **kwargs):
            raise cad10.ToolError("missing evidence")
        with self.assertRaises(cad10.ToolError):
            score(bridge=tool)
        def cad(*args, **kwargs):
            raise cad10.DesignError("cad", "shape unavailable")
        result = score(bridge=cad)
        self.assertEqual(result["row"]["stage"], "cad")
        self.assertTrue(all(x == "unreached" for x in result["row"]["invalid"]))

    def test_replay_mismatch(self):
        mock = dict(proofs={s["key"]: "alpha" for s in design10.schedule()}, scores=[])
        other = deepcopy(mock)
        k = next(iter(mock["proofs"]))
        other["proofs"][k] = "beta"
        self.assertEqual(stage.compare(mock, other)["different"], [k])
        self.assertFalse(stage.compare(mock, other)["same_summary"])
        with self.assertRaises(ValueError):
            stage.compare(mock, dict(proofs={}, scores=[]))
