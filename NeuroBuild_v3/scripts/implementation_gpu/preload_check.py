"""Bounded cold-start diagnostic. No study inputs, recovery operations or retries."""

import argparse
import hashlib
import json
import os
from pathlib import Path
import sys
import threading
import time

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parent))

import device
from device import require
import jobs
import local as loc


def stamp():
    return dict(mono_ns=time.monotonic_ns(), wall_ns=time.time_ns(),
                boot_ns=time.clock_gettime_ns(time.CLOCK_BOOTTIME))


class TimedInventory:
    """Time only the watcher's NVML calls, separate from Run.finish polling."""

    def __init__(self, inv):
        self.inv = inv

    def read(self, uid):
        self.start = time.monotonic_ns()
        try:
            return self.inv.read(uid)
        finally:
            self.end = time.monotonic_ns()


class TraceWatch(device.Watch):
    """Keep Watch's admission, cross-device, retirement and shutdown decisions."""

    def __init__(self, inv, uid, out):
        super().__init__(TimedInventory(inv), uid, out)
        self.trace = (out / "timeline.jsonl").open("x", buffering=1)
        self.stage = "startup"
        self.bound, self.dead = {}, set()
        self.tracker = threading.Thread(target=self.track, daemon=True)
        self.event("clock", hz=os.sysconf("SC_CLK_TCK"), supervisor=device.proc(os.getpid()))

    def event(self, name, **fields):
        with self.guard:
            self.trace.write(json.dumps(dict(event=name, stage=self.stage, **stamp(), **fields)) + "\n")

    def attach(self, process, binaries):
        super().attach(process, binaries)
        self.stage = "discovery"
        require(device.same_owner(self.root), "unverified_root")
        self.family()

    def listed(self):
        # A disappearing, never-bound PID in a kernel child list is not a pin.
        listed = set()
        for pid, info in self.known.items():
            if pid in self.dead or not device.same_owner(info):
                continue
            try:
                for task in Path("/proc", str(pid), "task").iterdir():
                    try:
                        listed.update(map(int, (task / "children").read_text().split()))
                    except (FileNotFoundError, ProcessLookupError):
                        continue  # A thread may finish during enumeration.
            except (FileNotFoundError, ProcessLookupError):
                require(device.retired(pid, info, self.pins[pid]), "lost_parent")
        return listed

    def family(self):
        listed = self.listed()
        live = super().family()
        missing = listed - self.known.keys()
        if missing:
            self.event("unbound", pids=sorted(missing))
            raise device.Stop("unbound_child")
        for pid, info in self.known.items():
            fd = self.pins[pid]
            if pid not in self.bound:
                require(pid in live and device.same_owner(info) and not device.exited(fd),
                        "unverified_binding")
                if info != self.root:
                    parent = live.get(info["parent"])
                    require(parent and device.same_owner(parent), "unverified_parent")
                self.bound[pid] = time.monotonic_ns()
                self.event("pin", identity=info, pidfd=fd, confirmed_ns=self.bound[pid])
            if pid in self.dead:
                require(pid not in live, "pid_reappeared")
            elif device.exited(fd):
                require(device.retired(pid, info, fd), "pid_reused")
                self.dead.add(pid)
                self.event("exit_confirmed", pid=pid)
                live.pop(pid, None)
        return live

    def track(self):
        # Between the regular pre/post-NVML family scans, use the very same
        # guarded identity table and pidfds. An extra scan never admits a GPU PID.
        try:
            while not self.done.wait(.012):
                with self.guard:
                    if self.done.is_set():
                        return
                    self.family()
        except BaseException as exc:
            self.error = self.error or jobs.code(exc)
            self.event("tracker_failure", reason=self.error)

    def start(self):
        self.tracker.start()
        super().start()

    def health(self):
        super().health()
        require(self.tracker.is_alive(), "tracker_stopped")

    def sample(self):
        with self.guard:
            try:
                row = super().sample()
                card = row["devices"][self.uid]
                for item in row["retiring"]:
                    require(self.bound[item["pid"]] <= self.inv.end, "late_pin")
                self.event("sample", start_ns=row["start_ns"], device_start_ns=self.inv.start,
                           device_ns=self.inv.end, at_ns=row["mono_ns"], compute=card["compute"],
                           util=card["util"], mib=card["mib"])
                return row
            except BaseException as exc:
                self.error = self.error or jobs.code(exc)
                self.event("sample_failure", reason=self.error)
                raise

    def gate(self, runner=None):
        with self.guard:
            self.health()
            row = self.sample()
            allowed = {self.root["pid"]}
            if runner is not None:
                allowed.add(runner)
            require(not self.draining and set(self.bound) - self.dead == allowed
                    and {item["pid"] for item in row["owners"]} == allowed, "uncleared_children")
            require(set(row["devices"][self.uid]["compute"]) ==
                    (set() if runner is None else {runner}), "unexpected_allocation")
            self.stage = "preload" if runner is None else "generation"
            self.event("gate", runner=runner)

    def finish(self):
        self.done.set()
        if self.tracker.ident:
            self.tracker.join(2)
        try:
            super().finish()
            require(not self.tracker.is_alive(), "tracker_stuck")
            self.event("closed", pinned=len(self.bound), exited=len(self.dead))
            require(set(self.known) == set(self.bound) == self.dead and not self.draining,
                    "incomplete_exit_evidence")
        finally:
            self.trace.close()


