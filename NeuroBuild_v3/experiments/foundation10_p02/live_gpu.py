"""One p02 service, owned by the authorized collector under its GPU lock.

No calls on import. The frozen dispatcher owns reservations and response bytes.
Only its transport callback can send a POST, including the empty preload.
"""
from __future__ import annotations

import ctypes as c
import json
import os
from pathlib import Path
import re
import socket
import time

import p02_paths
import device
import dispatch10
from packets import LOAD, PILOT, setup, load_ok
import guard10
import jobs
import local as loc
from guard10 import NS, encode, require, sha
from preload_check import TraceWatch


class _BeforeLoad(Exception):
    """Hand off from jobs.Run's discovery to the study journal before any POST."""


def _resident(models, card, runner, owners, initial_mib):
    require(len(models) == 1, "missing or multiple residents")
    jobs.verify_model(models[0])
    require(runner in owners and list(card["compute"]) == [runner["pid"]]
            and card["compute"][runner["pid"]] > 0 and card["mib"] > initial_mib,
            "inference process disappeared or changed")


class _ExclusiveInventory:
    """Supplement the ordinary NVML inventory for the frozen exclusive checks."""

    def __init__(self, source, out):
        self.source = source
        self.file = (out / "nvml.jsonl").open("xb", buffering=0)

    def read(self, own):
        devices = self.source.read(own)
        for uid, card in devices.items():
            if uid != own:
                handle, util = c.c_void_p(), device.Util()
                self.source.call("nvmlDeviceGetHandleByUUID", uid.encode("ascii"), c.byref(handle))
                self.source.call("nvmlDeviceGetUtilizationRates", handle, c.byref(util))
                card.update(graphics=sorted(self.source.pids(handle, "Graphics")), util=int(util.gpu))
        # Preserve the inventory even if a process exits before the second family scan.
        line = encode(dict(mono_ns=time.monotonic_ns(), devices=devices)) + b"\n"
        require(self.file.write(line) == len(line), "short inventory write")
        return devices

    def close(self):
        try:
            self.file.close()
        finally:
            self.source.close()


class _StudyWatch(TraceWatch):
    """One continuous inventory. Include /ps before NVML throughout generation."""

    def __init__(self, service, inv, uid, out):
        super().__init__(inv, uid, out)
        self.service = service
        self.monitor = (out / "monitor.jsonl").open("xb", buffering=0)
        self.observed = []

    def start(self):
        guard10.check_devices(self.initial, self.uid)
        super().start()

    def sample(self):
        with self.guard:
            try:
                start = time.monotonic_ns()
                live = self.service
                runner = live.runner if self.phase != "release" else None
                ps = live._http("ps")["models"] if runner else []
                row = super().sample()
                inventory = row["devices"]
                guard10.check_devices(inventory, self.uid, self.initial)
                gpu = inventory[self.uid]
                if runner:
                    _resident(ps, gpu, runner, row["owners"], self.initial[self.uid]["mib"])
                sample = dict(row, start_ns=start, device_start_ns=self.inv.start, device_ns=self.inv.end,
                              at_ns=time.monotonic_ns(), wall_ns=time.time_ns(), loaded=bool(ps), ps=ps,
                              ps_checked=runner is not None, runner=runner, util=gpu["util"], key=live.pending)
                line = encode(sample) + b"\n"
                require(self.monitor.write(line) == len(line), "short study observation")
                guard10.verify_gap(self.observed[-1] if self.observed else None, sample)
                self.observed.append(sample)
                return sample
            except BaseException as exc:
                self.error = self.error or str(exc) or type(exc).__name__
                self.service.cancel_post()
                raise

    def _watch(self):
        # Keep TraceWatch's faster sampling through discovery and loading. In the
        # study phase schedule from the start, not the end, of each 200ms period.
        delay = .08
        while not self.done.wait(delay):
            started = time.monotonic_ns()
            try:
                if self.phase != "release":
                    self.service._authorized()
                if self.error:
                    self.service.cancel_post()
                self.sample()
            except Exception as exc:
                self.error = self.error or str(exc) or type(exc).__name__
                self.service.cancel_post()
            delay = (max(0, (started + guard10.INTERVAL - time.monotonic_ns()) / NS)
                     if self.phase == "active" else .08)

    def finish(self):
        try:
            # Run.finish skips its final device sample when monitoring failed.
            # Recheck the pinned processes even then, retaining the original error.
            try:
                with self.guard:
                    self.family()
            finally:
                super().finish()
        finally:
            self.monitor.close()


