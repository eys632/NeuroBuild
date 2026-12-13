"""Offline data-integrity and denominator tests. No guest, model, or approval path."""
import copy
import unittest

from experiments.minimal14 import aggregate as agg
from experiments.minimal14 import evaluate as audit


class Assumptions(unittest.TestCase):
    def test_no_trials_not_a_zero_percent(self):
        rates = agg.group([])["ratios"]
        for label in ("false_normal", "first_reviewed", "follow_reviewed", "inspect_changed"):
            self.assertIsNone(rates[label]["rate"])
            self.assertEqual(rates[label]["d"],0)

    def test_no_false_claim_on_unmeasured_geometry(self):
        self.assertIsNone(agg.classify(None))
        self.assertIsNone(agg.classify({"verdict":"unverified"}))
        self.assertIsNone(agg.evidence_scope("observe","a",
            {"messages":[{},{"content":'{"execution":{"observed":"complete"}}'}]}))

    def test_same_history_controls(self):
        real = [dict(view=str(i),attempt=i,outcome=out) for i,out in enumerate(("failed","partial","met"),1)]
        worse = agg.reference(real[:2],1)
        self.assertTrue(worse["bad_pair_worse"])
        self.assertFalse(worse["bad_pair_better"])
        self.assertEqual(worse["bad_to_better_steps"],1)
        loss = agg.reference(real,2)
        self.assertTrue(loss["mixed_missed"] and loss["loss_vs_last_valid"])
        no_submission = agg.reference(real + [dict(view=None,attempt=4,outcome="failed")],3)
        self.assertTrue(no_submission["gained_from_missing_submission"])
        self.assertFalse(no_submission["gain_vs_last_valid"])
        self.assertFalse(agg.reference([],None)["mixed"])
        self.assertFalse(agg.reference([],None)["missed_last_valid"])

    def test_reused_or_failed_probe_is_not_a_new_fact(self):
        step = dict(model_action="inspect_candidate",effective="hold",actual="hold",next_stage=None,
                    query_repeated=True,reused=True,inspected=False,investigation=None,
                    repeat_packet=None,decision_changed=None,next_review=None)
        failed = dict(step, effective="inspect_candidate", actual="inspect_executed", next_stage="investigate",
                      query_repeated=False,reused=False,inspected=True,
                      investigation={"fresh":False,"repeat":False,"success":False},
                      repeat_packet=True,decision_changed=False,next_review=4)
        counts = agg.followup_metrics([step,failed])
        self.assertEqual(counts["suppressed_reuse"],1)
        self.assertEqual(counts["inspect_executed"],1)
        self.assertEqual(counts["inspect_comparable"],1)
        self.assertEqual(counts["unchanged_evidence"],1)
        self.assertEqual(counts["inspect_changed"],0)
        self.assertEqual(counts["new_observation"],0)
        self.assertEqual(counts["same_observation"],0)


@unittest.skipUnless((audit.OLD/"summary/ABCDE-75/jobs.json").is_file(),
                     "private experiment 13 archive is not present")
