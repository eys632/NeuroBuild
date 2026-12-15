"""Fixed KST rendezvous for two independently operated synthetic GPU checks.

The caller manages the device lock and every process. Only measured calculation
intervals enter the summary, never startup, whole-process or residency intervals.
"""

from datetime import datetime, timedelta, timezone
import json
import os
from pathlib import Path
import re
import stat
import time

BASE = Path(__file__).resolve().parents[2] / "runtime" / "implementation_gpu"
KST = timezone(timedelta(hours=9))
NS = 1_000_000_000
PERIOD = 120 * NS
ACTIVE = 90 * NS
SCHEMA = "neurobuild-gpu-pair-v1"
ROLES = {
    "implementation": ("inference", "training", "inference", "training"),
    "paper": ("inference", "inference", "training", "training"),
}
TIMES = ("start_wall_ns", "end_wall_ns", "start_mono_ns", "end_mono_ns")
LIMIT = 4096
MAX_BYTES = 4 << 20
UNSAFE = {
    "monitor_failure",
    "foreign_compute",
    "cross_device",
    "identity_lost",
    "separation_error",
    "invalid_result",
    "executor_exception",
    "unexpected_child",
    "device_query_error",
    "unresolved_retirement",
    "unowned_listener",
    "port_conflict",
}
UUID = re.compile(r"GPU-[0-9a-fA-F]{8}(?:-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12}")
CODE = re.compile(r"[a-zA-Z][a-zA-Z0-9_-]{0,63}")


def require(value, why):
    if not value:
        raise ValueError(why)


def start_ns(text):
    pattern = r"(?:병행 점검 시작 )?([0-9]{4}-[0-9]{2}-[0-9]{2} [0-9]{2}:[0-9]{2}:[0-9]{2}) KST"
    match = re.fullmatch(pattern, text)
    require(match, "expected YYYY-MM-DD HH:MM:SS KST")
    dt = datetime.strptime(match.group(1), "%Y-%m-%d %H:%M:%S").replace(tzinfo=KST)
    return int(dt.timestamp()) * NS


def private(path):
    path = Path(path).absolute()
    require(
        path.is_relative_to(BASE) and ".." not in path.parts and path != BASE,
        "expected a private project path",
    )
    # Walk parents in order. Never resolve an incoming symlink into a peer project.
    for part in [*reversed(path.parents), path]:
        require(not part.is_symlink(), "linked path")
    require(path.stat().st_uid == os.getuid(), "wrong owner")
    return path


def read_summary(path):
    path = private(path)
    info = path.stat()
    require(
        stat.S_ISREG(info.st_mode) and info.st_nlink == 1 and info.st_size <= MAX_BYTES,
        "expected one small local summary",
    )
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    with os.fdopen(fd, "rb") as f:
        require(os.path.samestat(info, os.fstat(fd)), "summary replaced")
        raw = f.read(MAX_BYTES + 1)
        require(
            len(raw) == info.st_size and info.st_ctime_ns == os.fstat(fd).st_ctime_ns, "summary changed"
        )
    return json.loads(raw, object_pairs_hook=_unique)


def _unique(items):
    result = dict(items)
    require(len(result) == len(items), "duplicate summary key")
    return result


def write(path, data):
    raw = json.dumps(data, ensure_ascii=False, allow_nan=False, separators=(",", ":")).encode()
    require(len(raw) <= MAX_BYTES, "summary too large")
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
    with os.fdopen(fd, "wb") as f:
        f.write(raw)
        f.flush()
        os.fsync(fd)


def integer(value, low=0):
    return type(value) is int and value >= low


def _windows(events):
    require(type(events) is list and len(events) <= LIMIT, "invalid interval count")
    wall = mono = 0
    for event in events:
        require(
            type(event) is dict and set(event) == set(TIMES) and all(integer(event[k]) for k in TIMES),
            "invalid operation timestamps",
        )
        a, b, c, d = (event[k] for k in TIMES)
        require(wall <= a < b and mono <= c < d, "unordered operation intervals")
        wall, mono = b, d
    return events


