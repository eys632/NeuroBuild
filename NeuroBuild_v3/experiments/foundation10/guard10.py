"""Exclusive-window service adapter for study 10. Importing never probes a device.

The caller owns the authorization, lock and durable journal. The journal brackets
each reservation and saved receipt with guard(key, "before"/"after"). Never use
this adapter to retry a reservation. There is no standalone command.
"""
from __future__ import annotations

import hashlib
import http.client
import ipaddress
import json
import os
from pathlib import Path
import re
import signal
import socket
import subprocess
import sys
import threading
import time
import xml.etree.ElementTree as ET

from design10 import schedule
from forms10 import contract09, encode, sha

ROOT = Path(__file__).resolve().parents[2]
BASE = ROOT / "runtime/foundations/09"
LAB = ROOT / "runtime/foundations/10"
FROZEN = "8b93f05a31beb0823b7f311e6eb2d8239aacb5510089d7f09ec5b304166eff28"
MODEL, DIGEST = contract09.MODEL, contract09.DIGEST
NS = 10**9
INTERVAL = NS // 5
LIMIT = 1 << 20
SLOTS = {slot["key"]: slot["seed"] for slot in schedule()}


def require(ok, why):
    if not ok:
        raise RuntimeError(why)


def packet(messages, seed):
    return encode(dict(model=MODEL, messages=messages,
                       options=dict(temperature=.2, top_p=.9, num_ctx=16384, num_predict=2048, seed=seed),
                       stream=False, keep_alive="15m", think=False))


def pilot_bytes():
    return packet([dict(role="system", content="일반 글쓰기 점검입니다. 요청한 글만 작성하세요."),
                   dict(role="user", content="계절에 따라 달라지는 숲의 소리와 향기를 주제로 "
                        "한국어 산문 한 편을 공백 포함 900~1100자로 쓰세요.")], 101)


def request_ok(key, raw):
    if key == "pilot":
        return raw == pilot_bytes()
    if key not in SLOTS or type(raw) is not bytes or len(raw) > 32768:
        return False
    msgs = json.loads(raw)["messages"]
    return (type(msgs) is list and len(msgs) == 2 and
            all(set(m) == {"role", "content"} and m["role"] == r and
                type(m["content"]) is str and m["content"].strip()
                for m, r in zip(msgs, ("system", "user"))) and
            sum(len(m["content"].encode()) for m in msgs) + 256 + 2048 < 16384 and
            packet(msgs, SLOTS[key]) == raw)


def model_ok(item, loaded=True):
    require(item["name"] == MODEL and item["digest"] == DIGEST and
            item["details"]["quantization_level"] == "Q4_K_M", "model identity")
    if loaded:
        require(item["context_length"] == 16384 and item["size_vram"] > 0, "loaded model")


def discovery(log, uid, loaded):
    entries = [line for line in log.splitlines() if 'msg="inference compute"' in line]
    require(len(entries) == 1 and "library=CUDA " in entries[0] and
            "filter_id=" + uid + " " in entries[0] and "default context" in log,
            "expected exactly the assigned CUDA device")
    require("using device Vulkan" not in log and "library=Vulkan" not in log,
            "unexpected backend")
    if loaded:
        require("offloaded 65/65 layers to GPU" in log and "using device CUDA0" in log,
                "incomplete CUDA offload")
    return entries[0]


def check_devices(devices, uid, baseline=None):
    """A stable baseline may include the desktop graphics contexts on the host."""
    require(len(devices) == 2 and uid in devices, "missing or extra device")
    for name, gpu in devices.items():
        require(0 <= gpu["util"] <= 100 and gpu["mib"] >= 0, "invalid sample")
        if baseline is None:
            require(not gpu["compute"], "existing compute allocation")
        else:
            require(name in baseline and gpu["graphics"] == baseline[name]["graphics"],
                    "device identity or graphics occupancy changed")
            if name != uid:
                require(not gpu["compute"] and gpu["mib"] == baseline[name]["mib"],
                        "unexpected occupancy on the second device")


