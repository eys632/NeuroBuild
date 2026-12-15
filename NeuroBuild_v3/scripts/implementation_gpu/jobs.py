"""Single-owner GPU jobs. The supervisor owns the lock from preflight through cleanup."""

import http.client
import json
import os
from pathlib import Path
import re
import signal
import subprocess
import threading
import time

import device
from device import Stop, require
import local as loc

NS = 10**9


def verify_model(item, loaded=True):
    require(
        item["name"] == loc.MODEL
        and item["digest"] == loc.PIN
        and item["details"]["quantization_level"] == "Q4_K_M",
        "model_identity",
    )
    if loaded:
        require(item["context_length"] == 16384 and item["size_vram"] > 0, "wrong_context")


def backend(log, uid, loaded):
    lines = [s for s in log.splitlines() if 'msg="inference compute"' in s]
    require(
        len(lines) == 1
        and "library=CUDA " in lines[0]
        and "filter_id=" + uid + " " in lines[0]
        and "default context" in log
        and "using device Vulkan" not in log
        and "library=Vulkan" not in log,
        "not_single_cuda",
    )
    if loaded:
        require(
            "offloaded 65/65 layers to GPU" in log and "using device CUDA0" in log, "offload_unconfirmed"
        )
    return lines[0]


def supported(rows, uid, pid, intervals):
    """Emit a conservative subset. A complete positive sample must fit inside each window."""
    observed = [
        r
        for r in rows
        if r["devices"][uid]["compute"].get(pid, 0) > 0
        and any(i["pid"] == pid for i in r["owners"])
        and r["devices"][uid]["util"] > 0
    ]
    kept, count = [], 0
    for a in intervals:
        n = sum(a["start_mono_ns"] <= r["start_ns"] <= r["mono_ns"] <= a["end_mono_ns"] for r in observed)
        if n:
            kept.append(a)
            count += n
    return kept, count


