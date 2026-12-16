"""Run the real study adapter against a synthetic host and in-memory HTTP fixture."""
from contextlib import ExitStack, nullcontext
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

import live_gpu as lg
import packets
import collection_p02 as ledger

device, loc, guard = lg.device, lg.loc, lg.guard10


class Adapter(unittest.TestCase):
    def setUp(self):
        stack = ExitStack()
        self.addCleanup(stack.close)
        base = Path(stack.enter_context(TemporaryDirectory(dir=loc.BASE / "tmp")))
        self.root = base / "phase2"
        self.root.mkdir(mode=0o700)
        self.plan = dict([*packets.setup().items(), *ledger.st.plans()[1]])
        self.posted = []
        self.now, self.port, self.loaded, self.pilot_util = 0, None, False, 46
        self.children, self.dead, self.compute = {}, set(), {}
        self.runner = dict(pid=23, parent=21, ticks=3, exe="fake/lib/ollama/llama-server")
        self.service = dict(pid=21, parent=os.getpid(), ticks=1, exe="fake/ollama")
        self.tag = dict(name=loc.MODEL, digest=loc.PIN, size=5,
                        details=dict(quantization_level="Q4_K_M"), size_vram=4, context_length=16384)

        def replace(target, attr, value):
            stack.enter_context(patch.object(target, attr, value))

        # No real service, model, device, network, signal, timers or process lookups.
        replace(lg.p02_paths, "P02", base)
        replace(loc, "config", lambda: dict(gpu_uuid="assigned", peer_uuid="peer",
                                           tools=Path("fake"), version="test"))
        replace(loc, "cuda_only", lambda _: (Path(self.service["exe"]), Path(self.runner["exe"])))
        replace(loc, "verified_store", lambda _: dict(total_bytes=5))
        replace(loc, "environment", lambda *_: {})
        replace(loc, "listener", lambda: self.port)
        replace(lg.jobs.subprocess, "Popen", self.spawn)
        replace(lg.jobs, "halt", self.halt)
        replace(lg.Live, "_identity", lambda _: None)
        replace(guard.http.client, "HTTPConnection", self.client)
        replace(guard.threading, "Timer", Mock())
        replace(guard.threading, "Thread", self.thread)
        replace(lg.time, "monotonic_ns", self.tick)
        replace(lg.time, "sleep", self.observe)
        replace(device, "Inventory", lambda: SimpleNamespace(read=self.inventory, close=lambda: None,
                                                             call=lambda *_: None, pids=lambda *_: {}))
        replace(device, "proc", lambda pid: self.children.get(pid, dict(pid=pid)))
        replace(device, "same_owner", lambda p: self.children.get(p["pid"]) == p)
        replace(device.os, "pidfd_open", lambda pid: os.open(base, os.O_RDONLY))
        replace(device, "exited", lambda fd: fd in self.dead)
        replace(device, "retired", lambda pid, info, fd: pid not in self.children and fd in self.dead)
        replace(device.Watch, "family", lambda _: dict(self.children))
        replace(lg.TraceWatch, "listed", lambda _: set(self.children))
        self.live = lg.Live(self.root, lambda: True, self.plan)

    def tick(self):
        self.now += 10**6
        return self.now

    def observe(self, seconds):
        self.now += int(seconds * lg.NS)
        self.live.watch.sample()

    def thread(self, **kwargs):
        return SimpleNamespace(ident=1, is_alive=lambda: not self.live.watch.done.is_set(),
                               start=lambda: None, join=lambda _: None)

    def inventory(self, uid):
        return dict(assigned=dict(index=0, compute=dict(self.compute), graphics=[], util=self.pilot_util,
                                  mib=8 + sum(self.compute.values())),
                    peer=dict(index=1, compute={}, mib=12))

    def spawn(self, args, **kwargs):
        self.children[21] = self.service
        self.port = 21
        kwargs["stdout"].write(b'msg="inference compute" library=CUDA filter_id=assigned default context\n')
        kwargs["stdout"].flush()
        return SimpleNamespace(pid=21, poll=lambda: None if self.port else 0)

    def halt(self, *args):
        self.dead.update(self.live.watch.pins.values())
        self.children.clear()
        self.compute.clear()
        self.port = None

    def child(self, record):
        pid = record["pid"]
        self.children[pid] = self.live.watch.known[pid] = record
        self.live.watch.pins[pid] = os.pidfd_open(pid)
        self.compute[pid] = 12
        self.observe(.08)

    def chat(self, raw):
        self.posted.append(raw)
        with (self.live.out / "child.log").open("ab") as log:
            log.write(b'POST "/api/chat"\n')
            if raw == self.plan[lg.LOAD]:
                self.child(dict(self.runner, pid=22, ticks=2))
                self.children.pop(22)
                self.dead.add(self.live.watch.pins[22])
                self.observe(.08)
                self.assertIn(22, self.live.watch.draining)
                self.compute.clear()
                self.observe(.08)
                self.assertFalse(self.live.watch.draining)
                self.child(self.runner)
                self.loaded = True
                log.write(b"using device CUDA0 offloaded 65/65 layers to GPU\n")
                return dict(model=loc.MODEL, done=True, done_reason="load")
        if raw == self.plan[lg.PILOT]:
            self.observe(.2)
        return dict(model=loc.MODEL, done=True, done_reason="stop", eval_count=2,
                    message=dict(role="assistant", content="mock"))

    def client(self, host, port, **opts):
        self.assertEqual((host, port), (loc.HOST, loc.PORT))
        req = {}

        def respond():
            if req["path"] == "/api/chat":
                self.assertEqual(req["method"], "POST")
                data = self.chat(req["packet"])
            else:
                self.assertEqual(req["method"], "GET")
                data = {"/api/version": dict(version="test"), "/api/tags": dict(models=[self.tag]),
                        "/api/ps": dict(models=[self.tag] if self.loaded else [])}[req["path"]]
            return nullcontext(SimpleNamespace(status=200, length=None,
                                               read=lambda _: guard.encode(data)))

        return SimpleNamespace(sock=SimpleNamespace(getpeername=lambda: (host, port), shutdown=lambda _: None),
                               connect=lambda: None, close=lambda: None, getresponse=respond,
                               request=lambda m, p, b=None, *args: req.update(method=m, path=p, packet=b))

    def send(self, key):
        self.assertTrue(self.live.guard(key, "before"))
        raw = self.live.transport(key, self.plan[key])
        self.assertTrue(self.live.guard(key, "after"))
        proof = (self.live.out / (key + "-after.json")).read_bytes()
        self.assertEqual(guard.sha(proof), self.live.proof(key))
        record = json.loads(proof)
        self.assertEqual(record["response_sha256"], guard.sha(raw))
        return record

    def test_only_reserved_non_streaming_calls_and_pilot_window(self):
        with self.live:
            self.assertFalse(self.posted)
            with self.assertRaisesRegex(RuntimeError, "unreserved"):
                self.live.request("chat", self.plan[lg.PILOT])
            with self.assertRaisesRegex(RuntimeError, "unresolved"):
                self.live.guard(lg.PILOT, "before")
            self.send(lg.LOAD)
            pilot = self.send(lg.PILOT)
            self.assertGreaterEqual(pilot["proof"]["before_ns"], 3*lg.NS)
            self.assertGreaterEqual(pilot["proof"]["after_ns"], 5*lg.NS)
            self.assertGreater(pilot["proof"]["positive"], 0)
            self.pilot_util = 0
            for key in guard.SLOTS:
                now = self.now
                self.assertNotIn("proof", self.send(key))
                self.assertLess(self.now-now, lg.NS)
        self.assertEqual(self.posted, list(self.plan.values()))
        release = json.loads((self.live.out / "released.json").read_bytes())
        self.assertTrue(release["returned"] and release["monitor_ok"])
        self.assertEqual(release["posts"], 98)

    def test_actual_dispatcher_and_simulated_live_transport(self):
        # Only a disposable mock ledger, with generated canonical input bytes.
        lab = self.root.parent / "lab"
        run = lab / "s10-20000101-p02"
        tmp = run / "phase1/tmp"
        root = tmp / "phase2"
        root.mkdir(mode=0o700, parents=True)
        plan = self.plan
        seal = guard.sha(b"mock")
        with (patch.object(ledger, "P02", run), patch.object(lg.p02_paths, "P02", tmp),
              patch.object(ledger.st, "LAB", lab), patch.object(lg.dispatch10, "ROOT", lab)):
            ledger.status(root, seal, plan, mock=True, create=True)
            self.live = lg.Live(root, lambda: True, plan)
            with self.live:
                ledger.send(root, seal, plan, self.live, mock=True, progress=lambda *_: None)
            self.assertEqual(len(ledger.read_complete(root, seal, plan, mock=True)), 96)
            self.assertEqual(self.posted, list(plan.values()))

    def test_no_inflight_gpu_evidence_blocks_main(self):
        self.pilot_util = 0
        with self.assertRaisesRegex(RuntimeError, "positive utilization"):
            with self.live:
                self.send(lg.LOAD)
                self.send(lg.PILOT)
        self.assertEqual(len(self.posted), 2)

    def test_unowned_allocation_stops_before_preload(self):
        with self.assertRaisesRegex(device.Stop, "foreign_compute"):
            with self.live:
                self.compute[90] = 12
                self.send(lg.LOAD)
        self.assertFalse(self.posted)

    def test_own_child_on_other_gpu_stops_before_generation(self):
        with self.assertRaisesRegex(device.Stop, "cross_device"):
            with self.live:
                self.send(lg.LOAD)
                other = self.inventory("assigned")
                other["peer"]["compute"] = {23: 12}
                with patch.object(self.live.inv.source, "read", return_value=other):
                    self.live.watch.sample()
        self.assertEqual(self.posted, [self.plan[lg.LOAD]])

    def test_unapproved_and_changed_preload(self):
        with self.assertRaisesRegex(RuntimeError, "changed setup"):
            lg.Live(self.root, lambda: True, dict(self.plan, **{lg.LOAD: b"{}"}))
        with self.assertRaisesRegex(RuntimeError, "authorization"):
            with lg.Live(self.root, lambda: False, self.plan):
                self.fail("entered service")
        self.assertFalse(self.live.out.exists())

    def test_runner_replaced(self):
        with self.assertRaisesRegex(RuntimeError, "changed"):
            with self.live:
                self.send(lg.LOAD)
                self.live.runner = dict(self.runner, ticks=9)
                self.live.watch.sample()
        self.assertEqual(self.posted, [self.plan[lg.LOAD]])
        release = json.loads((self.live.out / "released.json").read_bytes())
        self.assertFalse(release["monitor_ok"])
        self.assertTrue(release["returned"])

    def test_second_device_and_stale_sampling(self):
        with self.assertRaises(RuntimeError):
            guard.check_devices(dict(assigned=dict(util=0, graphics=[], mib=8, compute={}),
                                     peer=dict(util=0, graphics=[], mib=9, compute={48: 12})),
                                "assigned", dict(assigned=dict(graphics=[]), peer=dict(graphics=[], mib=9)))
        with self.assertRaisesRegex(device.Stop, "monitor_failure"):
            with self.live:
                self.observe(1.1)
        self.assertFalse(self.posted)
