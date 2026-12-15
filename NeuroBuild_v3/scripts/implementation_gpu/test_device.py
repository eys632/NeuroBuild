"""Pure tests for the new shared-host path, using synthetic process and GPU snapshots."""

from pathlib import Path
import time
import tempfile
import unittest
from unittest.mock import Mock, patch

import device
import local
import jobs


def card(index, pids=(), mib=10):
    return dict(index=index, compute={p: 12 for p in pids}, mib=mib, util=42, graphics=[101])


class Safety(unittest.TestCase):
    def test_peer_may_change(self):
        device.inspect_snapshot({"mine": card(2, [8]), "peer": card(0, [18], 22001)}, "mine", 2, {8})

    def test_assignment_and_overlap(self):
        for expected, here, there in [
            ("identity_lost", card(0), card(2)),
            ("foreign_compute", card(2, [8, 21]), card(0)),
            ("cross_device", card(2, [8]), card(0, [8, 9])),
        ]:
            with self.assertRaisesRegex(device.Stop, expected):
                device.inspect_snapshot({"mine": here, "peer": there}, "mine", 2, {8})

    def test_port(self):
        self.assertIsNone(local.parse_listener(""))
        for text in ("LISTEN 0 1 *:123 *:*", "LISTEN 0 1 127.0.0.1:11506 *:*"):
            with self.assertRaises(device.Stop):
                local.parse_listener(text)

    def test_pid_reused(self):
        info = dict(pid=52, parent=23, ticks=88, exe="x")
        with (
            patch.object(device, "proc", return_value=dict(info, ticks=90)),
            patch.object(device.signal, "pidfd_send_signal") as send,
        ):
            with self.assertRaises(device.Stop):
                device.terminate_child(info, 8)
            send.assert_not_called()

    def test_retirement_only_after_kernel_exit(self):
        with patch.object(device, "exited", return_value=False):
            self.assertFalse(device.retired(52, dict(ticks=88), 5))
        for ticks, state, ok in [(88, "Z", True), (89, "Z", False), (88, "S", False)]:
            stat = "52 (x) " + " ".join([state] + ["0"] * 18 + [str(ticks)])
            with (
                patch.object(device, "exited", return_value=True),
                patch.object(Path, "read_text", return_value=stat),
            ):
                self.assertEqual(device.retired(52, dict(ticks=88), 5), ok)

    def test_retiring_needs_previously_pinned_child_and_closed_gate(self):
        inv = Mock()
        inv.read.return_value = {"mine": card(0)}
        with tempfile.TemporaryDirectory(dir=local.BASE / "tmp") as d:
            watcher = device.Watch(inv, "mine", Path(d))
            self.addCleanup(watcher.finish)
            inv.read.return_value = {"mine": card(0, [23])}
            watcher.phase = "loading"
            watcher.known[23] = dict(pid=23, ticks=5)
            watcher.recent[23] = time.monotonic_ns()
            with (
                patch.object(device, "retired", return_value=True),
                patch.object(device, "exited", return_value=True),
            ):
                with self.assertRaisesRegex(device.Stop, "foreign_compute"):
                    watcher.sample()
                watcher.error = None
                with patch.dict(watcher.pins, {23: 901}):
                    row = watcher.sample()
                    self.assertTrue(row["retiring"])
                    with (
                        patch.object(watcher, "health"),
                        self.assertRaisesRegex(device.Stop, "unexplained"),
                    ):
                        watcher.admit()
                    watcher.phase = "active"
                    with self.assertRaisesRegex(device.Stop, "foreign_compute"):
                        watcher.sample()

    def test_deadline_reserve(self):
        with patch.object(jobs.time, "time_ns", return_value=10 * jobs.NS):
            self.assertFalse(jobs.request_fits(29 * jobs.NS, 0))
            self.assertTrue(jobs.request_fits(30 * jobs.NS, 4 * jobs.NS))
            self.assertFalse(jobs.request_fits(30 * jobs.NS, 18 * jobs.NS))

    def test_memory_without_utilization_is_not_compute(self):
        cards = card(0, [11])
        cards["util"] = 0
        rows = [dict(devices={"mine": cards}, start_ns=5, mono_ns=7, owners=[{"pid": 11}])]
        window = dict(start_mono_ns=3, end_mono_ns=8)
        self.assertEqual(jobs.supported(rows, "mine", 11, [window]), ([], 0))

    def test_model_pins_and_context(self):
        item = dict(
            name=local.MODEL,
            digest=local.PIN,
            context_length=16384,
            size_vram=8,
            details={"quantization_level": "Q4_K_M"},
        )
        jobs.verify_model(item)
        for updates in (dict(digest="other"), dict(context_length=8192), dict(size_vram=0)):
            with self.assertRaises(device.Stop):
                jobs.verify_model(dict(item, **updates))

    def test_shutdown_state(self):
        self.assertTrue(device.returned(card(0), card(0), []))
        self.assertFalse(device.returned(card(0, [52]), card(0), []))
        self.assertFalse(device.returned(card(0), card(0), [52]))
        self.assertFalse(device.returned(card(0, mib=12), card(0), []))

    def test_cuda_only(self):
        good = 'msg="inference compute" library=CUDA filter_id=dev default context using device CUDA0 offloaded 65/65 layers to GPU'
        jobs.backend(good, "dev", True)
        for bad in (
            good.replace("65/65", "51/65"),
            good.replace("CUDA", "Vulkan"),
            good + "\n" + good,
            good.replace("dev ", "other "),
        ):
            with self.assertRaises(device.Stop):
                jobs.backend(bad, "dev", True)

    def test_partial_sample_or_wait_excluded(self):
        rows = [dict(devices={"a": card(0, [11])}, start_ns=10, mono_ns=12, owners=[{"pid": 11}])]
        windows = [dict(start_mono_ns=t, end_mono_ns=t + 5) for t in (2, 8, 11, 13)]
        self.assertEqual(jobs.supported(rows, "a", 11, windows), ([windows[1]], 1))
        self.assertEqual(jobs.supported(rows, "a", 22, windows), ([], 0))

    def test_exclusive_then_released_on_error(self):
        with tempfile.TemporaryDirectory(dir=local.BASE / "tmp") as d, patch.object(local, "BASE", Path(d)):
            with self.assertRaisesRegex(ValueError, "abort"):
                with local.gpu_lock():
                    with self.assertRaisesRegex(device.Stop, "gpu_busy"):
                        with local.gpu_lock():
                            self.fail()
                    raise ValueError("abort")
            with local.gpu_lock():
                pass


if __name__ == "__main__":
    unittest.main()
