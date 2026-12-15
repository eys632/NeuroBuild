"""Offline audit of two pinned GPU summaries. Never starts a workload or queries hardware."""

import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parent))

import local as loc
import pair
from pair import require


def pinned(path, expected):
    """Bind the exact input bytes to the digest and the existing private-summary reader."""
    path = pair.private(path)
    before = loc.signature(path)
    doc = pair.read_summary(path)
    with path.open("rb") as stream:
        raw = stream.read(pair.MAX_BYTES + 1)
    require(before == loc.signature(path), "source changed")
    require(hashlib.sha256(raw).hexdigest() == expected, "source SHA-256 mismatch")
    require(json.loads(raw, object_pairs_hook=pair._unique) == doc, "source changed")
    return raw, doc


def compatible(raw, start, peer_uuid):
    """Accept only a complete zero-based paper exchange and patch exactly four digits."""
    original = json.loads(raw, object_pairs_hook=pair._unique)
    require(original["schema"] == pair.SCHEMA and original["role"] == "paper", "wrong exchange")
    require(original["start_wall_ns"] == start, "different start times")
    slots = original["slots"]
    require(isinstance(slots, list) and len(slots) == 4, "expected four slots")
    for i, (row, kind) in enumerate(zip(slots, pair.ROLES["paper"])):
        require(pair.integer(row["slot"]) and row["slot"] == i, "expected zero-based slots")
        require(
            row["kind"] == kind and row["scheduled_wall_ns"] == start + i * pair.PERIOD,
            "unexpected workload or schedule",
        )

    # Reject unknown formatting instead of rewriting timestamps or reserializing the source.
    offsets = [m.start(1) for m in re.finditer(rb'"slot"\s*:\s*([0-3])(?=\s*[,}])', raw)]
    require(len(offsets) == 4, "expected four literal slot digits")
    changed = bytearray(raw)
    for i, offset in enumerate(offsets):
        require(raw[offset] == ord("0") + i, "unexpected slot digit")
        changed[offset] += 1
    copy = json.loads(changed, object_pairs_hook=pair._unique)
    expected = dict(original, slots=[dict(row, slot=i + 1) for i, row in enumerate(slots)])
    require(copy == expected, "unexpected change outside slot numbers")
    pair._validate(copy, "paper", peer_uuid)
    return bytes(changed), offsets


def duration(events):
    return sum(w["end_mono_ns"] - w["start_mono_ns"] for w in events)


def intersections(left, right):
    """Count positive interval pairs independently from the official two-pointer sweep."""
    count = total = 0
    for a in left:
        for b in right:
            if b["end_mono_ns"] <= a["start_mono_ns"]:
                continue
            if b["start_mono_ns"] >= a["end_mono_ns"]:
                break
            wall = min(a["end_wall_ns"], b["end_wall_ns"]) - max(a["start_wall_ns"], b["start_wall_ns"])
            mono = min(a["end_mono_ns"], b["end_mono_ns"]) - max(a["start_mono_ns"], b["start_mono_ns"])
            if min(wall, mono) > 0:
                count += 1
                total += min(wall, mono)
    return count, total


def measurements(ours, paper, official):
    rows = []
    for a, b, verdict in zip(ours["slots"], paper["slots"], official["slots"], strict=True):
        count, total = intersections(a["intervals"], b["intervals"])
        require(total == verdict["overlap_ns"], "independent overlap disagrees")
        rows.append(
            dict(
                **verdict,
                implementation_ns=duration(a["intervals"]),
                paper_ns=duration(b["intervals"]),
                overlap_pairs=count,
                overlap_observed=count > 0,
                distinct_uuid=bool(
                    a["gpu_uuid"] and b["gpu_uuid"] and a["gpu_uuid"].lower() != b["gpu_uuid"].lower()
                ),
                distinct_index=None not in (a["index"], b["index"]) and a["index"] != b["index"],
                distinct_pid=bool(a["pid"] and b["pid"] and a["pid"] != b["pid"]),
                ownership_ok=[a["ownership_ok"], b["ownership_ok"]],
                monitor_ok=[a["monitor_ok"], b["monitor_ok"]],
                returned=[a["returned"], b["returned"]],
            )
        )
    return rows


def run(args):
    cfg = loc.config()
    _, ours = pinned(args.ours, args.ours_sha256)
    raw, _ = pinned(args.paper, args.paper_sha256)
    require(ours["start_wall_ns"] == args.start_wall_ns, "different start times")
    pair._validate(ours, "implementation", cfg["gpu_uuid"])
    data, offsets = compatible(raw, args.start_wall_ns, cfg["peer_uuid"])
    out = args.output.absolute()
    require(out.parent == pair.BASE, "use a fresh directory under the private GPU root")
    out.mkdir(mode=0o700)
    dest = out / "paper_compatible.json"
    with dest.open("xb") as file:
        file.write(data)
    digest = hashlib.sha256(data).hexdigest()
    saved, paper = pinned(dest, digest)
    require(
        len(saved) == len(raw) and [i for i, (a, b) in enumerate(zip(raw, saved)) if a != b] == offsets,
        "wrong byte changes",
    )

    # Delegate the verdict to the original command, with no access to any live workload.
    command = [
        sys.executable,
        "-I",
        "-B",
        str(loc.HERE / "gpu.py"),
        "compare",
        "--ours",
        str(args.ours),
        "--theirs",
        str(dest),
    ]
    official = json.loads(subprocess.check_output(command, timeout=30))
    require(
        official == pair.compare(ours, paper, own_uuid=cfg["gpu_uuid"], peer_uuid=cfg["peer_uuid"]),
        "CLI and library disagree",
    )
    rows = measurements(ours, paper, official)
    for path, pin in ((args.ours, args.ours_sha256), (args.paper, args.paper_sha256), (dest, digest)):
        pinned(path, pin)
    pair.write(out / "compare.json", official)
    audit = dict(
        start_wall_ns=args.start_wall_ns,
        implementation_sha256=args.ours_sha256,
        paper_sha256=args.paper_sha256,
        compatible_sha256=digest,
        changed_byte_offsets=offsets,
        slots=rows,
        observed_count=sum(r["overlap_observed"] for r in rows),
        verified_count=official["verified_count"],
    )
    pair.write(out / "audit.json", audit)
    return audit


def main():
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("ours", "paper"):
        parser.add_argument("--" + name, type=Path, required=True)
        parser.add_argument("--" + name + "-sha256", required=True)
    parser.add_argument("--start-wall-ns", type=int, required=True)
    parser.add_argument("--output", type=Path, required=True)
    try:
        print(json.dumps(run(parser.parse_args()), indent=2))
    except (ValueError, OSError, RuntimeError, KeyError, TypeError, subprocess.SubprocessError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
