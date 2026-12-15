"""Audit the first pre-dispatch study 10 discovery failure using local records only.

This is deliberately specific to a stopped, single-attempt run. It cannot
reconcile a ledger, authorize a resume, probe hardware or contact a service.
"""

import argparse
import datetime as dt
import hashlib
import json
import os
from pathlib import Path
import re
import stat
import sys

LAB = Path(__file__).absolute().parents[2] / "runtime/foundations/10"
KST = dt.timezone(dt.timedelta(hours=9))
NS = 10**9
LIMIT = 1 << 20
PHASE_FILES = {"calibration", "final.json", "final.sha256", "provisional.sha256", "service", "windows"}
SERVICE_FILES = {"before.json", "monitor.jsonl", "monitor-failure.json", "serve.log", "released.json"}
WINDOW_FILES = {"begin.json", "interrupted.json", "end.json"}


def require(condition, message):
    if not condition:
        raise ValueError(message)


def directory(path):
    for node in (*reversed(path.parents), path):
        require(stat.S_ISDIR(node.lstat().st_mode), "directory expected, links prohibited")
    return path


def small(path):
    directory(path.parent)
    with os.fdopen(os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK), "rb") as file:
        before = os.fstat(file.fileno())
        require(stat.S_ISREG(before.st_mode) and before.st_size <= LIMIT, "invalid evidence type or size")
        value = file.read(LIMIT + 1)
        after = path.lstat()
        require(
            os.path.samestat(before, after)
            and len(value) == before.st_size
            and after.st_ctime_ns == before.st_ctime_ns,
            "evidence changed",
        )
        return value


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def stamp(ns):
    sec, sub = divmod(ns, NS)
    return dt.datetime.fromtimestamp(sec, KST).replace(microsecond=sub // 1000).isoformat()


def check_layout(phase, service, window):
    require(set(phase) == PHASE_FILES, "not a pre-reservation stop")
    require(
        SERVICE_FILES <= set(service) <= SERVICE_FILES | {"tmp", "empty", "home", "cache"},
        "missing service file or later activity",
    )
    require(set(window) == WINDOW_FILES, "unexpected window records")


def load(run):
    run = run.absolute()
    require(
        run.parent == LAB and re.fullmatch(r"s10-[0-9]{8}-p[0-9]{2}", run.name),
        "use the private study 10 run directory",
    )
    phase = directory(run / "phase2")
    op = run / "operations"
    index = json.loads(small(op / "pre-dispatch-evidence.json"))
    data = {}
    groups = {}
    for name, field in (("service", "service_folder"), ("windows", "window")):
        key = index[field]
        require(re.fullmatch("[a-f0-9]{32}", key), "invalid evidence key")
        base = directory(phase / name)
        require(list(base.iterdir()) == [base / key], "requires one original attempt")
        groups[name] = directory(base / key)
    check_layout(
        *(
            set(p.name for p in directory(d).iterdir())
            for d in (phase, groups["service"], groups["windows"])
        )
    )
    for folder, names in (
        (phase, {"final.json", "final.sha256", "provisional.sha256"}),
        (groups["service"], SERVICE_FILES),
        (groups["windows"], WINDOW_FILES),
    ):
        for name in names:
            path = folder / name
            content = small(path)
            require(
                digest(content) == index["sha256"][path.relative_to(phase).as_posix()],
                "evidence digest mismatch",
            )
            data[name] = content
    calibration = directory(phase / "calibration/evidence")
    controls = [k for k in index["sha256"] if k.startswith("calibration/evidence/")]
    require(len(index["sha256"]) == 44 and len(controls) == 33, "unexpected evidence count")
    for key in controls:
        name = key.removeprefix("calibration/evidence/")
        require(re.fullmatch(r"[a-z0-9-]+[.]json", name), "unexpected control name")
        require(digest(small(calibration / name)) == index["sha256"][key], "control digest mismatch")
    seal = digest(data["final.json"])
    frozen = json.loads(data["final.json"])
    require(
        seal == index["final"] == data["final.sha256"].decode()
        and frozen["provisional"] == data["provisional.sha256"].decode()
        and len(frozen["calibration"]) == 33,
        "final seal mismatch",
    )
    require(
        index["before_request"] and index["confirmed"] == index["unresolved"] == 0,
        "review the original receipts",
    )
    data["start-01.log"] = small(op / "start-01.log")
    return data


def timing(rows):
    require(len(rows) >= 2, "not enough samples")
    fields = ("start_ns", "device_start_ns", "device_ns", "at_ns")
    intervals = []
    for i, row in enumerate(rows):
        times = [row[key] for key in fields]
        require(times == sorted(times) and times[-1] - times[0] <= NS, "invalid or slow sample")
        if i:
            prior = rows[i - 1]
            require(
                prior["at_ns"] <= row["start_ns"] and all(0 < row[k] - prior[k] <= NS for k in fields),
                "gap or clock reversal",
            )
            intervals.append((row["device_ns"] - prior["device_ns"]) / 1e6)
    return dict(
        samples=len(rows),
        target_ms=200,
        limit_ms=1000,
        gaps_ms=intervals,
        query_ms=[(r["device_ns"] - r["device_start_ns"]) / 1e6 for r in rows],
    )


def check_evidence(data):
    before, failure, released, begin, end, stopped, final = [
        json.loads(data[name + ".json"])
        for name in ("before", "monitor-failure", "released", "begin", "end", "interrupted", "final")
    ]
    rows = [json.loads(line) for line in data["monitor.jsonl"].splitlines()]
    monitor = timing(rows)
    service = data["serve.log"].decode()
    start = data["start-01.log"].decode()
    require(
        not any(s in service for s in ("/api/chat", "/api/generate", "POST ", "offloaded "))
        and not any(s in start for s in ("[pilot]", "[natural]", "[diagnostic]")),
        "request or load evidence present",
    )
    require(
        "discovering available GPUs" in service
        and "context canceled" in service
        and 'msg="inference compute" id=cpu' in service,
        "unexpected discovery history",
    )
    require(
        re.fullmatch(r"\[Errno 2\] No such file or directory: '/proc/[0-9]+'", failure["error"])
        and ("FileNotFoundError: " + failure["error"]) in start
        and all(
            s in start
            for s in (
                "in _monitor",
                "in _snapshot",
                "in _child",
                "in _process",
                "in __enter__",
                "owners.append(self._child(pid))",
            )
        )
        and stopped["reason"] == "device monitor failed",
        "different failure",
    )
    require(
        end["before"] == begin["baseline"]
        and end["monitor_status"] == "failed"
        and end["monitor_ok"] is released["monitor_ok"] is False
        and released["pending"] is released["pilot_sha256"] is None
        and released["returned"] is end["returned"] is end["devices_returned"] is True
        and released["samples"] == len(rows),
        "release or monitor history differs",
    )
    uid = before["gpu"]["uuid"]
    baseline = before["devices"]
    require(len(baseline) == 2 and uid in baseline, "expected two devices")
    (other,) = set(baseline) - {uid}
    for row in rows:
        require(
            row["key"] is row["runner"] is None
            and not row["owners"]
            and not row["loaded"]
            and not row["ps"],
            "unexpected service activity",
        )
    for cards in [
        baseline,
        *[row["devices"] for row in rows],
        released["devices"],
        end["after"]["devices"],
    ]:
        require(
            cards.keys() == baseline.keys()
            and all(
                not gpu["compute"]
                and gpu["mib"] == baseline[key]["mib"]
                and gpu["graphics"] == baseline[key]["graphics"]
                for key, gpu in cards.items()
            ),
            "different allocation in complete samples",
        )
    require(
        before["wall_ns"]
        < rows[0]["wall_ns"]
        <= rows[-1]["wall_ns"]
        < failure["wall_ns"]
        < released["wall_ns"],
        "wall clock chronology",
    )
    limits = {k: final[k] for k in ("pilot_limit", "natural", "diagnostic")}
    require(tuple(limits.values()) == (1, 72, 24), "unexpected allocation")
    return dict(
        classification="pre_dispatch_process_vanished",
        owner="unknown",
        monitoring=monitor,
        failure_kst=stamp(failure["wall_ns"]),
        last_sample_to_failure_wall_ms=(failure["wall_ns"] - rows[-1]["wall_ns"]) / 1e6,
        complete_sample_util_pct=[r["devices"][uid]["util"] for r in rows],
        service_release_util_pct=released["devices"][uid]["util"],
        baseline_mib=[baseline[k]["mib"] for k in (uid, other)],
        pilot_sent=0,
        main_sent=0,
        responses=0,
        remaining=limits,
        resume_ready=False,
        monitor_ok=False,
        returned=True,
        service_release_kst=stamp(released["wall_ns"]),
        end_kst=end["end_kst"],
        final_sha256=digest(data["final.json"]),
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run", required=True, type=Path)
    args = parser.parse_args()
    try:
        result = check_evidence(load(args.run))
    except (OSError, ValueError, KeyError, TypeError, IndexError, RecursionError) as exc:
        print(json.dumps({"classification": "inconclusive", "error": type(exc).__name__}))
        return 2
    print(json.dumps(result, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
