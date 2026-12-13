"""No model or guest calls. Negative checks for accounting, reproducibility and attribution."""
import csv
import io
import json
import unittest
from copy import deepcopy
from unittest.mock import patch

from experiments.minimal15 import evaluate as ev, aggregate as ag


def index():
    return [dict(key=f"{a}-{c}-{s}", arm=a, case=c, seed=s, subset=kind, job_id=f"{i:032x}")
            for i, (a, c, s, kind) in enumerate(sorted(ev.expected(), key=str))]


def booking(ever=False, chosen=False, normal=False):
    return dict(ever_met=ever, never_met=not ever, selected_met=chosen, normal=normal,
                ever_lost=ever and not chosen, elapsed_ms=1234, selection_status="review",
                false_normal=normal and not chosen, normal_met=normal and chosen,
                status="review", ask=False, question_returned=False, draft=chosen and not normal)


class EvaluationTest(unittest.TestCase):
    def test_order(self):
        records = index()
        ev.schedule(records)
        self.assertEqual(len(records), 61)
        with self.assertRaises(ValueError):
            ev.schedule(records[1:])
        with self.assertRaises(ValueError):
            ev.schedule(records[:-1] + [dict(records[0], job_id=records[-1]["job_id"])])
        records[-1]["job_id"] = records[0]["job_id"]
        with self.assertRaises(ValueError):
            ev.schedule(records)

    def test_seal_and_selection(self):
        study = {"order": [{"job_id":"x", "key":"trial"}]}
        digests = {"jobs/x/result.json":"r", "jobs/x/selection.json":"s", "jobs/x/call-1.json":"a"}
        manifest = {"freeze": "f", "jobs": dict(digests)}
        def load(path):
            return manifest if path.name == "sealed.json" else {"calls":[{}]}
        def digest(path):
            return "f" if path.name == "frozen.json" else digests[path.relative_to(ev.LAB).as_posix()]
        with patch.object(ev, "read", load), patch.object(ev, "hash_file", digest):
            ev.sealed(ev.LAB, study)
            manifest["jobs"]["jobs/x/call-1.json"] = "foreign"
            with self.assertRaises(ValueError):
                ev.sealed(ev.LAB, study)
            del manifest["jobs"]["jobs/x/selection.json"]
            with self.assertRaises(ValueError):
                ev.sealed(ev.LAB, study)

    def test_nonoverlap(self):
        jobs = [booking(), booking(True), booking(True, True), booking(True, True, True)]
        for row in jobs:
            ag.flow(row)
            self.assertEqual(sum(v is not None for k,v in row.items() if k.startswith("response_")), 1)
        self.assertEqual([r["flow"] for r in jobs], list(ag.FLOW))
        wrong = booking(True, False, True)
        ag.flow(wrong)
        self.assertEqual(wrong["flow"], "ever_lost")
        self.assertEqual(wrong["terminal"], "bad")
        with self.assertRaises(ValueError):
            ag.flow(booking(False, True, True))

    def test_denominators(self):
        self.assertIsNone(ag.ratio(0,0)["rate"])
        self.assertEqual(ag.ratio(0,2)["rate"], 0)
        with self.assertRaises(ValueError):
            ag.ratio(1,0)
        q = ag.outcomes([dict(terminal="ask",clarification="met")], [], [], question=True)
        self.assertNotIn("normal_met", q["ratios"])
        self.assertEqual(q["ratios"]["question_met"]["d"], 1)
        self.assertEqual(ag.cohorts(dict(case="T5", subset="transfer", arm="B")), ["question/B"])

    def test_pair_identity_and_attributes(self):
        rows = index()
        for r in rows:
            r.update(dict.fromkeys(ag.PAIRED, 0), request=str(r["case"]), input_sha256="base", revision="1",
                     selected_ids=["1"], first_submission_ifc=None, first_valid_ifc="ifc"+r["arm"],
                     first_mesh="mesh",selected_ifc=None,selected_mesh=None)
        pairs = ag.paired_rows(rows)
        self.assertEqual(len(pairs), 32)
        self.assertTrue(all(r["first_mesh_equal"] and not r["first_valid_ifc_equal"] for r in pairs))
        totals = ag.matched(pairs)
        self.assertEqual(totals["main/BC"]["first_met"]["tied"], 9)
        self.assertEqual(totals["new/AB"]["first_submission_ifc_equal"]["missing"], 8)
        next(r for r in rows if r["arm"]=="C")["selected_ids"] = ["other"]
        with self.assertRaises(ValueError):
            ag.paired_rows(rows)

    def test_every_warning(self):
        d = dict(unknown=["u"], violations=[], coverage=[{"quote":"move", "finding":"supported"}],
                 binding={"warnings":["u","v"],"violations":["contra"]})
        log = dict(request="keep", attempts=[dict(self_observations=[d])],
                   calls=[dict(public_response='{"action":"finish"}')])
        event = dict(attempt=1, review=1, call=1)
        before = deepcopy(log)
        ag.review_detail(event, log)
        self.assertEqual(log, before)
        self.assertEqual(event["first_warning"], "u")
        self.assertEqual(event["warnings"], ["u", "v"])
        self.assertEqual(event["violations"], ["contra"])
        self.assertEqual(event["quotes_unmatched"], 1)
        self.assertEqual(event["support_without_facts"], 1)

    def test_conflicts_are_not_thresholds(self):
        t = dict(outcome="partial", view="a", checks=dict(common={}, facts={},
             request_proxies={"movement":False, "neighbor":False, "access":False},
             study_assumptions={"alongside":False}))
        unmet = ag.failure(t)
        self.assertEqual(len(unmet["explicit"]), 1)
        self.assertEqual(len(unmet["proxy"]), 1)
        self.assertEqual(len(unmet["assumptions"]), 2)
        self.assertEqual(ag.failure(dict(t, outcome="unverified", checks=None))["unverified"],
                         ["missing observation"])

    def test_question_without_design_or_vm(self):
        item = next(x for x in index() if x["case"] == "T5")
        subject = "fixture"
        log = dict(status="needs_info", question="방향?", selected_ids=[], request=subject,
                   revision="source", input_sha256="hash", model=dict(name="fixture"),
                   limits=dict(model_calls=12, generated_tokens=18000, total_tokens=80000, seconds=420),
                   attempt_limit=3, duration_ms=101, calls=[dict(stage="intent",duration_ms=100,
                   eval_count=1,prompt_tokens=5, end_ms=100)], attempts=[])
        choice = dict(selected=None, normal=False, status="ask", candidates=[])
        external = dict(attempts=[], summary=dict(case="T5", job_id=item["job_id"], normal=False,
                        selected=None, selected_verdict="none", any_met=False, clarification="manual_content_check"))
        ledger = dict(vm={}, score_sha256="file", result_sha256="file", selection_sha256="file")
        path = ev.LAB/"jobs"/item["job_id"]
        with patch.object(ag,"hash_file",return_value="file"), patch.object(ag,"read",
             side_effect=[ledger, external]), patch("experiments.minimal15.transfer.base",
             return_value={"sha256":"hash"}):
            record = ag.transfer_record(ev.LAB, item, (path, log, choice))
            job, submitted, reviews, calls = ag.enrich(record, log, path)
            ag.observations(job, log, path, choice, submitted, reviews)
        self.assertEqual([job["vm_ms"],len(submitted),len(reviews),len(calls)], [0,0,0,1])
        self.assertEqual(job["flow"], "question_only")
        self.assertEqual(job["terminal"], "ask")
        self.assertFalse(job["normal"])
        self.assertEqual(job["intent_ms"], 100)

    def test_early_question_and_reply_cannot_be_confused(self):
        a = dict(key="first",case="T5",job_id="j1",selected_ids=["x"],request="initial",
                 clarification="met",question_text="where?",elapsed_ms=100,calls=1,input_sha256="hash")
        b = dict(key="second",case="R1",job_id="j2",selected_ids=["x"],request="initial\nanswer",
                 normal_met=True,ever_met=True,elapsed_ms=200,calls=2,input_sha256="hash")
        with patch.object(ag,"read",return_value={"intent_before":{"parent":
                {"answer":"answer","question":"where?","prior":"digest"}}}), patch.object(ag,"hash_file",return_value="digest"):
            self.assertTrue(ag.dialogue([a,b])["complete"])
            self.assertFalse(ag.dialogue([dict(a,question_text="who?"),b])["complete"])
            self.assertFalse(ag.dialogue([dict(a,clarification="failed"),b])["complete"])
            with self.assertRaises(ValueError):
                ag.dialogue([a,dict(b,input_sha256="other")])

    def test_safe_spreadsheet(self):
        rows = list(csv.DictReader(io.StringIO(ag.export([dict(a=" =test"), dict(b=["@"])])
                                               .decode("utf-8-sig"))))
        self.assertTrue(rows[0]["a"].startswith("'"))
        self.assertEqual(json.loads(rows[1]["b"]), ["@"])

    @unittest.skipUnless((ev.OLD/"sealed.json").is_file(), "requires the local immutable experiment 14")
    def test_historical_parity_offline(self):
        with patch.object(ev.vm, "run_code", side_effect=AssertionError("must be archive-only")):
            metrics, tables = ag.collect(True)
        self.assertEqual(metrics["tasks"], 60)
        self.assertEqual(sum(r["normal_met"] for r in tables["jobs"]), 4)
        self.assertEqual(sum(r["ever_met"] for r in tables["jobs"]), 33)
        self.assertEqual(sum(r["selected_withheld"] for r in tables["jobs"]), 29)
        self.assertEqual(len(tables["review_chain"]), 93)


if __name__ == "__main__":
    unittest.main()
