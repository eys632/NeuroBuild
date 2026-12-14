"""No CAD or network calls. New 09 messages versus the public 08 contract."""
import socket
import unittest
from pathlib import Path
from unittest.mock import patch

import audit08 as audit
import compat09 as old


class PublicAudit(unittest.TestCase):
    def test_reconstruct_without_network_history_or_writes(self):
        original = Path.open
        permitted = {audit.REPORT, Path(old.disclosure8.__file__)}

        def restricted(path, mode="r", *args, **kwargs):
            self.assertIn(path, permitted)
            self.assertEqual(mode, "rb")
            return original(path, mode, *args, **kwargs)

        with patch.object(Path, "open", restricted), patch.object(
                socket.socket, "connect", side_effect=AssertionError("network")):
            report = audit.verify(audit.planned_d())
        self.assertEqual((report["blocks"], report["requests"], report["unique"]), (54, 378, 378))
        self.assertEqual(report["systems"], old.disclosure8.SYSTEM)
        self.assertEqual(report["d_reference"], report["d_matches"])
        self.assertEqual(len(report["d_matches"]), 18)
        self.assertEqual((report["sent"], report["responses_replayed"]), (0, 0))
        self.assertEqual(report["published"]["totals"]["R0G2"], {"paired": 21, "types": 8})

    def test_exact_d_payloads(self):
        bodies = {k: old.encode(v) for k, v in audit.planned_d().items()}
        self.assertEqual(len(audit.check_d(bodies)), 18)
        key = next(iter(bodies))
        # Even a change invisible to a JSON parser invalidates byte parity.
        bodies[key] += b" "
        with self.assertRaisesRegex(ValueError, "09 D"):
            audit.check_d(bodies)
        del bodies[key]
        with self.assertRaisesRegex(ValueError, "09 D keys"):
            audit.check_d(bodies)

    def test_no_legacy_launch_or_historical_freeze(self):
        for function in (old.transport._send, old.transport.call, old.transport._request,
                         old.sampling.records, old.sampling.freeze, old.disclosure8.audit_requests,
                         old.fresh_bench().job):
            self.assertIs(function, old._disabled)
        with self.assertRaisesRegex(ValueError, "confined"):
            old.interface.save(old.LAB.parent / "08/blocked", None)

    def test_refuse_drift(self):
        with patch.object(old.disclosure8, "PACKETS", "0" * 64):
            with self.assertRaisesRegex(ValueError, "PACKETS"):
                audit.verify()
        with patch.dict(old.disclosure8.SYSTEM, G2="0" * 64):
            with self.assertRaisesRegex(ValueError, "SYSTEM"):
                audit.verify()

    def test_original_calibration_without_cad(self):
        old.oracle8.check()
        self.assertEqual(set(old.oracle8.G), set(audit.GROUPS))
        self.assertIsNot(old.fresh_bench(), old.fresh_bench())


if __name__ == "__main__":
    unittest.main()
