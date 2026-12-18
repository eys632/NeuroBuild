"""Instrumented W2 Windows service. No generation or arbitrary POST interface."""
from collections import deque
from contextlib import contextmanager
import ctypes as c
import hashlib
import http.client
import os
from pathlib import Path
import re
import socket
import threading
import time

from core import (LAB, W1, NS, dw, require, private, create, put, data, profile, read,
                  digest, now, encode, decode, file_hash, w1_idle)
from observe import Sensors, processes, image
from policy import (Family, reviewed, audit_external, race_allowed, check_row, residency,
                    limits, returned, DESKTOP)
from prepare_win import IMAGE, TAG
from service_win import model, HOST
from probe import backend
from w2 import admission, generation, return_check


def survey():
    """Create fresh private inventory, no service or HTTP."""
    cfg = profile()
    require(dw.listener(cfg["port"]) is None, "occupied private port")
    folder = create(LAB/f"review-{time.time_ns()}")
    sensor = Sensors(cfg)
    rows, roster = [], {}
    try:
        for _ in range(64):
            time.sleep(.15)
            row, table = sensor.sample()
            row["end"] = now()
            check_row(rows[-1] if rows else None, row)
            rows.append(row)
            for pid, entry in row["identities"].items():
                if pid in (os.getpid(),sensor.inv.proc.pid):
                    require(not row["engine"].get(pid) and pid not in row["card"]["compute"],
                            "active observer")
                    continue
                require(entry, "unknown background")
                if pid not in roster:
                    roster[pid] = dict(entry=entry, path=image(pid,entry))
                require(entry == roster[pid]["entry"], "unstable review")
        for pid,item in roster.items():
            require(processes().get(pid) == item["entry"], "changed background")
            path = item["path"]
            item.update(sha=file_hash(Path(path)) if path != "kernel" else None,
                        activity=sorted({k for r in rows for k in r["engine"].get(pid,{})}),
                        compute=sum(pid in r["card"]["compute"] for r in rows),
                        graphics=sum(pid in r["card"]["graphics"] for r in rows))
            print(item["entry"][-1], item["activity"], item["compute"],item["graphics"])
        sha = put(folder/"roster.json",roster)
        print(folder.name, sha, limits(rows))
    finally:
        sensor.close()
        put(folder/"survey.json",rows)


def verify_extra(pid,item,table,signatures):
    """Only two OS roles separately reviewed today. Never infer a role by name alone."""
    entry = tuple(item["entry"])
    path = Path(item["path"])
    root = Path(os.environ["ProgramFiles"])
    if entry[3].lower() == "tabtip.exe":
        valid = path == root/"Common Files/microsoft shared/ink/TabTip.exe"
    else:
        valid = (entry[3].lower() == "yourphoneappproxyhost.exe" and
                 path.parent.parent == root/"WindowsApps" and
                 path.parent.match("Microsoft.YourPhone_*__8wekyb3d8bbwe"))
    require(valid and not item["activity"] and item["graphics"] == item["compute"] == 64
            and table.get(pid)==entry and image(pid,entry)==str(path)
            and signatures.get(entry[3])==item["sha"]==file_hash(path), "unverified OS identity")
    return entry


def roster(name, sha, signatures):
    require(re.fullmatch(r"review-[0-9]+", name), "invalid review")
    path = private(LAB/name/"roster.json")
    require(file_hash(path) == sha and 0 <= time.time()-path.stat().st_mtime < 3600,
            "missing or stale review")
    catalog = data(path)
    checked = reviewed(catalog)
    table = processes()
    for key,item in catalog.items():
        require(set(item["activity"]) <= {"3D","Copy"} and
                item["compute"] <= item["graphics"], "unreviewed desktop work")
        if item["entry"][3].lower() not in DESKTOP:
            checked[int(key)] = verify_extra(int(key),item,table,signatures)
    return checked


