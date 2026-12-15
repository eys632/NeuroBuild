"""Study 10 single-attempt collection and offline replay. No network or device code.

The caller supplies the frozen ordered request bytes, an independent seal, and
the single-use transport. One reservation consumes a slot even if the process
dies before the transport is entered. No read or reconciliation calls transport.
Two append-only files in separately preserved directories must agree. A torn
journal or damaged chain needs investigation, never automatic reconstruction.
"""
from contextlib import contextmanager, ExitStack
import fcntl
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import stat
import time

from design10 import schedule


ROOT = Path(__file__).resolve().parents[2] / "runtime/foundations/10"
RUN = re.compile(r"s10-[0-9]{8}-p[0-9]{2}")
MODEL = "qwen3.5:27b"
LIMIT = 2 << 20
HEX = re.compile(r"[a-f0-9]{64}")
SYSTEM = {
    ("natural", "direct"): "2ad8f21b60ca181edc520eb7270b4a99bcf3868b28f4f8ad736daffbadd6eda8",
    ("natural", "operator"): "d5367f8ccb4d89deb32907d31e04de5406c0c8530ce2165100fb67f992775b54",
    ("diagnostic", "direct"): "3e084c52eeb6f8037c568304998b1bdd56b601bba2fbaabaa4e5f7f7393368ab",
    ("diagnostic", "operator"): "4525d1e27f9d787cb0b87407aa336de1962a40ceeb845f736cbe8a55870d889b",
}


class Hold(RuntimeError):
    """Stop before any subsequent reservation. An explicit evidence review is required."""
    def __init__(self, key):
        self.key = key
        super().__init__("review required before continuing: " + key)


class Lost(Exception):
    """The request was sent. A transport may include an HTTP error's raw body."""
    def __init__(self, status=None, raw=b""):
        self.status, self.raw = status, raw
        super().__init__("no usable response")


def _require(ok, reason):
    if not ok:
        raise ValueError(reason)


def _sha(raw):
    return sha256(raw).hexdigest()


def _line(obj):
    return json.dumps(obj, ensure_ascii=False, separators=(",", ":"), allow_nan=False).encode() + b"\n"


def _unique(pairs):
    obj = dict(pairs)
    _require(len(obj) == len(pairs), "duplicate field")
    return obj


def _loads(raw):
    return json.loads(raw.decode("utf-8"), object_pairs_hook=_unique,
                      parse_constant=lambda _: _require(False, "nonfinite value"))


def _live_packet(raw, slot):
    p = _loads(raw)
    system, user = p["messages"]
    for m, role in ((system, "system"), (user, "user")):
        _require(set(m) == {"role", "content"} and m["role"] == role
                 and type(m["content"]) is str and m["content"].strip(), "message schema")
    if slot:
        _require(_sha(system["content"].encode()) == SYSTEM[slot["study"], slot["arm"]], "system drift")
    opts = dict(temperature=0.2, top_p=0.9, num_ctx=16384, num_predict=2048,
                seed=slot["seed"] if slot else 101)
    expected = dict(model=MODEL, messages=p["messages"], options=opts, stream=False,
                    think=False, keep_alive="15m")
    _require(p == expected and p["think"] is False and p["stream"] is False and
             all(type(p["options"][k]) is type(v) for k, v in opts.items()), "model or options")
    _require(sum(len(m["content"].encode()) for m in p["messages"]) + 256 + 2048 < 16384, "context")


def _plan(plan, seal, mock, pilot):
    _require(type(mock) is bool and type(pilot) is bool and type(seal) is str and HEX.fullmatch(seal),
             "mode or seal")
    items = tuple((k, raw) for k, raw in plan)
    _require(0 < len(items) <= 96 and all(type(k) is str and re.fullmatch("[A-Za-z0-9._:-]{1,96}", k)
             and type(r) is bytes and 0 < len(r) <= 65536 for k, r in items), "plan schema")
    keys = [k for k, _ in items]
    _require(len(set(keys)) == len({_sha(r) for _, r in items}) == len(items), "repeated key or request")
    if pilot:
        _require(keys == ["pilot"], "one separate pilot")
    else:
        _require("pilot" not in keys, "pilot in trial plan")
        groups = [k.startswith("diagnostic-") for k in keys]
        _require(groups == sorted(groups) and groups.count(False) <= 72 and groups.count(True) <= 24,
                 "phase order or count")
        if not mock or len(keys) == 96:
            _require(keys == [s["key"] for s in schedule()], "incomplete or reordered schedule")
    if not mock:
        for (_, raw), slot in zip(items, [None] if pilot else schedule(), strict=True):
            _live_packet(raw, slot)
    return items


