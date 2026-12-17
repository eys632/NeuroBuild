"""Probe/W2 host policy. No study questions, study API or transport."""
import math
import os
import time
from pathlib import Path

from observe import NS, file_hash, image, processes, require, dw
from service_win import check_gap, model

MIB = 2**20
# Actual GGUF tensor layout, 16 full attention layers, one sequence.
FILES = (16547399008 + 931145984) / MIB
KV = 16384 * 16 * 4 * (256+256) * 2 / MIB
SSM = 48 * (48*128**2 + 3*10240) * 4 / MIB
BASE = max(18335, 17477738166/MIB, FILES+KV+SSM)
EXTRA = max(2048, math.ceil(.15*BASE))
RESERVE = 2048
DESKTOP = {
    "system", "csrss.exe", "dwm.exe", "systemsettings.exe", "applicationframehost.exe",
    "chrome.exe", "code.exe", "gcc.exe", "explorer.exe", "crossdeviceresume.exe",
    "searchhost.exe", "startmenuexperiencehost.exe", "shellexperiencehost.exe",
    "shellhost.exe", "msedgewebview2.exe", "lockapp.exe", "textinputhost.exe",
    "nvidia overlay.exe", "phoneexperiencehost.exe", "taskmgr.exe",
}


def limits(rows):
    require(len(rows) >= 50 and rows[-1]["end"]-rows[0]["start"] >= 8*NS, "short idle period")
    cards = [r["card"] for r in rows]
    used = [c["used_mib"] for c in cards]
    free = [c["free_mib"] for c in cards]
    delta = max(max(used)-min(used), max(free)-min(free))
    require(delta <= 256, "unstable idle allocation")
    cushion = max(64, math.ceil(2*delta))
    floor = math.ceil(BASE+EXTRA+cushion)
    require(min(free) >= floor and min(r["ram_free_mib"] for r in rows) >= 8192
            and min(r["commit_free_mib"] for r in rows) >= 8192, "low memory before load")
    return dict(expected_mib=BASE, buffer_mib=EXTRA, swing=delta, cushion=cushion,
                entry_mib=floor, abort_below_mib=RESERVE, initial=used[-1],
                low=min(used), high=max(used), return_mib=max(used)+cushion,
                w1_memory=min(c["headroom"] for c in cards) >= 24000)


def check_row(last, row):
    check_gap(last, row)
    require(0 < row["period"] <= 1, "GPU engine sample gap")
    require(row["card"]["free_mib"] >= RESERVE and row["ram_free_mib"] >= 4096
            and row["commit_free_mib"] >= 4096, "memory reserve exhausted")
    require(row["card"]["temp"] < 85, "temperature limit")


def engine_ok(activity):
    return all(k.lower() in {"3d", "copy"} for k in activity)


def audit_external(row, known, owned, observers, exits=()):
    """A private, reviewed roster must match birth, parent, path and digest.

    An engine-only observer must be the instrumentation itself. Unknown GPUs,
    processes, new contexts and compute engines are not desktop activity.
    """
    compute = set(row["card"]["compute"])
    graphics = set(row["card"]["graphics"])
    engines = set(row["engine_pids"])
    require(set(row["identities"]) == compute | graphics | engines, "incomplete attribution")
    for p, entry in row["identities"].items():
        if p in owned:
            require(entry and owned[p]["creation"] == entry[0]
                    and owned[p]["exe"].lower() != "conhost.exe", "stale GPU identity")
        elif p in observers:
            require(entry == observers[p] and p not in compute | graphics
                    and not row["engine"].get(p), "observer GPU activity")
        else:
            require(p in known and entry == known[p], f"unknown or reused GPU PID {p}")
            require(p in engines and p not in row["pending"], "unmeasured external engine")
            require(p not in compute or p in graphics, "unmatched external compute")
            activity = row["engine"].get(p, {})
            if not engine_ok(activity):
                # System's scheduling counters are not per-application inference.
                # Only a brief tick overlapping an owned CUDA child or its exit.
                correlated = set(exits) | (compute & owned.keys())
                require(p == 4 and entry[1:] == (0, 0, "System") and p not in compute | graphics
                        and correlated and set(activity) <= {"3D", "Copy", "Cuda"}
                        and 0 < activity.get("Cuda", 0) < 1, "non-desktop engine")
                row["kernel_overlap"] = sorted(correlated)


