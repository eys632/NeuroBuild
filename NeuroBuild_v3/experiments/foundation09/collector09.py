"""Study 9 single-writer ledger. No CLI, automatic retry, live default or fallback host."""
from __future__ import annotations

import collections
import datetime as dt
import fcntl
import hashlib
import http.client
import json
import os
from pathlib import Path
import re
import socket
import stat
import threading
import time
import uuid

from compat09 import encode, transport as tr

_SOURCE = Path(__file__).absolute().parents[2]
_RUNS = ("runtime", "foundations", "09", "runs")
_DIR = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,127}")
_REQUIRED = {"base", "tasks", "source", "grammar", "messages", "environment"}
_CHECKPOINT = "checkpoint.json"
_LIMIT = 1 << 20
_BUDGET = 396
_MODEL = "qwen3.5:27b"
_DIGEST = "64ae5b1d651fb2709d5928ccb8dcfb4bb2cc9c2c8001ac34497e36a6cf905b59"


def _sha(raw):
    return hashlib.sha256(raw).hexdigest()


def _utc():
    return dt.datetime.now(dt.timezone.utc).isoformat()


def _validate(body):
    """Allow exactly the two-turn, single-sample Study 8 wire contract."""
    if type(body) is not dict or type(body.get("options")) is not dict:
        raise ValueError("invalid request")
    seed = body["options"].get("seed")
    messages = body.get("messages")
    if (type(seed) is not int or seed not in (101, 202, 303)
            or type(messages) is not list or len(messages) != 2):
        raise ValueError("seed or message count")
    for item, role in zip(messages, ("system", "user")):
        if (type(item) is not dict or set(item) != {"role", "content"}
                or item["role"] != role or type(item["content"]) is not str
                or not item["content"].strip()):
            raise ValueError("invalid role or message field")
    if sum(len(m["content"].encode()) for m in messages) + 256 + 2048 >= 16384:
        raise ValueError("message budget")
    raw = encode(body)
    if (tr.DIGESTS[_MODEL] != _DIGEST or tr.TIMEOUT != 100
            or tr.OPTIONS != dict(temperature=.2, top_p=.9, num_ctx=16384, num_predict=2048)
            or raw != encode(tr.payload(_MODEL, messages, seed))):
        raise ValueError("wire contract drift")
    return raw


def _exchange(raw):
    """Exactly one TCP connection. Cut off stalled or trickling replies at 100 s."""
    client = http.client.HTTPConnection("127.0.0.1", 11506, timeout=100)
    client.auto_open = 0
    start = time.monotonic()
    timer = None
    phase = "connect"
    data = b""
    try:
        client.connect()
        sock = client.sock

        def abort():
            try:
                sock.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass

        left = 100 - (time.monotonic() - start)
        if left <= 0:
            raise TimeoutError()
        timer = threading.Timer(left, abort)
        timer.daemon = True
        timer.start()
        phase = "send"
        client.request("POST", "/api/chat", raw, {"Content-Type": "application/json"})
        phase = "receive"
        with client.getresponse() as reply:
            length = reply.length
            data = reply.read(_LIMIT + 1)
            if (len(data) > _LIMIT or not data
                    or (length is not None and length != len(data))):
                raise http.client.IncompleteRead(data)
            if time.monotonic() - start > 100:
                raise TimeoutError()
            return {"status": reply.status, "phase": phase}, data
    except (OSError, http.client.HTTPException) as exc:
        partial = getattr(exc, "partial", data)
        return dict(error=type(exc).__name__, phase=phase, partial=True,
                    cut=len(partial) > _LIMIT), partial[:_LIMIT]
    finally:
        if timer:
            timer.cancel()
        client.close()


def _record(header, data):
    """Return only public content to the grader. Preserve raw wire bytes separately."""
    result = dict(stage="transport", calls=1, prompt=0, output=0, text=None,
                  model=_MODEL, model_digest=_DIGEST, **header)
    if "error" in header:
        if header["phase"] != "connect":
            result["stage"] = "uncertain"
        return result
    meta, text = tr._parse(_MODEL, header["status"], data)
    result.update(meta)
    if meta["stage"] in ("ok", "truncated"):
        result.update(prompt=meta["prompt_eval_count"], output=meta["eval_count"])
        if result["prompt"] + result["output"] > 16384:
            result.update(stage="transport", error="context budget exceeded")
        else:
            result["text"] = text
    return result


def _open_directory(run_id, create):
    # Descend from the known source root one component at a time. No resolve-then-open.
    fd = os.open(_SOURCE, _DIR)
    try:
        for position, part in enumerate((*_RUNS, run_id, "collector")):
            if create:
                try:
                    os.mkdir(part, mode=0o700, dir_fd=fd)
                    os.fsync(fd)
                except FileExistsError:
                    if position == len(_RUNS) + 1:
                        raise
            child = os.open(part, _DIR, dir_fd=fd)
            os.close(fd)
            fd = child
            if os.fstat(fd).st_uid != os.geteuid():
                raise PermissionError("collector path owner changed")
        return fd
    except BaseException:
        os.close(fd)
        raise


