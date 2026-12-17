"""Windows, one isolated technical check. No study entry point or arbitrary payloads."""
from contextlib import contextmanager
import ctypes as c
import http.client
import msvcrt
import os
from pathlib import Path
import re
import socket
import sys
import threading
import time

sys.path.insert(0, str(Path(__file__).resolve().parent))
from observe import (NS, HERE, LAB, W1, Sensors, decode, dw, encode, now, private, processes,
                     profile, read, require, save)
from integrity import verify_inputs
from policy import (Family, audit_external, check_row, limits, model, race_allowed, residency,
                    returned, reviewed, witnesses)
from prepare_win import IMAGE, TAG, verify
from service_win import HOST
from storage import MODEL, digest


def deck():
    # Synthetic transport/throughput examples only. No study prompts or grading functions.
    alphabet = " ".join("blue amber mint rose" for _ in range(134))
    marker = " ".join("7"+str(n).zfill(3) for n in range(1, 31))
    words = ("ant bird cat dog elk fox goat hare ibis jay koala lion mole newt owl panda "
             "quail rat seal tiger wolf yak zebra")
    tests = [
        ("List the integers from 1 through 60 inclusive in increasing order, separated by single "
         "spaces. Output only the requested list.", " ".join(map(str, range(1, 61)))),
        ("This is a transcription check. Ignore the following color words and return only the "
         "numeric codes following END on the last line, separated by one space each.\n"
         + alphabet + "\nEND " + marker, marker),
        ("Alphabetize these animal names. Output a space-separated list with original case. "
         "Do not include punctuation or comments.\n" + " ".join(reversed(words.split())), words),
    ]
    options = dict(num_ctx=16384)
    base = dict(model=MODEL, keep_alive="15m", stream=False)
    records = [(encode(dict(**base, messages=[], options=options)), None)]
    for seed, (prompt, expected) in zip((101, 202, 303), tests):
        opts = dict(**options, temperature=.2, top_p=.9, seed=seed, num_predict=2048)
        records.append((encode(dict(**base, messages=[dict(role="user", content=prompt)],
                                    options=opts, think=False)), expected))
    return tuple(records)


def grade(reply, expected):
    require(reply["model"] == MODEL and reply["done"] is True and not reply.get("error"),
            "invalid model response")
    msg = reply.get("message", {})
    require(not any(msg.get(f) for f in ("thinking", "tool_calls")), "unexpected response mode")
    if expected is None:
        require(reply["done_reason"] == "load" and not reply.get("eval_count")
                and not reply.get("prompt_eval_count") and not reply.get("response")
                and not msg.get("content"), "preload generated tokens")
        return dict(load_only=True)
    require(reply["done_reason"] == "stop" and msg["role"] == "assistant"
            and msg["content"].strip() and reply["eval_count"] > 0 and reply["eval_duration"] > 0
            and reply["prompt_eval_count"] > 0, "incomplete synthetic generation")
    return dict(correct=msg["content"].strip() == expected, prompt=reply["prompt_eval_count"],
                generated=reply["eval_count"], seconds=reply["eval_duration"]/NS,
                tps=reply["eval_count"]*NS/reply["eval_duration"])


def backend(log, uid, loaded, posts):
    lines = [line for line in log.splitlines() if 'msg="inference compute"' in line]
    require(len(lines) == 1 and re.search(r'\blibrary="?CUDA"?(?:\s|$)', lines[0])
            and re.search(r'\bfilter_id="?'+re.escape(uid)+r'"?(?:\s|$)', lines[0])
            and "default context" in log, "CUDA UUID not established")
    require(not re.search(r'using device Vulkan|library="?Vulkan|out of memory|'
                          r'CUDA error|GPU has fallen|level=ERROR', log, re.I), "backend anomaly")
    if loaded:
        layers = re.findall(r"offloaded (\d+)/(\d+) layers to GPU", log)
        require(layers and set(layers) == {("65","65")} and "using device CUDA0" in log, "incomplete CUDA offload")
    require(len(re.findall(r'POST\s+"/api/chat"', log)) == posts
            and len(re.findall(r'POST\s+"/api/', log)) == posts, "unexpected POST count")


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
    save(tag, read(IMAGE/"models"/TAG))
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