def request_fits(stop, longest):
    return stop - time.time_ns() >= max(20 * NS, longest * 3 // 2 + 2 * NS)


def code(exc):
    if isinstance(exc, Stop):
        return str(exc)
    if isinstance(exc, (TimeoutError, subprocess.TimeoutExpired)):
        return "timeout"
    if isinstance(exc, (InterruptedError, KeyboardInterrupt)):
        return "cancelled"
    return "internal_" + type(exc).__name__


def halt(proc, owner, fd, timeout):
    if proc.poll() is None:
        device.terminate_child(owner, fd)
        proc.wait(timeout=timeout)


class Run:
    watch_class = device.Watch

    def __init__(self, cfg, kind, action, fd, stop, cleanup):
        self.cfg, self.kind, self.action, self.fd = cfg, kind, action, fd
        self.stop, self.cleanup = stop, cleanup
        self.out = loc.directory(loc.BASE / "runs")
        self.uid = cfg["gpu_uuid"]
        self.res = dict(
            kind=kind,
            intervals=[],
            gpu_uuid=self.uid,
            index=None,
            pid=None,
            peak_mib=0,
            completed=0,
            ownership_ok=False,
            monitor_ok=False,
            returned=False,
            error_code=None,
        )
        self.started = time.time_ns()
        self.inv = self.watch = self.proc = self.pidfd = self.owner = None
        self.abort = threading.Event()
        self.env = {}
        self.details = dict(
            action=action, started_wall_ns=self.started, started_mono_ns=time.monotonic_ns()
        )
        self.posts = 0
        self.limit = time.monotonic() + ({"finetune": 3600, "start": 3600}.get(action, 150))
        if stop:
            self.limit = min(self.limit, time.monotonic() + (stop - time.time_ns()) / NS)

    def health(self):
        self.watch.health()
        require(not self.abort.is_set(), "cancelled")
        require(time.monotonic() < self.limit and (not self.stop or time.time_ns() < self.stop), "timeout")

    def begin(self):
        self.inv = device.Inventory()
        self.watch = self.watch_class(self.inv, self.uid, self.out)
        self.res["index"] = self.watch.index
        self.details["initial"] = self.watch.initial
        require(self.cfg["peer_uuid"] in self.watch.initial, "identity_lost")
        require(not self.watch.initial[self.uid]["compute"], "foreign_compute")
        require(loc.listener() is None, "port_conflict")
        self.watch.start()
        self.env = loc.environment(self.out, self.cfg, self.watch.index, self.kind == "inference")
        loc.save(self.out / "begin.json", self.details)

    def spawn(self, args, executables):
        self.health()
        require(loc.listener() is None, "port_conflict")
        with (self.out / "child.log").open("xb") as stream, self.watch.guard:
            self.watch.sample()
            self.proc = subprocess.Popen(
                args,
                cwd=self.out / "home",
                env=self.env,
                stdin=subprocess.DEVNULL,
                stdout=stream,
                stderr=stream,
                start_new_session=True,
                pass_fds=(self.fd,) if self.kind == "training" else (),
            )
            self.pidfd = os.pidfd_open(self.proc.pid)
            self.owner = device.proc(self.proc.pid)
            self.watch.attach(self.proc, executables)
            self.details["child"] = self.owner
            loc.save(self.out / "child.json", self.owner)

    def training(self, model=None, data=None, method="lora", steps=1, confirm=False):
        exe = loc.safe(loc.BASE / "venv/bin/python")
        argv = [
            str(exe),
            "-I",
            "-B",
            str(loc.safe(loc.HERE / "train.py")),
            "--out",
            str(self.out),
            "--mode",
            self.action,
            "--method",
            method,
            "--steps",
            str(steps),
        ]
        if self.action == "finetune":
            require(confirm, "training_confirmation_required")
            self.env["NB_GPU_CONFIRM_TRAINING"] = "1"
        if self.stop:
            argv += ["--stop-wall-ns", str(self.stop)]
        for k, v in (("--model", model), ("--data", data)):
            if v:
                argv.extend((k, str(Path(v).absolute())))
        self.env.update(NB_GPU_MANAGED="1", NB_GPU_LOCK_FD=str(self.fd))
        self.watch.admit()
        self.spawn(argv, {str(exe)})
        self.res["pid"] = self.proc.pid
        while self.proc.poll() is None:
            if self.stop and time.time_ns() >= self.stop:
                require(time.time_ns() < min(self.cleanup - 3 * NS, self.stop + 6 * NS), "timeout")
                self.watch.health()
                require(not self.abort.is_set(), "cancelled")
            else:
                self.health()
            time.sleep(0.05)
        result = loc.read(self.out / "train-result.json")
        require(result["pid"] == self.proc.pid, "identity_lost")
        require(result["ok"] and self.proc.returncode == 0, result["error_code"] or "training_failed")
        require(
            result["gpu_uuid"] == self.uid
            and result["logical_device"] == "cuda:0"
            and result["device_count"] == 1
            and result["peak_allocated_bytes"] > 0,
            "identity_lost",
        )
        self.res.update(intervals=result["intervals"], completed=result["completed"])
        if self.action in ("synthetic", "finetune"):
            require(result["completed"] > 0 and result["intervals"], "no_update")
        return result

    def identity(self):
        require(self.proc.poll() is None and device.same_owner(self.owner), "identity_lost")
        require(loc.listener() == self.proc.pid, "unowned_listener")
        require(not any((self.out / "empty").iterdir()), "driver_directory_changed")
        # No inspection of any other process's environment.
        parts = Path("/proc", str(self.owner["pid"]), "environ").read_bytes().split(b"\0")
        require(all(os.fsencode(k + "=" + v) in parts for k, v in self.env.items()), "service_environment")

    def log(self):
        path = self.out / "child.log"
        require(path.stat().st_size < 32 << 20, "log_limit")
        return path.read_text(errors="replace")

    def request(self, endpoint, body=None, loading=False):
        self.health()
        self.identity()
        require(
            (endpoint in ("version", "tags", "ps") and body is None) or (endpoint == "chat" and body),
            "request_blocked",
        )
        client = http.client.HTTPConnection(
            loc.HOST, loc.PORT, timeout=min(65, max(0.1, self.limit - time.monotonic()))
        )
        client.auto_open = 0
        active = threading.Event()
        active.set()

        def cancel():
            while active.is_set():
                if (
                    self.abort.is_set()
                    or self.watch.error
                    or time.monotonic() >= self.limit
                    or self.stop
                    and time.time_ns() >= self.stop
                ):
                    try:
                        client.sock.shutdown(2)
                    except (AttributeError, OSError):
                        pass
                    return
                time.sleep(0.04)

        try:
            client.connect()
            require(client.sock.getpeername()[:2] == (loc.HOST, loc.PORT), "unowned_listener")
            self.identity()
            self.health()
            threading.Thread(target=cancel, daemon=True).start()
            if body:
                self.posts += 1
            client.request(
                "POST" if body else "GET", "/api/" + endpoint, body, {"Content-Type": "application/json"}
            )
            with client.getresponse() as response:
                require(response.status == 200, "http_error")
                if not body or loading:
                    data = response.read(2**20 + 1)
                    require(len(data) <= 2**20, "oversize")
                    return json.loads(data)
                return self.stream(response)
        finally:
            active.clear()
            client.close()

    def stream(self, response):
        # Do not count model load, prompt preparation or waiting as generation.
        first = last = None
        chunks = 0
        for _ in range(1024):
            line = response.readline(65537)
            require(0 < len(line) <= 65536, "stream_error")
            stamp = (time.time_ns(), time.monotonic_ns())
            self.health()
            data = json.loads(line)
            require(data.get("model") == loc.MODEL and not data.get("error"), "model_error")
            msg = data.get("message", {})
            require(not msg.get("thinking"), "thinking_enabled")
            if msg.get("content"):
                chunks += 1
                if first is None:
                    first = stamp
                last = stamp
            if data.get("done"):
                require(
                    chunks >= 2
                    and data.get("eval_count", 0) > 0
                    and data.get("eval_duration", 0) > 0
                    and data.get("done_reason") == "stop",
                    "generation_incomplete",
                )
                interval = dict(
                    start_wall_ns=first[0], start_mono_ns=first[1], end_wall_ns=last[0], end_mono_ns=last[1]
                )
                require(interval["end_mono_ns"] > interval["start_mono_ns"], "invalid_interval")
                self.details.setdefault("inferences", []).append(
                    dict(
                        chunks=chunks,
                        eval_count=data["eval_count"],
                        eval_duration=data["eval_duration"],
                        prompt_tokens=data.get("prompt_eval_count"),
                        load_duration=data.get("load_duration"),
                    )
                )
                return interval
        raise Stop("stream_limit")

    def confirm(self):
        (resident,) = self.request("ps")["models"]
        verify_model(resident)
        sample = self.watch.sample()
        (pid,) = list(sample["devices"][self.uid]["compute"])
        require(pid != self.proc.pid and self.watch.live(pid), "identity_lost")
        runner = self.watch.known[pid]
        require(
            runner["parent"] == self.proc.pid
            and runner["exe"] == str(self.cfg["tools"] / "lib/ollama/llama-server"),
            "identity_lost",
        )
        require(sample["devices"][self.uid]["compute"][pid] > 0, "no_gpu_memory")
        require(self.res["pid"] in (None, pid), "identity_lost")
        log = self.log()
        backend(log, self.uid, True)
        require(len(re.findall(r'POST\s+"/api/chat"', log)) == self.posts, "unexpected_request")
        self.res["pid"] = pid
        self.details.update(
            backend="CUDA",
            layers=65,
            context=resident["context_length"],
            model=resident["name"],
            digest=resident["digest"],
            quantization="Q4_K_M",
            runner=self.watch.known[pid],
            model_size_vram=resident["size_vram"],
        )
        return sample

    def inference(self, ttl=300):
        exe, runner = loc.cuda_only(self.cfg)
        store = loc.verified_store(self.cfg)
        self.spawn([str(exe), "serve"], {str(exe), str(runner)})
        deadline = time.monotonic() + 35
        while time.monotonic() < deadline:
            self.health()
            require(self.proc.poll() is None, "launch_failed")
            require(loc.listener() in (None, self.proc.pid), "port_conflict")
            if "default context" in self.log():
                break
            time.sleep(0.1)
        else:
            raise Stop("startup_timeout")
        self.details["device_line"] = backend(self.log(), self.uid, False)
        while time.monotonic() < deadline:
            self.health()
            if not self.watch.sample()["devices"][self.uid]["compute"]:
                break
            time.sleep(0.05)
        self.watch.admit()
        version = self.request("version")["version"]
        require(version == self.cfg["version"], "wrong_version")
        self.details["version"] = version
        (tag,) = [t for t in self.request("tags")["models"] if t["name"] == loc.MODEL]
        verify_model(tag, False)
        require(
            tag["size"] == store["total_bytes"] and not self.request("ps")["models"],
            "resident_before_request",
        )
        require(not self.watch.sample()["devices"][self.uid]["compute"], "unexplained_allocation")
        # Empty messages ask the server to load without a generation. It can
        # run additional short backend probes even after startup discovery.
        lifetime = f"{ttl+120}s" if self.action == "start" else "5m"
        with self.watch.guard:
            self.watch.phase = "loading"
        load = json.dumps(
            dict(
                model=loc.MODEL, messages=[], stream=False, keep_alive=lifetime, options={"num_ctx": 16384}
            )
        ).encode()
        reply = self.request("chat", load, loading=True)
        require(
            reply["model"] == loc.MODEL
            and reply["done"] is True
            and reply["done_reason"] == "load"
            and not reply.get("eval_count")
            and not reply.get("prompt_eval_count")
            and not reply.get("message", {}).get("content"),
            "load_result",
        )
        sample = self.confirm()
        with self.watch.guard:
            self.watch.health()
            require(not self.watch.draining and self.watch.live(self.res["pid"]), "identity_lost")
            self.watch.phase = "active"
        loc.save(
            self.out / "resident.json",
            dict(**self.details, at=sample["wall_ns"], devices=sample["devices"]),
        )
        print(
            json.dumps(
                dict(
                    loaded=True,
                    model=loc.MODEL,
                    runner=self.res["pid"],
                    index=self.watch.index,
                    mib=sample["devices"][self.uid]["mib"],
                    run=self.out.name,
                )
            ),
            flush=True,
        )
        msg = "List the integers from 1 through 80 in ascending order, separated by commas. Return only the list."
        body = json.dumps(
            dict(
                model=loc.MODEL,
                stream=True,
                think=False,
                keep_alive=lifetime,
                options=dict(num_ctx=16384, num_predict=320, temperature=0),
                messages=[dict(role="user", content=msg)],
            )
        ).encode()
        longest = 0
        for _ in range(64 if self.stop else 1):
            if self.stop and not request_fits(self.stop, longest):
                require(self.res["completed"], "slot_too_short")
                break
            self.health()
            began = time.monotonic_ns()
            window = self.request("chat", body)
            self.confirm()
            longest = max(longest, time.monotonic_ns() - began)
            self.res["intervals"].append(window)
            self.res["completed"] += 1
        if self.action == "start":
            self.validate()
            require(10 <= ttl <= 3300, "invalid_ttl")
            loc.save(
                self.out / "ready.json",
                dict(
                    supervisor=device.proc(os.getpid()),
                    service=self.owner,
                    runner=self.details["runner"],
                    model=loc.MODEL,
                    verified=True,
                    expires_wall_ns=time.time_ns() + ttl * NS,
                ),
            )
            print(json.dumps(dict(run=self.out.name, ready=True, pid=self.res["pid"], ttl=ttl)), flush=True)
            until = time.monotonic() + ttl
            while time.monotonic() < until and not (self.out / "stop").exists():
                self.health()
                self.identity()
                ps = self.request("ps")["models"]
                require(len(ps) == 1 and self.watch.live(self.res["pid"]), "identity_lost")
                verify_model(ps[0])
                time.sleep(0.5)

    def validate(self):
        rows = self.watch.rows[:]
        pid = self.res["pid"]
        occupied = [
            r
            for r in rows
            if r["devices"][self.uid]["compute"].get(pid, 0) > 0
            and any(i["pid"] == pid for i in r["owners"])
        ]
        require(occupied, "no_process_evidence")
        self.details["pid_samples"] = len(occupied)
        kept, count = supported(rows, self.uid, pid, self.res["intervals"])
        self.details["positive_overlap_samples"] = count
        self.details.setdefault("compute_windows", self.res["intervals"])
        if self.res["intervals"]:
            require(self.details["positive_overlap_samples"] > 0, "no_compute_evidence")
        self.res["intervals"] = kept
        self.res["ownership_ok"] = True

    def finish(self):
        started = time.monotonic()
        if self.watch:
            self.watch.phase = "release"
        if self.proc is not None:
            try:
                timeout = (
                    18 if not self.cleanup else max(0.2, min(18, (self.cleanup - time.time_ns()) / NS - 3))
                )
                halt(self.proc, self.owner, self.pidfd, timeout)
            except Exception as ex:
                self.details["shutdown_error"] = code(ex)
            finally:
                if self.pidfd is not None:
                    os.close(self.pidfd)
        if not self.watch:
            return
        watch = self.watch
        end = started + 25
        if self.cleanup:
            end = min(end, time.monotonic() + (self.cleanup - time.time_ns()) / NS - 1)
        try:
            while True:
                # The supervisor can still query release if the monitor itself failed.
                devices = self.inv.read(self.uid)
                with watch.guard:
                    alive = [pid for pid, fd in watch.pins.items() if not device.exited(fd)]
                if self.proc and self.proc.poll() is None and self.proc.pid not in alive:
                    alive.append(self.proc.pid)
                port = loc.listener() if self.kind == "inference" and self.proc else None
                quiet = device.returned(devices[self.uid], watch.initial[self.uid], alive)
                self.details.update(final=devices, remaining=alive, listener=port)
                if quiet and port is None:
                    self.res["returned"] = True
                    break
                if self.proc is None:
                    self.res["returned"] = True
                    break
                if time.monotonic() >= end:
                    break
                time.sleep(0.12)
            if watch.worker.ident and not watch.error:
                watch.sample()
        finally:
            watch.finish()
            rows = watch.rows
            self.details["samples"] = len(rows)
            self.details["monitor_error"] = watch.error
            self.details["max_gap_ms"] = max(
                ((b["mono_ns"] - a["mono_ns"]) / 1e6 for a, b in zip(rows, rows[1:])), default=None
            )
            self.details["max_util_pct"] = max((r["devices"][self.uid]["util"] for r in rows), default=0)
            self.res["peak_mib"] = max((r["devices"][self.uid]["mib"] for r in rows), default=0)
            self.res["monitor_ok"] = bool(watch.worker.ident and len(rows) >= 2 and not watch.error)
            if watch.error:
                self.res["error_code"] = watch.error
        if not self.res["returned"]:
            raise Stop("release_unconfirmed")

    def run(self, kwargs):
        signals = {}

        def stop(*args):
            self.abort.set()

        for sig in (signal.SIGINT, signal.SIGTERM):
            signals[sig] = signal.signal(sig, stop)
        try:
            self.begin()
            if self.kind == "inference":
                self.inference(**kwargs)
            else:
                self.training(**kwargs)
            self.watch.health()
            self.validate()
        except Exception as exc:
            self.res["error_code"] = code(exc)
            self.details["failure_type"] = type(exc).__name__
        finally:
            try:
                self.finish()
            except Exception as exc:
                self.res["error_code"] = self.res["error_code"] or code(exc)
                self.details["cleanup_error"] = code(exc)
                self.res["monitor_ok"] = False
            finally:
                if self.inv:
                    self.inv.close()
                for sig, handler in signals.items():
                    signal.signal(sig, handler)
            if self.proc is None:
                self.res["returned"] = True
            self.details.update(ended_wall_ns=time.time_ns(), ended_mono_ns=time.monotonic_ns())
            if not self.res["monitor_ok"] and not self.res["error_code"]:
                self.res["error_code"] = "monitor_failure"
            loc.save(self.out / "end.json", dict(**self.details, summary=self.res))
        return self.res


def execute(cfg, kind, action, stop=None, cleanup=None, **kwargs):
    with loc.gpu_lock() as fd:
        job = Run(cfg, kind, action, fd, stop, cleanup)
        return job.run(kwargs), job.out