def returned_to_baseline(devices, baseline, listener, remaining):
    return (listener is None and not remaining and devices.keys() == baseline.keys() and
            all(not card["compute"] and card["graphics"] == baseline[name]["graphics"]
                and card["mib"] <= baseline[name]["mib"] for name, card in devices.items()))


def verify_gap(previous, row):
    a, b = row["start_ns"], row["at_ns"]
    require(a <= row["device_start_ns"] <= row["device_ns"] <= b and b-a <= NS,
            "incomplete or slow device query")
    if previous:
        require(previous["at_ns"] <= a and all(0 < row[k]-previous[k] <= NS
                for k in ("start_ns", "device_start_ns", "device_ns", "at_ns")), "device sample gap")


def evidence(rows, start, sent, headers, end, runner):
    """Only complete, loaded observations strictly inside the response wait count.

    All clocks are monotonic nanoseconds. The post window cannot rescue a missed
    in-flight sample. This check applies to the pilot and first generation after
    a fresh, non-generating reload.
    """
    require(rows and start <= sent < headers <= end and runner, "request interval")
    prev, positive, resident = None, [], False
    gaps = {"before": [], "during": [], "after": []}
    for row in rows:
        verify_gap(prev, row)
        a, b = row["start_ns"], row["at_ns"]
        if prev:
            p = prev["device_ns"]
            for name, inside in (("before", p < sent), ("during", b >= sent and p < end),
                                 ("after", b >= end)):
                if inside:
                    gaps[name].append(row["device_ns"]-p)
        if row["loaded"]:
            require(row["runner"] == runner, "unverified inference child")
            resident = True
            if sent < a and b < headers and row["util"] > 0:
                positive.append(row)
        else:
            require(not resident, "resident model disappeared")
        prev = row
    require(start - rows[0]["at_ns"] >= 3*NS, "short pre-window")
    require(rows[-1]["start_ns"] - end >= 5*NS, "short post-window")
    require(positive, "no simultaneous loaded runner and positive utilization while awaiting reply")
    return dict(positive=len(positive), witness=positive[0], samples=len(rows),
                before_ns=start-rows[0]["at_ns"], after_ns=rows[-1]["start_ns"]-end,
                max_gap_ns={k: max(v) for k, v in gaps.items()}, target_ns=INTERVAL)


def _owned(path):
    require(path.resolve(strict=True) == path and path.stat().st_uid == os.getuid(),
            "unknown path or owner")
    return path


def _read(path, limit=8*LIMIT):
    require(_owned(path).is_file() and path.stat().st_size <= limit, "oversized file")
    return path.read_bytes()


def _hash(path):
    result = hashlib.sha256()
    with _owned(path).open("rb") as file:
        for block in iter(lambda: file.read(4*LIMIT), b""):
            result.update(block)
    return result.hexdigest()


def _save(path, obj):
    raw = encode(obj)
    with path.open("xb", buffering=0) as out:
        require(out.write(raw) == len(raw), "short write")
        os.fsync(out.fileno())
    fd = os.open(path.parent, os.O_DIRECTORY | os.O_RDONLY | os.O_NOFOLLOW)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)
    return sha(raw)


def _service_path(folder):
    safe = r"[A-Za-z0-9][A-Za-z0-9_.-]{0,100}"
    require(isinstance(folder, Path) and folder.is_relative_to(LAB) and
            len(folder.relative_to(LAB).parts) == 4 and
            folder.parent.parts[-2:] == ("phase2", "service") and
            re.fullmatch(safe, folder.name) and re.fullmatch(r"s10-[0-9]{8}-p[0-9]{2}", folder.parents[2].name),
            "private service directory")
    _owned(folder.parent)
    return folder