def _eligible(row):
    """Independently re-evaluate both local verdicts when comparing summaries."""
    scheduled = row["scheduled_wall_ns"]
    finished = row["finished_wall_ns"]
    if not (
        row["error_code"] is None
        and row["completed"] > 0
        and row["ownership_ok"]
        and row["monitor_ok"]
        and row["returned"]
        and row["intervals"]
        and row["gpu_uuid"]
        and integer(row["index"])
        and integer(row["pid"], 2)
        and integer(row["peak_mib"], 1)
        and scheduled <= finished <= scheduled + PERIOD
    ):
        return False
    return all(
        scheduled <= e["start_wall_ns"] < e["end_wall_ns"] <= min(finished, scheduled + ACTIVE)
        and e["end_mono_ns"] - e["start_mono_ns"] <= ACTIVE
        for e in row["intervals"]
    )


def _summary(kind, result):
    require(type(result) is dict and result.get("kind") == kind, "wrong workload result")
    gpu = result.get("gpu_uuid")
    require(gpu is None or type(gpu) is str and UUID.fullmatch(gpu), "invalid GPU UUID")
    row = dict(kind=kind, gpu_uuid=gpu)
    for name in ("pid", "index", "peak_mib"):
        value = result.get(name)
        require(value is None or integer(value), "invalid device record")
        row[name] = value
    for name in ("ownership_ok", "monitor_ok", "returned"):
        require(type(result.get(name)) is bool, "missing evidence status")
        row[name] = result[name]
    code = result.get("error_code")
    require(code is None or type(code) is str and CODE.fullmatch(code), "expected short error code")
    require(integer(result["completed"]), "invalid completion count")
    events = result["intervals"]
    row.update(error_code=code, completed=result["completed"], intervals=_windows(events))
    return row


def _empty(kind, error, *, returned=True):
    return dict(
        kind=kind,
        gpu_uuid=None,
        index=None,
        pid=None,
        peak_mib=None,
        completed=0,
        intervals=[],
        ownership_ok=False,
        monitor_ok=False,
        returned=returned,
        error_code=error,
    )


def unavailable(kind):
    return _empty(kind, "missing_environment")


def run_schedule(start: str, out: Path, execute) -> dict:
    """Wait in foreground. execute must enforce its two absolute deadlines."""
    t = start_ns(start)
    require(t > time.time_ns(), "only an explicitly agreed future KST start is allowed")
    out = private(out)
    require(
        out.is_dir() and not out.stat().st_mode & 0o077 and not any(out.iterdir()),
        "expected a fresh owner-only output folder",
    )
    schedule = dict(schema=SCHEMA, role="implementation", start_wall_ns=t)
    write(out / "schedule.json", schedule)
    records, stopped, last_end = [], False, 0
    for i, kind in enumerate(ROLES["implementation"]):
        scheduled = t + i * PERIOD
        cutoff, cleanup = scheduled + ACTIVE, scheduled + PERIOD
        if stopped:
            row = _empty(kind, "safety_stop")
        elif last_end > scheduled:
            row = _empty(kind, "previous_overrun")
        else:
            while (left := scheduled - time.time_ns()) > 0:
                time.sleep(min(left / NS, 5))
            if time.time_ns() >= cutoff:
                row = _empty(kind, "window_missed")
            else:
                try:
                    raw = execute(kind, cutoff, cleanup)
                except Exception:
                    # Unknown process state. No subsequent launch or exception text in export.
                    row = _empty(kind, "executor_exception", returned=False)
                else:
                    try:
                        row = _summary(kind, raw)
                    except (KeyError, TypeError, ValueError):
                        row = _empty(kind, "invalid_result", returned=False)
        finish = time.time_ns()
        last_end = max(last_end, finish)
        row.update(slot=i + 1, scheduled_wall_ns=scheduled, finished_wall_ns=finish)
        if row["error_code"] is None and not _eligible(row):
            late = finish > cleanup or any(x["end_wall_ns"] > cutoff for x in row["intervals"])
            row["error_code"] = "slot_timeout" if late else "incomplete_evidence"
        row["local_ok"] = _eligible(row)
        if (
            not row["returned"]
            or row["error_code"] in UNSAFE
            or (row["pid"] and not (row["monitor_ok"] and row["ownership_ok"]))
        ):
            stopped = True
        records.append(row)
        write(out / f"slot-{i+1}.json", row)
        print(f"[pair] {i+1}/4 {kind} {row['error_code'] or 'local_ok'}", flush=True)
    doc = dict(schedule, slots=records)
    write(out / "summary.json", doc)
    return doc


