"""Study 10 recovery monitor. The original exclusive guard owns all transport.

Only discovery children can retire between the device and ownership queries.
A prior, live pidfd binding and subsequent device clearance are both required.
Import and construction perform no host or device probes.
"""
from dataclasses import dataclass
import os
from pathlib import Path
import select
import threading
import time

import bootstrap
import guard10
from guard10 import NS, require

VERSION = "study10-discovery-v1"
LOST = (FileNotFoundError, ProcessLookupError)


@dataclass
class Pin:
    identity: dict
    fd: int
    first_ns: int
    last_ns: int


def _exited(fd, wait_ms=0):
    listener = select.poll()
    listener.register(fd, select.POLLIN)
    events = listener.poll(wait_ms)
    if not events:
        return False
    flags = events[0][1]
    require(not flags & (select.POLLERR | select.POLLNVAL)
            and flags & (select.POLLIN | select.POLLHUP), "invalid pidfd")
    return True


def _status(pid):
    fields = (Path("/proc") / str(pid) / "stat").read_bytes().rsplit(b")", 1)[1].split()
    return fields[0], int(fields[1]), int(fields[19])


def _confirm_exit(pin, wait_ms):
    require(_exited(pin.fd, wait_ms), "exit not confirmed by pidfd")
    identity = pin.identity
    try:
        state, parent, ticks = _status(identity["pid"])
    except LOST:
        return "absent"
    require(state in (b"Z", b"X") and ticks == identity["start_ticks"]
            and parent == identity["parent"], "PID reused or still live")
    return "zombie"


def _children(pid):
    # A service thread can exit during enumeration. A missed entry grants no
    # permission: an unpinned, vanished compute PID always stops the monitor.
    children = set()
    for task in (Path("/proc") / str(pid) / "task").iterdir():
        try:
            children.update(map(int, (task / "children").read_bytes().split()))
        except LOST:
            require(not task.exists(), "incomplete service child list")
    return sorted(children)


