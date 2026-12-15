"""Synthetic monitor and raw observations only. No files, services or devices."""
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import devices10 as d


def cards(compute=None):
    return {"mine": dict(compute=compute or {}, graphics=[], util=0, mib=16),
            "other": dict(compute={}, graphics=[], util=0, mib=18)}


class DeviceAudit(unittest.TestCase):
    def setUp(self):
        self.owner = dict(pid=7, parent=6, start_ticks=11, exe="ollama")
        self.child = dict(pid=8, parent=7, start_ticks=12, exe="llama-server")
        self.clock = dict(start=70, sent=72, end=99)
        self.raw, self.rows, self.events = [], [], []
        self.event("pinned", 5, identity=self.child, parent=self.owner, pinned_ns=4)
        self.sample(10, {"8": 75})
        self.event("retiring", 19, identity=self.child, device_ns=13, pinned_ns=4,
                   last_seen_ns=11, exit_confirmed_ns=18, status="absent")
        self.sample(30, {})
        self.event("cleared", 39, identity=self.child, device_start_ns=31,
                   exit_confirmed_ns=18, status="absent")
        self.sample(80, {"9": 12}, failed=True)
        self.event("child_unavailable", 90, pid=9, parent=self.owner)
        self.event("sample_failure", 92, start_ns=80, reason="unverified compute PID")

    def event(self, event, t, **fields):
        item = dict(version="study10-discovery-v1", event=event, mono_ns=t, wall_ns=t, **fields)
        self.events.append(item)
        return item

    def sample(self, t, compute, failed=False):
        sample = dict(start_ns=t, device_start_ns=t+1, device_ns=t+3, devices=cards(compute), ps=[])
        self.raw.append(self.event("device", t+4, key="pilot" if failed else None, api=failed, **sample))
        if not failed:
            self.rows.append(dict(at_ns=t+6, wall_ns=t+6, loaded=False, **sample,
                                  owners=[self.child] if compute else [], retiring=[8] if compute else []))

    def review(self):
        raw = d.bind_raw(self.events, self.rows, "mine", cards())
        return d.failures(self.events, raw, self.rows, self.owner, "mine", self.clock)

    def test_raw_failure_and_verified_probe_are_distinct(self):
        result = self.review()
        self.assertEqual(result["retired_and_cleared"], 1)
        self.assertTrue(result["parent_list_pid_match"])
        self.assertFalse(result["owner_verified"])
        self.assertEqual(result["unverified_mib"], 12)
        rows = d.sample_csv(2, self.rows, self.raw, "mine", "other", {83: "failed_unverified"}, self.clock)
        self.assertEqual(len(rows), 5)
        self.assertEqual(rows[-1]["record"], "failed_unverified")
        self.assertIsNone(rows[-1]["loaded"])
        self.assertIsNone(rows[0]["ps_count"])
        self.assertEqual(rows[-1]["ps_count"], 0)

    def test_missing_clearance(self):
        self.events = [e for e in self.events if e["event"] != "cleared"]
        with self.assertRaisesRegex(RuntimeError, "clearance"):
            self.review()

    def test_foreign_parent_hint_does_not_match(self):
        self.events[-2]["parent"] = dict(self.owner, start_ticks=9)
        with self.assertRaisesRegex(RuntimeError, "ownership"):
            self.review()

    def test_pid_reuse_invalidates_retirement(self):
        self.events[2]["identity"] = dict(self.child, start_ticks=15)
        with self.assertRaisesRegex(RuntimeError, "exit evidence"):
            self.review()

    def test_raw_and_validated_sample_must_agree(self):
        self.rows[0]["devices"] = cards()
        with self.assertRaisesRegex(RuntimeError, "differ"):
            self.review()

    def test_failed_sample_cannot_hide_peer_compute(self):
        self.raw[-1]["devices"]["other"]["compute"] = {"9": 12}
        with self.assertRaisesRegex(RuntimeError, "second device"):
            self.review()

    def test_event_outside_sent_to_end(self):
        self.clock["sent"] = 81
        with self.assertRaisesRegex(RuntimeError, "outside pilot"):
            self.review()

    def test_no_synthetic_gap_filling(self):
        self.assertEqual(d.gaps(self.rows)["n"], 1)
        self.rows[1].update({k: self.rows[1][k] + d.NS for k in
                            ("start_ns", "device_start_ns", "device_ns", "at_ns")})
        with self.assertRaisesRegex(RuntimeError, "sample gap"):
            d.gaps(self.rows)


if __name__ == "__main__":
    unittest.main()
