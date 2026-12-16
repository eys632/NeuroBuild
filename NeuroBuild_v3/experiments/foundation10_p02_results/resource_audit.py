"""Offline verification of p02 timing, device residency and saved CAD jobs.

Consumes only committed observations and the completion record. Nothing here
can start a service, execute supplied model text or submit a CAD job.
"""
from collections import Counter
from datetime import datetime
from hashlib import sha256
import json
import os
from pathlib import Path
import re
from statistics import median

BASE = Path(__file__).resolve().parents[2]
RUN = BASE / "runtime/foundations/10/s10-20261216-p02"
SEAL = "696dee11fac57612240b361744f824ae9373696c368fd49dd43465ea41c4b59e"
NS = 10**9


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def read(path, checksum=None):
    require(path.resolve(strict=True) == path and path.is_file(), "unsafe evidence path")
    data = path.read_bytes()
    if checksum is not None:
        require(sha256(data).hexdigest() == checksum, "changed evidence " + path.name)
    return data


def doc(path, checksum=None):
    return json.loads(read(path, checksum))


def lines(path):
    return [json.loads(line) for line in read(path).splitlines()]


def usage(samples):
    require(len(samples) >= 2, "missing host samples")
    busy, periods = [], []
    for a, b in zip(samples, samples[1:]):
        elapsed = b["mono_ns"] - a["mono_ns"]
        total, idle = b["total"] - a["total"], b["idle"] - a["idle"]
        require(elapsed > 0 and total > 0 and 0 <= idle <= total, "CPU counter order")
        busy.append(100 * (1 - idle / total))
        periods.append(elapsed / NS)
    a, b = samples[0], samples[-1]
    return dict(samples=len(samples), first_ns=a["wall_ns"], last_ns=b["wall_ns"],
                max_interval_s=max(periods), median_busy_pct=median(busy), max_busy_pct=max(busy),
                overall_busy_pct=100*(1-(b["idle"]-a["idle"])/(b["total"]-a["total"])),
                min_available_gib=min(s["available_kib"] for s in samples) / 2**20)


def check_samples(rows, resident):
    uid = next(k for k in resident["initial"] if k in resident["device_line"])
    other, = set(resident["initial"]) - {uid}
    runner = resident["runner"]
    require(runner["parent"] == resident["child"]["pid"] and
            resident["backend"] == "CUDA" and resident["layers"] == 65 and
            resident["context"] == 16384 and resident["quantization"] == "Q4_K_M", "device pin")
    gaps = []
    loaded = []
    for position, row in enumerate(rows):
        require(row["start_ns"] <= row["device_start_ns"] <= row["device_ns"] <= row["at_ns"]
                <= row["start_ns"] + NS, "slow query")
        if position:
            prev = rows[position-1]
            require(row["start_ns"] >= prev["at_ns"], "overlap")
            for field in ("start_ns", "device_start_ns", "device_ns", "at_ns"):
                gap = row[field] - prev[field]
                require(0 < gap <= NS, "sample gap")
            gaps.append((row["device_ns"]-prev["device_ns"])/1e6)
        cards = row["devices"]
        require(set(cards) == {uid, other} and not cards[other]["compute"]
                and cards[other]["mib"] == resident["initial"][other]["mib"], "other allocation")
        own = cards[uid]
        require(own["index"] == resident["initial"][uid]["index"]
                and own["util"] == row["util"] and 0 <= row["util"] <= 100, "card identity")
        if row["loaded"]:
            model, = row["ps"]
            require(row["runner"] == runner and runner in row["owners"] and
                    list(own["compute"]) == [str(runner["pid"])] and
                    model["digest"] == resident["digest"] and
                    model["details"]["quantization_level"] == "Q4_K_M" and
                    model["context_length"] == 16384, "resident evidence")
            loaded.append(row)
    require(len(loaded) > 0 and gaps, "no generation samples")
    return dict(total=len(rows), resident=len(loaded), median_gap_ms=median(gaps),
                max_gap_ms=max(gaps), peak_mib=max(r["devices"][uid]["mib"] for r in rows),
                other_mib=resident["initial"][other]["mib"], initial_mib=resident["initial"][uid]["mib"],
                peak_pct=max(r["util"] for r in loaded), median_pct=median(r["util"] for r in loaded),
                positive=sum(r["util"] > 0 for r in loaded))


def request_times(service, plan, proofs, rows):
    times = {}
    last = 0
    for i, (key, _, fingerprint) in enumerate(plan):
        before = doc(service / (key + "-before.json"))
        after = doc(service / (key + "-after.json"), proofs[key]["evidence"])
        phase = key.split("-")[0]
        clock = after["clock"]
        a, b = before["sample"], after["sample"]
        require(before["posts"] == i and after["posts"] == i+1 and
                after["request_sha256"] == fingerprint, "submission order")
        require(last <= a["start_ns"] <= a["at_ns"] <= clock["start"] <= clock["sent"]
                < clock["headers"] <= clock["end"] <= b["start_ns"] <= b["at_ns"], "timing")
        last = b["at_ns"]
        witnessed = sum(clock["sent"] < r["start_ns"] and r["at_ns"] < clock["headers"] and
                          r["loaded"] and r["util"] > 0 for r in rows)
        if phase == "pilot":
            proof = after["proof"]
            require(witnessed == proof["positive"] > 0 and
                    clock["start"] - rows[0]["at_ns"] == proof["before_ns"] >= 3*NS and
                    b["start_ns"] - clock["end"] >= 5*NS and proof["after_ns"] >= 5*NS, "pilot")
        times[key] = dict(phase=phase, positive_samples=witnessed,
                          http_s=(clock["end"]-clock["start"])/NS,
                          before_s=(clock["start"]-a["start_ns"])/NS,
                          after_s=(b["at_ns"]-clock["end"])/NS)
    return times


