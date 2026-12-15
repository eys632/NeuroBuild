"""Offline reconciliation of the three cold-start trials. Never opens NVML or a socket."""

import argparse
import csv
import json
import os
from pathlib import Path
import re
import sys

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parent))

from device import require
import jobs
import local as loc
from preload_latency import compare


def lines(path):
    data = loc.safe(path, private=True).read_bytes()
    require(data.endswith(b"\n"), "truncated record")
    return [json.loads(row) for row in data.splitlines()]


def processes(events, observations, samples, detail):
    clock = events[0]
    require(clock["event"] == "clock" and events[-1]["event"] == "closed", "open trace")
    pins = [e for e in events if e["event"] == "pin"]
    exits = [e for e in events if e["event"] == "exit_confirmed"]
    by_pid = {e["identity"]["pid"]: e for e in pins}
    end = {e["pid"]: e["mono_ns"] for e in exits}
    root, runner = detail["child"]["pid"], detail["runner"]["pid"]
    require(len(pins) == len(by_pid) == len(exits) == len(end) == events[-1]["exited"]
            == events[-1]["pinned"] and set(by_pid) == set(end), "incomplete lineage")
    require(by_pid[root]["identity"] == detail["child"] and by_pid[runner]["identity"] == detail["runner"]
            and detail["child"]["parent"] == clock["supervisor"]["pid"], "service identity")
    data = []
    for pid, pin in by_pid.items():
        ident, bound = pin["identity"], pin["confirmed_ns"]
        require(pin["pidfd"] >= 0 and bound <= pin["mono_ns"] < end[pid], "pin order")
        if pid != root:
            require(ident["parent"] == root and by_pid[root]["confirmed_ns"] < bound < end[root]
                    and ident["exe"] in (detail["runner"]["exe"], detail["child"]["exe"]),
                    "unexpected child")
        # /proc start ticks are quantized. Device times are observations, not kernel events.
        tick = ident["ticks"] * 10**9 // clock["hz"]
        first = pin["wall_ns"] - pin["boot_ns"] + tick
        seen = [i for i, row in enumerate(samples) if str(pid) in row["compute"]]
        retire = []
        for i, row in enumerate(observations):
            for m in row.get("missing", []):
                if m["pid"] == pid:
                    require(m["previously_owned"] and ident in row["retiring"] and i in seen
                            and row["phase"] in {"discovery", "loading", "release"},
                            "unverified retirement")
                    retire.append(m["exit_confirmed_ns"])
        outcome = dict(identity=ident, stage=pin["stage"], pidfd=pin["pidfd"],
                       role="service" if pid == root else "runner" if pid == runner else "helper",
                       birth_tick_wall_ns=first, tick_ns=10**9 // clock["hz"], pin_ns=bound,
                       exit_seen_ns=min([end[pid], *retire]), retiring=bool(retire), samples=len(seen))
        if seen:
            low, high = seen[0], seen[-1]
            require(high+1 < len(samples) and seen == list(range(low, high+1)), "uncleared or reappeared")
            require(bound <= samples[low]["device_start_ns"], "missing early binding")
            outcome.update(first_gpu_ns=samples[low]["device_ns"], last_gpu_ns=samples[high]["device_ns"],
                           clear_ns=samples[high+1]["device_ns"],
                           first_mib=samples[low]["compute"][str(pid)],
                           peak_mib=max(samples[i]["compute"][str(pid)] for i in seen))
            if retire:
                require(samples[high]["device_ns"] <= min(retire) <= max(retire)
                        <= samples[high+1]["device_start_ns"] < min(retire) + 10**9, "retirement gap")
        data.append(outcome)
    return data


