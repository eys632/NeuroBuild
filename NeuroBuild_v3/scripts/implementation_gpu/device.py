"""GPU inventory and ownership. No CUDA context and no foreign process inspection."""

import ctypes as c
import json
import os
from pathlib import Path
import signal
import select
import threading
import time


class Stop(RuntimeError):
    pass


def require(condition, message):
    if not condition:
        raise Stop(message)


class Memory(c.Structure):
    _fields_ = [("version", c.c_uint)] + [(k, c.c_ulonglong) for k in ("total", "reserved", "free", "used")]


class Util(c.Structure):
    _fields_ = [("gpu", c.c_uint), ("memory", c.c_uint)]


class Process(c.Structure):
    _fields_ = [("pid", c.c_uint), ("used", c.c_ulonglong), ("gi", c.c_uint), ("ci", c.c_uint)]


class Inventory:
    """Keep a read-only NVML session open so enumeration is not a subprocess per sample."""

    def __init__(self):
        self.lib = c.CDLL("libnvidia-ml.so.1")
        self.call("nvmlInit_v2")

    def close(self):
        self.call("nvmlShutdown")

    def call(self, name, *args):
        rc = getattr(self.lib, name)(*args)
        require(rc == 0, "device_query_error")

    def pids(self, handle, kind):
        count = c.c_uint(1024)
        rows = (Process * count.value)()
        self.call("nvmlDeviceGet" + kind + "RunningProcesses_v3", handle, c.byref(count), rows)
        return {int(r.pid): int(r.used) // 2**20 for r in rows[: count.value]}

    def read(self, own):
        count = c.c_uint()
        self.call("nvmlDeviceGetCount_v2", c.byref(count))
        devices = {}
        for i in range(count.value):
            h = c.c_void_p()
            self.call("nvmlDeviceGetHandleByIndex_v2", c.c_uint(i), c.byref(h))
            buf = c.create_string_buffer(128)
            self.call("nvmlDeviceGetUUID", h, buf, len(buf))
            uid = buf.value.decode("ascii")
            require(uid and uid not in devices, "identity_lost")
            mem = Memory()
            mem.version = (2 << 24) | c.sizeof(Memory)
            self.call("nvmlDeviceGetMemoryInfo_v2", h, c.byref(mem))
            item = dict(
                index=i,
                mib=(mem.used + 2**20 - 1) // 2**20,
                total_mib=mem.total // 2**20,
                compute=self.pids(h, "Compute"),
            )
            if uid == own:
                util = Util()
                self.call("nvmlDeviceGetUtilizationRates", h, c.byref(util))
                item.update(util=int(util.gpu), graphics=sorted(self.pids(h, "Graphics")))
            devices[uid] = item
        require(own in devices, "identity_lost")
        return devices


def proc(pid):
    """Called only on our child, its kernel-reported descendants, or a known supervisor."""
    root = Path("/proc", str(pid))
    require(pid > 1 and root.stat().st_uid == os.getuid(), "identity_lost")
    stat = (root / "stat").read_text().rsplit(")", 1)[1].split()
    exe = os.readlink(root / "exe")
    return dict(pid=pid, parent=int(stat[1]), ticks=int(stat[19]), exe=exe)


def same_owner(known):
    try:
        return proc(known["pid"]) == known
    except (FileNotFoundError, ProcessLookupError, PermissionError, Stop):
        return False


def terminate_child(info, fd):
    """No process group, PID-only signals or force kill."""
    require(same_owner(info), "identity_lost")
    signal.pidfd_send_signal(fd, signal.SIGTERM)


def inspect_snapshot(devices, own, index, verified):
    require(own in devices and devices[own]["index"] == index, "identity_lost")
    for uid, card in devices.items():
        pids = set(card["compute"])
        if uid == own:
            require(not pids.difference(verified), "foreign_compute")
        else:
            require(not pids.intersection(verified), "cross_device")


def returned(card, initial, alive):
    return not alive and not card["compute"] and card["mib"] <= initial["mib"]


def exited(fd, timeout_ms=0):
    poll = select.poll()
    poll.register(fd, select.POLLIN)
    return any(flags & (select.POLLIN | select.POLLHUP) for _, flags in poll.poll(timeout_ms))


def retired(pid, record, fd):
    """An exited, previously observed child, never a replacement using its number."""
    # /proc can lose exe while the driver is still releasing its allocations.
    # A pidfd cannot be reassigned. Await kernel confirmation before admission.
    if not exited(fd, 250):
        return False
    try:
        fields = Path("/proc", str(pid), "stat").read_text().rsplit(")", 1)[1].split()
    except (FileNotFoundError, ProcessLookupError):
        return True
    return fields[0] in ("Z", "X") and int(fields[19]) == record["ticks"]


class Watch:
    """Record from before spawn through release. Never infer an owner from a vanished PID."""

    def __init__(self, inv, uid, out):
        self.inv, self.uid, self.out = inv, uid, out
        self.guard = threading.RLock()
        self.done = threading.Event()
        self.rows, self.known = [], {}
        self.error = None
        self.root = None
        self.proc = None
        self.phase = "discovery"
        self.pins = {}
        self.draining = {}
        self.recent = {}
        self.worker = threading.Thread(target=self._watch, daemon=True)
        self.file = (out / "observations.jsonl").open("x", buffering=1)
        self.initial = self.inv.read(uid)
        self.index = self.initial[uid]["index"]

    def start(self):
        self.sample()
        self.worker.start()

    def attach(self, process, binaries):
        # serialize Popen + registration against sampling in the parent
        info = proc(process.pid)
        require(info["exe"] in binaries and info["parent"] == os.getpid(), "identity_lost")
        self.proc, self.root, self.binaries = process, info, binaries
        self.known[process.pid] = info
        self.pins[process.pid] = os.pidfd_open(process.pid)

    def family(self):
        verified = {}
        if not self.root:
            return verified
        pending = [self.root]
        while pending:
            info = pending.pop()
            pid = info["pid"]
            if pid in verified or not same_owner(info):
                continue
            verified[pid] = info
            # Look only at kernel child lists of already identified processes.
            try:
                tasks = list(Path("/proc", str(pid), "task").iterdir())
            except (FileNotFoundError, ProcessLookupError):
                continue
            children = set()
            for entry in tasks:
                try:
                    children.update(map(int, (entry / "children").read_text().split()))
                except (FileNotFoundError, ProcessLookupError):
                    continue
            for child in children:
                try:
                    item = proc(child)
                except (FileNotFoundError, ProcessLookupError):
                    continue
                if item["parent"] == pid:
                    require(
                        item["exe"] in self.binaries and item["ticks"] >= info["ticks"], "unexpected_child"
                    )
                    require(child not in self.known or self.known[child] == item, "identity_lost")
                    if child not in self.pins:
                        try:
                            fd = os.pidfd_open(child)
                        except ProcessLookupError:
                            continue
                        if not same_owner(item):
                            os.close(fd)
                            continue
                        self.pins[child] = fd
                    self.known[child] = item
                    pending.append(item)
        return verified

    def sample(self):
        with self.guard:
            before = time.monotonic_ns()
            pre = self.family()
            devices = self.inv.read(self.uid)
            post = self.family()
            mono = time.monotonic_ns()
            row = dict(
                start_ns=before,
                mono_ns=mono,
                wall_ns=time.time_ns(),
                devices=devices,
                phase=self.phase,
                owners=list(post.values()),
                retiring=[],
            )
            try:
                if self.rows:
                    require(mono - self.rows[-1]["mono_ns"] <= 10**9, "monitor_failure")
                require(mono - before <= 10**9 and set(devices) == set(self.initial), "monitor_failure")
                for uid, d in devices.items():
                    if uid != self.uid:
                        require(not set(d["compute"]).intersection(self.known), "cross_device")
                for pid in set(pre) | set(post):
                    self.recent[pid] = before
                # During discovery, preload or teardown only, hold the gate closed until a
                # previously pinned, provably exited child disappears from NVML.
                unknown = set(devices[self.uid]["compute"]) - set(post)
                for pid in unknown:
                    row.setdefault("missing", []).append(
                        dict(
                            pid=pid,
                            previously_owned=pid in self.pins,
                            exit_at_sample=pid in self.pins and exited(self.pins[pid]),
                        )
                    )
                    if (
                        self.phase in ("discovery", "loading", "release")
                        and pid in self.pins
                        and mono - self.recent.get(pid, 0) < 10**9
                        and retired(pid, self.known[pid], self.pins[pid])
                    ):
                        row["missing"][-1].update(exit_confirmed_ns=time.monotonic_ns())
                        self.draining.setdefault(pid, mono)
                        row["retiring"].append(self.known[pid])
                self.draining = {k: v for k, v in self.draining.items() if k in unknown}
                allowed = set(post) | {p["pid"] for p in row["retiring"]}
                inspect_snapshot(devices, self.uid, self.index, allowed)
                require(time.monotonic_ns() - before < 10**9, "monitor_failure")
                require(all(mono - t < 10**9 for t in self.draining.values()), "unresolved_retirement")
            except Exception as err:
                row["failure"] = str(err) if isinstance(err, Stop) else "monitor_failure"
                self.error = self.error or row["failure"]
                raise
            finally:
                self.file.write(json.dumps(row, separators=(",", ":")) + "\n")
                self.rows.append(row)
            return row

    def admit(self):
        with self.guard:
            self.health()
            row = self.sample()
            require(not self.draining and not row["devices"][self.uid]["compute"], "unexplained_allocation")
            self.phase = "active"

    def _watch(self):
        while not self.done.wait(0.08):
            try:
                self.sample()
            except Exception as err:
                self.error = self.error or (str(err) if isinstance(err, Stop) else "monitor_failure")
                # Keep observing cleanup even when the outcome is already failed.

    def health(self):
        require(not self.error, self.error or "monitor_failure")
        require(
            self.worker.is_alive() and self.rows and time.monotonic_ns() - self.rows[-1]["mono_ns"] < 10**9,
            "monitor_failure",
        )

    def live(self, pid):
        with self.guard:
            info = self.known.get(pid)
            return bool(info and same_owner(info))

    def finish(self):
        self.done.set()
        if self.worker.ident:
            self.worker.join(2)
        require(not self.worker.is_alive(), "monitor_failure")
        self.file.close()
        for fd in self.pins.values():
            os.close(fd)