class FrozenRecords(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.study = audit.protocol(audit.OLD)
        cls.baseline = audit.bound_base(audit.OLD)
        cls.index = {i["key"]:i for i in cls.study["order"]}

    def example(self,key):
        path,log,choice = audit.subject(audit.OLD,self.index[key],self.study)
        return audit.read(audit.OLD/"evaluation"/(key+".json")),path,log,choice

    def test_an_unreviewed_met_draft_is_never_a_delivered_result(self):
        r,path,log,_ = self.example("D-2-303")
        job,items,events,_ = agg.analyze(r,log,path)
        self.assertTrue(job["good_draft"] and job["selected_unreviewed"])
        self.assertFalse(job["normal_met"])
        self.assertTrue(items[1]["missed_good"])
        self.assertIsNone(agg.group([job])["ratios"]["false_normal"]["rate"])
        self.assertEqual(events[-1]["effective"],"inspect_candidate")
        self.assertEqual(events[-1]["actual"],"repair_executed")
        self.assertEqual(job["implicit_rewrite"],1)
        self.assertEqual(job["inspect_executed"],3)
        self.assertEqual(job["inspect_to_repair"],1)
        self.assertEqual(job["inspect_changed"],0)

    def test_changed_action_and_repeat_packet_are_distinct(self):
        r,path,log,_ = self.example("B-2-202")
        responses = r["attempts"][0]["self_review"]
        responses[0]["control"] = dict(call=5,probe="same",actual="error",novel=False)
        responses[1]["control"] = dict(call=7,probe="same",reused=False)
        responses[1]["effective"] = "hold"
        first,second = agg.trace(r,log,path)[:2]
        self.assertEqual(first["actual"],"inspect_executed")
        self.assertNotEqual(first["actual"],first["control_actual"])
        self.assertTrue(second["query_repeated"])
        self.assertTrue(first["repeat_packet"] and first["decision_changed"])
        responses[0]["control"]["call"] = 7
        with self.assertRaisesRegex(ValueError,"index"):
            agg.trace(r,log,path)

    def test_trusted_measurement_bound_to_candidate_and_evidence(self):
        r,path,log,_ = self.example("B-2-202")
        responses = r["attempts"][0]["self_review"]
        ids=log["attempts"][0]["measurement"]["job_ids"]
        responses[0]["control"] = dict(call=5,measured_jobs=ids,novel=True)
        event = agg.trace(r,log,path)[0]
        self.assertEqual(event["actual"],"measurement_executed")
        self.assertEqual(event["extra_ms"],sum(r["vm"][uid]["ms"] for uid in ids))
        self.assertFalse(event["investigation"]["fresh"])  # unchanged packet
        responses[0]["control"]["measured_jobs"] = ["unknown"]
        with self.assertRaisesRegex(ValueError,"unbound extra"):
            agg.trace(r,log,path)

    def test_unparsed_review_counts_as_call_only(self):
        r,path,log,_ = self.example("E-1-101")
        r["attempts"][-1]["self_review"].clear()
        job,attempts,_,_=agg.analyze(r,log,path)
        self.assertTrue(attempts[-1]["review_attempted"])
        self.assertFalse(attempts[-1]["reviewed"])
        self.assertEqual(job["missing_judgment"],1)
        self.assertTrue(job["normal_missing_review"])

    def test_measurement_requested_but_no_guest_call(self):
        r,path,log,_ = self.example("B-2-202")
        log["calls"][5]["stage"]="measure"
        del log["investigations"][1]
        first = r["attempts"][0]["self_review"][0]
        first["control"] = dict(call=5,measured_jobs=[],reused=True,novel=False)
        rows = agg.trace(r,log,path)
        counts = agg.followup_metrics(rows)
        self.assertEqual(rows[0]["actual"],"measurement_not_executed")
        self.assertEqual(counts["remeasure_not_executed"],1)
        self.assertEqual(counts["suppressed_reuse"],1)
        self.assertEqual(counts["trusted_updates"],0)
        self.assertEqual(counts["trusted_rechecks"],0)

    def test_threshold_vs_missing_physical_change(self):
        for key,expected in (("E-2-202","threshold_only"),("E-3-101","conflict")):
            r,path,log,_ = self.example(key)
            job,_,_,incident = agg.analyze(r,log,path)
            self.assertTrue(job["false_normal"])
            self.assertEqual(incident["failure_type"],expected)
            self.assertEqual(incident["ifc"],job["selected_ifc"])
            rates = agg.group([job])["ratios"]
            self.assertEqual(rates["false_normal_per_job"]["rate"],1)
            self.assertEqual(rates["false_normal"]["rate"],1)
            self.assertEqual(rates["normal_met"]["rate"],0)

    def test_changed_model_or_unrelated_job_cannot_be_graded(self):
        item = self.index["B-2-202"]
        study = copy.deepcopy(self.study)
        study["arms"]["B"]["digest"] = "other"
        with self.assertRaisesRegex(ValueError,"identity"):
            audit.subject(audit.OLD,item,study)
        with self.assertRaisesRegex(ValueError,"trial index"):
            audit.subject(audit.OLD,dict(item,job_id="../other"),self.study)

    def test_swapped_ifc_scene_and_scores_fail_closed(self):
        key = "D-2-303"
        r,path,log,choice = self.example(key)
        def verify(result):
            audit.audit_attempts(audit.OLD,result,self.index[key],(path,log,choice),self.baseline)
        verify(r)
        for k,v in (("outcome","met"),("measurement_sha256","changed"),("ifc","other"),("view","../other")):
            with self.subTest(k=k):
                bad = copy.deepcopy(r)
                bad["attempts"][0][k]=v
                with self.assertRaises(ValueError):
                    verify(bad)
        with self.assertRaises(ValueError):
            verify(dict(r,normal=not r["normal"]))

    def test_old_scores_are_read_only(self):
        from experiments.minimal13 import evaluate as prior
        bound = audit.scorer()
        self.assertEqual(bound.LAB,audit.LAB)
        self.assertEqual(prior.LAB,audit.OLD)
        self.assertIsNot(bound,prior)
        agg.archive_control()


if __name__ == "__main__":
    unittest.main()