class Probe(jobs.Run):
    watch_class = TraceWatch

    def request(self, endpoint, body=None, loading=False):
        if endpoint != "chat":
            return super().request(endpoint, body, loading)
        payload = json.loads(body)
        name = "preload" if loading else "generation"
        require(self.posts == (0 if loading else 1) and
                (payload["messages"] == []) == loading, "post_order")
        if not loading:
            require(self.res["pid"] and self.details.get("preload_verified"), "no_resident")
        self.watch.gate(None if loading else self.res["pid"])
        # Exclusive, durable intent before touching the network. No retry on ambiguity.
        loc.save(self.out / (name + ".intent.json"),
                 dict(**stamp(), request_sha256=hashlib.sha256(body).hexdigest()))
        self.watch.event("request_enter", kind=name)
        reply = super().request(endpoint, body, loading)
        self.watch.event("response_complete", kind=name)
        loc.save(self.out / (name + ".receipt.json"), dict(**stamp(), result=reply))
        if loading:
            require(not reply.get("message", {}).get("thinking"), "load_generated_thinking")
        return reply

    def confirm(self):
        sample = super().confirm()
        if self.posts == 1:
            # The inherited inference method has already checked load-only semantics.
            self.details["preload_verified"] = True
        self.watch.event("resident", runner=self.res["pid"], posts=self.posts)
        return sample

    def stream(self, response):
        self.watch.event("stream_open")
        with (self.out / "synthetic.ndjson").open("xb") as out:
            class Tee:
                def readline(self, limit):
                    line = response.readline(limit)
                    out.write(line)
                    return line

            interval = super().stream(Tee())
        lines = (self.out / "synthetic.ndjson").read_bytes().splitlines()
        content = "".join(json.loads(line)["message"].get("content", "") for line in lines)
        self.details["sequence_correct"] = [
            token.strip() for token in content.split(",")
        ] == [str(i) for i in range(1, 81)]
        require(content.strip(), "empty_generation")
        return interval

    def finish(self):
        try:
            if self.watch:
                with self.watch.guard:
                    self.watch.phase = self.watch.stage = "release"
                    self.watch.event("shutdown_requested")
        finally:
            super().finish()


def passed(result, job):
    detail = job.details
    return bool(not result["error_code"] and result["ownership_ok"] and result["monitor_ok"]
                and result["returned"] and result["completed"] == 1 and len(result["intervals"]) == 1
                and detail.get("preload_verified") and job.posts == 2
                and detail.get("positive_overlap_samples", 0) > 0
                and not detail.get("shutdown_error") and not detail.get("cleanup_error")
                and not job.abort.is_set())


def series(cfg, fd, folder):
    # One marker per authorization, including an incomplete or crashed series.
    folder.mkdir(mode=0o700)
    loc.save(folder / "budget.json", dict(**stamp(), trials=3, preloads=3, generations=3,
                                         model=loc.PIN, supervisor=device.proc(os.getpid())))
    for trial in range(1, 4):
        job = Probe(cfg, "inference", "infer", fd, None, None)
        loc.save(folder / f"{trial}.start.json", dict(**stamp(), run=job.out.name))
        result = job.run({})
        ok = passed(result, job)
        summary = dict(trial=trial, run=job.out.name, ok=ok, posts=job.posts,
                       error=result["error_code"], returned=result["returned"])
        loc.save(folder / f"{trial}.end.json", dict(**stamp(), **summary))
        print(json.dumps(summary), flush=True)
        if not ok:
            return False
    return True


if __name__ == "__main__":
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--confirm-three-cold-trials", action="store_true", required=True)
    parser.parse_args()
    config = loc.config()
    with loc.gpu_lock() as lock:
        success = series(config, lock, loc.BASE / "preload-check-v1")
    sys.exit(0 if success else 2)