def _validate(doc, role, gpu):
    require(
        type(doc) is dict
        and set(doc) == {"schema", "role", "start_wall_ns", "slots"}
        and doc["schema"] == SCHEMA
        and doc["role"] == role,
        "wrong summary type",
    )
    t, slots = doc["start_wall_ns"], doc["slots"]
    require(
        integer(t, NS) and t % NS == 0 and type(slots) is list and len(slots) == 4,
        "expected four fixed slots",
    )
    devices = set()
    for i, (row, kind) in enumerate(zip(slots, ROLES[role])):
        clean = _summary(kind, row)
        require(
            set(row) == set(clean) | {"slot", "scheduled_wall_ns", "finished_wall_ns", "local_ok"}
            and type(row["local_ok"]) is bool
            and len(row["intervals"]) <= LIMIT
            and integer(row["slot"])
            and row["slot"] == i + 1
            and integer(row["scheduled_wall_ns"])
            and row["scheduled_wall_ns"] == t + i * PERIOD
            and integer(row["finished_wall_ns"]),
            "changed slot or schema",
        )
        if row["gpu_uuid"]:
            devices.add(row["gpu_uuid"])
            require(gpu is None or row["gpu_uuid"] == gpu, "assignment mismatch")
    require(len(devices) <= 1, "device changed within schedule")
    return slots


def overlap_ns(a, b):
    """Only overlapping wall AND monotonic intervals of the same pair count."""
    left = right = total = 0
    while left < len(a) and right < len(b):
        x, y = a[left], b[right]
        overlap = min(
            min(x[f"end_{clock}_ns"], y[f"end_{clock}_ns"])
            - max(x[f"start_{clock}_ns"], y[f"start_{clock}_ns"])
            for clock in ("wall", "mono")
        )
        total += max(0, overlap)
        if x["end_mono_ns"] <= y["end_mono_ns"]:
            left += 1
        else:
            right += 1
    return total


def compare(ours: dict, theirs: dict, *, peer_uuid=None, own_uuid=None) -> dict:
    local = _validate(ours, "implementation", own_uuid)
    peer = _validate(theirs, "paper", peer_uuid)
    require(ours["start_wall_ns"] == theirs["start_wall_ns"], "different start times")
    output = []
    for a, b in zip(local, peer):
        ns = overlap_ns(a["intervals"], b["intervals"])
        a_ok, b_ok = (row["local_ok"] and _eligible(row) for row in (a, b))
        if not (a_ok and b_ok):
            reason = "incomplete_evidence"
        elif a["gpu_uuid"].lower() == b["gpu_uuid"].lower() or any(a[k] == b[k] for k in ("index", "pid")):
            reason = "same_resource"
        elif not ns:
            reason = "no_overlap"
        else:
            reason = None
        output.append(
            dict(
                slot=a["slot"],
                implementation=a["kind"],
                paper=b["kind"],
                implementation_ok=a_ok,
                paper_ok=b_ok,
                implementation_error=a["error_code"],
                paper_error=b["error_code"],
                overlap_ns=ns,
                verified=reason is None,
                reason=reason,
            )
        )
    return dict(
        start_wall_ns=ours["start_wall_ns"],
        slots=output,
        verified_count=sum(item["verified"] for item in output),
    )