def reviewed(catalog):
    table = processes()
    checked = {}
    for pid, item in catalog.items():
        p, identity = int(pid), tuple(item["entry"])
        if identity[3].lower() not in DESKTOP or p not in table:
            continue
        require(table[p] == identity and image(p, identity) == item["path"], "review identity drift")
        if item["path"] != "kernel":
            require(file_hash(Path(item["path"])) == item["sha"], "review image drift")
        checked[p] = identity
    require(checked, "missing desktop review")
    return checked


def stable_birth(known, pid, entry):
    require(known.setdefault(pid, entry) == entry, "reused process or changed ancestry")


class Family(dw.Job):
    """Handle-pinned job. A signalled child may vanish between two queries."""
    def __init__(self):
        super().__init__()
        self.births = {}
        self.events = []

    def family(self, remaining=4):
        before = set(self.pids())
        try:
            group = super().family()
        except (OSError, dw.Stop) as exc:
            # The job PID list may still include a process whose handle is
            # signalled. Bound the skew, and never excuse a wrong image.
            if isinstance(exc, dw.Stop) and str(exc) != "detached or stale process":
                raise
            for _ in range(16):
                time.sleep(.005)
                after = set(self.pids())
                gone = before-after
                if gone and all(p in self.births and self.dead(p) for p in gone):
                    break
            else:
                raise dw.Stop(f"ambiguous job membership ({exc})") from exc
            require(self.pid in after, "service exited")
            self.events.append(dict(exited_during_query=sorted(gone), reason=str(exc)))
            require(remaining > 0, "excessive job churn")
            # Two concurrent discovery workers can both exit during collection.
            # Only repeat the read-only membership query, never an HTTP operation.
            return self.family(remaining-1)
        table = processes()
        alive = {}
        for p, record in group.items():
            if p not in table and p != self.pid and self.dead(p):
                self.events.append(dict(exited_before_inventory=p))
                continue
            require(p in table and table[p][0] == record["creation"], "job birth mismatch")
            stable_birth(self.births, p, table[p])
            if p == self.pid:
                require(table[p][1] == os.getpid(), "wrong service parent")
            elif record["exe"].lower() != "conhost.exe":
                parent = table[p][1]
                require(parent in self.known and self.known[parent]["creation"] <= table[p][0]
                        and self.known[parent]["exe"] == self.exe.name, "unowned runner parent")
            alive[p] = record
        return alive

    def dead(self, pid):
        return (pid in self.handles and pid not in self.pids()
                and dw._kernel("WaitForSingleObject", dw.H, dw.U)(self.handles[pid], 0) == 0)


def race_allowed(pid, previous, job, runner, repeat):
    """A stale discovery sample cannot establish residency or in-flight use."""
    return (pid != job.pid and pid != runner and pid in previous
            and pid in job.births and job.dead(pid) and pid not in repeat)


def residency(row, pid, baseline):
    require(len(row["ps"]) == 1 and pid in row["owners"]
            and pid in row["card"]["compute"] and pid in row["engine_pids"]
            and pid not in row["pending"] and row["card"]["compute"][pid] != 0
            and row["card"]["used_mib"]-baseline > 15000, "unconfirmed model allocation")
    model(row["ps"][0], True)
    require(row["ps"][0]["size_vram"] > 15000*MIB, "small GPU allocation")


def witnesses(rows, clock, pid):
    require(clock["start"] <= clock["sent"] < clock["headers"] <= clock["end"]
            and clock["start"]-rows[0]["end"] >= 3*NS
            and rows[-1]["start"]-clock["end"] >= 5*NS, "incomplete observation")
    inside = [r for r in rows if clock["sent"] < r["start"] <= r["end"] < clock["headers"]
              and r["runner"] == pid and r["card"]["util"] > 0]
    # A nonzero PDH interval must also start after the POST. The API cannot
    # be inferred from an engine label alone (some drivers schedule on 3D).
    hits = [r for r in inside if r["start"]-r["period"]*NS > clock["sent"]
            and r["engine"].get(pid)]
    require(hits, "no correlated in-flight GPU witness")
    return dict(positive=len(inside), attributed=len(hits))


def returned(row, threshold, service_pids):
    return (row["listener"] is None and not service_pids.intersection(row["identities"])
            and row["card"]["used_mib"] <= threshold)
