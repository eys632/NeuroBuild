"""Exercise the budget, receipts and stop conditions without NVML or HTTP."""

import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock, patch

import device
import jobs
import local
import preload_check as check


def successful():
    result = dict(error_code=None, ownership_ok=True, monitor_ok=True, returned=True,
                  completed=1, intervals=[{"start": 1, "end": 2}])
    probe = Mock(posts=2, details=dict(positive_overlap_samples=1, preload_verified=True))
    probe.abort.is_set.return_value = False
    probe.out.name = "synthetic"
    probe.run.return_value = result
    return probe


class Budget(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory(dir=local.BASE / "tmp")
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)

    def test_budget_is_not_reset_after_use(self):
        path = self.base / "budget"
        with patch.object(check, "Probe", side_effect=[successful() for _ in range(3)]) as probe:
            self.assertTrue(check.series({}, 4, path))
            with self.assertRaises(FileExistsError):
                check.series({}, 5, path)
            self.assertEqual(probe.call_count, 3)

    def test_failed_attempt_is_final(self):
        second = successful()
        second.run.return_value.update(error_code="cross_device", monitor_ok=False)
        with patch.object(check, "Probe", side_effect=[successful(), second]) as probe:
            self.assertFalse(check.series({}, 4, self.base / "budget"))
            self.assertEqual(probe.call_count, 2)
            self.assertFalse((self.base / "budget/3.start.json").exists())

    def test_reject_partial_or_cleanup_failure(self):
        for key in ["monitor_ok", "returned", "ownership_ok", "intervals", "completed"]:
            job = successful()
            self.assertFalse(check.passed(dict(job.run(), **{key: [] if key == "intervals" else False}), job))
        for key in ["cleanup_error", "shutdown_error"]:
            job = successful()
            job.details[key] = "error"
            self.assertFalse(check.passed(job.run(), job))
        job = successful()
        job.details["positive_overlap_samples"] = 0
        self.assertFalse(check.passed(job.run(), job))

    def test_ambiguous_submission_keeps_intent_and_blocks_repetition(self):
        job = check.Probe.__new__(check.Probe)
        job.watch, job.out, job.posts = Mock(), self.base, 0
        with patch.object(jobs.Run, "request", side_effect=TimeoutError) as send:
            body = json.dumps(dict(messages=[])).encode()
            with self.assertRaises(TimeoutError):
                job.request("chat", body, True)
            self.assertTrue((self.base / "preload.intent.json").is_file())
            self.assertFalse((self.base / "preload.receipt.json").exists())
            with self.assertRaises(FileExistsError):
                job.request("chat", body, True)
            self.assertEqual(send.call_count, 1)

    def test_no_generation_before_load_or_second_generation(self):
        job = check.Probe.__new__(check.Probe)
        job.watch, job.out, job.details, job.res = Mock(), self.base, {}, {"pid": None}
        with patch.object(jobs.Run, "request") as send:
            for job.posts in (0, 1, 2):
                with self.assertRaises(device.Stop):
                    job.request("chat", b'{"messages":[{}]}')
            send.assert_not_called()
