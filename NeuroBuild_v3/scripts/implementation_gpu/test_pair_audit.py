"""Synthetic receipts for the offline audit only. No server, hardware or schedule."""

from argparse import Namespace
import hashlib
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import local as loc
import pair
import pair_audit as audit
from test_pair import fixture, interval, T, S, U, V


def zero_based():
    doc = fixture("paper")
    for i, row in enumerate(doc["slots"]):
        row["slot"] = i
    doc["slots"][0].update(monitor_ok=False, local_ok=False, error_code="contention")
    return doc


def encode(obj):
    return json.dumps(obj, indent=2).encode() + b"\n"


class Conversion(unittest.TestCase):
    def test_exact_byte_changes_preserve_failure(self):
        original = zero_based()
        raw = encode(original)
        saved, offsets = audit.compatible(raw, T, V)
        self.assertEqual(len(saved), len(raw))
        self.assertEqual([i for i, (x, y) in enumerate(zip(raw, saved)) if x != y], offsets)
        self.assertEqual(bytes(raw[i] for i in offsets), b"0123")
        self.assertEqual(bytes(saved[i] for i in offsets), b"1234")
        decoded = json.loads(saved)
        for row in decoded["slots"]:
            row["slot"] -= 1
        self.assertEqual(decoded, original)
        with self.assertRaises(ValueError):
            audit.compatible(saved, T, V)

    def test_bad_role_uuid_time_order_and_duplicate_key(self):
        for key, value in (("role", "implementation"), ("start_wall_ns", T + S), ("schema", "other")):
            with self.subTest(key=key), self.assertRaises(ValueError):
                audit.compatible(encode(dict(zero_based(), **{key: value})), T, V)
        for key, value in (
            ("kind", "training"),
            ("scheduled_wall_ns", T + S),
            ("slot", False),
            ("gpu_uuid", U),
            ("local_ok", 1),
        ):
            doc = zero_based()
            doc["slots"][0][key] = value
            with self.subTest(key=key), self.assertRaises(ValueError):
                audit.compatible(encode(doc), T, V)
        raw = encode(zero_based()).replace(b'"slot": 0', b'"slot": 0, "slot": 0', 1)
        with self.assertRaises(ValueError):
            audit.compatible(raw, T, V)

    def test_overlap_does_not_promote_a_failure(self):
        ours = fixture("implementation")
        paper = json.loads(audit.compatible(encode(zero_based()), T, V)[0])
        verdict = pair.compare(ours, paper, own_uuid=U, peer_uuid=V)
        stats = audit.measurements(ours, paper, verdict)
        self.assertEqual(verdict["verified_count"], 3)
        self.assertTrue(all(row["overlap_observed"] for row in stats))
        self.assertFalse(stats[0]["verified"])
        self.assertEqual(stats[0]["monitor_ok"], [True, False])
        self.assertEqual(stats[0]["returned"], [True, True])
        self.assertEqual(stats[0]["overlap_pairs"], 2)
        self.assertEqual(stats[0]["implementation_ns"], 5 * S)
        self.assertEqual(stats[0]["overlap_ns"], 5 * S)
        verdict["slots"][0]["overlap_ns"] += 1
        with self.assertRaises(ValueError):
            audit.measurements(ours, paper, verdict)

    def test_only_positive_intersections_and_shorter_clock_count(self):
        a = [interval(T, 1, 5), interval(T, 7, 9)]
        b = [interval(T, 0, 2), interval(T, 3, 4), interval(T, 5, 7), interval(T, 8, 10)]
        b[1]["start_mono_ns"] += S // 2
        self.assertEqual(audit.intersections(a, b), (3, 5 * S // 2))
        self.assertEqual(audit.intersections(a, []), (0, 0))
        b[0]["start_wall_ns"] -= 2 * S
        b[0]["end_wall_ns"] -= 2 * S
        self.assertEqual(audit.intersections(a, b), (2, 3 * S // 2))

    def test_pins_before_creation_and_no_overwrite(self):
        with tempfile.TemporaryDirectory(dir=loc.BASE / "tmp") as d:
            root = Path(d)
            ours, theirs = root / "ours.json", root / "paper.json"
            ours.write_bytes(encode(fixture("implementation")))
            theirs.write_bytes(encode(zero_based()))
            args = Namespace(
                ours=ours,
                paper=theirs,
                output=root / "out",
                start_wall_ns=T,
                ours_sha256=loc.digest(ours),
                paper_sha256="0" * 64,
            )
            original = theirs.read_bytes()
            expected = pair.compare(
                fixture("implementation"), json.loads(audit.compatible(original, T, V)[0])
            )
            with (
                patch.object(pair, "BASE", root),
                patch.object(loc, "config", return_value=dict(gpu_uuid=U, peer_uuid=V)),
                patch.object(audit.subprocess, "check_output", return_value=encode(expected)) as cli,
            ):
                with self.assertRaisesRegex(ValueError, "SHA-256"):
                    audit.run(args)
                cli.assert_not_called()
                self.assertFalse(args.output.exists())
                args.paper_sha256 = hashlib.sha256(original).hexdigest()
                result = audit.run(args)
                self.assertEqual((result["observed_count"], result["verified_count"]), (4, 3))
                self.assertEqual(cli.call_args.args[0][4], "compare")
                with self.assertRaises(FileExistsError):
                    audit.run(args)
                self.assertEqual(theirs.read_bytes(), original)
                self.assertEqual(loc.digest(ours), args.ours_sha256)
                self.assertEqual(json.loads((args.output / "compare.json").read_bytes()), expected)


class OrdinaryCommands(unittest.TestCase):
    def test_routine_jobs_do_not_require_slot_or_reservation(self):
        import gpu

        result = dict(intervals=[], error_code=None, returned=True)
        for action, kind in (("infer", "inference"), ("synthetic", "training")):
            with (
                self.subTest(action=action),
                patch.object(gpu.sys, "argv", ["gpu.py", action]),
                patch.object(gpu.os, "umask"),
                patch.object(gpu.loc, "config", return_value={}),
                patch.object(gpu.jobs, "execute", return_value=(result, Path("mock"))) as execute,
                patch.object(gpu.pair, "run_schedule", side_effect=AssertionError) as schedule,
                patch.object(gpu.loc, "save", side_effect=AssertionError),
                patch("builtins.print"),
            ):
                self.assertEqual(gpu.main(), 0)
                self.assertEqual(execute.call_args.args, ({}, kind, action))
                schedule.assert_not_called()