class RecoveryLive(guard10.Live):
    def __init__(self, folder, *, allowed, progress, pilot_key="pilot", prior=None):
        super().__init__(folder, allowed=allowed, progress=progress, pilot_key=pilot_key, prior=prior)
        self._pins, self._draining, self._cleared = {}, {}, set()
        self._probes = set()
        self._lock, self._log_lock = threading.Lock(), threading.Lock()
        self._log = None

    def _record(self, event, **fields):
        with self._log_lock:
            if self._log is None:
                self._log = (self.folder / "ownership-v1.jsonl").open("xb", buffering=0)
                directory = os.open(self.folder, os.O_DIRECTORY | os.O_RDONLY | os.O_NOFOLLOW)
                try:
                    os.fsync(directory)
                finally:
                    os.close(directory)
            line = guard10.encode(dict(version=VERSION, event=event, mono_ns=time.monotonic_ns(),
                                       wall_ns=time.time_ns(), **fields)) + b"\n"
            require(self._log.write(line) == len(line), "incomplete ownership log")
            os.fsync(self._log.fileno())

    def _remember(self, pid, parent):
        # Only called for kernel-listed descendants of our verified service.
        info = guard10._process(pid)
        require(info["parent"] == parent["pid"] and info["start_ticks"] >= parent["start_ticks"]
                and info["exe"] in (str(self.old.EXE), str(self.old.TOOLS / "lib/ollama/llama-server")),
                "unexpected service child")
        if pid in self._pins:
            pin = self._pins[pid]
            require(pin.identity == info, "child identity changed or PID reused")
            if _exited(pin.fd):
                # The probe may exit after _process returned. Keep its original
                # pin; this scan alone cannot clear a device allocation.
                require(not self.open, "active service child exited")
                self._record("scan_exit", identity=info, status=_confirm_exit(pin, 0))
                return None
            pin.last_ns = time.monotonic_ns()
        else:
            fd = os.pidfd_open(pid)
            try:
                require(guard10._process(pid) == info and guard10._process(parent["pid"]) == parent
                        and not _exited(fd), "unverified pidfd binding")
                now = time.monotonic_ns()
                self._record("pinned", identity=info, parent=parent, pinned_ns=now)
                self._pins[pid] = Pin(info, fd, now, now)
            except BaseException:
                os.close(fd)
                raise
        return info

    def _scan(self):
        require(guard10._process(self.owner["pid"]) == self.owner, "service identity lost")
        queue = [(self.owner, 0)]
        while queue:
            parent, depth = queue.pop()
            try:
                children = _children(parent["pid"])
            except LOST:
                if parent == self.owner:
                    raise
                self._record("child_list_lost", parent=parent)
                continue
            for pid in children:
                require(depth < 6, "unexpected descendant depth")
                try:
                    child = self._remember(pid, parent)
                except LOST:
                    # No new pin. This cannot authorize any GPU sample.
                    self._record("child_unavailable", pid=pid, parent=parent)
                else:
                    if child is not None:
                        queue.append((child, depth + 1))

    def _launch(self):
        # The GPU query itself may span a short-lived discovery helper's entire
        # lifetime. Pin children independently while the frozen launcher starts.
        done = threading.Event()

        def discover():
            try:
                while not done.wait(.04) and not self.open and not self.stop.is_set():
                    if self.signal_fd is not None:
                        with self._lock:
                            self._scan()
            except BaseException as exc:
                self.failure = exc
                self._record("discovery_failure", error=type(exc).__name__, reason=str(exc))

        watcher = threading.Thread(target=discover, name="discovery-pins", daemon=True)
        watcher.start()
        try:
            super()._launch()
        finally:
            done.set()
            watcher.join()
        self._health()
        require(not self._draining and not self._probes, "discovery clearance missing")

    def _resolve(self, pid, device_ns, discovery):
        if pid not in self._pins:
            self._scan()
        require(pid in self._pins, "unverified compute PID")
        require(pid not in self._cleared, "cleared PID reappeared")
        if discovery:
            self._probes.add(pid)
        require(discovery or pid not in self._probes, "probe cannot become a runner")
        pin = self._pins[pid]
        if not _exited(pin.fd):
            try:
                child = self._child(pid)
            except LOST:
                # An unavailable /proc entry is never itself proof of exit.
                child = None
            if child is not None:
                require(pin.identity == child, "child identity changed or PID reused")
                if not _exited(pin.fd):
                    pin.last_ns = time.monotonic_ns()
                    return child, False

        require(discovery and pin.first_ns <= device_ns, "unverified exit or active runner lost")
        status = _confirm_exit(pin, 250)
        now = time.monotonic_ns()
        require(0 <= now - pin.last_ns <= NS, "stale child identity")
        self._draining.setdefault(pid, now)
        self._record("retiring", identity=pin.identity, status=status, device_ns=device_ns,
                     pinned_ns=pin.first_ns, last_seen_ns=pin.last_ns, exit_confirmed_ns=now)
        return pin.identity, True

    def _clear(self, compute, device_start):
        for pid, exited in list(self._draining.items()):
            pin = self._pins[pid]
            require(time.monotonic_ns() - exited <= NS, "unresolved discovery exit")
            if pid not in compute and device_start >= exited:
                status = _confirm_exit(pin, 0)
                self._record("cleared", identity=pin.identity, status=status,
                             exit_confirmed_ns=exited, device_start_ns=device_start)
                self._cleared.add(pid)
                self._probes.discard(pid)
                del self._draining[pid]
        # A helper can also vanish *between* two complete inventories. Keep
        # its identity separate from a later inference child in either case.
        for pid in sorted(self._probes - self._draining.keys() - compute.keys()):
            pin = self._pins[pid]
            if _exited(pin.fd):
                status = _confirm_exit(pin, 0)
                self._record("probe_exit_and_clear", identity=pin.identity, status=status,
                             device_start_ns=device_start)
                self._cleared.add(pid)
                self._probes.remove(pid)

    def _snapshot(self, api):
        start = time.monotonic_ns()
        try:
            return self._observe(api, start)
        except BaseException as exc:
            self.failure = exc
            self._record("sample_failure", start_ns=start, error=type(exc).__name__, reason=str(exc))
            raise

    def _observe(self, api, start):
        runner = self.runner
        # Preserve the frozen order: confirm residency before sampling hardware.
        ps = self._http("ps")["models"] if api else []
        require(len(ps) <= 1, "multiple residents")
        if ps:
            guard10.model_ok(ps[0])
        device_start = time.monotonic_ns()
        devices = guard10._devices()
        device_time = time.monotonic_ns()
        # Persist both observed inventories before checking any sampled PID.
        self._record("device", start_ns=start, device_start_ns=device_start, device_ns=device_time,
                     key=self.pending, api=api, ps=ps, devices=devices)
        guard10.check_devices(devices, self.uid, self.baseline)
        gpu = devices[self.uid]
        owners, retiring = [], []
        with self._lock:
            discovery = (not api and not self.open and self.pending is None and not self.posts
                         and self.window is None and runner is None)
            self._clear(gpu["compute"], device_start)
            for pid, mib in gpu["compute"].items():
                require(self.owner, "compute outside service lifetime")
                if pid == self.owner["pid"]:
                    require(not ps and mib <= 16 and guard10._process(pid) == self.owner,
                            "unexpected service allocation")
                else:
                    info, exited = self._resolve(pid, device_time, discovery)
                    owners.append(info)
                    if exited:
                        retiring.append(pid)
            require(discovery or not self._draining, "discovery clearance missing")

        child = None
        if ps:
            require(len(owners) == 1 and gpu["compute"][owners[0]["pid"]] > 0 and
                    gpu["mib"] > self.baseline[self.uid]["mib"], "unverified resident process")
            child = owners[0]
        if runner and api:
            require(child == runner, "inference child disappeared or changed")
        row = dict(start_ns=start, device_start_ns=device_start, device_ns=device_time,
                   at_ns=time.monotonic_ns(), wall_ns=time.time_ns(), devices=devices, loaded=bool(ps),
                   ps=ps, runner=child, owners=owners, util=gpu["util"], retiring=retiring)
        guard10.verify_gap(None, row)
        return row

    def _http(self, endpoint, body=None):
        if body is not None:
            require(not self._draining and not self._probes and self.failure is None, "monitor admission blocked")
        return super()._http(endpoint, body)

    def close(self):
        try:
            super().close()
        finally:
            for pin in self._pins.values():
                os.close(pin.fd)
            self._pins.clear()
            if self._log is not None:
                self._log.close()
