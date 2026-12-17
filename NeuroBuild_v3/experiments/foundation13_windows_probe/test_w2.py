"""W2 operational checks only. Synthetic host observations, no request construction."""
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_policy import idle, sample, NS, Stop, RUNNER
import w2


class OperatingLimits(unittest.TestCase):
    def test_prior_observations_only_raise_entry(self):
        data = idle()
        self.assertEqual(w2.admission(data, 18000, sample())["entry_mib"], 21150)
        self.assertEqual(w2.admission(data, 19500, sample())["entry_mib"], 21612)
        for delta in (14999, 23000, float("inf"), float("nan")):
            with self.assertRaises(Stop):
                w2.admission(data, delta, sample())
        for key in ("commit_free_mib", "ram_free_mib"):
            with self.assertRaises(Stop):
                w2.admission(data, 18000, dict(sample(), **{key:8191}))

    def test_no_credit_for_device_only_or_copy(self):
        clock = dict(start=4*NS, sent=4*NS, headers=6*NS, end=6*NS)
        rows = [sample(n*NS//5) for n in range(58)]
        for r in rows:
            r["runner"] = RUNNER
            r["engine"][RUNNER] = {"Copy": 10}
            r["card"]["compute"][RUNNER] = None
        with self.assertRaises(Stop):
            w2.generation(rows, clock, RUNNER)
        rows[25]["engine"][RUNNER]["Cuda"] = .1
        self.assertEqual(w2.generation(rows, clock, RUNNER)[1], 1)
        with self.assertRaises(Stop):
            w2.generation(rows[:-5], clock, RUNNER)
        rows[25]["card"]["util"] = 0
        with self.assertRaises(Stop):
            w2.generation(rows, clock, RUNNER)

    def test_consecutive_release_vs_single_low(self):
        rows = idle()
        limit = dict(initial=800, return_mib=864)
        result = w2.return_check(rows, limit, {RUNNER})
        self.assertFalse(result["strict"])
        for r in rows:
            r["card"]["compute"] = {}
        self.assertTrue(w2.return_check(rows, limit, {RUNNER})["strict"])
        for key, value in (("listener",9), ("identities",{RUNNER:()})):
            tail = rows[:]
            tail[-3] = dict(tail[-3], **{key:value})
            with self.assertRaises(Stop):
                w2.return_check(tail, limit, {RUNNER})
        rows[-4]["card"]["used_mib"] = 865
        with self.assertRaises(Stop):
            w2.return_check(rows, limit, {RUNNER})

    def test_release_gap(self):
        rows = idle()
        with self.assertRaises(Stop):
            w2.return_check(rows[:8]+rows[18:], dict(initial=800, return_mib=864), {RUNNER})