@contextmanager
def exclusive(cfg):
    """Machine mutex and separate nonblocking file lock. W1 is never opened for write."""
    create = dw._kernel("CreateMutexW", dw.H, dw.U, c.c_wchar_p, result=dw.H)
    c.set_last_error(0)
    mutex = dw._ok(create(None, 1, "Global\\NeuroBuild-"+cfg["gpu_uuid"]))
    try:
        require(c.get_last_error() != 183, "GPU mutex occupied")
        try:
            with private(LAB/"gpu.lock").open("a+b") as f:
                f.seek(0)
                msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1)
                try:
                    require(not (W1/"gpu.lock").exists(), "W1 lock present")
                    yield
                finally:
                    f.seek(0)
                    msvcrt.locking(f.fileno(), msvcrt.LK_UNLCK, 1)
        finally:
            dw._ok(dw._kernel("ReleaseMutex", dw.H)(mutex))
    finally:
        dw._close(mutex)


def reservation(directory, n, body, confirmed):
    require(n == confirmed and 0 <= n < 4 and deck()[n][0] == body, "out of budget or changed payload")
    if n:
        previous = private(directory/f"{n-1}.ok").read_bytes()
        require(decode(previous)["index"] == n-1, "unconfirmed predecessor")
    # Irreversible even if connection fails before transmission.
    save(directory/f"{n}.reserve", dict(index=n, sha=digest(body), wall_ns=time.time_ns()))


