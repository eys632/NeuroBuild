"""Private Windows transport for the controller's already reserved packets.

No standalone command, retries, fallback address or extra generation. The caller
owns installation/provenance checks, approval, locks and durable reservations.
"""
import http.client
import os
from pathlib import Path
import re
import socket
import threading
import time

from device_win import Inventory, Job, Stop, listener, require
from storage import LAB, MODEL, PIN, STUDY, decode, digest, encode, folder, read, safe, save

HOST = "127.0.0.1"
NS = 10**9
POSTS = 290


def environment(out, config):
    """Apply the Windows study 8 home/parallelism policy without inheriting a user profile."""
    home, cache, temp, empty = (folder(out / name, new=True)
                                for name in ("home", "cache", "tmp", "empty"))
    system = os.environ["SystemRoot"]
    return dict(SystemRoot=system, WINDIR=system, PATH=str(Path(system) / "System32"),
                HOME=str(home), USERPROFILE=str(home), APPDATA=str(home),
                LOCALAPPDATA=str(home), TEMP=str(temp), TMP=str(temp), CUDA_CACHE_PATH=str(cache),
                CUDA_VISIBLE_DEVICES=config["gpu_uuid"], OLLAMA_MODELS=str(config["models"]),
                OLLAMA_HOST=f"{HOST}:{config['port']}", OLLAMA_NO_CLOUD="1", OLLAMA_NOPRUNE="1",
                OLLAMA_NUM_PARALLEL="1", OLLAMA_MAX_LOADED_MODELS="1", OLLAMA_CONTEXT_LENGTH="16384",
                OLLAMA_DEBUG_LOG_REQUESTS="0", OLLAMA_VULKAN="0", VK_DRIVER_FILES=str(empty),
                VK_ICD_FILENAMES=str(empty))


def preflight(config, card, owner):
    require(card["uuid"] == config["gpu_uuid"] and card["driver"] == config["driver"],
            "wrong device or driver")
    require(owner is None and not card["compute"], "listener or compute occupancy")
    # Preserve the original conservative threshold pending a separate Windows study.
    require(card["total_mib"] - card["used_mib"] >= 24000, "insufficient headroom")
    require(config.get("memory_validated") is True, "Windows memory profile not validated")


def model(item, loaded):
    require(item["name"] == MODEL and item["digest"] == PIN
            and item["details"]["quantization_level"] == "Q4_K_M", "wrong model")
    if loaded:
        require(item["context_length"] == 16384 and item["size_vram"] > 0,
                "unverified context or model residency")


def backend(log, uid, loaded, posts):
    lines = [line for line in log.splitlines() if 'msg="inference compute"' in line]
    require(len(lines) == 1 and "library=CUDA " in lines[0]
            and "filter_id=" + uid + " " in lines[0] and "default context" in log
            and "using device Vulkan" not in log and "library=Vulkan" not in log,
            "CUDA discovery not confirmed")
    if loaded:
        require("offloaded 65/65 layers to GPU" in log and "using device CUDA0" in log,
                "incomplete CUDA offload")
    require(len(re.findall(r'POST\s+"/api/chat"', log)) == posts
            and len(re.findall(r'POST\s+"/api/', log)) == posts, "unexpected request")
    return lines[0]


def resident(items, card, owners, runner, baseline):
    require(len(items) == 1 and owners.get(runner["pid"]) == runner, "runner changed")
    model(items[0], True)
    require(list(card["compute"]) == [runner["pid"]] and card["used_mib"] > baseline,
            "device allocation unconfirmed")
    value = card["compute"][runner["pid"]]
    require(value is None or value > 0, "empty process allocation")
    # If unavailable, proof relies on the PID in NVML, Job membership, model
    # residency, CUDA logs, board delta and the pilot. Never attribute bytes.
    return value


def pilot_proof(rows, clock, runner):
    require(rows and clock["start"] <= clock["sent"] < clock["headers"] <= clock["end"],
            "invalid pilot window")
    require(clock["start"] - rows[0]["end"] >= 3*NS
            and rows[-1]["start"] - clock["end"] >= 5*NS, "incomplete observation window")
    hits = sum(clock["sent"] < r["start"] <= r["end"] < clock["headers"]
               and r["runner"] == runner and r["card"]["util"] > 0 for r in rows)
    require(hits > 0, "no in-flight GPU utilization witness")
    return hits


