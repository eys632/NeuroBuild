"""Pure, synthetic tests. No private recordings or device access."""

import json
from pathlib import Path
import unittest

if __package__:
    from . import incident as audit
else:
    import incident as audit


def fake_rows():
    return [
        dict(start_ns=i, device_start_ns=i + 2, device_ns=i + 4, at_ns=i + 6)
        for i in (0, 300_000_000, 600_000_000)
    ]


def fixture():
    rows = fake_rows()
    cards = {k: dict(mib=5, util=0, compute={}, graphics=[]) for k in ("assigned", "other")}
    for n, r in enumerate(rows):
        r.update(devices=cards, wall_ns=n + 2, key=None, runner=None, owners=[], loaded=False, ps=[])
    missing = "[Errno 2] No such file or directory: '/proc/123'"
    docs = {
        "before": dict(wall_ns=1, gpu={"uuid": "assigned"}, devices=cards),
        "monitor-failure": dict(wall_ns=5, error=missing),
        "released": dict(
            monitor_ok=False,
            pending=None,
            returned=True,
            pilot_sha256=None,
            wall_ns=6,
            devices=cards,
            samples=len(rows),
        ),
        "begin": dict(baseline={}),
        "end": dict(
            before={},
            after=dict(devices=cards),
            returned=True,
            monitor_status="failed",
            monitor_ok=False,
            devices_returned=True,
            end_kst="synthetic",
        ),
        "interrupted": dict(reason="device monitor failed"),
        "final": dict(pilot_limit=1, natural=72, diagnostic=24),
    }
    return {
        **{k + ".json": json.dumps(v).encode() for k, v in docs.items()},
        "monitor.jsonl": b"\n".join(json.dumps(x).encode() for x in rows),
        "serve.log": b'discovering available GPUs context canceled msg="inference compute" id=cpu',
        "start-01.log": (
            "in _monitor in _snapshot in _child in _process in __enter__ "
            "owners.append(self._child(pid)) FileNotFoundError: " + missing
        ).encode(),
    }


class Incident(unittest.TestCase):
    def test_scope(self):
        with self.assertRaises(ValueError):
            audit.load(Path("not-a-recording"))

    def test_intervals(self):
        result = audit.timing(fake_rows())
        self.assertEqual(result["gaps_ms"], [300, 300])
        self.assertEqual(result["target_ms"], 200)

    def test_clock_reversal_and_gap(self):
        for key in ("start_ns", "device_start_ns", "device_ns", "at_ns"):
            rows = fake_rows()
            rows[1][key] = -1
            with self.assertRaises(ValueError):
                audit.timing(rows)
        rows = fake_rows()
        rows[2] = {k: v + audit.NS for k, v in rows[2].items()}
        with self.assertRaises(ValueError):
            audit.timing(rows)

    def test_no_admission_with_ledger_or_request(self):
        p, s, w = audit.PHASE_FILES, audit.SERVICE_FILES, audit.WINDOW_FILES
        audit.check_layout(p, s, w)
        for sets in (
            (p | {"journal"}, s, w),
            (p | {"anchor"}, s, w),
            (p, s | {"pilot-before.json"}, w),
            (p, s, w - {"end.json"}),
        ):
            with self.assertRaises(ValueError):
                audit.check_layout(*sets)

    def test_hypothesis_does_not_authorize(self):
        result = audit.check_evidence(fixture())
        self.assertEqual(result["remaining"], dict(pilot_limit=1, natural=72, diagnostic=24))
        self.assertTrue(result["returned"])
        self.assertFalse(result["resume_ready"])
        self.assertFalse(result["monitor_ok"])
        self.assertEqual(result["owner"], "unknown")

    def test_other_evidence_blocks_conclusion(self):
        for file, extra in (("serve.log", b"POST /api/chat"), ("start-01.log", b"[pilot]")):
            data = fixture()
            data[file] += extra
            with self.assertRaises(ValueError):
                audit.check_evidence(data)
        for file, field, value in (
            ("released.json", "pending", "pilot"),
            ("end.json", "returned", False),
            ("interrupted.json", "reason", "device sample gap"),
        ):
            data = fixture()
            event = json.loads(data[file])
            event[field] = value
            data[file] = json.dumps(event).encode()
            with self.assertRaises(ValueError):
                audit.check_evidence(data)


if __name__ == "__main__":
    unittest.main()