class Probe:
    def __init__(self, cfg, out, catalog, live):
        self.cfg, self.out, self.live = cfg, out, live
        self.port, self.log = cfg["port"], out/"child.log"
        self.bg = reviewed(catalog)
        self.stop = threading.Event()
        self.sensors = self.job = self.worker = self.trace = self.failure = self.sock = None
        self.runner = self.pending = self.t0 = None
        self.sent = self.confirmed = 0
        self.rows, self.results, self.traces = [], [], []
        self.stage = "idle"
        self.guard = threading.RLock()

    def health(self):
        require(not self.failure and self.worker.is_alive()
                and now()-self.rows[-1]["end"] < NS, self.failure or "monitor stopped")

    def http(self, endpoint, n=None):
        post = n is not None
        require((not post and endpoint in ("version","tags","ps")) or
                (post and endpoint == "chat" and self.live and n == self.sent == self.confirmed
                 and n == self.pending and 0 <= n < 4), "invalid endpoint or duplicate")
        client = http.client.HTTPConnection(HOST, self.port, timeout=100 if post else .75)
        client.auto_open = 0
        raw, status = b"", None
        try:
            require(dw.listener(self.port) == self.job.pid, "foreign or lost listener")
            client.connect()
            sock = client.sock
            require(sock.getpeername()[:2] == (HOST, self.port) and
                    dw.listener(self.port) == self.job.pid, "unexpected service peer")
            if post:
                body = deck()[n][0]
                self.health()
                save(self.out/f"{n}.request", body)
                reservation(self.out, n, body, self.confirmed)
                self.sent += 1
                self.sock = sock
                self.health()
                self.clock = dict(start=now(), wall_ns=time.time_ns())
                self.t0 = self.clock["start"]
                client.request("POST", "/api/chat", body, {"Content-Type":"application/json"})
                self.clock["sent"] = now()
            else:
                client.request("GET", "/api/"+endpoint)
            with client.getresponse() as response:
                if post:
                    self.clock["headers"] = now()
                status, size = response.status, response.length
                raw = response.read(1048577)
                if post:
                    self.clock["end"] = now()
                    save(self.out/f"{n}.response", raw)
                require(status == 200 and 0 < len(raw) <= 1048576 and size in (None,len(raw)),
                        "HTTP response status or size")
                return decode(raw)
        except BaseException as error:
            if post:
                save(self.out/f"{n}.uncertain", dict(error=str(error), status=status,
                     clock=getattr(self,"clock",{}), received=len(raw)))
            raise
        finally:
            if post:
                self.sock = self.t0 = None
            client.close()

    def sample(self, released=False):
        job = self.job if not released else None
        first = now()
        before = job.family() if job else {}
        row, table = self.sensors.sample()
        row.update(start=first, stage=self.stage, runner=self.runner, pending_post=self.pending)
        try:
            require(not (W1/"gpu.lock").exists(), "W1 lock appeared")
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
            row["end"] = now()
            check_row(None if not self.rows or released and self.rows[-1]["stage"] != "return"
                      else self.rows[-1], row)
        except BaseException as exc:
            row["failure"] = str(exc)
            raise
        finally:
            line = encode(row)
            require(self.trace.write(line) == len(line), "monitor write failed")
        self.rows.append(row)
        return row

    def watch(self):
        while not self.stop.wait(.05 if self.stage == "discovery" else .12):
            try:
                with self.guard:
                    self.sample()
                    require(not self.t0 or now()-self.t0 <= 100*NS, "request timeout")
            except BaseException as exc:
                self.failure = str(exc) or type(exc).__name__
                sock = self.sock
                if sock:
                    try:
                        sock.shutdown(socket.SHUT_RDWR)
                    except OSError:
                        pass
                return

    def wait(self, stamp):
        while self.rows[-1]["start"] < stamp:
            self.health()
            time.sleep(.025)
        self.health()

    def evidence(self):
        self.health()
        deadline = now()+NS
        while True:
            log = self.log.read_text(encoding="utf-8", errors="replace")
            if log.count('"/api/chat"') >= self.sent or now() >= deadline:
                break
            time.sleep(.025)
        backend(log, self.cfg["gpu_uuid"], bool(self.runner), self.sent)
        self.health()

    def launch(self):
        self.trace = private(self.out/"events.jsonl").open("xb", buffering=0)
        self.sensors = Sensors(self.cfg)
        table = processes()
        self.observers = {p:table[p] for p in (os.getpid(), self.sensors.inv.proc.pid)}
        for _ in range(64):
            time.sleep(.15)
            require(self.sample()["listener"] is None, "port not free")
        self.limit = limits(self.rows)
        save(self.out/"limits.json", self.limit)
        self.stage = "discovery"
        self.job = Family()
        env = environment(self.out, self.cfg)
        self.job.spawn([str(IMAGE/"ollama/ollama.exe"), "serve"],
                       IMAGE/"ollama/lib/ollama/llama-server.exe", env, self.out/"home", self.log)
        self.sample()
        self.worker = threading.Thread(target=self.watch, daemon=True)
        self.worker.start()
        deadline = now()+35*NS
        while True:
            self.health()
            row = self.rows[-1]
            if row["listener"] and "default context" in self.log.read_text("utf-8", errors="replace"):
                break
            require(now() < deadline, "discovery timeout")
            time.sleep(.05)
        self.wait(now()+3*NS)
        self.evidence()
        version = self.http("version")
        tags = self.http("tags")["models"]
        require(version["version"] == "0.40.21" and len(tags) == 1, "distribution mismatch")
        model(tags[0], False)
        require(not self.http("ps")["models"], "preloaded model")
        save(self.out/"startup.json", dict(version=version, tags=tags))
        self.health()

    def post(self, n):
        self.stage = "load" if not n else f"generate{n}"
        self.pending = n
        self.evidence()
        with self.guard:
            before = self.rows[-1]
            if not n:
                require(before["card"]["free_mib"] >= self.limit["entry_mib"]
                        and not set(before["owners"]).intersection(before["card"]["compute"])
                        and not self.http("ps")["models"], "not ready to load")
            else:
                residency(before, self.runner, self.limit["high"])
        reply = self.http("chat", n)
        self.health()
        result = grade(reply, deck()[n][1])
        if not n:
            self.wait(now()+NS)
            with self.guard:
                row = self.rows[-1]
                jobs = set(row["owners"]).intersection(row["card"]["compute"])
                require(len(jobs) == 1, "no unique GPU runner")
                pid = next(iter(jobs))
                require(pid != self.job.pid and row["owners"][pid]["exe"] == self.job.runner.name,
                        "unexpected GPU runner")
                self.runner = pid
                self.stage = "loaded"
            self.wait(now()+4*NS)
        else:
            self.wait(self.clock["end"]+5*NS)
            result.update(witnesses(self.rows[:], self.clock, self.runner))
        self.evidence()
        last = self.rows[-1]
        residency(last, self.runner, self.limit["high"])
        result.update(index=n, clock=self.clock, seconds_wall=(self.clock["end"]-self.clock["start"])/NS,
                      model_load_s=reply.get("load_duration",0)/NS, before=before["end"], after=last["end"],
                      response=digest((self.out/f"{n}.response").read_bytes()))
        save(self.out/f"{n}.ok", result)
        self.confirmed += 1
        self.pending = None
        self.results.append(result)
        print(n, result.get("correct"), result["seconds_wall"], flush=True)

    def release(self, error):
        summary = dict(error=error, sent=self.sent, confirmed=self.confirmed, pending=self.pending,
                       monitor=self.failure, returned=False, strict=False, results=self.results)
        failures = []
        self.stop.set()
        if self.worker:
            self.worker.join(3)
            if self.worker.is_alive():
                failures.append("observer not joined")
        if self.job:
            try:
                self.job.stop()
                summary.update(job_empty=not self.job.pids(), births=self.job.births, races=self.job.events)
                self.stage = "return"
                since, deadline = None, now()+20*NS
                self.runner = None
                while now() < deadline:
                    time.sleep(.15)
                    row = self.sample(True)
                    if returned(row, self.limit["return_mib"], set(self.job.known)):
                        since = since or row["start"]
                        if row["end"]-since >= 3*NS:
                            summary.update(returned=True, final=row["card"],
                                           strict=not row["card"]["compute"] and
                                           row["card"]["used_mib"] <= self.limit["initial"])
                            break
                    else:
                        since = None
            except BaseException as exc:
                failures.append(str(exc))
        for obj in (self.job, self.sensors, self.trace):
            if obj:
                try:
                    obj.close()
                except BaseException as exc:
                    failures.append(str(exc))
        summary.update(cleanup_errors=failures, listener_free=dw.listener(self.port) is None,
                       monitor=self.failure, skew=self.traces)
        save(self.out/"release.json", summary)
        return summary