# Adapted from the pinned technical service. Local paths are W2-only.
@contextmanager
def model_view(directory):
    """Isolate Ollama-generated metadata without duplicating any weight file.

    Only the pinned manifest is copied. Hold Windows deny-write/delete handles
    for every blob through Job termination. Never traverse a link for cleanup.
    """
    import _winapi
    import stat
    root = directory/"models"
    tag = root/TAG
    private(tag.parent).mkdir(parents=True)
    put(tag, read(IMAGE/"models"/TAG))
    source, junction = IMAGE/"models/blobs", root/"blobs"
    private(junction)
    require(not junction.exists() and not junction.is_symlink(), "view exists")
    handles = []
    create = dw._kernel("CreateFileW", c.c_wchar_p, dw.U, dw.U, dw.H, dw.U, dw.U, dw.H,
                        result=dw.H)
    try:
        for path in source.iterdir():
            h = create(str(path), 0x80000000, 1, None, 3, 0x80, None)
            require(h not in (None, dw.H(-1).value), "blob read guard unavailable")
            handles.append(h)
        require(len(handles) == 6, "wrong pinned store")
        _winapi.CreateJunction(str(source), str(junction))
        try:
            require(junction.resolve(strict=True) == source, "wrong blob view")
            yield
        finally:
            require(private(root) == root and junction.parent == root
                    and junction.lstat().st_reparse_tag == stat.IO_REPARSE_TAG_MOUNT_POINT
                    and junction.resolve(strict=True) == source, "refuse to detach unknown view")
            os.rmdir(junction)  # Windows junction only, never recursive
    finally:
        for h in handles:
            dw._close(h)


def environment(directory, cfg):
    home, cache, tmp, empty = [directory / part for part in ("home","cache","tmp","empty")]
    for path in (home, cache, tmp, empty):
        private(path).mkdir()
    system = os.environ["SystemRoot"]
    return dict(SystemRoot=system, WINDIR=system, PATH=str(Path(system)/"System32"),
                HOME=str(home), USERPROFILE=str(home), APPDATA=str(home), LOCALAPPDATA=str(home),
                TEMP=str(tmp), TMP=str(tmp), CUDA_CACHE_PATH=str(cache),
                CUDA_VISIBLE_DEVICES=cfg["gpu_uuid"], OLLAMA_MODELS=str(directory/"models"),
                OLLAMA_HOST=f"{HOST}:{cfg['port']}", OLLAMA_NO_CLOUD="1", OLLAMA_NOPRUNE="1",
                OLLAMA_NUM_PARALLEL="1", OLLAMA_MAX_LOADED_MODELS="1", OLLAMA_CONTEXT_LENGTH="16384",
                OLLAMA_DEBUG_LOG_REQUESTS="0", OLLAMA_VULKAN="0", VK_DRIVER_FILES=str(empty),
                VK_ICD_FILENAMES=str(empty))



def memory_mib():
    fields = (dw.Q*16)()
    dw.U.from_buffer(fields).value = 80
    current = dw._kernel("GetCurrentProcess", result=dw.H)()
    dw._ok(dw._kernel("K32GetProcessMemoryInfo", dw.H, dw.H, dw.U)(current,fields,80))
    return fields[2]/2**20