def _normalize(raw):
    """Interpret only the API envelope. Preserve the model's content for the independent scorer."""
    out = dict(stage="submission", text="", reason="envelope")
    try:
        obj = _loads(raw)
        if type(obj) is not dict or obj.get("model") != MODEL or obj.get("done") is not True:
            return out
        for src, dest in (("prompt_eval_count", "tokens_in"), ("eval_count", "tokens_out")):
            value = obj.get(src)
            if type(value) is int and 0 <= value <= 16384:
                out[dest] = value
        if obj.get("done_reason") == "length":
            out.update(stage="truncated", reason="length")
            return out
        msg = obj.get("message")
        if (obj.get("done_reason") == "stop" and type(msg) is dict and msg.get("role") == "assistant"
                and not msg.get("thinking") and not msg.get("tool_calls") and type(msg.get("content")) is str):
            msg["content"].encode("utf-8")
            out.update(stage="ok", text=msg["content"], reason="stop")
    except (ValueError, RecursionError, OverflowError):
        pass
    return out


def _directory(path, create):
    _require(path.resolve() == path and path.is_relative_to(ROOT), "redirected directory")
    if create and not path.exists():
        _require(path.parent.is_dir() and path.parent.resolve(strict=True) == path.parent, "parent")
        path.mkdir(mode=0o700, exist_ok=True)
        _sync(path.parent)
    st = path.lstat()
    _require(stat.S_ISDIR(st.st_mode) and st.st_uid == os.getuid(), "unsafe directory")


def _sync(folder):
    fd = os.open(folder, os.O_DIRECTORY | os.O_RDONLY | os.O_NOFOLLOW)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def _open(path, flags):
    _require(path.parent.resolve(strict=True) == path.parent, "redirected parent")
    fd = os.open(path, flags | os.O_NONBLOCK | os.O_NOFOLLOW, 0o600)
    st = os.fstat(fd)
    if not (stat.S_ISREG(st.st_mode) and st.st_uid == os.getuid() and st.st_nlink == 1):
        os.close(fd)
        raise ValueError("unsafe journal file")
    return fd


def _read(path):
    with os.fdopen(_open(path, os.O_RDONLY), "rb") as stream:
        data = stream.read(LIMIT + 1)
    _require(len(data) <= LIMIT, "oversize evidence")
    return data


def _save(path, data, new):
    flags = os.O_WRONLY | (os.O_CREAT | os.O_EXCL if new else os.O_APPEND)
    with os.fdopen(_open(path, flags), "ab") as out:
        out.write(data)
        out.flush()
        os.fsync(out.fileno())
    if new:
        _sync(path.parent)


def _receipt(index, outcome, status, raw, elapsed):
    _require(outcome in ("received", "no_response", "uncertain"), "receipt class")
    _require((status is None or (type(status) is int and 100 <= status <= 599))
             and (elapsed is None or (type(elapsed) is int and elapsed >= 0)), "receipt metadata")
    _require((outcome != "received" or (status == 200 and raw is not None)) and
             (outcome != "uncertain" or (raw is None and status is None and elapsed is None)), "receipt evidence")
    return ["receipt", index, outcome, status, _sha(raw) if raw is not None else None, elapsed]


