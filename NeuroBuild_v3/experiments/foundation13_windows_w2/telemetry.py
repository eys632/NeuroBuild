"""Reconstruct W2 device evidence from disk only. No service, sensor or dispatch calls."""
import hashlib
import re

from core import W1, NS, data, decode, private, read, require
from policy import audit_external, check_row, residency
from probe import backend
from replay import numbers
from service_win import model
from w2 import admission, generation, return_check


class Summary:
    """Sample statistics, not time-weighted energy or per-process VRAM estimates."""
    def __init__(self):
        self.n, self.values, self.sums = 0, {}, {}

    def add(self, row):
        c = row["card"]
        self.n += 1
        if self.n == 1:
            self.values["rss_first_mib"] = row["rss_mib"]
        self.values["rss_last_mib"] = row["rss_mib"]
        for key, value in (("used_max", c["used_mib"]), ("free_min", c["free_mib"]),
                           ("ram_free_min", row["ram_free_mib"]),
                           ("commit_free_min", row["commit_free_mib"]),
                           ("rss_max_mib", row["rss_mib"]), ("ram_mib", row["ram_mib"]),
                           ("cpu", row["cpu"]), ("util", c["util"]),
                           ("temp", c["temp"]), ("watts", c["watts"])):
            op = min if key.endswith("_min") else max
            self.values[key] = op(self.values.get(key, value), value)
            if key in ("cpu", "util", "watts", "temp"):
                self.sums[key] = self.sums.get(key, 0) + value

    def result(self):
        return dict(self.values, samples=self.n,
                    **{k+"_mean": v/self.n for k, v in self.sums.items()})


def _receipts(receipts, end):
    require(len(receipts) == 290, "incomplete receipt count")
    previous = None
    for n, a in enumerate(receipts):
        c = a["clock"]
        require(a["n"] == n and a["runner"] == end["runner"]
                and a["pilot"] == (end["pilot"] if n else None), "wrong receipt identity")
        require(64 <= a["before"] < a["after"] < end["samples"]
                and 0 < c["start"] <= c["sent"] < c["headers"] <= c["end"]
                and c["end"]-c["start"] <= 100*NS, "invalid receipt interval")
        if previous:
            require(previous["after"] <= a["before"] and
                    previous["clock"]["end"] <= c["start"], "overlapping dispatch")
        previous = a


def _request(a, window, pilot_rows, inference, runner, limit, idle, delta):
    """Only the device pilot has minimum duration and positive CUDA requirements."""
    n, clock, first, last = a["n"], a["clock"], window[0], window[-1]
    require(first["end"] <= clock["sent"] and last["start"] >= clock["end"]
            and first["listener"] == last["listener"] and first["listener"] is not None
            and last["runner"] == runner and (first["runner"] == runner if n else
                                               first["runner"] is None), "request boundary")
    expected = (("load", "loaded") if n == 0 else ("pilot",) if n == 1 else ("main",))
    require(all(r["pending_post"] == n and r["stage"] in expected for r in window[1:]),
            "wrong in-flight reservation")
    if not n:
        require(admission(idle, delta, first) == limit and
                not set(first["owners"]).intersection(first["card"]["compute"]),
                "load admission drift")
    if n == 1:
        _, count = generation(pilot_rows, clock, runner)
        require(a["pilot"] == count, "wrong pilot evidence")
    current, hits = Summary(), 0
    for row in window:
        if clock["sent"] < row["start"] and row["end"] < clock["headers"]:
            current.add(row)
            if n >= 2:
                inference.add(row)
            if (row["runner"] == runner and row["card"]["util"] > 0 and
                    row["start"]-row["period"]*NS > clock["sent"] and
                    row["engine"].get(runner, {}).get("Cuda", 0) > 0 and
                    runner in row["card"]["compute"]):
                hits += 1
    for key in ("used", "free", "temp", "util"):
        field = key+"_mib" if key in ("used", "free") else key
        if key in a:
            require(a[key] == last["card"][field], "receipt telemetry drift")
    return dict(n=n, wall=(clock["end"]-clock["start"])/NS, cuda=hits,
                **current.result())