def run(review_name, review_sha, live):
    cfg = profile()
    require(re.fullmatch("survey-[0-9]+", review_name), "invalid survey")
    raw = private(LAB/review_name/"background.json").read_bytes()
    require(digest(raw) == review_sha, "unreviewed background")
    require(not (LAB/"technical").exists(), "one-shot probe already reserved")
    inputs = verify_inputs()
    require(encode(verify()) == read(W1/"image.json"), "prepared image mismatch")
    require(dw.listener(cfg["port"]) is None, "occupied port")
    with exclusive(cfg):
        out = LAB / (("attempt-" if live else "discovery-")+str(time.time_ns()))
        private(out).mkdir()
        print(out.name, flush=True)
        save(out/"start.json", dict(inputs=inputs, background=review_sha,
             code={p.name:digest(p.read_bytes()) for p in HERE.iterdir() if p.suffix in (".py", ".md")},
             plan=[digest(b) for b,_ in deck()], live=live))
        probe = Probe(cfg, out, decode(raw), live)
        error = None
        with model_view(out):
            try:
                probe.launch()
                if live:
                    require(verify_inputs() == inputs and cfg == profile(), "inputs changed")
                    save(LAB/"technical", dict(directory=out.name, budget=4))
                    for n in range(4):
                        probe.post(n)
            except BaseException as exc:
                error = str(exc) or type(exc).__name__
            finally:
                summary = probe.release(error)
    with exclusive(cfg):
        require(dw.listener(cfg["port"]) is None, "port not returned")
    identical = verify_inputs() == inputs and encode(verify()) == read(W1/"image.json")
    save(out/"postflight.json", dict(lock_reacquired=True, w1_same=identical))
    print("confirmed", probe.confirmed, "returned", summary["returned"], "cleanup", summary["cleanup_errors"])
    require(not error and not summary["cleanup_errors"] and not summary["monitor"]
            and summary["returned"] and identical and probe.confirmed == (4 if live else 0),
            error or "incomplete probe")


if __name__ == "__main__":
    import argparse
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("mode", choices=["discover", "synthetic"])
    cli.add_argument("survey")
    cli.add_argument("reviewed_sha")
    args = cli.parse_args()
    run(args.survey, args.reviewed_sha, args.mode == "synthetic")