class _Journal:
    def __init__(self, folder, anchor, plan, seal, mock, pilot, create):
        self.folder, self.anchor, self.plan = folder, anchor, plan
        self.log, self.head = folder / "events.jsonl", anchor / "heads.sha256"
        self.raw, self.chain = b"", b""
        self.owner = os.getpid()
        self.data = {}
        self.pending = None
        self.rows = {k: dict(key=k, stage="unreached", state="unreached", hold=False, text="",
                             request_sha=digest) for k, digest in plan}
        header = ["study10-v1", "mock" if mock else "live", "pilot" if pilot else "main",
                  seal, [[r["key"], r["request_sha"]] for r in self.rows.values()]]
        if create and not any(folder.iterdir()) and not any(anchor.iterdir()):
            self.append(header, new=True)
        else:
            _require(self.log.exists() and self.head.exists(), "missing ledger or anchor")
            records = _read(self.log).splitlines(keepends=True)
            _require(records and records[0] == _line(header), "plan or seal changed")
            self.extend(records[0])
            for raw in records[1:]:
                event = _loads(raw)
                _require(type(event) is list and len(event) >= 2 and raw == _line(event), "malformed event")
                self.advance(event)
                self.extend(raw)
            if self.pending is not None:
                i = self.pending
                row = self.row(i)
                if row["state"] == "reserved" and self.file(i).exists():
                    # Raw bytes persisted just before interruption, no receipt yet.
                    row["response_sha"] = _sha(self.body(i))
            self.verify()

    def row(self, i):
        _require(type(i) is int and 0 <= i < len(self.plan), "slot index")
        return self.rows[self.plan[i][0]]

    def file(self, i):
        return self.folder / f"{i:03d}.response"

    def body(self, i):
        path = self.file(i)
        raw = _read(path)
        self.data[path] = path.lstat()
        return raw

    def verify(self):
        _require(os.getpid() == self.owner and set(self.anchor.iterdir()) == {self.head}
                 and set(self.folder.iterdir()) == {self.log, *self.data}, "unexpected or missing evidence")
        _require(_read(self.log) == self.raw and _read(self.head) == self.chain, "ledger/anchor mismatch")
        for path, old in self.data.items():
            st = path.lstat()
            _require(os.path.samestat(st, old) and st.st_ctime_ns == old.st_ctime_ns
                     and st.st_size == old.st_size and st.st_nlink == 1, "changed response")

    def extend(self, raw):
        self.raw += raw
        self.chain += _sha(self.chain[-65:] + raw).encode() + b"\n"

    def append(self, event, *, new=False):
        if not new:
            self.verify()
            self.advance(event)
        raw = _line(event)
        self.extend(raw)
        _save(self.log, raw, new)
        _save(self.head, self.chain[-65:], new)

    def advance(self, event):
        op, i = event[:2]
        row = self.row(i)
        if op == "reserve":
            _require(self.pending is None and row["state"] == "unreached" and
                     (i == 0 or self.row(i-1)["state"] in ("confirmed", "reconciled")) and
                     event == ["reserve", i, row["key"], row["request_sha"]], "duplicate or wrong reservation")
            self.pending = i
            row.update(state="reserved", stage="uncertain", hold=True)
            return
        _require(i == self.pending, "out-of-order receipt")
        if op == "receipt":
            _, _, outcome, status, digest, ns = event
            raw = self.body(i) if digest is not None else None
            _require(row["state"] == "reserved" and event == _receipt(i, outcome, status, raw, ns), "receipt")
            row.update(state="received" if outcome == "received" else outcome, stage=outcome,
                       status=status, response_sha=digest, receipt_sha=_sha(_line(event)))
            if ns is not None:
                row["latency_ms"] = ns / 1_000_000
            if outcome == "received":
                row.update(_normalize(raw))
            return
        _require(op == "confirm" and len(event) == 4 and event[2] == row.get("receipt_sha")
                 and "receipt_sha" in row, "unbound confirmation")
        evidence = event[3]
        if evidence is None:
            _require(row["state"] == "received" and row.get("reason") != "envelope", "unverified receipt")
        else:
            _require(type(evidence) is str and HEX.fullmatch(evidence), "manual evidence")
        row.update(state="confirmed" if evidence is None else "reconciled", hold=False, evidence_sha=evidence)
        self.pending = None

    def receive(self, i, outcome, raw, status, elapsed):
        if raw is not None:
            _require(type(raw) is bytes and len(raw) <= LIMIT, "response bytes")
            _save(self.file(i), raw, True)
            self.data[self.file(i)] = self.file(i).lstat()
        self.append(_receipt(i, outcome, status, raw, elapsed))


def _other_lane(lanes, seal, mock, pilot):
    """Do not cross a pending pilot/trial boundary, even on a fresh invocation."""
    other = [p.with_name("main" if pilot else "pilot") for p in lanes]
    if all(not p.exists() and not p.is_symlink() for p in other):
        _require(mock or pilot, "live trials require an approved pilot")
        return
    for path in other:
        _directory(path, False)
    header = _loads(_read(other[0] / "events.jsonl").partition(b"\n")[0])
    pins = header[4]
    _require(type(pins) is list and 1 <= len(pins) <= 96 and
             all(type(k) is str and type(h) is str and HEX.fullmatch(h) for k, h in pins), "other plan")
    previous = _Journal(*other, pins, seal, mock, not pilot, False)
    if previous.pending is not None:
        raise Hold(previous.row(previous.pending)["key"])
    if pilot:
        _require(all(r["state"] == "unreached" for r in previous.rows.values()), "late pilot")
    else:
        _require(list(previous.rows) == ["pilot"], "pilot key")
        row = previous.row(0)
        _require(row["state"] in ("confirmed", "reconciled") and not row["hold"]
                 and row["stage"] == "ok" and row["text"].strip(), "successful pilot required")


