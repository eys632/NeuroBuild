"""Mock clocks and callback receipts only. No reservation, accelerator or service."""

import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import pair


U = "GPU-" + "-".join("a" * n for n in (8, 4, 4, 4, 12))
V = U.replace("a", "b")
STAMP = "2040-01-02 07:00:03 KST"
T = pair.start_ns(STAMP)
S = pair.NS


class FakeClock:
    def __init__(self):
        self.now = T - S

    def time_ns(self):
        return self.now

    def sleep(self, seconds):
        self.now += int(seconds * S)


def interval(t, start, end):
    return dict(
        start_wall_ns=t + start * S,
        end_wall_ns=t + end * S,
        start_mono_ns=t + start * S - S * 10,
        end_mono_ns=t + end * S - S * 10,
    )


def work(kind, t):
    return dict(
        kind=kind,
        intervals=[interval(t, 1, 2), interval(t, 4, 8)],
        gpu_uuid=U,
        pid=91,
        index=0,
        peak_mib=1234,
        completed=2,
        ownership_ok=True,
        monitor_ok=True,
        returned=True,
        error_code=None,
    )


def fixture(role):
    rows = []
    for i, kind in enumerate(pair.ROLES[role]):
        t = T + pair.PERIOD * i
        row = work(kind, t)
        if role == "paper":
            row.update(gpu_uuid=V, pid=19, index=1)
        row.update(slot=i + 1, scheduled_wall_ns=t, finished_wall_ns=t + 10 * S, local_ok=True)
        rows.append(row)
    return dict(schema=pair.SCHEMA, start_wall_ns=T, role=role, slots=rows)