def _verify(rows, receipts, start, end, cfg):
    _receipts(receipts, end)
    service, runner = end["service"], end["runner"]
    birth = {int(p): tuple(x) for p, x in end["births"].items()}
    observers = {int(p): tuple(x) for p, x in start["observers"].items()}
    background = {int(p): tuple(x) for p, x in start["background"].items()}
    require(birth[runner][1] == service and birth[runner][-1] == "llama-server.exe"
            and birth[service][-1] == "ollama.exe" and birth[service][1] in observers,
            "invalid job ancestry")
    limit = start["limits"]
    delta = start["prior_delta"]
    require(delta == 18021.3046875, "unexpected technical baseline")
    idle, pilot_rows, tail, window, results = [], [], [], [], []
    overall, inference = Summary(), Summary()
    gap = ps = kernel = unknown = resolved = post_gap = 0
    prev = None
    stage = -1
    stages = ("idle", "discovery", "load", "loaded", "pilot", "main", "return")
    for i, row in enumerate(rows):
        require(row["seq"] == i and "failure" not in row, "missing or failed sample")
        current = stages.index(row["stage"])
        require(stage <= current <= stage+1 and (i < 64) == (current == 0),
                "monitor phase or idle count")
        boundary = current == 6 and stage != 6
        stage = current
        check_row(None if boundary else prev, row)
        if boundary:
            post_gap = row["start"]-prev["end"]
            require(post_gap >= 0, "return clock reversal")
        elif prev:
            gap = max(gap, *(row[k]-prev[k] for k in ("start", "nvml_start", "nvml_end", "end")))
        c, owners = row["card"], row["owners"]
        if i == 0:
            luid, total = row["luid"], c["total_mib"]
        require(row["observer"] == birth[service][1] and row["luid"] == luid
                and c["wddm"] and c["uuid"] == cfg["gpu_uuid"] and c["driver"] == cfg["driver"]
                and c["total_mib"] == total and c["name"] == "NVIDIA GeForce RTX 4090",
                "device or observer changed")
        require(all(birth[p][0] == t["creation"] and birth[p][-1] == t["exe"]
                    and t["pid"] == p for p, t in owners.items()), "job identity changed")
        exits = {p for p in row["departed"] if prev and p in prev["owners"]
                 and p in prev["engine_pids"] and p not in row["identities"]
                 and p not in owners and p != service}
        kernel_record = row.pop("kernel_overlap", None)
        audit_external(row, background, owners, observers, exits)
        require(row.get("kernel_overlap") == kernel_record, "unverified kernel event")
        kernel += int(kernel_record is not None)
        if stage in (0, 6):
            require(not owners and row["listener"] is None, "unexpected service")
            (idle if stage == 0 else tail).append(row)
        else:
            require(service in owners and (row["listener"] == service or
                    stage == 1 and row["listener"] is None), "service ownership")
        if 3 <= stage <= 5:
            require(row["runner"] == runner and set(owners).intersection(c["compute"]) == {runner},
                    "unexpected worker allocation")
            residency(row, runner, limit["high"])
            ps += 1
            unknown += int(c["compute"][runner] is None)
            if len(results) <= 1:
                pilot_rows.append(row)
        else:
            require(row["runner"] is None, "worker outside loaded interval")
        if row.get("departed_job"):
            # Device.sample has already checked the signalled process handles.
            # The skewed first query is never credited as a CUDA observation.
            stale = set(row["departed_job"])
            require(resolved < len(end["skew"]), "missing exit query")
            raw = end["skew"][resolved]
            require(raw["start"] == row["start"] and raw["nvml_end"] <= row["nvml_start"]
                    and not stale.intersection({runner, service, *row["identities"]})
                    and stale <= birth.keys() and all(str(p) in raw["identities"]
                    and (raw["identities"][str(p)] is None or
                         tuple(raw["identities"][str(p)]) == birth[p]) for p in stale),
                    "invalid transient exit")
            resolved += 1
        overall.add(row)
        if len(results) < len(receipts):
            a = receipts[len(results)]
            if a["before"] <= i <= a["after"]:
                window.append(row)
            if i == a["after"]:
                results.append(_request(a, window, pilot_rows, inference, runner, limit, idle, delta))
                window = [row] if len(results) < 290 and receipts[len(results)]["before"] == i else []
        prev = row
    require(overall.n == end["samples"] and len(results) == 290 and len(end["skew"]) == resolved,
            "missing telemetry")
    released = return_check(tail, limit, set(birth))
    require(released == end["release"] and tail[-1]["end"]-tail[0]["start"] <= 20*NS,
            "release evidence mismatch")
    return dict(overall=overall.result(), inference=inference.result(), requests=results,
                idle_samples=len(idle), return_samples=len(tail),
                pilot_before_s=(receipts[1]["clock"]["start"]-pilot_rows[0]["end"])/NS,
                pilot_after_s=(pilot_rows[-1]["start"]-receipts[1]["clock"]["end"])/NS,
                limits=limit, released=released, pilot=end["pilot"], runner_ps=ps,
                largest_gap_ms=gap/1e6, job_shutdown_gap_ms=post_gap/1e6,
                elapsed_s=(tail[-1]["end"]-idle[0]["start"])/NS,
                main_cuda_requests=sum(a["cuda"] > 0 for a in results[2:]),
                main_cuda_samples=sum(a["cuda"] for a in results[2:]),
                main_no_inner_samples=sum(not a["samples"] for a in results[2:]),
                kernel_ticks=kernel, discovery_races=len(end["races"]), skew=resolved,
                runner_vram_unknown_samples=unknown, w1_memory=limit["w1_memory"],
                gpu=c["name"], driver=c["driver"], total_mib=total)


def audit(folder, receipts):
    """Offline replay over a completed device folder. Fail closed on gaps or drift."""
    cfg = decode(read(W1/"host.json"))
    start, end, boot = (data(folder/name) for name in ("initial.json", "release.json", "startup.json"))
    require(end["returned"] and end["empty"] and end["port_free"] and not end["errors"]
            and end["monitor"] is None, "unclean service termination")
    require(boot["version"]["version"] == "0.40.21" and len(boot["tags"]) == 1, "startup drift")
    model(boot["tags"][0], False)
    log = private(folder/"child.log").read_text("utf-8", errors="replace")
    backend(log, cfg["gpu_uuid"], True, 290)
    require(re.search(r"llama_context: n_ctx\s*=\s*16384\b", log)
            and "Ollama cloud disabled: true" in log, "context or cloud drift")
    sha = hashlib.sha256()

    def stream(file):
        for line in file:
            require(line.endswith(b"\n"), "incomplete monitor record")
            sha.update(line)
            yield numbers(decode(line))

    with private(folder/"samples.jsonl").open("rb") as f:
        result = _verify(stream(f), receipts, start, end, cfg)
    require(sha.hexdigest() == end["sha"], "monitor digest mismatch")
    return result