@contextmanager
def _book(folder, anchor, plan, seal, mock, pilot, create, *, edit=False):
    items = _plan(plan, seal, mock, pilot)
    paths = [Path(p).absolute() for p in (folder, anchor)]
    _require(all(p.is_relative_to(ROOT) and p != ROOT and ".." not in p.parts for p in paths), "outside study")
    name = paths[0].relative_to(ROOT).parts[0]
    _require(RUN.fullmatch(name), "run identifier")
    run = ROOT / name
    if mock:
        tmp = run / "phase1/tmp"
        _require(all(p.is_relative_to(tmp) and p != tmp for p in paths), "mock scratch only")
    else:
        _require(paths == [run / "phase2" / k for k in ("journal", "anchor")], "fixed live directories")
    _directory(run, False)
    _require(not paths[0].is_relative_to(paths[1]) and not paths[1].is_relative_to(paths[0]), "separate anchor")
    with ExitStack() as stack:
        lanes = []
        for path in paths:
            _directory(path, create)
            mode = path / ("mock" if mock else "live")
            _directory(mode, create)
            fd = os.open(mode, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
            stack.callback(os.close, fd)
            fcntl.flock(fd, (fcntl.LOCK_EX if create or edit else fcntl.LOCK_SH) | fcntl.LOCK_NB)
            lane = mode / ("pilot" if pilot else "main")
            _directory(lane, create)
            lanes.append(lane)
        pins = [(k, _sha(raw)) for k, raw in items]
        book = _Journal(*lanes, pins, seal, mock, pilot, create)
        if create and book.pending is None and any(r["state"] == "unreached" for r in book.rows.values()):
            _other_lane(lanes, seal, mock, pilot)
        book.requests = dict(items)
        yield book


def read(folder, anchor, plan, seal, *, mock=True, pilot=False):
    """Verify all saved bytes under shared locks. Missing assignments remain explicit."""
    with _book(folder, anchor, plan, seal, mock, pilot, False) as book:
        return book.rows


def reconcile(folder, anchor, plan, seal, key, evidence_sha, *, mock=True, pilot=False, response_sha=None):
    """Record the independent review. A missing reply stays missing, even after release.

    If a crash left bytes without a receipt, the caller must independently verify
    those exact bytes and pass their digest. The original rows are never modified.
    """
    _require(type(evidence_sha) is str and HEX.fullmatch(evidence_sha), "manual review digest")
    with _book(folder, anchor, plan, seal, mock, pilot, False, edit=True) as book:
        i = book.pending
        _require(i is not None and book.row(i)["key"] == key, "not the held key")
        row = book.row(i)
        if row["state"] == "reserved":
            _require(response_sha == row.get("response_sha"), "unconfirmed raw bytes")
            if response_sha is None:
                book.append(_receipt(i, "uncertain", None, None, None))
            else:
                book.append(_receipt(i, "received", 200, _read(book.file(i)), None))
        else:
            _require(response_sha is None or response_sha == row["response_sha"], "wrong response")
        book.append(["confirm", i, row["receipt_sha"], evidence_sha])
        book.verify()
        return book.rows


def _one(book, i, transport, guard, mock):
    key, fingerprint = book.plan[i]
    packet = book.requests[key]
    if guard is not None and guard(key, "before") is not True:
        raise PermissionError("preflight failed before reservation")
    book.append(["reserve", i, key, fingerprint])
    start = None if mock else time.monotonic_ns()
    try:
        raw = transport(key, packet)
    except Lost as exc:
        elapsed = None if mock else time.monotonic_ns() - start
        book.receive(i, "no_response", exc.raw or None, exc.status, elapsed)
    except Exception:
        book.receive(i, "uncertain", None, None, None)
    else:
        elapsed = None if mock else time.monotonic_ns() - start
        _require(type(raw) is bytes, "transport must return raw bytes")
        book.receive(i, "received", raw, 200, elapsed)
    # The independent receipt head is durable before any post-call device check.
    try:
        approved = guard is None or guard(key, "after") is True
    except Exception as exc:
        raise Hold(key) from exc
    row = book.row(i)
    if not approved or row["state"] != "received" or row["reason"] == "envelope":
        raise Hold(key)
    book.append(["confirm", i, row["receipt_sha"], None])


def run(folder, anchor, plan, seal, transport, progress, *, mock=True, pilot=False, guard=None):
    """Collect pending assignments once, reporting (phase, completed, total).

    Live use requires a separate exclusive-window authorization by the caller,
    a frozen plan, an independent device guard, and the fixed live directories.
    The transport must send exactly once and must not perform its own retries.
    """
    _require(callable(transport) and callable(progress) and
             (callable(guard) or (mock and guard is None)), "missing callback or live guard")
    with _book(folder, anchor, plan, seal, mock, pilot, True) as book:
        if book.pending is not None:
            raise Hold(book.row(book.pending)["key"])
        phases = ["pilot" if pilot else "diagnostic" if k.startswith("diagnostic-") else "natural"
                  for k, _ in book.plan]
        for phase in dict.fromkeys(phases):
            indices = [i for i, name in enumerate(phases) if name == phase]
            done = sum(book.row(i)["state"] != "unreached" for i in indices)
            progress(phase, done, len(indices))
            for i in indices[done:]:
                _one(book, i, transport, guard, mock)
                done += 1
                progress(phase, done, len(indices))
        book.verify()
        return book.rows
