"""Offline W2 device checks. No experiment, dispatch, or authorization interface."""
import math
from policy import BASE, EXTRA, RESERVE, check_row, limits, returned
from observe import NS, require


def admission(idle, measured_delta, ready):
    """Preserve the conservative pre-probe estimate or increase it on new evidence."""
    require(math.isfinite(measured_delta) and measured_delta > 15000, "missing full-load measurement")
    result = limits(idle)
    floor = math.ceil(max(BASE + EXTRA, measured_delta + RESERVE)) + result["cushion"]
    require(all(t["card"]["free_mib"] >= floor and
                min(t["ram_free_mib"], t["commit_free_mib"]) >= 8192 for t in [*idle, ready]),
            "not enough capacity")
    return dict(result, entry_mib=floor)


def generation(rows, clock, worker):
    """Replay the independent CUDA witness. Never credit system activity or partial intervals."""
    inside = [t for t in rows if t["start"] > clock["sent"] and t["end"] < clock["headers"]]
    require(inside and clock["start"] <= clock["sent"] < clock["headers"] <= clock["end"]
            and clock["end"]-clock["start"] <= 100*NS, "invalid generation interval")
    require(clock["start"]-rows[0]["end"] >= 3*NS and rows[-1]["start"]-clock["end"] >= 5*NS,
            "insufficient pre/post samples")
    hits = [t for t in inside if t["runner"] == worker and t["card"]["util"] > 0 and
            t["start"]-t["period"]*NS > clock["sent"] and
            t["engine"].get(worker, {}).get("Cuda", 0) > 0 and worker in t["card"]["compute"]]
    require(hits, "no active CUDA worker interval")
    return inside, len(hits)


def return_check(rows, limit, owned):
    """Require a continuous clean tail, not a single low outlier."""
    require(rows and owned, "missing release observations")
    since = None
    for i, row in enumerate(rows):
        check_row(rows[i-1] if i else None, row)
        if returned(row, limit["return_mib"], owned):
            since = since or row["start"]
        else:
            since = None
    require(since is not None and rows[-1]["end"]-since >= 3*NS, "return not stable")
    final = rows[-1]["card"]
    return dict(seconds=(rows[-1]["end"]-since)/NS, background=len(final["compute"]),
                strict=not final["compute"] and final["used_mib"] <= limit["initial"],
                used=final["used_mib"], free=final["free_mib"])