def stages(times):
    result = {}
    for label in ("preload", "pilot", "natural", "diagnostic"):
        entries = [v for v in times.values() if v["phase"] == label]
        result[label] = dict(n=len(entries), positive_calls=sum(v["positive_samples"] > 0 for v in entries),
                             **{name: sum(v[name] for v in entries)
                                for name in ("positive_samples", "http_s", "before_s", "after_s")})
    return result


def job_summary(folder):
    """Verify writer and reader separately, including the actual shape bytes."""
    count, durations = Counter(), []
    for path in folder.glob("natural-*/*/state.json"):
        state = doc(path)
        count[state["stage"]] += 1
        work = path.parent / "work"
        ids = [state[lane] for lane in ("writer", "reader") if lane in state]
        require(len(ids) == len(set(ids)) and
                all(re.fullmatch("[a-f0-9]{32}", job) for job in ids), "job identifiers")
        jobs = []
        for index, identifier in enumerate(ids):
            wd = work / identifier
            meta = doc(wd / "job.json")
            limits = doc(wd / "limits.json")
            require(meta["script"] == ("worker.py", "observe.py")[index] and
                    meta["code"] == 0 and meta["unchanged"] and meta["access_ok"] and
                    limits == meta["limits"] and limits["seccomp"] and limits["landlock"] >= 3
                    and limits["cap_mib"] == 2560 and limits["cpu_seconds"] == 25, "CAD job audit")
            require(meta["outputs"] == ({"observation.json": state["observation"]} if index
                                         else state["files"]), "CAD index")
            for name, digest in meta["outputs"].items():
                require(Path(name).name == name, "invalid output name")
                read(wd / name, digest)
            jobs.append(meta)
            durations.append(meta["ms"])
        count["writer"] += 1
        if len(ids) == 2:
            require(jobs[0]["pid"] != jobs[1]["pid"], "same readback process")
            objects = doc(work / ids[1] / "observation.json")["objects"]
            shapes = {k: v for k, v in state["files"].items() if k.endswith(".brep")}
            require({k+".brep": v["sha256"] for k, v in objects.items()} == shapes
                    and "u.brep" in shapes, "wrong BREP")
            count["reader"] += 1
            count["design_breps"] += len(shapes)-1
        else:
            require(not any(f.endswith(".brep") for f in state["files"]), "unverified BREP")
    require(len(durations) == sum(1 for _ in folder.glob("natural-*/*/work/*/job.json")),
            "unaccounted CAD job")
    return dict(counts=dict(count), jobs=len(durations), sum_ms=sum(durations),
                median_ms=median(durations) if durations else None)


def audit(run):
    stage, root = run / "phase1", run / "phase2"
    complete = doc(root / "completed.json")
    frozen = doc(stage / "freeze.json", SEAL)
    require(complete["seal"] == SEAL and not complete["p02"]["hold"] and
            complete["p02"]["charged"] == frozen["budget"] and
            len(complete["p02"]["states"]) == 98 and
            set(complete["p02"]["states"].values()) == {"confirmed"}, "not complete")
    end = doc(root / "window/end.json", complete["release_sha256"])
    svc = root / "service"
    release = doc(svc / "released.json")
    require(end["returned"] and end["monitor_ok"] and release["returned"] and
            release["monitor_ok"] and release["posts"] == 98 and release["pending"] is None, "release")
    monitors = lines(svc / "monitor.jsonl")
    require(len(monitors) == release["samples"], "monitor count")
    resident = doc(svc / "resident.json")
    gpu = check_samples(monitors, resident)
    trace = lines(svc / "timeline.jsonl")
    pins = [row for row in trace if row["event"] == "pin"]
    exits = [row["pid"] for row in trace if row["event"] == "exit_confirmed"]
    require(sorted(exits) == sorted(row["identity"]["pid"] for row in pins)
            == sorted(release["pids"]) and len(set(exits)) == len(exits), "exit confirmations")
    gpu["pins"] = dict(Counter(row["stage"] for row in pins))
    gpu["exited"] = len(exits)
    index = doc(root / "proofs.json")
    require(index["seal"] == SEAL, "proof index")
    requests = request_times(svc, frozen["ordered"], index["proofs"], monitors)
    elapsed = doc(root / "collection-time.json")
    start, finish = map(datetime.fromisoformat, (end["start_kst"], end["end_kst"]))
    sections = {name: job_summary(root / name) for name in ("primary", "replay")}
    require(sections["primary"]["counts"] == sections["replay"]["counts"], "CAD counts")
    return dict(seal=SEAL, window_s=(finish-start).total_seconds(),
                collection_s=(elapsed["end_ns"]-elapsed["start_ns"])/NS,
                assessment_s={k: v/NS for k, v in doc(root/"timing.json")["assessment_ns"].items()},
                gpu=gpu, stages=stages(requests), cad=sections, requests=requests,
                host=usage(lines(run / "operations/host.jsonl")))


if __name__ == "__main__":
    os.umask(0o077)
    print(json.dumps(audit(RUN), allow_nan=False, indent=2))