class Device:
    def __init__(self, folder, cfg, known, prior_delta):
        self.folder, self.cfg, self.bg = folder, cfg, known
        self.port, self.delta = cfg["port"], prior_delta
        self.log = folder/"child.log"
        self.guard, self.halt = threading.RLock(), threading.Event()
        self.failure = self.worker = self.sensors = self.trace = self.job = None
        self.sock = self.t0 = self.runner = self.pending = None
        self.rows = deque(maxlen=1300)
        self.stage = "idle"
        self.count = 0
        self.sha = hashlib.sha256()
        self.traces = []
        self.pilot = None

    def health(self):
        require(not self.failure and self.worker and self.worker.is_alive()
                and not self.halt.is_set() and now()-self.rows[-1]["end"] < NS,
                self.failure or "stale or stopped monitor")

    def connect(self, timeout=100):
        require(dw.listener(self.port) == self.job.pid, "lost listener")
        conn = http.client.HTTPConnection(HOST,self.port,timeout=timeout)
        conn.auto_open = 0
        try:
            conn.connect()
            require(conn.sock.getpeername()[:2] == (HOST,self.port)
                    and dw.listener(self.port) == self.job.pid, "service peer changed")
            return conn
        except BaseException:
            conn.close()
            raise

    def http(self, endpoint):
        require(endpoint in ("ps","tags","version"), "unknown GET")
        client = self.connect(.8)
        try:
            client.request("GET","/api/"+endpoint)
            with client.getresponse() as response:
                raw = response.read(1048577)
                require(response.status == 200 and 0 < len(raw) <= 1048576, "invalid GET")
                return decode(raw)
        finally:
            client.close()

    def sample(self, released=False):
        job = self.job if not released else None
        first = now()
        before = job.family() if job else {}
        row, table = self.sensors.sample()
        row.update(start=first, stage=self.stage, runner=self.runner, pending_post=self.pending)
        try:
            require((W1/"gpu.lock").exists() and (LAB/"gpu.lock").exists(), "missing GPU lock")
            w1_idle()
            owners = job.family() if job else {}
            stale = set(row["identities"]).intersection(before)-owners.keys()
            if stale:
                # No substitution for this sample. Retain it as query skew and
                # immediately establish departure. A pinned runner may never vanish.
                self.traces.append(row.copy())
                time.sleep(.025)
                row2, table = self.sensors.sample()
                require(all(race_allowed(p, before, job, self.runner, row2["identities"])
                            for p in stale), "unverified GPU exit")
                # The OS table is read after NVML. Retain missing entries
                # verbatim in the skew trace and check all other PIDs too.
                observed = dict(row["identities"])
                for p in stale:
                    if observed[p] is None:
                        observed[p] = job.births[p]
                audit_external(dict(row, identities=observed), self.bg, {**before, **owners},
                               self.observers)
                owners = job.family()
                row2.update(start=first, stage=self.stage, runner=self.runner, pending_post=self.pending,
                            departed_job=sorted(stale))
                row = row2
            row.update(owners=owners, listener=dw.listener(self.port))
            exits = []
            if self.rows and self.job:
                previous = self.rows[-1]
                for p in set(row["departed"]).intersection(previous["owners"]):
                    if (p in previous["engine_pids"] and p not in row["identities"]
                            and p != self.job.pid and previous["owners"][p]["exe"] in
                            (self.job.runner.name, self.job.exe.name)
                            and self.job.dead(p)):
                        exits.append(p)
            audit_external(row, self.bg, owners, self.observers, exits)
            if job:
                require(row["listener"] == job.pid or
                        (self.stage == "discovery" and row["listener"] is None), "listener anomaly")
            if job and self.runner:
                row["ps"] = self.http("ps")["models"]
                residency(row, self.runner, self.limit["high"])
                require(set(owners).intersection(row["card"]["compute"]) == {self.runner},
                        "extra job allocation")
            row["rss_mib"] = memory_mib()
            row["seq"] = self.count
            row["end"] = now()
            check_row(None if not self.rows or released and self.rows[-1]["stage"] != "return"
                      else self.rows[-1], row)
        except BaseException as exc:
            row["failure"] = str(exc)
            raise
        finally:
            line = encode(row)
            require(self.trace.write(line) == len(line), "monitor write failed")
        self.sha.update(line)
        self.count += 1
        self.rows.append(row)
        return row


    def watch(self):
        while not self.halt.wait(.05 if self.stage == "discovery" else .12):
            with self.guard:
                try:
                    self.sample()
                    require(not self.t0 or now()-self.t0 <= 100*NS,"request timeout")
                except BaseException as exc:
                    # Latch under the same lock that protects the send boundary.
                    self.failure = str(exc) or type(exc).__name__
                    if self.sock:
                        try:
                            self.sock.shutdown(socket.SHUT_RDWR)
                        except OSError:
                            pass
                    return

    def wait(self, stamp):
        while self.rows[-1]["start"] < stamp:
            self.health()
            time.sleep(.015)
        self.health()

    def log_check(self, count):
        self.health()
        deadline = now()+NS
        while True:
            log = self.log.read_text("utf-8", errors="replace")
            if log.count('"/api/chat"') >= count or now() >= deadline:
                break
            time.sleep(.015)
        backend(log,self.cfg["gpu_uuid"],self.runner is not None,count)
        require("Ollama cloud disabled: true" in log, "cloud setting")
        if self.runner:
            require(re.search(r"llama_context: n_ctx\s*=\s*16384\b",log), "runtime context")
        self.health()

    def start(self):
        self.trace = private(self.folder/"samples.jsonl").open("xb",buffering=0)
        self.sensors = Sensors(self.cfg)
        table = processes()
        self.observers = {p:table[p] for p in (os.getpid(),self.sensors.inv.proc.pid)}
        for _ in range(64):
            time.sleep(.15)
            require(self.sample()["listener"] is None, "port in use")
        self.idle = list(self.rows)
        self.limit = admission(self.idle,self.delta,self.idle[-1])
        self.stage = "discovery"
        put(self.folder/"initial.json",dict(prior_delta=self.delta,limits=self.limit,observers=self.observers,
                                           background=self.bg))
        self.job = Family()
        self.job.spawn([str(IMAGE/"ollama/ollama.exe"), "serve"],
                       IMAGE/"ollama/lib/ollama/llama-server.exe",
                       environment(self.folder,self.cfg),self.folder/"home",self.log)
        self.sample()
        self.worker = threading.Thread(target=self.watch, daemon=True)
        self.worker.start()
        deadline = now()+35*NS
        while True:
            self.health()
            if self.rows[-1]["listener"] and "default context" in self.log.read_text("utf-8",errors="replace"):
                break
            require(now()<deadline,"CUDA discovery timeout")
            time.sleep(.04)
        self.wait(now()+3*NS)
        self.log_check(0)
        version = self.http("version")
        tags = self.http("tags")["models"]
        require(version["version"]=="0.40.21" and len(tags)==1 and not self.http("ps")["models"],
                "initial service status")
        model(tags[0],False)
        put(self.folder/"startup.json",dict(version=version,tags=tags))
        self.ready(0)

    def ready(self, n):
        self.health()
        row = self.rows[-1]
        require(dw.listener(self.port) == self.job.pid and row["listener"] == self.job.pid,
                "listener ownership")
        if n == 0:
            require(admission(self.idle,self.delta,row)==self.limit
                    and not set(row["owners"]).intersection(row["card"]["compute"]),
                    "capacity or existing allocation")
        else:
            residency(row,self.runner,self.limit["high"])
            require(n == 1 or self.pilot, "missing pilot proof")
        return row["seq"]

    def prepare(self, n):
        self.log_check(n)
        with self.guard:
            if n == 0:
                require(not self.http("ps")["models"], "pre-existing allocation")
            self.ready(n)
            self.pending = n
            self.stage = ("load","pilot")[n] if n < 2 else "main"

    def after(self, n, clock):
        self.wait(clock["end"])
        if n == 0:
            self.wait(clock["end"]+NS)
            with self.guard:
                row = self.rows[-1]
                active = set(row["owners"]).intersection(row["card"]["compute"])
                require(len(active)==1,"GPU worker count")
                pid, = active
                require(pid != self.job.pid and row["owners"][pid]["exe"] == self.job.runner.name,
                        "wrong worker executable")
                self.runner = pid
                self.stage = "loaded"
            self.wait(now()+4*NS)
        if n == 1:
            self.wait(clock["end"]+5*NS)
            with self.guard:
                window = [r for r in self.rows if r["runner"] == self.runner]
            _, self.pilot = generation(window,clock,self.runner)
        self.log_check(n+1)
        with self.guard:
            seq = self.ready(n+1)
            row = self.rows[-1]
            self.pending = None
            return dict(after=seq, runner=self.runner, pilot=self.pilot, free=row["card"]["free_mib"],
                        used=row["card"]["used_mib"], temp=row["card"]["temp"], util=row["card"]["util"])

    def close(self):
        self.halt.set()
        result = dict(errors=[], returned=False)
        if self.worker:
            self.worker.join(3)
            if self.worker.is_alive():
                result["errors"].append("watcher still active")
        if self.job:
            try:
                self.job.stop()
                result.update(empty=not self.job.pids(), births=self.job.births, races=self.job.events,
                              service=self.job.pid, runner=self.runner, pilot=self.pilot)
                self.runner, self.stage = None, "return"
                tail, since, deadline = [], None, now()+20*NS
                while now()<deadline:
                    time.sleep(.15)
                    row = self.sample(True)
                    tail.append(row)
                    if returned(row,self.limit["return_mib"],set(self.job.known)):
                        since = since or row["start"]
                        if row["end"]-since >= 3*NS:
                            break
                    else:
                        since = None
                result["release"] = return_check(tail,self.limit,set(self.job.known))
                result["returned"] = True
            except BaseException as exc:
                result["errors"].append(str(exc))
        for item in (self.job,self.sensors,self.trace):
            if item:
                try:
                    item.close()
                except BaseException as exc:
                    result["errors"].append(str(exc))
        result.update(monitor=self.failure, samples=self.count, sha=self.sha.hexdigest(),skew=self.traces,
                      port_free=dw.listener(self.port) is None)
        put(self.folder/"release.json",result)
        return result