def check_gap(previous, row):
    keys = ("start", "nvml_start", "nvml_end", "end")
    stamps = [row[k] for k in keys]
    require(stamps == sorted(stamps) and stamps[-1]-stamps[0] <= NS, "slow device query")
    if previous:
        require(previous["end"] <= row["start"] and
                all(0 < row[k]-previous[k] <= NS for k in keys), "device monitoring gap")


class Service:
    def __init__(self, config, directory):
        self.config, self.out = dict(config), Path(directory) / "service"
        self.port, self.uid = config["port"], config["gpu_uuid"]
        self.inv = self.job = self.runner = self.trace = self.worker = self.active = None
        self.initial = self.monitor_error = self.failure = self.pending = None
        self.guard = threading.RLock()
        self.done = threading.Event()
        self.rows = []
        self.posts = self.confirmed = self.positive = 0
        self.open = False

    def _reserve(self, key, body, phase):
        root, n = self.out.parent, self.confirmed
        begin = read(root / "begin.json")
        require(begin == self.begin and not any((root / name).exists() for name in
                ("completed.json", "interrupted.json")), "inactive collection")
        events = root / "events"
        previous = digest(read(events / f"{n-1:03d}.confirmed") if n else begin)
        if n:
            require(read(root / "anchors" / f"{n-1:03d}.sha256") == previous.encode(),
                    "altered confirmation")
        require(read(events / f"{n:03d}.reserve") == encode(dict(n=n, previous=previous, phase=phase,
                key=key, request=digest(body))) and not (events / f"{n:03d}.confirmed").exists(),
                "missing or changed reservation")

    def __enter__(self):
        require(self.config.get("memory_validated") is True, "Windows memory profile not validated")
        from reconstruct import fingerprints, packets
        from study import authorization, profile
        require(self.out.parent == LAB / "live", "wrong live directory")
        require(self.config == dict(profile(), memory_validated=True), "host profile mismatch")
        self.begin = read(self.out.parent / "begin.json")
        begin = decode(self.begin)
        claim = decode(read(LAB / "dispatch.json"))
        require(claim["image"] == digest(read(LAB / "image.json")), "dispatch image changed")
        authorization(claim["qualification"], claim["approved"], begin["seal"])
        plan = packets()
        require(begin["mock"] is False and begin["study"] == STUDY and begin["posts"] == POSTS
                and begin["plan"] == fingerprints(plan) and re.fullmatch("[0-9a-f]{64}", begin["seal"]),
                "live ledger unavailable")
        self.plan = tuple(plan.items())
        require(len(self.plan) == POSTS and len({v for _, v in self.plan}) == POSTS,
                "invalid request set")
        exe = safe(self.config["ollama"])
        library = safe(exe.parent / "lib/ollama")
        runner = safe(library / "llama-server.exe")
        require(exe.name == "ollama.exe" and exe.is_file() and runner.is_file()
                and safe(self.config["models"]).is_dir(), "missing staged deployment")
        require({p.name for p in library.iterdir() if p.is_dir()} == {"cuda_v12", "cuda_v13"}
                and all("vulkan" not in p.name.lower() for p in library.rglob("*")),
                "unexpected backend in staged deployment")
        folder(self.out, new=True)
        try:
            self.inv = Inventory(self.config)
            for i in range(3):
                if i:
                    time.sleep(.45)
                self.initial = self.inv.read(timeout=5)
                save(self.out / f"preflight-{i}.json", encode(self.initial))
                preflight(self.config, self.initial, listener(self.port))
            self.trace = (self.out / "monitor.jsonl").open("xb", buffering=0)
            self.job = Job()
            env = environment(self.out, self.config)
            self.job.spawn([str(exe), "serve"], runner, env, self.out / "home", self.out / "child.log")
            self._sample()
            self.worker = threading.Thread(target=self._watch, daemon=True)
            self.worker.start()
            deadline = time.monotonic() + 35
            while True:
                self._health()
                owner = listener(self.port)
                require(owner in (None, self.job.pid), "foreign listener")
                if owner and "default context" in self._log() and not self.rows[-1]["card"]["compute"]:
                    break
                require(time.monotonic() < deadline, "startup timeout")
                time.sleep(.08)
            backend(self._log(), self.uid, False, 0)
            require(self._http("version")["version"] == "0.40.21", "unexpected Ollama version")
            tags = self._http("tags")["models"]
            require(len(tags) == 1 and not self._http("ps")["models"], "store or initial residency")
            model(tags[0], False)
            self.open = True
            return self
        except BaseException as error:
            self.__exit__(type(error), error, None)
            raise

    def _log(self):
        log = safe(self.out / "child.log")
        require(log.stat().st_size < 32 << 20 and not any((self.out / "empty").iterdir()),
                "service log limit or driver directory changed")
        return log.read_text(encoding="utf8", errors="replace")

    def _health(self):
        require(not self.failure and not self.monitor_error and self.worker.is_alive()
                and self.rows and time.monotonic_ns() - self.rows[-1]["end"] < NS,
                "monitor or service failed")

    def _identity(self):
        require(listener(self.port) == self.job.pid, "listener not owned by service")
        with self.guard:
            self.job.family()

    def _http(self, endpoint, body=None):
        require((endpoint in ("ps", "version", "tags") and body is None)
                or (endpoint == "chat" and self.open and self.pending is not None
                    and self.posts == self.confirmed + 1
                    and self.plan[self.confirmed] == (self.pending, body)), "unreserved request")
        self._identity()
        client = http.client.HTTPConnection(HOST, self.port, timeout=100 if body else .9)
        client.auto_open = 0
        status, raw = None, b""
        try:
            client.connect()
            sock = client.sock
            require(sock.getpeername()[:2] == (HOST, self.port), "unexpected peer")
            self._identity()
            if body:
                self._reserve(self.pending, body, self.phase)
                self._health()
                self.clock = dict(start=time.monotonic_ns(), wall_ns=time.time_ns())
                self.active = sock
                self._health()
                client.request("POST", "/api/chat", body, {"Content-Type": "application/json"})
                self.clock["sent"] = time.monotonic_ns()
            else:
                client.request("GET", "/api/" + endpoint)
            with client.getresponse() as response:
                if body:
                    self.clock["headers"] = time.monotonic_ns()
                status, length = response.status, response.length
                raw = response.read((1 << 20)+1)
                if body:
                    self.clock["end"] = time.monotonic_ns()
                require(status == 200 and 0 < len(raw) <= 1 << 20 and length in (None, len(raw)),
                        "invalid or incomplete HTTP response")
                return raw if body else decode(raw)
        except BaseException as error:
            if body:
                save(self.out / "transport-error.json", encode(dict(status=status,
                    error=type(error).__name__, posted=self.posts, clock=self.clock)))
                partial = getattr(error, "partial", raw)
                if partial:
                    save(self.out / "partial.response", partial)
            raise
        finally:
            if body:
                self.active = None
            client.close()

    def _sample(self):
        with self.guard:
            started = time.monotonic_ns()
            runner = self.runner
            items = self._http("ps")["models"] if runner else []
            self.job.family()
            a = time.monotonic_ns()
            card = self.inv.read()
            b = time.monotonic_ns()
            owners = self.job.family()
            row = dict(start=started, end=time.monotonic_ns(), nvml_start=a, nvml_end=b,
                       wall_ns=time.time_ns(), key=self.pending, card=card,
                       owners=owners, runner=runner, ps=items)
            try:
                check_gap(self.rows[-1] if self.rows else None, row)
                eligible = {pid for pid, info in owners.items() if info["exe"].lower() != "conhost.exe"}
                require(set(card["compute"]).issubset(eligible), "foreign compute allocation")
                if runner:
                    row["runner_bytes"] = resident(items, card, owners, runner, self.initial["used_mib"])
            except BaseException as exc:
                row["error"] = str(exc)
                raise
            finally:
                line = encode(row)
                require(self.trace.write(line) == len(line), "monitor write failed")
            self.rows.append(row)
            return row

    def _watch(self):
        delay = .08
        while not self.done.wait(delay):
            started = time.monotonic()
            try:
                self._sample()
                delay = max(0., started + .2 - time.monotonic()) if self.runner else .08
                if self.active and time.monotonic_ns() - self.clock["start"] > 100 * NS:
                    raise Stop("request timeout")
            except BaseException as error:
                self.monitor_error = str(error) or type(error).__name__
                sock = self.active
                if sock:
                    try:
                        sock.shutdown(socket.SHUT_RDWR)
                    except OSError:
                        pass
                return

    def _wait(self, deadline_ns):
        while self.rows[-1]["start"] < deadline_ns:
            self._health()
            time.sleep(.02)

    def _evidence(self):
        self._health()
        self._identity()
        row = self._sample()
        # A successful HTTP response can arrive just before the access log flush.
        # Poll only the local log; never retry the network request.
        deadline = time.monotonic() + .45
        log = self._log()
        while log.count('"/api/chat"') < self.posts and time.monotonic() < deadline:
            self._health()
            time.sleep(.01)
            log = self._log()
        entry = backend(log, self.uid, self.runner is not None, self.posts)
        self._health()
        return dict(sample=row, cuda=entry, posts=self.posts)

    def post(self, key, body, phase):
        """The controller has already durably spent this key before calling us."""
        require(self.open and self.pending is None and self.posts == self.confirmed < POSTS
                and (key, body) == self.plan[self.confirmed] and type(body) is bytes
                and phase == ("load" if self.posts == 0 else "pilot" if self.posts == 1 else "main"),
                "unreserved, repeated or changed submission")
        self._reserve(key, body, phase)
        self.pending, self.clock, self.phase = key, {}, phase
        try:
            if phase == "pilot":
                self._wait(self.rows[0]["end"] + 3*NS)
            before = self._evidence()
            if phase == "load":
                require(not self._http("ps")["models"] and not before["sample"]["card"]["compute"],
                        "pre-existing allocation")
            save(self.out / f"{self.posts:03d}-before.json", encode(dict(key=key, **before)))
            self.posts += 1
            raw = self._http("chat", body)
            # The service copy survives even if the subsequent monitor check fails.
            save(self.out / f"{self.confirmed:03d}.response", raw)
            reply = decode(raw)
            require(reply["model"] == MODEL and reply["done"] is True and not reply.get("error"),
                    "wrong response")
            if phase == "load":
                require(reply["done_reason"] == "load" and not reply.get("eval_count")
                        and not reply.get("prompt_eval_count") and not reply.get("response")
                        and not any(reply.get("message", {}).get(field)
                                    for field in ("thinking", "content", "tool_calls")), "load generated")
                with self.guard:
                    sample = self._sample()
                    (pid,) = sample["card"]["compute"]
                    runner = sample["owners"][pid]
                    require(pid != self.job.pid and runner["exe"] == self.job.runner.name,
                            "unknown CUDA runner")
                    self.runner = runner
            elif phase == "pilot":
                require(reply.get("eval_count", 0) > 0 and reply["message"]["content"].strip()
                        and not reply["message"].get("thinking") and reply["done_reason"] == "stop",
                        "incomplete pilot")
                self._wait(self.clock["end"] + 5*NS)
                self.positive = pilot_proof(self.rows[:], self.clock, self.runner)
            record = dict(key=key, request_sha256=digest(body), response_sha256=digest(raw),
                          clock=self.clock, pilot_positive=self.positive, **self._evidence())
            save(self.out / f"{self.confirmed:03d}-after.json", encode(record))
            self.confirmed += 1
            self.pending = None
            return raw
        except BaseException as exc:
            self.failure = str(exc) or type(exc).__name__
            raise

    def __exit__(self, typ, error, tb):
        self.open = False
        self.done.set()
        release = dict(returned=False, monitor_ok=False, complete=False, posts=self.posts,
                       confirmed=self.confirmed, pending=self.pending, pilot_positive=self.positive,
                       remaining=None, listener=None, final=None, error=self.failure or
                       (str(error) or typ.__name__ if typ else None), cleanup_errors=[])
        failures = release["cleanup_errors"]
        try:
            if self.worker and self.worker.ident:
                self.worker.join(4)
                require(not self.worker.is_alive(), "monitor shutdown timeout")
            if self.job:
                self.job.stop()
                release["remaining"] = self.job.pids()
                release["known"] = self.job.known
                deadline = time.monotonic() + 20
                while True:
                    final = self.inv.read()
                    owner = listener(self.port)
                    release.update(final=final, listener=owner)
                    if not final["compute"] and final["used_mib"] <= self.initial["used_mib"] and owner is None:
                        release["returned"] = not release["remaining"]
                        break
                    require(time.monotonic() < deadline, "device or listener not returned")
                    time.sleep(.15)
        except BaseException as exc:
            failures.append(str(exc) or type(exc).__name__)
        finally:
            for resource in (self.job, self.inv, self.trace):
                if resource:
                    try:
                        resource.close()
                    except BaseException as exc:
                        failures.append(str(exc) or type(exc).__name__)
            ok = bool(self.rows and not self.monitor_error and not failures)
            release.update(monitor_ok=ok, monitor_error=self.monitor_error, samples=len(self.rows),
                           complete=bool(ok and release["returned"] and not release["error"]
                                         and self.posts == self.confirmed == POSTS and self.positive > 0))
            save(self.out / "released.json", encode(release))
        if typ is None:
            require(release["complete"], "incomplete evidence or unconfirmed resource return")
