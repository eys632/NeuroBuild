"""Tests use a synthetic receipt and the public frozen hand-checks."""
from collections import Counter
from copy import deepcopy
import unittest
from unittest.mock import patch

import pilot_stop as stop


class PilotAudit(unittest.TestCase):
    def setUp(self):
        packet = b"synthetic pilot"
        digest = stop.sha(packet)
        receipt = stop.encode(["receipt", 0, "no_response", None, None, 8000000]) + b"\n"
        self.pilot = {"pilot": dict(key="pilot", request_sha=digest, stage="no_response",
                                    state="no_response", status=None, latency_ms=8.0, response_sha=None,
                                    receipt_sha=stop.sha(receipt), hold=True)}
        self.sent = dict(key="pilot", window=dict(start=1, sent=2, end=3, wall_ns=4))
        self.release = dict(pending="pilot", monitor_ok=False, returned=True, pilot_sha256=None)
        self.events = b"[]\n" + stop.encode(["reserve", 0, "pilot", digest]) + b"\n" + receipt
        self.args = (self.pilot, {}, self.sent, self.release, packet, self.events)

    def test_spent_is_not_confirmed(self):
        before = deepcopy(self.args)
        result = stop.verify_stop(*self.args)
        self.assertEqual(before, self.args)
        self.assertEqual(result["client_sent"], 1)
        self.assertEqual(result["remaining"], 0)
        self.assertIsNone(result["generation_completed"])
        self.assertIsNone(result["tokens_out"])
        self.assertIsNone(result["generation_ms"])

    def test_rejects_contradictory_evidence(self):
        for index, key, val in ((0, "hold", False), (0, "status", 200), (0, "latency_ms", 9.0),
                                (1, "model", True), (2, "key", "not-pilot"), (3, "returned", False),
                                (3, "monitor_ok", True), (3, "pending", None), (3, "pilot_sha256", "x")):
            args = deepcopy(self.args)
            target = args[0]["pilot"] if index == 0 else args[index]
            target[key] = val
            with self.subTest(key=key), self.assertRaises(ValueError):
                stop.verify_stop(*args)

    def test_ambiguous_send_and_changed_receipt(self):
        for events in (self.events[:-1], self.events + b"[]\n", self.events.replace(b"reserve", b"other")):
            with self.assertRaises(ValueError):
                stop.verify_stop(*self.args[:-1], events)
        self.sent["window"].pop("sent")
        with self.assertRaises(ValueError):
            stop.verify_stop(*self.args)

    def test_denominators_and_unobserved_status(self):
        tables = stop.unobserved_tables()
        self.assertEqual(len({s["key"] for s in tables["assignments"]}), 96)
        self.assertTrue(all(r["result"] == stop.NA and not r["reserved"] for r in tables["assignments"]))
        self.assertEqual([g["planned"] for g in tables["groups"]], [36, 36, 12, 12])
        self.assertEqual(Counter(r["unit"] for r in tables["comparisons"]),
                         dict(intent=36, calculation=12, both_intents=18, omit_family=6))
        self.assertTrue(all(r["contrast"] == stop.NA for r in tables["comparisons"]))

    def test_checked_tables_bind_the_control_count(self):
        with patch.object(stop, "audit", return_value={"main_received": 0}):
            report, tables = stop.checked_tables(None)
        self.assertEqual(report["hand_control_states"], len(tables["hand_controls"]))
        self.assertEqual(len(stop.csv_bytes(tables["assignments"]).splitlines()), 97)

    def test_controls_are_separate(self):
        with patch("socket.socket", side_effect=AssertionError), patch("subprocess.Popen", side_effect=AssertionError):
            rows = stop.control_rows()
        self.assertEqual(len(rows), 20)
        self.assertEqual({r["alignment"] for r in rows}, {"min", "center", "max"})
        self.assertTrue(all(r["source"] == "hand_control" and r["delta"] == 0 for r in rows))