class Live(jobs.Run):
    """Use the proven discovery, process tracker, CUDA evidence and shutdown.

    The service folder is exclusive to this attempt. No synthetic question or
    ordinary inference transport is available in the study adapter.
    """
    old = loc
    _http = guard10.Live._http
    _authorized = guard10.Live._authorized

    def __init__(self, root, allowed, packets):
        require(root == p02_paths.P02 / "phase2" and callable(allowed), "wrong p02 session")
        require(list(packets) == [LOAD, PILOT, *guard10.SLOTS], "wrong study order")
        require(all(packets[k] == v for k, v in setup().items()), "changed setup")
        require(len(set(packets.values())) == len(packets)
                and all(guard10.request_ok(k, packets[k]) for k in guard10.SLOTS), "study packet")
        self.packets = dict(packets)
        self.allowed, self.out = allowed, root / "service"
        self.pending = self.window = self.response = self.active = self.runner = None
        self.sent, self.proofs = set(), {}
        self.posts = 0
        # jobs.Run normally allocates an independent runs/ directory and a
        # per-job timer. p02 uses the sealed service path and exclusive deadline.
        self.kind, self.action, self.cleanup = "inference", "study10-p02", None
        self.inv = self.watch = self.proc = self.pidfd = self.owner = None
        self.details, self.res = {}, dict(pid=None, returned=False, monitor_ok=False)
        self.open = False

    def watch_class(self, inv, uid, out):
        self.inv = _ExclusiveInventory(inv, out)
        return _StudyWatch(self, self.inv, uid, out)

    def health(self):
        self._authorized()
        self.watch.health()

    _health = health

    def _identity(self):
        self.identity()
        proc = Path("/proc", str(self.owner["pid"]))
        require((proc / "cmdline").read_bytes().split(b"\0")[:2] ==
                [os.fsencode(self.owner["exe"]), b"serve"] and
                (proc / "fd/2").resolve(strict=True) == self.out / "child.log",
                "service command or log changed")

    def request(self, endpoint, body=None, loading=False):
        # jobs.Run.inference stops at its first proposed POST. It never sends
        # even its load packet. The journal owns both load and generation.
        if endpoint == "chat" and loading and not self.open and not self.posts:
            require(json.loads(body)["messages"] == [], "unexpected launcher request")
            raise _BeforeLoad
        require(endpoint in ("ps", "tags", "version") and body is None, "unreserved request")
        self.health()
        return self._http(endpoint)

    def cancel_post(self):
        active = self.active
        if active is not None:
            try:
                active.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass

    def __enter__(self):
        self._authorized()
        loc.safe(self.out.parent, True, True)
        self.cfg = loc.config()
        self.uid = self.cfg["gpu_uuid"]
        self.out.mkdir(mode=0o700)
        try:
            self.begin()
            try:
                self.inference()
            except _BeforeLoad:
                require(self.watch.phase == "loading" and self.posts == 0, "discovery order")
            else:
                raise RuntimeError("missing preload boundary")
            self.open = True
            return self
        except BaseException as original:
            self._cleanup(original)
            raise

    def _wait(self, deadline_ns):
        while self.watch.observed[-1]["start_ns"] < deadline_ns:
            self.health()
            time.sleep(.02)
        self.health()

    def _check(self):
        self.health()
        self._identity()
        loaded = self.runner is not None
        if not loaded:
            require(not self.request("ps")["models"], "already loaded")
        sample = self.watch.sample()
        require(sample["loaded"] == loaded and (loaded or not sample["devices"][self.uid]["compute"]),
                "unexpected residency")
        log = self.log()
        entry = jobs.backend(log, self.uid, loaded)
        require(len(re.findall(r'POST\s+"/api/chat"', log)) == self.posts, "unexpected POST")
        self.health()
        return dict(sample=sample, entry=entry, posts=self.posts)

    def guard(self, key, phase):
        require(self.open and key in self.packets, "inactive journal")
        if phase == "before":
            require(self.pending is None and key not in self.sent and
                    list(self.packets)[len(self.proofs)] == key, "unresolved or repeated request")
            self.pending = key
            self.response = self.window = None
            if key == LOAD:
                self.watch.gate()
            elif key == PILOT:
                self._wait(self.watch.observed[0]["at_ns"] + 3*NS)
            else:
                require(PILOT in self.proofs, "unconfirmed pilot")
            guard10._save(self.out / (key + "-before.json"), self._check())
        else:
            require(phase == "after" and self.pending == key and self.response is not None,
                    "unresolved submission")
            self._after(key)
            self.pending = None
        return True

    def transport(self, key, raw):
        require(self.open and self.pending == key and key not in self.sent and
                raw == self.packets[key], "unreserved or changed request")
        self.sent.add(key)
        self.window = {}
        self.response = self._http("chat", raw)
        # Persist unmodified response and receipt in the caller before _after.
        return self.response

    def _after(self, key):
        raw = self.response
        if key == LOAD:
            require(load_ok(raw), "invalid load response")
            self.confirm()
            with self.watch.guard:
                self.watch.gate(self.res["pid"])
                self.runner = self.details["runner"]
                self.watch.phase = "active"
            guard10._save(self.out / "resident.json", self.details)
        elif key == PILOT:
            self._wait(self.window["end"] + 5*NS)
        record = dict(uid=self.uid, request_sha256=sha(self.packets[key]), response_sha256=sha(raw),
                      clock=self.window, **self._check())
        if key == PILOT:
            reply = dispatch10._normalize(raw)
            require(reply["stage"] == "ok" and reply["text"].strip() and reply.get("tokens_out", 0) > 0,
                    "incomplete pilot")
            clock = self.window
            record["proof"] = guard10.evidence(self.watch.observed[:], clock["start"], clock["sent"],
                                              clock["headers"], clock["end"], self.runner)
        self.proofs[key] = guard10._save(self.out / (key + "-after.json"), record)
        self.health()

    def proof(self, key):
        fingerprint = self.proofs[key]
        require(sha(guard10._read(self.out / (key + "-after.json"))) == fingerprint,
                "changed service proof")
        return fingerprint

    def close(self):
        self.open = False
        if self.watch:
            with self.watch.guard:
                self.watch.phase = self.watch.stage = "release"
        try:
            self.finish()
        finally:
            if self.inv:
                self.inv.close()
            devices = self.details.get("final", {})
            returned = bool(self.watch and self.res["returned"] and guard10.returned_to_baseline(
                devices, self.watch.initial, self.details.get("listener"), self.details.get("remaining")))
            release = dict(returned=returned, monitor_ok=self.res["monitor_ok"] and
                           not self.details.get("shutdown_error"), pending=self.pending,
                           posts=self.posts, samples=self.details.get("samples", 0),
                           pilot_sha256=self.proofs.get(PILOT), devices=devices,
                           pids=sorted(self.watch.known) if self.watch else [],
                           monitor_error=self.watch.error if self.watch else None,
                           wall_ns=time.time_ns(), clock=self.window)
            guard10._save(self.out / "released.json", release)
        require(release["returned"] and release["monitor_ok"], "incomplete GPU return or monitoring")

    def _cleanup(self, original):
        try:
            self.close()
        except BaseException as cleanup:
            if original is not None:
                raise original from cleanup
            raise

    def __exit__(self, typ, value, tb):
        self._cleanup(value)
        if typ is None:
            require(self.pending is None and len(self.proofs) == len(self.packets),
                    "incomplete collection")