def _equipment():
    """Read the previous pin before loading its definitions. Live authorization only."""
    frozen = _read(BASE/"freeze/prepared.json")
    require(sha(frozen) == FROZEN and _read(BASE/"freeze/prepared.sha256").decode().strip() == FROZEN,
            "study 9 pin")
    doc = json.loads(frozen)
    src = ROOT/"experiments/foundation09"
    for fn in ("live09.py", "compat09.py", "contract09.py", "collector09.py", "linux09.py"):
        path = src/fn
        require(sha(_read(path)) == doc["source"][str(path.relative_to(ROOT))], "adapter source drift")
    sys.path.insert(0, str(src))
    try:
        import live09 as old
    finally:
        del sys.path[0]
    require(Path(old.__file__) == src/"live09.py" and old.LAB == BASE, "adapter path")
    env, cfg = doc["environment"], old.config()
    require(cfg == env["service"] and cfg["CUDA_VISIBLE_DEVICES"] == env["hardware"]["uuid"]
            and cfg["OLLAMA_HOST"] == f"{old.HOST}:{old.PORT}"
            and ipaddress.IPv4Address(old.HOST).is_loopback, "assignment changed")
    require(old.MODELS == BASE/"models" and _owned(old.MODELS).is_dir() and
            _owned(old.TOOLS).is_dir() and cfg["OLLAMA_VULKAN"] == "0", "dedicated installation")
    old.cuda_only()
    for path in (old.EXE, old.TOOLS/"lib/ollama/llama-server"):
        require(_hash(path) == env["tools"][str(path.relative_to(BASE))], "tool drift")
    manifest = _read(old.MODELS/"manifests/registry.ollama.ai/library/qwen3.5/27b")
    require(sha(manifest) == DIGEST, "manifest drift")
    model = json.loads(manifest)
    for part in [model["config"], *model["layers"]]:
        require(re.fullmatch("sha256:[a-f0-9]{64}", part["digest"]), "blob digest")
        blob = old.MODELS/"blobs"/part["digest"].replace(":", "-")
        require(_owned(blob).stat().st_size == part["size"] and
                _hash(blob) == part["digest"][7:], "model drift")
    return old, env


def _listener(old):
    lines = subprocess.check_output(["/usr/bin/ss", "-H", "-lntp", f"sport = :{old.PORT}"],
                                    timeout=3, text=True).splitlines()
    if not lines:
        return None
    require(len(lines) == 1 and lines[0].split()[3] == f"{old.HOST}:{old.PORT}",
            "unexpected listener")
    owners = re.findall(r"pid=(\d+)", lines[0])
    require(len(owners) == 1, "listener ownership unknown")
    return int(owners[0])


def _process(pid):
    root = Path("/proc", str(pid))
    require(pid > 1 and root.stat().st_uid == os.getuid(), "foreign process")
    fields = (root/"stat").read_text().rsplit(")", 1)[1].split()
    return dict(pid=pid, parent=int(fields[1]), start_ticks=int(fields[19]),
                exe=str((root/"exe").resolve(strict=True)))


def _number(item, path, unit):
    text = item.findtext(path, "").strip()
    require(re.fullmatch(r"\d+\s*" + unit, text), "missing device counter")
    return int(text[:-len(unit)])


def _devices():
    raw = subprocess.check_output(["/usr/bin/nvidia-smi", "-q", "-x"], timeout=1)
    return parse_devices(raw)


def parse_devices(raw):
    devices = {}
    for card in ET.fromstring(raw).findall("gpu"):
        name = card.findtext("uuid")
        require(name and name not in devices and card.find("processes") is not None and
                not card.findtext("processes", "").strip(),
                "incomplete device inventory")
        gpu = dict(mib=_number(card, "fb_memory_usage/used", "MiB"),
                   util=_number(card, "utilization/gpu_util", "%"), compute={}, graphics=[])
        for p in card.findall("processes/process_info"):
            pid, kind = int(p.findtext("pid")), p.findtext("type")
            if kind == "G":
                gpu["graphics"].append(pid)
            else:
                require(kind == "C" and pid not in gpu["compute"], "ambiguous allocation")
                gpu["compute"][pid] = _number(p, "used_memory", "MiB")
        gpu["graphics"].sort()
        devices[name] = gpu
    return devices


