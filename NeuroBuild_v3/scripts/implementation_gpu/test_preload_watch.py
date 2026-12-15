"""Deterministic TraceWatch checks. No real processes, devices, models or threads."""
from contextlib import ExitStack
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import device
import local
from preload_check import TraceWatch


class PreloadWatch(unittest.TestCase):
    def setUp(self):
        stack = ExitStack()
        self.addCleanup(stack.close)
        scratch = local.safe(local.BASE / "tmp", folder=True, private=True)
        self.out = Path(stack.enter_context(TemporaryDirectory(dir=scratch)))
        self.mine, self.peer = {}, {}
        self.live = {11: dict(pid=11, parent=10, exe="service", ticks=20)}
        self.ended, self.listed, self.closed = set(), set(), []
        fake_os = SimpleNamespace(getpid=lambda: 10, pidfd_open=self.fd, close=self.closed.append)
        stack.enter_context(patch.object(device, "os", fake_os))
        stack.enter_context(patch.object(device, "proc", self._proc))
        stack.enter_context(patch.object(device, "exited", self.ended.__contains__))
        stack.enter_context(patch.object(device, "retired", self._retired))
        stack.enter_context(patch.object(device.Watch, "family", self._verified))
        stack.enter_context(patch.object(TraceWatch, "listed", self.listed.copy))
        watch = self.watch = TraceWatch(SimpleNamespace(read=self._read), "mine", self.out)
        stack.callback(watch.file.close)
        stack.callback(watch.trace.close)
        for thread in (watch.worker, watch.tracker):
            stack.enter_context(patch.object(thread, "is_alive", lambda: not watch.done.is_set()))
        watch.attach(SimpleNamespace(pid=11), {"service", "runner"})
        watch.sample()

    @staticmethod
    def fd(pid):
        return 10000 + pid

    def _proc(self, pid):
        return self.live.get(pid, dict(pid=10, parent=1, exe="supervisor", ticks=10))

    def _retired(self, pid, info, fd):
        return fd == self.fd(pid) and fd in self.ended and pid not in self.live

    def _verified(self):
        return {p: r for p, r in self.watch.known.items() if self.live.get(p) == r}

    def _read(self, uid):
        self.assertEqual(uid, "mine")
        return dict(mine=dict(index=2, util=40, mib=10 + sum(self.mine.values()),
                              compute=self.mine.copy(), graphics=[20]),
                    peer=dict(index=0, mib=10 + sum(self.peer.values()), compute=self.peer.copy()))

    def _child(self):
        self.listed.add(12)
        self.live[12] = self.watch.known[12] = dict(pid=12, parent=11, exe="runner", ticks=30)
        self.watch.pins[12] = self.fd(12)
        self.watch.sample()

    def _exit(self, pid):
        del self.live[pid]
        self.listed.discard(pid)
        self.ended.add(self.fd(pid))

    def _events(self, event):
        lines = (self.out / "timeline.jsonl").read_text().splitlines()
        return [row for row in map(json.loads, lines) if row["event"] == event]

    def test_unidentified_twelve_mib_remains_failed_after_clearance(self):
        self.mine[77] = 12
        with self.assertRaisesRegex(device.Stop, "foreign_compute"):
            self.watch.sample()
        row = json.loads((self.out / "observations.jsonl").read_text().splitlines()[-1])
        self.assertEqual(row["devices"]["mine"]["compute"], {"77": 12})
        self.assertFalse(row["missing"][0]["previously_owned"])
        self.mine.clear()
        self.watch.sample()
        with self.assertRaisesRegex(device.Stop, "foreign_compute"):
            self.watch.gate()
        self.assertEqual(self._events("sample_failure")[0]["reason"], "foreign_compute")
        self.assertFalse(self._events("gate"))

    def test_other_load_allowed_but_own_child_on_peer_blocks(self):
        self.peer[88] = 12000
        self.watch.gate()
        self._child()
        self.peer[12] = 12
        with self.assertRaisesRegex(device.Stop, "cross_device"):
            self.watch.sample()
        self.assertEqual(self.watch.error, "cross_device")
        self.assertEqual([e["stage"] for e in self._events("gate")], ["preload"])

    def test_pidfd_exit_with_reused_number_is_not_retirement(self):
        self._child()
        self.ended.add(self.fd(12))
        self.live[12] = dict(self.live[12], ticks=31)
        with self.assertRaisesRegex(device.Stop, "pid_reused"):
            self.watch.sample()
        self.assertNotIn(12, self.watch.dead)
        self.assertFalse(self._events("exit_confirmed"))

    def test_listed_but_unpinned_child_denied(self):
        self.listed.add(77)
        with self.assertRaisesRegex(device.Stop, "unbound_child"):
            self.watch.gate()
        self.assertEqual(self._events("unbound")[0]["pids"], [77])
        self.assertNotIn(77, self.watch.bound)
        self.assertFalse(self._events("gate"))

    def test_live_child_and_retiring_allocation_each_block_preload(self):
        self._child()
        with self.assertRaisesRegex(device.Stop, "uncleared_children"):
            self.watch.gate()
        self._exit(12)
        self.mine[12] = 12
        with self.assertRaisesRegex(device.Stop, "uncleared_children"):
            self.watch.gate()
        self.assertIn(12, self.watch.draining)
        self.assertFalse(self._events("gate"))
        self.mine.clear()
        self.watch.gate()
        self.assertFalse(self.watch.draining)
        self.assertEqual(self.watch.stage, "preload")

    def test_verified_runner_and_final_exit_evidence(self):
        self.watch.gate()
        self._child()
        self.mine[12] = 4096
        self.watch.gate(runner=12)
        self.assertEqual([e["runner"] for e in self._events("gate")], [None, 12])
        self.mine.clear()
        self._exit(12)
        self._exit(11)
        self.watch.sample()
        self.watch.finish()
        self.assertCountEqual(self.closed, [self.fd(11), self.fd(12)])
        summary, = self._events("closed")
        self.assertEqual((summary["pinned"], summary["exited"]), (2, 2))


if __name__ == "__main__":
    unittest.main()