def reconcile(out, trial, cfg):
    detail = loc.read(out / "end.json")
    result = detail["summary"]
    uid = cfg["gpu_uuid"]
    require(result["gpu_uuid"] == uid and result["monitor_ok"] and result["ownership_ok"]
            and result["completed"] == 1 and detail["version"] == cfg["version"]
            and result["pid"] == detail["runner"]["pid"]
            and result["returned"] and not result["error_code"] and not detail["remaining"]
            and not detail["listener"] and not detail["initial"][uid]["compute"]
            and not detail["final"][uid]["compute"]
            and detail["final"][uid]["mib"] <= detail["initial"][uid]["mib"], "failed trial")
    resident = loc.read(out / "resident.json")
    log = loc.safe(out / "child.log", private=True).read_text()
    jobs.backend(log, uid, True)
    require(len(re.findall(r'POST\s+"/api/chat"', log)) == 2, "unexpected POST count")
    for record in (resident, detail):
        require(record["digest"] == loc.PIN and record["context"] == 16384
                and record["quantization"] == "Q4_K_M" and record["runner"] == detail["runner"]
                and record["backend"] == "CUDA" and record["layers"] == 65
                and record["model_size_vram"] > 0, "resident mismatch")
    load = loc.read(out / "preload.receipt.json")["result"]
    require(load["done"] is True and load["done_reason"] == "load" and load["model"] == loc.MODEL
            and not any(load.get(k) for k in ("eval_count", "prompt_eval_count"))
            and not any(load["message"].get(k) for k in ("thinking", "content")), "generated on load")
    stream = lines(out / "synthetic.ndjson")
    last = stream[-1]
    text = "".join(row["message"].get("content", "") for row in stream)
    require(last["done"] is True and last["done_reason"] == "stop"
            and last["eval_count"] == detail["inferences"][0]["eval_count"] > 0
            and [part.strip() for part in text.split(",")] == list(map(str, range(1, 81))),
            "synthetic response")
    events, rows = lines(out / "timeline.jsonl"), lines(out / "observations.jsonl")
    samples = [dict(row, trial=trial) for row in events if row["event"] == "sample"]
    require(len(rows) == len(samples) == detail["samples"], "sample count")
    procs = processes(events, rows, samples, detail)
    owners = {p["identity"]["pid"]: p["identity"] for p in procs}
    gates = [e for e in events if e["event"] == "gate"]
    require([e["runner"] for e in gates] == [None, result["pid"]]
            and [e["kind"] for e in events if e["event"] == "request_enter"]
            == [e["kind"] for e in events if e["event"] == "response_complete"]
            == ["preload", "generation"], "request order")
    resident_events = [e for e in events if e["event"] == "resident"]
    require([(e["posts"], e["runner"]) for e in resident_events] ==
            [(1, result["pid"]), (2, result["pid"])], "resident identity")
    signatures = []
    for i, stage in enumerate(("preload", "generation")):
        intent = loc.read(out / (stage + ".intent.json"))
        receipt = loc.read(out / (stage + ".receipt.json"))
        request, = [e for e in events if e["event"] == "request_enter" and e["stage"] == stage]
        reply, = [e for e in events if e["event"] == "response_complete" and e["stage"] == stage]
        limit = gates[1]["mono_ns"] if not i else events[-1]["mono_ns"]
        require(gates[i]["mono_ns"] < intent["mono_ns"] < request["mono_ns"] < reply["mono_ns"]
                < receipt["mono_ns"] < resident_events[i]["mono_ns"] < limit, "receipt order")
        signatures.append(intent["request_sha256"])
    for item in procs:
        if item["role"] == "helper":
            boundary = gates[0 if item["stage"] == "discovery" else 1]["mono_ns"]
            require(max(item["exit_seen_ns"], item.get("clear_ns", 0)) <= boundary, "gate too early")
    window, = result["intervals"]
    require(loc.read(out / "generation.receipt.json")["result"] == window, "generation window")
    positive = []
    for sample, row in zip(samples, rows):
        card = row["devices"][uid]
        require(sample["at_ns"] == row["mono_ns"] and sample["start_ns"] == row["start_ns"]
                and all(sample[k] == card[k] for k in ("compute", "mib", "util"))
                and not row.get("failure") and card["index"] == result["index"], "device sample")
        require(set(row["devices"]) == set(detail["initial"]) and cfg["peer_uuid"] in row["devices"],
                "device set changed")
        for other, gpu in row["devices"].items():
            if other != uid:
                require(not set(map(int, gpu["compute"])).intersection(owners), "cross device")
        checked = {p["pid"]: p for p in row["owners"] + row["retiring"]}
        require(all(checked.get(int(k)) == owners[int(k)] for k in card["compute"])
                and all(owners.get(k) == value for k, value in checked.items()), "owner mismatch")
        if window["start_mono_ns"] <= row["start_ns"] <= row["mono_ns"] <= window["end_mono_ns"]:
            require(detail["runner"] in row["owners"] and card["compute"][str(result["pid"])] > 0,
                    "runner lost")
            if card["util"] > 0:
                positive.append(card["util"])
    require(len(positive) == detail["positive_overlap_samples"] > 0, "missing GPU evidence")
    return dict(trial=trial, start_ns=detail["started_mono_ns"], end_ns=detail["ended_mono_ns"],
                start_wall_ns=detail["started_wall_ns"], end_wall_ns=detail["ended_wall_ns"],
                processes=procs, request_hashes=signatures, window=window, positive=len(positive), peak_pct=max(positive),
                peak_mib=result["peak_mib"], tokens=last["eval_count"], count=len(rows)), samples


def audit(monitor):
    cfg = loc.config()
    folder = loc.safe(loc.BASE / "preload-check-v1", True, True)
    budget = loc.read(folder / "budget.json")
    require([budget[k] for k in ("trials", "preloads", "generations")] == [3, 3, 3], "budget")
    trials, samples = [], []
    for n in range(1, 4):
        start, end = (loc.read(folder / f"{n}.{part}.json") for part in ("start", "end"))
        key = end["run"]
        require(start["run"] == key and re.fullmatch("[a-f0-9]{32}", key)
                and end["trial"] == n and end["ok"] and end["posts"] == 2, "series identity")
        trial, rows = reconcile(loc.BASE / "runs" / key, n, cfg)
        require(trial["start_ns"] <= start["mono_ns"] < trial["end_ns"] <= end["mono_ns"]
                and (not trials or trials[-1]["end_ns"] < trial["start_ns"]), "trial order")
        require(not trials or trials[0]["request_hashes"] == trial["request_hashes"], "payload changed")
        trials.append(trial)
        samples.extend(rows)
    require(monitor.name == "monitor.jsonl" and monitor.is_relative_to(loc.ROOT / "runtime/foundations/10"),
            "expected historical device monitor")
    return dict(trials=trials, latency=compare(loc.safe(monitor, private=True), samples))


def process_table(path, doc):
    columns = ["trial", "stage", "role", "pid", "parent", "exe", "ticks", "birth_tick_wall_ns",
               "tick_ns", "pidfd", "pin_ns", "exit_seen_ns", "samples", "first_gpu_ns",
               "last_gpu_ns", "clear_ns", "first_mib", "peak_mib", "retiring"]
    with path.open("x", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, fieldnames=columns)
        writer.writeheader()
        for trial in doc["trials"]:
            for process in trial["processes"]:
                fields = dict(process)
                fields.update(fields.pop("identity"))
                writer.writerow(dict(trial=trial["trial"], **fields))


if __name__ == "__main__":
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--monitor", required=True, type=Path)
    doc = audit(parser.parse_args().monitor)
    output = loc.directory(loc.BASE / "audit") / "preload.json"
    loc.save(output, doc)
    process_table(output.with_name("processes.csv"), doc)
    print(output)