class Collector:
    """Use as a context manager. No guard means strictly read-only replay.

    The guard must affirm the live service, GPU identity and scheduling constraints
    immediately before each attempt. The caller supplies independently recomputed
    fingerprints and reconstructs every dynamic request from verified prior records.
    """

    def __init__(self, run_id, fingerprints, plan, *, guard=None, create=False, exchange=None):
        plan = tuple(plan)
        if (len(plan) != _BUDGET or len(set(plan)) != len(plan)
                or not all(type(s) is str and _NAME.fullmatch(s) for s in (run_id, *plan))):
            raise ValueError("unsafe ID or unexpected call plan")
        if (type(fingerprints) is not dict or not _REQUIRED <= fingerprints.keys()
                or any(not fingerprints[k] for k in _REQUIRED)):
            raise ValueError("missing frozen conditions")
        if guard is not None and not callable(guard):
            raise TypeError("guard must be callable")
        if create and guard is None:
            raise PermissionError("read-only collector cannot create a run")
        self._run, self._plan = run_id, plan
        self._guard, self._create = guard, create
        self._exchange = exchange or _exchange
        self._manifest = dict(schema=1, run=run_id, plan=list(plan),
                              fingerprints=json.loads(encode(fingerprints)))
        self._fd = None

    def __enter__(self):
        if self._fd is not None:
            raise RuntimeError("collector already entered")
        self._fd = _open_directory(self._run, self._create)
        try:
            self._owner = (os.getpid(), threading.get_ident())
            mode = fcntl.LOCK_EX if self._guard is not None else fcntl.LOCK_SH
            fcntl.flock(self._fd, mode | fcntl.LOCK_NB)
            self._seal = None
            if self._create:
                self._slots = []
                self._commit()
            self._verify()
            return self
        except BaseException:
            self.__exit__()
            raise

    def __exit__(self, *_):
        if self._fd is not None:
            os.close(self._fd)
            self._fd = None

    def _check(self):
        if self._fd is None or self._owner != (os.getpid(), threading.get_ident()):
            raise RuntimeError("no active collector lease")

    def _read(self, name):
        fd = os.open(name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=self._fd)
        with os.fdopen(fd, "rb") as stream:
            st = os.fstat(fd)
            limit = 8 * _LIMIT if name == _CHECKPOINT else _LIMIT + 4096
            if (not stat.S_ISREG(st.st_mode) or st.st_nlink != 1
                    or st.st_uid != os.geteuid() or st.st_size > limit):
                raise ValueError("invalid collector file")
            data = stream.read(limit + 1)
            if len(data) != st.st_size:
                raise ValueError("changed during read")
            return data

    def _publish(self, name, raw):
        self._check()
        if self._guard is None:
            raise PermissionError("read-only replay")
        if len(raw) > (8 * _LIMIT if name == _CHECKPOINT else _LIMIT + 4096):
            raise ValueError("oversize record")
        tmp = ".partial-" + uuid.uuid4().hex
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW,
                     0o600, dir_fd=self._fd)
        with os.fdopen(fd, "wb") as stream:
            stream.write(raw)
            stream.flush()
            os.fsync(fd)
        if name != _CHECKPOINT and name in os.listdir(self._fd):
            raise FileExistsError(name)
        os.replace(tmp, name, src_dir_fd=self._fd, dst_dir_fd=self._fd)
        os.fsync(self._fd)

    def _commit(self):
        data = dict(manifest=self._manifest, slots=self._slots, writer_pid=os.getpid(),
                    updated=_utc())
        if self._seal is not None and self._seal != _sha(self._read(_CHECKPOINT)):
            raise ValueError("checkpoint changed under lock")
        raw = encode(dict(data=data, sha256=_sha(encode(data))))
        self._publish(_CHECKPOINT, raw)
        self._seal = _sha(raw)
        self._pid = data["writer_pid"]

    def _verify(self):
        raw = self._read(_CHECKPOINT)
        self._seal = _sha(raw)
        seal = json.loads(raw)
        data = seal["data"]
        if (_sha(encode(data)) != seal["sha256"]
                or json.dumps(data["manifest"], sort_keys=True) != json.dumps(self._manifest, sort_keys=True)
                or len(data["slots"]) > _BUDGET):
            raise ValueError("checkpoint or frozen conditions drift")
        self._pid, self._slots = data["writer_pid"], data["slots"]
        files = set(os.listdir(self._fd))
        expected = {_CHECKPOINT}
        for i, slot in enumerate(self._slots):
            if slot["key"] != self._plan[i]:
                raise ValueError("order drift")
            if slot["state"] == "skipped":
                continue
            req, receipt = f"{i:03}.request.json", f"{i:03}.receipt"
            if slot["state"] == "prepared":
                if i != len(self._slots) - 1:
                    raise ValueError("unfinished request inside plan")
                if req not in files:
                    continue
            expected.add(req)
            self.request(slot["key"])
            if slot["state"] == "dispatching":
                # SIGKILL after reservation. An atomic receipt is sufficient for
                # recovery. Without one, burn the slot and never send it again.
                if receipt in files:
                    slot.update(state="received", receipt=_sha(self._read(receipt)))
                else:
                    slot.update(state="uncertain")
            if slot["state"] == "received":
                expected.add(receipt)
                self.result(slot["key"])
            elif slot["state"] not in ("prepared", "uncertain"):
                raise ValueError("invalid transaction state")
        if any(not re.fullmatch(r"\.partial-[0-9a-f]{32}", f) for f in files - expected):
            raise ValueError("unaccounted collector files")

    def request(self, key):
        self._check()
        i = self._plan.index(key)
        if i >= len(self._slots) or self._slots[i]["state"] == "skipped":
            return None
        raw = self._read(f"{i:03}.request.json")
        if _sha(raw) != self._slots[i]["request"] or _validate(json.loads(raw)) != raw:
            raise ValueError("request bytes changed")
        return raw

    def _receipt(self, i):
        # First line is the HTTP envelope. All subsequent bytes are the unmodified body.
        slot = self._slots[i]
        raw = self._read(f"{i:03}.receipt")
        line, body = raw.split(b"\n", 1)
        header = json.loads(line)
        check = header.pop("header_sha")
        if (_sha(encode(header)) != check or _sha(raw) != slot["receipt"]
                or header["request"] != slot["request"]
                or header["key"] != slot["key"] or header["response_sha"] != _sha(body)):
            raise ValueError("receipt drift")
        return header, body

    def response(self, key):
        self._check()
        i = self._plan.index(key)
        if i < len(self._slots) and self._slots[i]["state"] == "received":
            return self._receipt(i)[1] or None
        return None

    def result(self, key):
        self._check()
        i = self._plan.index(key)
        if i >= len(self._slots) or self._slots[i]["state"] == "prepared":
            raise LookupError("request has not been attempted")
        slot = self._slots[i]
        if slot["state"] == "received":
            return _record(*self._receipt(i))
        skipped = slot["state"] == "skipped"
        return dict(key=key, stage="skipped" if skipped else "uncertain", text=None,
                    calls=0 if skipped else 1, seconds=None, prompt=0, output=0,
                    reason=slot.get("reason", "interrupted after reservation"))

    def _cursor(self):
        return len(self._slots) - int(bool(self._slots and self._slots[-1]["state"] == "prepared"))

    def summary(self):
        self._check()
        n = self._cursor()
        records = [self.result(k) for k in self._plan[:n]]
        return dict(planned=_BUDGET, processed=n, calls=sum(r["calls"] for r in records),
                    remaining=_BUDGET-n, stages=dict(collections.Counter(r["stage"] for r in records)),
                    uncertain=[r["key"] for r in records if r["stage"] == "uncertain"],
                    next=self._plan[n] if n < _BUDGET else None, writer_pid=self._pid)

    def skip(self, key, reason):
        """Only the planner can decide that an unreadable B definition precludes G."""
        self._check()
        i = self._plan.index(key)
        if type(reason) is not str or not 1 <= len(reason) <= 256:
            raise ValueError("missing skip reason")
        if i == len(self._slots) == self._cursor() and self._guard is not None:
            self._slots.append(dict(key=key, state="skipped", reason=reason, utc=_utc()))
            self._commit()
        if (i >= len(self._slots) or self._slots[i]["state"] != "skipped"
                or self._slots[i]["reason"] != reason):
            raise ValueError("skip does not match ledger")
        return self.result(key)

    def call(self, key, body):
        self._check()
        raw = _validate(body)
        i = self._plan.index(key)
        if i < self._cursor():
            if self.request(key) != raw:
                raise ValueError("replay differs from saved packet")
            return self.result(key)
        if i != self._cursor() or self._guard is None:
            raise PermissionError("out of order or read-only")
        if i == len(self._slots):
            self._slots.append(dict(key=key, state="prepared", request=_sha(raw)))
            self._commit()
        slot = self._slots[i]
        if slot["request"] != _sha(raw):
            raise ValueError("prepared packet drift")
        name = f"{i:03}.request.json"
        if name not in os.listdir(self._fd):
            self._publish(name, raw)
        if self.request(key) != raw or self._guard() is not True:
            raise PermissionError("live guard failed")
        slot.update(state="dispatching", utc=_utc())
        self._commit()
        start = time.monotonic()
        header, response = self._exchange(raw)
        header.update(key=key, request=_sha(raw), response_sha=_sha(response),
                      utc=_utc(), seconds=time.monotonic() - start)
        header["header_sha"] = _sha(encode(header))
        receipt = encode(header) + b"\n" + response
        self._publish(f"{i:03}.receipt", receipt)
        slot.update(state="received", receipt=_sha(receipt))
        self._commit()
        return self.result(key)
