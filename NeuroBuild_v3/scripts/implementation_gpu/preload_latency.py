"""Compare saved complete observations only. No probes, interpolation or trial bridging."""
import json
from pathlib import Path
from statistics import median

if __package__:
    from .incident import require, small
else:
    from incident import require, small

CLOCKS = ("start_ns", "device_start_ns", "device_ns", "at_ns")
MS = 10**6


def _stats(values):
    return dict(n=len(values), min=min(values)/MS, median=median(values)/MS, max=max(values)/MS,
                over_200ms=sum(x > 200*MS for x in values))


def _summarize(rows, historical=False):
    require(type(rows) is list and rows, "missing observations")
    query, post, gaps = [], [], []
    previous = trial = None
    trials = count = 0
    for row in rows:
        require(type(row) is dict and all(type(row.get(k)) is int for k in CLOCKS), "invalid clocks")
        times = [row[k] for k in CLOCKS]
        start, before, device, end = times
        require(0 <= start <= before <= device <= end <= start + 1000*MS, "invalid sample window")
        key = 0 if historical else row.get("trial")
        require(type(key) is int and key >= 0, "invalid trial")
        if previous:
            require(previous[-1] <= start, "overlap or reversed time")
        if trial != key:
            require(trial is None or (count >= 2 and key == trial+1), "missing intervals or reordered trial")
            trials += 1
            trial, count = key, 0
        else:
            require(all(0 < t-p <= 1000*MS for p, t in zip(previous, times)),
                    "missing or reversed observation")
            gaps.append(device - previous[2])
        count += 1
        previous = times
        query.append(device - before)
        post.append(end - device)
    require(count >= 2, "missing intervals")
    return dict(trials=trials, query_ms=_stats(query), post_ms=_stats(post), gap_ms=_stats(gaps))


def compare(monitor_path: Path, samples: list[dict]) -> dict:
    raw = small(monitor_path)
    require(raw.endswith(b"\n") and len(raw.splitlines()) == 17, "incomplete recovery monitor")
    old = [json.loads(line) for line in raw.splitlines()]
    return dict(historical=_summarize(old, historical=True), nvml=_summarize(samples))