class Slots(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.out = self.root / "run"
        self.out.mkdir(mode=0o700)
        self.clock = FakeClock()
        self.calls = []
        display = patch.object(pair, "print", create=True)
        display.start()
        self.addCleanup(display.stop)
        for name, value in (("time", self.clock), ("BASE", self.root)):
            p = patch.object(pair, name, value)
            p.start()
            self.addCleanup(p.stop)

    def step(self, kind, end, cleanup):
        start = self.clock.now
        self.calls.append((kind, start, end, cleanup))
        self.clock.now += 10 * S
        return work(kind, start)

    def test_four_deadlines(self):
        result = pair.run_schedule("병행 점검 시작 " + STAMP, self.out, self.step)
        self.assertEqual(result, fixture("implementation"))
        self.assertEqual(pair.read_summary(self.out / "summary.json"), result)
        for i, (kind, start, cutoff, end) in enumerate(self.calls):
            self.assertEqual(start, T + 120 * i * S)
            self.assertEqual((cutoff - start, end - start), (90 * S, 120 * S))
            self.assertEqual(kind, pair.ROLES["implementation"][i])
        self.clock.now = T - S
        with self.assertRaises(ValueError):
            pair.run_schedule(STAMP, self.out, self.step)
        self.assertEqual(len(self.calls), 4)

    def test_time_input_must_be_agreed_and_future(self):
        self.assertEqual(T, 2209068003 * S)
        self.clock.now = T
        for text in (STAMP, "2040-01-02 07:00:02 KST", "2040-01-02 07:00:06", "now", ""):
            with self.assertRaises(ValueError):
                pair.run_schedule(text, self.out, self.step)
        self.assertFalse(self.calls)
        self.assertFalse(list(self.out.iterdir()))

    def test_missing_training_does_not_shift_later_inference(self):
        def step(*args):
            result = self.step(*args)
            if result["kind"] == "training":
                return pair.unavailable("training")
            result["private_text"] = "no-export"
            return result

        output = pair.run_schedule(STAMP, self.out, step)
        self.assertNotIn("no-export", json.dumps(output))
        self.assertEqual([r["local_ok"] for r in output["slots"]], [True, False, True, False])
        self.assertEqual(self.calls[2][1], T + 240 * S)

    def test_long_cleanup_prevents_next_launch(self):
        def step(*args):
            result = self.step(*args)
            if len(self.calls) == 1:
                self.clock.now = T + 121 * S
            return result

        out = pair.run_schedule(STAMP, self.out, step)
        self.assertEqual(
            [r["error_code"] for r in out["slots"]], ["slot_timeout", "previous_overrun", None, None]
        )
        self.assertEqual(self.calls[1][1], T + 240 * S)

    def test_unconfirmed_release_stops(self):
        def step(*args):
            return dict(self.step(*args), returned=False)

        out = pair.run_schedule(STAMP, self.out, step)
        self.assertEqual(len(self.calls), 1)
        self.assertTrue(all(not s["local_ok"] for s in out["slots"]))

    def test_monitor_loss_is_not_retried(self):
        def step(*args):
            return dict(self.step(*args), monitor_ok=False)

        pair.run_schedule(STAMP, self.out, step)
        self.assertEqual(len(self.calls), 1)

    def test_untrusted_exception_is_redacted(self):
        def fail(*args):
            raise RuntimeError("sensitive text")

        out = pair.run_schedule(STAMP, self.out, fail)
        self.assertNotIn("sensitive", json.dumps(out))
        self.assertEqual(out["slots"][0]["error_code"], "executor_exception")

    def test_local_regular_file_only(self):
        source = self.out / "source.json"
        source.write_text('{"key":1,"key":2}')
        with self.assertRaises(ValueError):
            pair.read_summary(source)
        link = self.out / "link"
        link.symlink_to(source)
        with self.assertRaises(ValueError):
            pair.read_summary(link)
        with self.assertRaises(ValueError):
            pair.read_summary(self.root.parent / "forbidden")
        linked = self.out / "linked"
        linked.hardlink_to(source)
        with self.assertRaises(ValueError):
            pair.read_summary(linked)


class Compare(unittest.TestCase):
    def setUp(self):
        self.ours, self.theirs = fixture("implementation"), fixture("paper")

    def test_exact_overlap(self):
        result = pair.compare(self.ours, self.theirs, own_uuid=U, peer_uuid=V)
        self.assertEqual(result["verified_count"], 4)
        self.assertEqual(result["slots"][0]["overlap_ns"], 5 * S)

    def test_no_waiting_intervals(self):
        self.theirs["slots"][0]["intervals"] = [interval(T, 2, 4)]
        result = pair.compare(self.ours, self.theirs)
        self.assertEqual(result["slots"][0]["reason"], "no_overlap")
        self.assertEqual(result["verified_count"], 3)

    def test_monotonic_intersection_required(self):
        for ev in self.theirs["slots"][0]["intervals"]:
            ev["start_mono_ns"] += 20 * S
            ev["end_mono_ns"] += 20 * S
        self.assertEqual(pair.compare(self.ours, self.theirs)["verified_count"], 3)

    def test_ownership_return_monitor_completion_and_limits(self):
        for key, value in (
            ("ownership_ok", False),
            ("monitor_ok", False),
            ("returned", False),
            ("error_code", "oom"),
            ("peak_mib", 0),
            ("completed", 0),
            ("finished_wall_ns", T + 121 * S),
            ("pid", 91),
            ("index", 0),
            ("local_ok", False),
            ("intervals", []),
            ("intervals", [interval(T, 1, 91)]),
        ):
            peer = fixture("paper")
            peer["slots"][0][key] = value
            self.assertFalse(pair.compare(self.ours, peer)["slots"][0]["verified"], key)

    def test_reject_forged_roles_and_invalid_schema(self):
        with self.assertRaises(ValueError):
            pair.compare(self.ours, self.ours)
        with self.assertRaises(ValueError):
            pair.compare(self.ours, self.theirs, peer_uuid=U)
        self.theirs["slots"][0]["pid"] = True
        with self.assertRaises(ValueError):
            pair.compare(self.ours, self.theirs)

    def test_overlapping_intervals_rejected(self):
        self.theirs["slots"][2]["intervals"] = [interval(T + 240 * S, 1, 7), interval(T + 240 * S, 6, 10)]
        with self.assertRaises(ValueError):
            pair.compare(self.ours, self.theirs)

    def test_same_uuid_never_counts(self):
        for item in self.theirs["slots"]:
            item["gpu_uuid"] = U.upper()
        self.assertEqual(pair.compare(self.ours, self.theirs)["verified_count"], 0)

    def test_reject_injected_payload(self):
        self.theirs["slots"][0]["intervals"][0]["payload"] = "text"
        with self.assertRaises(ValueError):
            pair.compare(self.ours, self.theirs)

    def test_errors_remain_distinct(self):
        self.ours["slots"][0]["error_code"] = "oom"
        self.theirs["slots"][0]["error_code"] = "slot_timeout"
        result = pair.compare(self.ours, self.theirs)["slots"][0]
        self.assertFalse(result["verified"])
        self.assertEqual(result["implementation_error"], "oom")
        self.assertEqual(result["paper_error"], "slot_timeout")

    def test_shifted_schedule(self):
        self.theirs["start_wall_ns"] += S
        with self.assertRaises(ValueError):
            pair.compare(self.ours, self.theirs)


if __name__ == "__main__":
    unittest.main()
