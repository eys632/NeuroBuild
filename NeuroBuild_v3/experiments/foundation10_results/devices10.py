"""Offline device evidence for two interrupted attempts, before and after pilot send.

Only reads the local service/window records. No device, process or API probes.
The independent receipt journal determines reservation and response disposition.
"""
import argparse
import csv
import datetime as dt
import json
import os
from pathlib import Path
import re
from statistics import median
import sys

SOURCE = Path(__file__).resolve().parents[1] / "foundation10"
sys.path.insert(0, str(SOURCE))
import guard10 as g
from guard10 import NS, require

KST = dt.timezone(dt.timedelta(hours=9))
STANDARD = {"before.json", "released.json", "monitor.jsonl", "monitor-failure.json", "serve.log"}
EXTRA = {"ownership-v1.jsonl", "pending.json", "pilot-before.json", "discovery.json"}


def stamp(ns):
    seconds, part = divmod(ns, NS)
    return dt.datetime.fromtimestamp(seconds, KST).replace(microsecond=part // 1000).isoformat()


def files(path):
    require(path.resolve(strict=True) == path and path.is_dir(), "invalid evidence directory")
    return {p.name for p in path.iterdir()}


def read(path):
    return json.loads(g._read(path))


def stream(path):
    raw = g._read(path)
    require(raw.endswith(b"\n"), "incomplete log")
    return [json.loads(line) for line in raw.splitlines()]


def gaps(rows):
    for i, row in enumerate(rows):
        g.verify_gap(rows[i - 1] if i else None, row)
    values = sorted(b["device_ns"] - a["device_ns"] for a, b in zip(rows, rows[1:]))
    require(values, "not enough samples")
    return dict(n=len(values), min_s=values[0]/NS, median_s=median(values)/NS,
                p95_s=values[(95*len(values)-1)//100]/NS, max_s=values[-1]/NS,
                above_target=sum(v > g.INTERVAL for v in values), above_limit=sum(v > NS for v in values))


def check_window(window, before, release, uid):
    require(files(window) == {"begin.json", "end.json", "interrupted.json"}, "window layout")
    end = read(window / "end.json")
    start, final = end["before"], end["after"]
    require(start == read(window / "begin.json")["baseline"] and start["uid"] == final["uid"] == uid
            and end["start_kst"] == start["kst"] and end["end_kst"] == final["kst"]
            and dt.datetime.fromisoformat(start["kst"]).timestamp() < before["wall_ns"]/NS
            < release["wall_ns"]/NS < dt.datetime.fromisoformat(final["kst"]).timestamp(),
            "window binding")
    require(read(window / "interrupted.json")["reason"] == "device monitor failed"
            and end["monitor_status"] == "failed" and end["monitor_ok"] is False,
            "changed monitoring disposition")
    item = {key: release[key] for key in ("samples", "pending", "returned", "monitor_ok")}
    require(dict(item, remaining=[]) in end["services"] and end["returned"] is True
            and end["devices_returned"] is True and final["cad_free"] == [True, True]
            and g.returned_to_baseline(final["devices"], start["devices"], final["listener"],
                                       final["processes"]["service"] + final["processes"]["cad"]),
            "incomplete return")
    return dict(start_kst=start["kst"], end_kst=final["kst"], host_before=start["host"],
                host_after=final["host"], returned=True, device_returned=True, listener_free=True,
                cad_free=True, tracked_pids_remaining=[], monitor_ok=False)


def bind_raw(events, complete, uid, base):
    """The last raw record is never promoted into a complete monitor observation."""
    require(all(e["version"] == "study10-discovery-v1" for e in events)
            and all(a["mono_ns"] <= b["mono_ns"] for a, b in zip(events, events[1:])), "event order")
    raw = [e for e in events if e["event"] == "device"]
    paired = {row["device_ns"]: row for row in complete}
    require(len(raw) == len(paired)+1 == len(complete)+1
            and len({r["device_ns"] for r in raw}) == len(raw), "device count")
    for row in raw:
        g.check_devices(row["devices"], uid, base)
        require(row["start_ns"] <= row["device_start_ns"] <= row["device_ns"] <= row["mono_ns"]
                and row["ps"] == [], "device timing or residency")
    for row in raw[:-1]:
        peer = paired.get(row["device_ns"])
        require(peer and all(row[k] == peer[k] for k in ("start_ns", "device_start_ns", "devices", "ps"))
                and row["mono_ns"] <= peer["at_ns"], "raw and complete observations differ")
    return raw


def failures(events, raw, rows, owner, uid, clock):
    """Validate the pinned discovery probes separately from the later unbound PID."""
    pins, draining, cleared = {}, {}, {}
    for e in events:
        event = e["event"]
        if event not in {"pinned", "retiring", "cleared"}:
            continue
        child = e["identity"]
        pid = child["pid"]
        if event == "pinned":
            require(pid not in pins and e["parent"] == owner and child["parent"] == owner["pid"]
                    and child["start_ticks"] >= owner["start_ticks"]
                    and Path(child["exe"]).name in ("ollama", "llama-server")
                    and e["pinned_ns"] <= e["mono_ns"] < clock["start"], "child identity")
            pins[pid] = e
            continue
        require(pins[pid]["identity"] == child and e["status"] in ("absent", "zombie")
                and e["mono_ns"] < clock["start"], "invalid exit evidence")
        if event == "retiring":
            require(pid not in draining and e["pinned_ns"] == pins[pid]["pinned_ns"]
                    and e["pinned_ns"] <= e["device_ns"] <= e["exit_confirmed_ns"]
                    and 0 <= e["exit_confirmed_ns"] - e["last_seen_ns"] <= NS
                    and any(r["device_ns"] == e["device_ns"] and pid in r["retiring"]
                            and child in r["owners"] and str(pid) in r["devices"][uid]["compute"]
                            for r in rows), "unbound retirement")
            draining[pid] = e
        else:
            require(pid in draining and pid not in cleared
                    and draining[pid]["exit_confirmed_ns"] == e["exit_confirmed_ns"]
                    <= e["device_start_ns"] <= e["mono_ns"] <= e["exit_confirmed_ns"] + NS
                    and any(r["device_start_ns"] == e["device_start_ns"]
                            and str(pid) not in r["devices"][uid]["compute"] for r in rows),
                    "unconfirmed probe clearance")
            cleared[pid] = e["mono_ns"]
    observed = {int(p) for r in rows for p in r["devices"][uid]["compute"]}
    require(observed and observed == cleared.keys() == draining.keys(), "incomplete discovery clearance")
    bad, fail = raw[-1], events[-1]
    require(fail["event"] == "sample_failure" and fail["reason"] == "unverified compute PID"
            and fail["start_ns"] == bad["start_ns"] and bad["api"] and bad["key"] == "pilot"
            and clock["sent"] < bad["start_ns"] < bad["mono_ns"] < fail["mono_ns"] < clock["end"],
            "failure outside pilot")
    ((number, mib),) = bad["devices"][uid]["compute"].items()
    pid = int(number)
    unavailable, = [e for e in events if e["event"] == "child_unavailable" and e["pid"] == pid
                    and bad["mono_ns"] < e["mono_ns"] < fail["mono_ns"]]
    require(pid not in pins and pid != owner["pid"] and unavailable["parent"] == owner,
            "unexpected ownership evidence")
    return dict(pinned_children=len(pins), retired_and_cleared=len(cleared),
                probes=[dict(pid=p, parent=owner["pid"], start_ticks=pins[p]["identity"]["start_ticks"],
                             executable=Path(pins[p]["identity"]["exe"]).name,
                             exit_ns=draining[p]["exit_confirmed_ns"], cleared_ns=cleared[p])
                        for p in sorted(cleared)],
                unverified_pid=pid, unverified_mib=mib, parent_list_pid_match=True, owner_verified=False,
                unverified_pid_kst=stamp(bad["wall_ns"]), child_unavailable_kst=stamp(unavailable["wall_ns"]),
                failed_raw_to_unavailable_record_s=(unavailable["mono_ns"]-bad["mono_ns"])/NS,
                last_complete_to_failed_device_s=(bad["device_ns"]-rows[-1]["device_ns"])/NS)


def sample_csv(attempt, rows, raw, uid, peer, labels, clock=None):
    origin = rows[0]["start_ns"]
    queried = {r["device_ns"]: r["api"] for r in raw}
    output = []
    for source, group in (("monitor", rows), ("raw", raw)):
        prior = None
        for r in group:
            gpu, other = r["devices"][uid], r["devices"][peer]
            end = r["at_ns"] if source == "monitor" else r["mono_ns"]
            api = queried.get(r["device_ns"])
            output.append(dict(attempt=attempt, source=source, record=labels.get(r["device_ns"], "monitor"),
                key=r.get("key"), kst=stamp(r["wall_ns"]), wall_ns=r["wall_ns"], device_ns=r["device_ns"],
                start_s=(r["start_ns"]-origin)/NS, device_start_s=(r["device_start_ns"]-origin)/NS,
                device_s=(r["device_ns"]-origin)/NS, recorded_s=(end-origin)/NS,
                query_s=(r["device_ns"]-r["device_start_ns"])/NS,
                gap_s=(r["device_ns"]-prior)/NS if prior else None,
                device_minus_sent_s=(r["device_ns"]-clock["sent"])/NS if clock else None,
                uuid=uid, mib=gpu["mib"], pct=gpu["util"], compute=json.dumps(gpu["compute"]),
                peer_uuid=peer, peer_mib=other["mib"], peer_pct=other["util"],
                peer_compute=json.dumps(other["compute"]), loaded=r.get("loaded"),
                queried_ps=api, ps_count=len(r["ps"]) if api else None))
            prior = r["device_ns"]
    return output


def audit_service(folder, window, attempt):
    second = attempt == 2
    require(files(folder) - {"home", "tmp", "empty", "cache"} == STANDARD | (EXTRA if second else set()),
            "not the interrupted service layout")
    before, release, failure = [read(folder / (name+".json")) for name in ("before", "released", "monitor-failure")]
    uid, base = before["gpu"]["uuid"], before["devices"]
    g.check_devices(base, uid)
    peer, = set(base) - {uid}
    rows = stream(folder / "monitor.jsonl")
    log = g._read(folder / "serve.log").decode()
    require(release["monitor_ok"] is False and release["returned"] is True and release["pilot_sha256"] is None
            and release["pending"] == ("pilot" if second else None) and len(rows) == release["samples"]
            and before["wall_ns"] < rows[0]["wall_ns"] <= rows[-1]["wall_ns"]
            < failure["wall_ns"] < release["wall_ns"]
            and g.returned_to_baseline(release["devices"], base, None, []), "inconsistent service return")
    require(not any(marker in log for marker in ("POST ", "/api/chat", "/api/generate", "offloaded ",
                                                  "using device CUDA", "using device Vulkan", "library=Vulkan")),
            "unexpected completion or backend evidence")
    for row in rows:
        g.check_devices(row["devices"], uid, base)
        require(not row["loaded"] and row["runner"] is None and not row["ps"]
                and row["util"] == row["devices"][uid]["util"], "unexpected loaded sample")
    report = dict(attempt=attempt, service=folder.name, window=check_window(window, before, release, uid),
                  uuid=uid, peer_uuid=peer, index=before["gpu"]["index"], monitor_ok=False,
                  monitor_samples=len(rows), gap_s=gaps(rows), target_s=g.INTERVAL/NS, limit_s=1,
                  failure_reason=failure["error"], failure_kst=stamp(failure["wall_ns"]),
                  last_complete_to_failure_wall_s=(failure["wall_ns"]-rows[-1]["wall_ns"])/NS,
                  release_kst=stamp(release["wall_ns"]), released_pids=release["pids"],
                  start_mib=base[uid]["mib"], returned_mib=release["devices"][uid]["mib"],
                  loaded_samples=0, actual_context=None, offloaded_layers=None, runner_pid=None,
                  generation_cuda_verified=False, logged_chat_completions=0, positive_inflight=None)
    labels, raw, clock = {}, [], None
    if second:
        admission, pre, pending = [read(folder / (name+".json"))
                                   for name in ("discovery", "pilot-before", "pending")]
        clock, owner = pending["window"], admission["owner"]
        require(pending["key"] == "pilot" and set(clock) == {"start", "sent", "end", "wall_ns"}
                and pre["sample"]["at_ns"] < clock["start"] < clock["sent"] < clock["end"]
                and clock["start"]-rows[0]["at_ns"] >= 3*NS and clock["wall_ns"] < failure["wall_ns"]
                and failure["error"] == "unverified compute PID", "unexpected pilot clock or failure")
        require(g.discovery(log, uid, False) == admission["entry"] == pre["entry"]
                and admission["posts"] == pre["posts"] == 0 and owner["pid"] in release["pids"],
                "CUDA discovery or owner")
        g.model_ok(admission["model"], loaded=False)
        env = admission["service"]
        require(admission["version"] == "0.40.21" and env["CUDA_VISIBLE_DEVICES"] == uid
                and env["OLLAMA_VULKAN"] == "0"
                and f'Listening on {env["OLLAMA_HOST"]} (version {admission["version"]})' in log
                and env["NEUROBUILD_GPU_INDEX"] == str(before["gpu"]["index"])
                and env["NEUROBUILD_OLLAMA_URL"] == "http://" + env["OLLAMA_HOST"]
                and env["OLLAMA_CONTEXT_LENGTH"] == "16384" and env["OLLAMA_NO_CLOUD"] == "1"
                and env["OLLAMA_NUM_PARALLEL"] == env["OLLAMA_MAX_LOADED_MODELS"] == "1"
                and Path(env["VK_DRIVER_FILES"]) == folder/"empty" and not files(folder / "empty"),
                "discovery environment")
        events = stream(folder / "ownership-v1.jsonl")
        raw = bind_raw(events, rows + [admission["sample"], pre["sample"]], uid, base)
        owners = failures(events, raw, rows, owner, uid, clock)
        require({item["pid"] for item in owners["probes"]} <= set(release["pids"]), "release PID mismatch")
        labels = {admission["sample"]["device_ns"]: "discovery", pre["sample"]["device_ns"]: "pilot_before",
                  raw[-1]["device_ns"]: "failed_unverified"}
        report.update(stage="pilot_sent_no_headers", cuda_discovered=True, version=admission["version"],
                      service_pid=owner["pid"], service_parent=owner["parent"], service_start_ticks=owner["start_ticks"],
                      configured_context=int(env["OLLAMA_CONTEXT_LENGTH"]), endpoint=env["NEUROBUILD_OLLAMA_URL"],
                      tag_digest=admission["model"]["digest"], quantization=admission["model"]["details"]["quantization_level"],
                      ownership=owners, raw_samples=len(raw), failed_raw_samples=1)
    else:
        require(re.fullmatch(r"\[Errno 2\] No such file or directory: '/proc/[0-9]+'", failure["error"])
                and 'msg="inference compute" id=cpu' in log and all(not r["owners"] for r in rows),
                "unexpected first interruption")
        report.update(stage="before_dispatch", cuda_discovered=False, raw_samples=None, failed_raw_samples=None)
    samples = sample_csv(attempt, rows, raw, uid, peer, labels, clock)
    report.update(peak_mib=max(s["mib"] for s in samples), peak_pct=max(s["pct"] for s in samples),
                  peer_peak_mib=max(s["peer_mib"] for s in samples),
                  peer_peak_pct=max(s["peer_pct"] for s in samples), peer_compute_observed=False)
    request = dict(attempt=attempt, key="pilot", stage=report["stage"], sent=bool(clock),
                   start_kst=stamp(clock["wall_ns"]) if clock else None,
                   start_ns=clock and clock["start"], sent_ns=clock and clock["sent"],
                   headers_ns=None, end_ns=clock and clock["end"],
                   pre_s=(clock["start"]-rows[0]["at_ns"])/NS if clock else None,
                   client_elapsed_s=(clock["end"]-clock["start"])/NS if clock else None,
                   sent_to_end_s=(clock["end"]-clock["sent"])/NS if clock else None,
                   complete_inside_sent_to_end=sum(clock["sent"] < r["start_ns"] and r["at_ns"] < clock["end"]
                                                   for r in rows) if clock else None,
                   positive_inflight=None, post_response_s=None, monitor_ok=False, returned=True)
    return report, request, samples


def audit(root):
    require(root.parent.parent == g.LAB and re.fullmatch(r"s10-[0-9]{8}-p[0-9]{2}", root.parent.name)
            and root.name == "phase2", "expected private study 10 phase")
    def folders(name):
        keys = files(root/name)
        require(len(keys) == 2 and all(re.fullmatch("[a-f0-9]{32}", k) for k in keys), "expected two attempts")
        return [root/name/k for k in keys]
    services = sorted(folders("service"), key=lambda p: read(p/"before.json")["wall_ns"])
    windows = sorted(folders("windows"), key=lambda p: read(p/"begin.json")["baseline"]["kst"])
    docs, requests, samples = [], [], []
    for number, (service, window) in enumerate(zip(services, windows, strict=True), 1):
        report, request, rows = audit_service(service, window, number)
        docs.append(report)
        requests.append(request)
        samples.extend(rows)
    require(docs[0]["uuid"] == docs[1]["uuid"] and docs[0]["peer_uuid"] == docs[1]["peer_uuid"],
            "device assignment changed")
    return dict(attempts=docs, requests=requests), samples


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", required=True, type=Path)
    parser.add_argument("--out", required=True, type=Path)
    args = parser.parse_args()
    os.umask(0o077)
    root, out = args.root.absolute(), args.out.absolute()
    report, samples = audit(root)
    require(out.is_relative_to(root.parent) and out.resolve() == out and out != root.parent
            and out.relative_to(root.parent).parts[0].startswith("analysis-")
            and not out.exists() and not out.is_symlink(), "use a new private analysis directory")
    out.mkdir(mode=0o700, parents=True)
    for name, rows in (("device_requests.csv", report["requests"]), ("device_samples.csv", samples)):
        with (out / name).open("x", newline="", encoding="utf-8") as stream:
            writer = csv.DictWriter(stream, fieldnames=list(rows[0]))
            writer.writeheader()
            writer.writerows(rows)
    with (out / "devices.json").open("x", encoding="utf-8") as stream:
        json.dump(report, stream, indent=2, ensure_ascii=False, allow_nan=False)
    print("two interrupted attempts verified", len(samples), "recorded rows")


if __name__ == "__main__":
    main()
