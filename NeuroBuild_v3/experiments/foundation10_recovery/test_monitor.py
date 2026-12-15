"""Synthetic clocks, PIDs and inventory. Only disposable test evidence is written."""
import json
from tempfile import TemporaryDirectory
from pathlib import Path
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

import bootstrap
import guard10
import monitor

NS = guard10.NS
ROOT = dict(pid=11, parent=7, start_ticks=100, exe="service")
CHILD = dict(pid=23, parent=11, start_ticks=110, exe="service")
CARD = "assigned"
PEER = "second"
MODEL = dict(name=guard10.MODEL, digest=guard10.DIGEST, context_length=16384,
             size_vram=32, details=dict(quantization_level="Q4_K_M"))


def devices(own=None, peer=None):
    return {uid: dict(compute=pids or {}, mib=8 + sum((pids or {}).values()), util=3, graphics=[6])
            for uid, pids in ((CARD, own), (PEER, peer))}


class RawObservation(unittest.TestCase):
    def test_device_proof_is_durable_before_failed_identity_lookup(self):
        import stage10
        with TemporaryDirectory(dir=stage10.private_folder(stage10.LAB)) as tmp:
            live = monitor.RecoveryLive(Path(tmp), allowed=lambda: False, progress=Mock())
            live.uid, live.baseline, live.owner = CARD, devices(), ROOT
            log = live.folder / "ownership-v1.jsonl"

            def read():
                return [json.loads(line) for line in log.read_bytes().splitlines()]

            def lost():
                self.assertEqual([event["event"] for event in read()], ["device"])
                self.assertEqual(read()[0]["devices"][CARD]["compute"], {"23": 12})
                raise FileNotFoundError("synthetic disappearance")

            try:
                with patch.object(guard10, "_devices", return_value=devices({23: 12})), \
                     patch.object(live, "_scan", side_effect=lost), self.assertRaises(FileNotFoundError):
                    live._snapshot(False)
            finally:
                if live._log is not None:
                    live._log.close()
            self.assertEqual([event["event"] for event in read()], ["device", "sample_failure"])
            self.assertIsInstance(live.failure, FileNotFoundError)