class Live:
    """Single-threaded journal adapter plus independent device observer.

    Use one new folder per launch. A resumed journal needs the first successful
    pilot folder and a separate receipt/chain comparison by the caller.
    """
    def __init__(self, folder, *, allowed, progress, pilot_key="pilot", prior=None):
        require(pilot_key == "pilot" and callable(allowed) and callable(progress), "guard setup")
        self.folder, self.allowed, self.progress, self.prior = folder, allowed, progress, prior
        self.proc = self.owner = self.runner = self.baseline = self.failure = None
        self.window = self.request = self.pending = self.watch = self.signal_fd = self.active = None
        self.stop = threading.Event()
        self.rows, self.sent = [], set()
        self.posts = 0
        self.ready = self.open = False

    def _authorized(self):
        require(self.allowed() is True, "no current exclusive authorization")

    def _health(self):
        if self.failure:
            raise RuntimeError("device monitor stopped") from self.failure
        require(self.watch and self.watch.is_alive() and not self.stop.is_set(), "monitor inactive")
        if self.rows:
            require(time.monotonic_ns()-self.rows[-1]["device_ns"] <= NS, "stale monitor")

    def _wait(self, deadline_ns):
        while not self.rows or self.rows[-1]["start_ns"] < deadline_ns:
            self._health()
            time.sleep(.02)
        self._health()

    def _identity(self, port=True):
        pid = self.proc.pid
        require(self.proc.poll() is None and _process(pid) == self.owner, "service identity lost")
        root = Path("/proc", str(pid))
        require((root/"cmdline").read_bytes().split(b"\0")[:2] ==
                [os.fsencode(self.old.EXE), b"serve"], "unexpected service command")
        env = (root/"environ").read_bytes().split(b"\0")
        require(all(os.fsencode(k+"="+v) in env for k, v in self.env.items()) and
                (root/"fd/2").resolve(strict=True) == self.folder/"serve.log",
                "service environment or log changed")
        if port:
            require(_listener(self.old) == pid, "port owner changed")

    def _child(self, pid):
        require(pid != self.owner["pid"], "inference cannot be the service")
        first = proc = _process(pid)
        valid = (str(self.old.EXE), str(self.old.TOOLS/"lib/ollama/llama-server"))
        for _ in range(6):
            require(proc["exe"] in valid and proc["start_ticks"] >= self.owner["start_ticks"],
                    "unexpected compute executable")
            if proc["parent"] == self.owner["pid"]:
                require(_process(proc["parent"]) == self.owner, "service ancestry")
                return first
            proc = _process(proc["parent"])
        raise RuntimeError("unowned compute allocation")

    def _http(self, endpoint, body=None):
        """A single pinned socket, no redirects, proxy lookup, retries or fallback."""
        from dispatch10 import Lost
        require((endpoint in ("ps", "tags", "version") and body is None)
                or (endpoint == "chat" and type(body) is bytes), "unknown endpoint")
        self._identity()
        client = http.client.HTTPConnection(self.old.HOST, self.old.PORT, timeout=100 if body else 2)
        client.auto_open = 0
        sent, status, raw, timer = False, None, b"", None
        try:
            client.connect()
            sock = client.sock
            require(sock.getpeername()[:2] == (self.old.HOST, self.old.PORT), "unexpected peer")
            self._identity()
            if body:
                def abort():
                    try:
                        sock.shutdown(socket.SHUT_RDWR)
                    except OSError:
                        pass
                timer = threading.Timer(100, abort)
                timer.daemon = True
                timer.start()
                self.active = sock
                self._health()
                self._authorized()
                self.window.update(start=time.monotonic_ns(), wall_ns=time.time_ns())
                client.request("POST", "/api/chat", body, {"Content-Type": "application/json"})
                sent = True
                self.posts += 1
                self.window["sent"] = time.monotonic_ns()
            else:
                client.request("GET", "/api/"+endpoint)
            with client.getresponse() as reply:
                if body:
                    self.window["headers"] = time.monotonic_ns()
                status, length = reply.status, reply.length
                raw = reply.read(LIMIT+1)
                if status != 200 or not raw or len(raw) > LIMIT or length not in (None, len(raw)):
                    if body:
                        raise Lost(status=status, raw=raw)
                    raise RuntimeError("incomplete state or HTTP failure")
                return raw if body else json.loads(raw)
        except (http.client.HTTPException, OSError) as exc:
            if sent:
                raise Lost(status=status, raw=getattr(exc, "partial", raw)) from exc
            raise
        finally:
            if body and sent:
                self.window["end"] = time.monotonic_ns()
            if timer:
                self.active = None
                timer.cancel()
            client.close()

    def _snapshot(self, api):
        start, runner = time.monotonic_ns(), self.runner
        # Query /ps first. The independent device sample must follow confirmation
        # of actual residency, not just an allocation seen during initial loading.
        ps = self._http("ps")["models"] if api else []
        require(len(ps) <= 1, "multiple residents")
        if ps:
            model_ok(ps[0])
        device_start = time.monotonic_ns()
        devices = _devices()
        device_time = time.monotonic_ns()
        check_devices(devices, self.uid, self.baseline)
        gpu = devices[self.uid]
        owners = []
        for pid, mib in gpu["compute"].items():
            require(self.owner, "compute outside service lifetime")
            if pid == self.owner["pid"]:
                require(not ps and mib <= 16 and _process(pid) == self.owner,
                        "unexpected service allocation")
            else:
                owners.append(self._child(pid))
        child = None
        if ps:
            require(len(owners) == 1 and gpu["compute"][owners[0]["pid"]] > 0 and
                    gpu["mib"] > self.baseline[self.uid]["mib"], "unverified resident process")
            child = owners[0]
        if runner and api:
            require(child == runner, "inference child disappeared or changed")
        return dict(start_ns=start, device_start_ns=device_start, device_ns=device_time,
                    at_ns=time.monotonic_ns(), wall_ns=time.time_ns(), devices=devices,
                    loaded=bool(ps), ps=ps, runner=child, owners=owners, util=gpu["util"])

    def _monitor(self):
        try:
            with (self.folder/"monitor.jsonl").open("xb", buffering=0) as out:
                while not self.stop.is_set():
                    row = self._snapshot(self.open)
                    row["key"] = self.pending
                    payload = encode(row)+b"\n"
                    require(out.write(payload) == len(payload), "incomplete sample log")
                    verify_gap(self.rows[-1] if self.rows else None, row)
                    self.rows.append(row)
                    remaining = (row["start_ns"] + INTERVAL - time.monotonic_ns())/NS
                    self.stop.wait(max(0, remaining))
                os.fsync(out.fileno())
        except BaseException as exc:
            self.failure = exc
            active = self.active
            if active is not None:
                try:
                    active.shutdown(socket.SHUT_RDWR)
                except OSError:
                    pass
            _save(self.folder/"monitor-failure.json", dict(error=str(exc), wall_ns=time.time_ns()))

    def _check(self, loaded):
        self._authorized()
        self._health()
        self._identity()
        self.old.cuda_only()
        require(not any(_owned(self.empty).iterdir()) and self.old.config() == self.frozen["service"],
                "device configuration drift")
        sample = self._snapshot(True)
        require(sample["loaded"] == loaded, "resident state")
        if not loaded:
            require(not sample["devices"][self.uid]["compute"], "unexpected allocation")
        log = _read(self.folder/"serve.log", 32*LIMIT).decode(errors="replace")
        entry = discovery(log, self.uid, loaded)
        require(len(re.findall(r'POST\s+"/api/chat"', log)) == self.posts, "unexpected chat count")
        self._health()
        return dict(sample=sample, entry=entry, posts=self.posts)

    def _launch(self):
        self._authorized()
        require(hasattr(os, "pidfd_open") and hasattr(signal, "pidfd_send_signal"),
                "safe process ownership checks unavailable")
        require(_listener(self.old) is None, "occupied port")
        self.empty = self.folder/"empty"
        for name in ("home", "cache", "tmp", "empty"):
            (self.folder/name).mkdir(mode=0o700)
        service = dict(self.frozen["service"], VK_DRIVER_FILES=str(self.empty))
        self.env = dict(HOME=str(self.folder/"home"), TMPDIR=str(self.folder/"tmp"),
                        XDG_CACHE_HOME=str(self.folder/"cache"), CUDA_CACHE_PATH=str(self.folder/"cache"),
                        LANG="C.UTF-8", PATH="/usr/bin:/bin", OLLAMA_NOPRUNE="1",
                        NEUROBUILD_GPU_INDEX=str(self.index),
                        NEUROBUILD_OLLAMA_URL="http://"+service["OLLAMA_HOST"], **service)
        self._health()
        with (self.folder/"serve.log").open("xb") as log:
            self.proc = subprocess.Popen([self.old.EXE, "serve"], env=self.env, cwd=self.folder/"home",
                                         stdout=log, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL,
                                         start_new_session=True)
        self.owner = _process(self.proc.pid)
        self.signal_fd = os.pidfd_open(self.proc.pid)
        require(self.owner["exe"] == str(self.old.EXE) and self.owner["parent"] == os.getpid(),
                "service parent or executable")
        for _ in range(120):
            self._health()
            self._identity(port=False)
            pid = _listener(self.old)
            require(pid in (None, self.proc.pid), "unowned listener")
            if pid and b"default context" in _read(self.folder/"serve.log"):
                break
            time.sleep(.2)
        else:
            raise RuntimeError("CUDA discovery timeout")
        self._wait(self.rows[0]["at_ns"] + 3*NS)
        self.open = True
        require(self._http("version")["version"] == self.old.VERSION, "unexpected daemon version")
        tag, = [item for item in self._http("tags")["models"] if item["name"] == MODEL]
        model_ok(tag, loaded=False)
        require(tag["size"] == self.frozen["identity"]["bytes"], "model size")
        _save(self.folder/"discovery.json", dict(owner=self.owner, service=self.env, model=tag,
                                                 version=self.old.VERSION, **self._check(False)))

    def _prior(self):
        folder = _service_path(self.prior)
        require(folder.parent == self.folder.parent, "pilot from another run")
        proof = _read(folder/"pilot.json")
        release = json.loads(_read(folder/"released.json"))
        require(sha(proof) == json.loads(_read(folder/"pilot.sha256")) == release["pilot_sha256"]
                and release["returned"] is True and release["pending"] != "pilot", "unverified prior service")
        pilot = json.loads(proof)
        require(pilot["uid"] == self.uid and pilot["request_sha256"] == sha(pilot_bytes())
                and re.fullmatch("[0-9a-f]{64}", pilot["response_sha256"])
                and pilot["proof"]["positive"] > 0, "incomplete prior pilot")
        return sha(proof)

    def _reload(self):
        self.window = {}
        body = encode(dict(model=MODEL, messages=[], stream=False, keep_alive="15m",
                           options={"num_ctx": 16384}))
        _save(self.folder/"reload-request.json", json.loads(body))
        result = json.loads(self._http("chat", body))
        _save(self.folder/"reload-response.json", result)
        require(result["model"] == MODEL and result["done"] is True and result["done_reason"] == "load" and
                not result.get("eval_count") and not result.get("prompt_eval_count") and
                not result.get("message", {}).get("content"), "reload generated output")
        state = self._check(True)
        self.runner = state["sample"]["runner"]
        _save(self.folder/"reload.json", dict(prior=self.pilot_sha256, clock=self.window, **state))

    def __enter__(self):
        self._authorized()
        require(self.watch is None, "one use only")
        _service_path(self.folder).mkdir(mode=0o700)
        self.old, self.frozen = _equipment()
        self.uid = self.frozen["hardware"]["uuid"]
        self.pilot_sha256 = self._prior() if self.prior is not None else None
        self._authorized()
        require(_listener(self.old) is None, "service already present")
        gpu = self.old.device()
        self.index = gpu["index"]
        require(all(gpu[k] == v for k, v in self.frozen["hardware"].items() if k != "index"),
                "GPU identity or driver mismatch")
        self.baseline = _devices()
        check_devices(self.baseline, self.uid)
        _save(self.folder/"before.json", dict(wall_ns=time.time_ns(), gpu=gpu, devices=self.baseline))
        self.watch = threading.Thread(target=self._monitor, name="device-guard", daemon=True)
        self.watch.start()
        try:
            self._wait(0)
            self._launch()
            if self.prior is not None:
                self._reload()
            return self
        except BaseException:
            self.close()
            raise

    def guard(self, key, phase):
        """Before reservation and after persistence. A failed check is terminal."""
        require((key == "pilot" or key in SLOTS) and self.open, "unknown key or inactive guard")
        if phase == "before":
            require(self.pending is None and key not in self.sent, "unresolved or repeated key")
            require((key == "pilot") == (self.pilot_sha256 is None), "pilot sequence")
            self.pending = key
            self.request = self.window = None
            check = self._check(self.runner is not None)
            _save(self.folder/(key+"-before.json"), check)
        else:
            require(phase == "after" and key == self.pending and self.request is not None,
                    "missing receipt or wrong guard order")
            self._after(key)
            self.pending = None
        return True

    def transport(self, key, raw):
        require(self.open and key == self.pending and key not in self.sent and request_ok(key, raw),
                "unreserved or changed request")
        self.sent.add(key)
        self.window = {}
        response = self._http("chat", raw)
        # Return bytes immediately. Evidence checks take place only once the
        # caller has persisted the response, even in the event of a guard trip.
        self.request = (raw, response)
        return response

    def _after(self, key):
        raw, response = self.request
        if not self.ready:
            self._wait(self.window["end"] + 5*NS)
        check = self._check(True)
        self.runner = check["sample"]["runner"]
        record = dict(uid=self.uid, request_sha256=sha(raw), response_sha256=sha(response),
                      clock=self.window, **check)
        if not self.ready:
            record["proof"] = evidence(self.rows[:], self.window["start"], self.window["sent"],
                                       self.window["headers"], self.window["end"], self.runner)
            if key == "pilot":
                msg = json.loads(response)
                require(msg["model"] == MODEL and msg["done"] is True and msg["done_reason"] == "stop"
                        and msg["eval_count"] > 0 and msg["message"]["role"] == "assistant"
                        and msg["message"]["content"].strip() and not msg["message"].get("thinking"),
                        "pilot incomplete")
                self.pilot_sha256 = _save(self.folder/"pilot.json", record)
                _save(self.folder/"pilot.sha256", self.pilot_sha256)
            self.ready = True
        _save(self.folder/(key+"-after.json"), record)
        self._health()

    def _shutdown(self):
        if self.proc is None or self.proc.poll() is not None:
            return
        self._identity(port=False)
        require(self.owner["parent"] == os.getpid() and self.owner["exe"] == str(self.old.EXE),
                "cannot establish service ownership")
        # A pidfd can never target an unrelated process after PID reuse.
        if self.signal_fd is None:
            # A launch failure before acquiring the pidfd. The unreaped child
            # is still pinned by its Popen object and ownership was rechecked.
            self.proc.terminate()
        else:
            signal.pidfd_send_signal(self.signal_fd, signal.SIGTERM)
        self.proc.wait(timeout=45)

    def close(self):
        self.open = False
        self.stop.set()
        self.watch.join()
        try:
            try:
                self.progress("release", 0, 1)
            finally:
                self._shutdown()
        finally:
            if self.signal_fd is not None:
                os.close(self.signal_fd)
                self.signal_fd = None
        if self.pending is not None:
            _save(self.folder/"pending.json", dict(key=self.pending, window=self.window))
        pids = sorted({item["pid"] for item in (self.owner, self.runner) if item} |
                      {item["pid"] for row in self.rows for item in row["owners"]})
        for _ in range(50):
            devices = _devices()
            remaining = [pid for pid in pids if Path("/proc", str(pid)).exists()]
            returned = returned_to_baseline(devices, self.baseline, _listener(self.old), remaining)
            if returned:
                break
            time.sleep(.2)
        _save(self.folder/"released.json",
              dict(wall_ns=time.time_ns(), devices=devices, returned=returned, pids=pids,
                   pending=self.pending, pilot_sha256=self.pilot_sha256,
                   samples=len(self.rows), monitor_ok=self.failure is None))
        require(returned, "service, inference process or VRAM still present")
        self.progress("release", 1, 1)
        if self.failure:
            raise RuntimeError("device monitor failed") from self.failure

    def __exit__(self, typ, value, tb):
        self.close()
        if typ is None:
            require(self.pending is None, "post-receipt device evidence incomplete")