class MonitorTest(unittest.TestCase):
    def setUp(self):
        self.now = 5 * NS
        self.live = monitor.RecoveryLive(Path("fixture"), allowed=lambda: True, progress=Mock())
        self.live.old = SimpleNamespace(EXE=Path("service"), TOOLS=Path("tools"))
        self.live.uid, self.live.baseline, self.live.owner = CARD, devices(), ROOT
        self.live._record = Mock()
        self.live._http = Mock(return_value={"models": []})
        self.clock = self.replace(monitor.time, "monotonic_ns", side_effect=lambda: self.now)
        self.inventory = self.replace(guard10, "_devices", return_value=devices({23: 12}))
        self.proc = self.replace(guard10, "_process", side_effect=lambda pid: {11: ROOT, 23: CHILD}[pid])
        self.children = self.replace(monitor, "_children", side_effect=lambda p: [23] if p == 11 else [])
        self.openfd = self.replace(monitor.os, "pidfd_open", return_value=88)
        self.closefd = self.replace(monitor.os, "close")
        self.exited = self.replace(monitor, "_exited", return_value=False)
        self.stat = self.replace(monitor, "_status", side_effect=FileNotFoundError)
        self.replace(guard10, "_save")
        self.replace(guard10, "_listener", return_value=None)

    def replace(self, obj, name, **kwargs):
        fixture = patch.object(obj, name, **kwargs)
        self.addCleanup(fixture.stop)
        return fixture.start()

    def pin(self):
        self.live._scan()
        self.assertEqual(self.live._pins[23].identity, CHILD)
        self.openfd.assert_called_once_with(23)
        self.now += NS // 10

    def lose(self):
        self.live._child = Mock(side_effect=FileNotFoundError)
        self.exited.return_value = True

    def events(self):
        return [call.args[0] for call in self.live._record.call_args_list]

    def test_prior_pin_exit_and_later_clearance(self):
        self.pin()
        self.lose()
        self.exited.side_effect = [False, True, True]
        row = self.live._snapshot(False)
        self.live._child.assert_called_once_with(23)
        self.assertEqual(row["retiring"], [23])
        self.assertFalse(row["loaded"])
        self.assertIsNone(row["runner"])
        self.assertEqual(self.events(), ["pinned", "device", "retiring"])
        with self.assertRaisesRegex(RuntimeError, "admission"):
            monitor.RecoveryLive._http(self.live, "chat", b"never sent")
        self.now += NS // 5
        self.inventory.return_value = devices()
        self.live._snapshot(False)
        self.assertEqual(self.events()[-2:], ["device", "cleared"])
        self.assertFalse(self.live._draining)
        self.assertIsNone(self.live.failure)
        self.inventory.return_value = devices({23: 12})
        with self.assertRaisesRegex(RuntimeError, "reappeared"):
            self.live._snapshot(False)

    def test_exit_between_complete_device_samples(self):
        self.pin()
        self.live._snapshot(False)
        self.assertEqual(self.live._probes, {23})
        self.inventory.return_value = devices()
        with self.assertRaisesRegex(RuntimeError, "admission"):
            monitor.RecoveryLive._http(self.live, "chat", b"never sent")
        self.now += NS // 5
        self.lose()
        self.live._snapshot(False)
        self.assertFalse(self.live._probes)
        self.assertEqual(self.events()[-1], "probe_exit_and_clear")

    def test_probe_cannot_become_inference_runner(self):
        self.pin()
        self.live._snapshot(False)
        self.live._http.return_value = {"models": [MODEL]}
        with self.assertRaisesRegex(RuntimeError, "probe cannot become"):
            self.live._snapshot(True)

    def test_exit_between_successful_proc_read_and_second_poll(self):
        self.pin()
        self.exited.side_effect = [False, True, True]
        row = self.live._snapshot(False)
        self.assertEqual(row["retiring"], [23])
        self.assertIn(23, self.live._draining)
        self.assertFalse(row["loaded"])

    def test_exit_requires_pidfd_and_matching_zombie_or_absence(self):
        pin = monitor.Pin(CHILD, 88, 1, 1)
        with self.assertRaisesRegex(RuntimeError, "pidfd"):
            monitor._confirm_exit(pin, 250)
        self.exited.return_value = True
        self.assertEqual(monitor._confirm_exit(pin, 0), "absent")
        self.stat.side_effect = None
        self.stat.return_value = (b"Z", 11, 110)
        self.assertEqual(monitor._confirm_exit(pin, 0), "zombie")
        for status in ((b"R", 11, 110), (b"Z", 11, 112), (b"X", 35, 110)):
            self.stat.return_value = status
            with self.assertRaisesRegex(RuntimeError, "reused"):
                monitor._confirm_exit(pin, 0)
        self.stat.side_effect = PermissionError
        with self.assertRaises(PermissionError):
            monitor._confirm_exit(pin, 0)

    def test_unverified_disappearance_preserves_original_device_record(self):
        def read(pid):
            if pid == 11:
                return ROOT
            self.assertEqual(self.events(), ["device"])
            raise FileNotFoundError
        self.proc.side_effect = read
        with self.assertRaisesRegex(RuntimeError, "unverified compute"):
            self.live._snapshot(False)
        self.assertEqual(self.events(), ["device", "child_unavailable", "sample_failure"])
        sample = self.live._record.call_args_list[0].kwargs
        self.assertEqual(sample["devices"], devices({23: 12}))
        self.assertIsNotNone(self.live.failure)
        self.openfd.assert_not_called()
        self.stat.assert_not_called()

    def test_unknown_pid_not_kernel_child(self):
        self.inventory.return_value = devices({42: 8})
        with self.assertRaisesRegex(RuntimeError, "unverified compute"):
            self.live._snapshot(False)
        self.assertNotIn(42, [c.args[0] for c in self.proc.call_args_list])

    def test_reused_pid_and_unverified_binding(self):
        self.pin()
        self.live._child = Mock(return_value=dict(CHILD, start_ticks=112))
        with self.assertRaisesRegex(RuntimeError, "identity changed"):
            self.live._snapshot(False)
        self.exited.return_value = True
        self.stat.side_effect = None
        self.stat.return_value = (b"R", 11, 110)
        self.live._child.return_value = CHILD
        with self.assertRaisesRegex(RuntimeError, "PID reused"):
            self.live._snapshot(False)

    def test_race_during_pin_releases_untrusted_fd(self):
        self.proc.side_effect = [ROOT, CHILD, dict(CHILD, parent=9)]
        with self.assertRaisesRegex(RuntimeError, "binding"):
            self.live._scan()
        self.closefd.assert_called_once_with(88)
        self.assertFalse(self.live._pins)

    def test_disappearing_runner_during_transfer_is_never_a_probe(self):
        self.pin()
        self.live.pending, self.live.open = "pilot", True
        self.live._http.return_value = {"models": [MODEL]}
        self.assertEqual(self.live._snapshot(True)["runner"], CHILD)
        self.lose()
        with self.assertRaisesRegex(RuntimeError, "active runner"):
            self.live._snapshot(True)
        self.assertNotIn("retiring", self.events())

    def test_stale_probe_or_unresolved_exit(self):
        self.pin()
        self.lose()
        self.live._snapshot(False)
        self.now += NS + 1
        self.inventory.return_value = devices()
        with self.assertRaisesRegex(RuntimeError, "unresolved"):
            self.live._snapshot(False)
        self.live._draining.clear()
        self.inventory.return_value = devices({23: 8})
        with self.assertRaisesRegex(RuntimeError, "stale"):
            self.live._snapshot(False)

    def test_cross_device_and_unrelated_occupancy_remain_exclusive(self):
        for pid in (23, 42):
            self.inventory.return_value = devices({23: 8}, {pid: 3})
            with self.assertRaisesRegex(RuntimeError, "second device"):
                self.live._snapshot(False)
        self.assertEqual(self.events(), ["device", "sample_failure"] * 2)

    def test_slow_device_or_missing_observation_blocks_admission(self):
        before = self.live._snapshot(False)
        self.now += NS + 1
        with self.assertRaisesRegex(RuntimeError, "sample gap"):
            guard10.verify_gap(before, self.live._snapshot(False))
        def slow():
            self.now += NS + 1
            return devices()
        self.inventory.side_effect = slow
        with self.assertRaisesRegex(RuntimeError, "slow device"):
            self.live._snapshot(False)
        with self.assertRaisesRegex(RuntimeError, "monitor stopped"):
            self.live._health()

    def test_failure_keeps_release_checks_and_closes_child_pins(self):
        self.pin()
        self.live._log, self.live.watch, self.live._shutdown = Mock(), Mock(), Mock()
        self.live.failure = RuntimeError("unknown process")
        self.live.pilot_sha256 = None
        self.inventory.return_value = devices()
        with patch.object(Path, "exists", return_value=False):
            with self.assertRaisesRegex(RuntimeError, "device monitor failed"):
                self.live.close()
        self.live.watch.join.assert_called_once()
        self.live._shutdown.assert_called_once()
        self.live._log.close.assert_called_once()
        self.closefd.assert_called_once_with(88)
        released = guard10._save.call_args.args[1]
        self.assertTrue(released["returned"])
        self.assertFalse(released["monitor_ok"])

    def test_observation_failure_aborts_active_socket(self):
        self.live.active = Mock()
        self.inventory.side_effect = TimeoutError("device query")
        with patch.object(Path, "open"):
            self.live._monitor()
        self.assertIsInstance(self.live.failure, TimeoutError)
        self.live.active.shutdown.assert_called_once_with(guard10.socket.SHUT_RDWR)
        self.assertEqual(self.events(), ["sample_failure"])
        self.assertEqual(guard10._save.call_args.args[0].name, "monitor-failure.json")

    def test_unchanged_pre_and_post_windows_and_inflight_only(self):
        step = NS // 5
        rows = [dict(start_ns=t, at_ns=t, device_start_ns=t, device_ns=t,
                     loaded=t >= 4*NS, runner=CHILD if t >= 4*NS else None, util=0)
                for t in range(0, 10 * NS + 1, step)]
        def check(start=3*NS, end=5*NS):
            return guard10.evidence(rows, start, 3*NS + 1, 5*NS - 1, end, CHILD)
        rows[19]["util"] = rows[26]["util"] = 25
        with self.assertRaisesRegex(RuntimeError, "simultaneous"):
            check()
        rows[21]["util"] = 25
        proof = check()
        self.assertEqual((proof["positive"], proof["target_ns"]), (1, step))
        with self.assertRaisesRegex(RuntimeError, "pre-window"):
            check(start=3*NS - 1)
        with self.assertRaisesRegex(RuntimeError, "post-window"):
            check(end=5*NS + 1)


if __name__ == "__main__":
    unittest.main()
