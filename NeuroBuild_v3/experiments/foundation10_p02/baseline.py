"""Authenticate the stopped p01 and reusable calibration without launching any jobs."""

from collections import Counter
import json
import os
import sys

import p02_paths as paths

# The earlier audit modules adjust sys.path for their standalone commands.
_original_path = sys.path[:]
try:
    import pilot_stop
    import evidence_zip
finally:
    sys.path[:] = _original_path

import cad10
import guard10
import session10
import stage10 as st
from stage10 import encode, require, sha, source


# SHA-256 over the original archive's SHA256SUMS lines for phase2/calibration/
# in byte order, retaining the final LF. Covers all saved job files and proofs.
CALIBRATION_INDEX = "23b828a69fac23d9968ee29fcaa4e4cec238c1fd8fb6245ab05440bd9d0bbeb5"


def _environment(frozen):
    """Read only the four previously pinned CAD files. Never import FreeCAD."""
    require(not {"NB09_CAD_PYTHON", "NB09_CAD_LIB"}.intersection(os.environ),
            "CAD environment override")
    raw = guard10._read(guard10.BASE / "freeze/prepared.json")
    require(sha(raw) == guard10.FROZEN, "CAD installation commitment")
    tools = {name: checksum for name, checksum in json.loads(raw)["environment"]["tools"].items()
             if name.startswith("tools/freecad/")}
    require(len(tools) == 4, "CAD file set changed")
    for name in tools:
        path = guard10.BASE / name
        require(all(not p.is_symlink() for p in (*reversed(path.parents), path))
                and path.is_file(), "linked or missing CAD installation")
    # The frozen environment comparison hashes the selected CAD files. It does
    # not query devices, import session_host or invoke either installed tool.
    current = session10.environment()
    current["inventory"] = dict(version="linux-login-v1", sha256=sha(source(paths.HOST / "session_host.py")))
    require(encode(current) == encode(frozen), "p01 CAD or isolation environment changed")
    return dict(environment_sha256=sha(encode(current)), tools_sha256=sha(encode(tools)),
                files=len(tools), version=cad10.VERSION, limits=current["limits"])


def _calibration_files(folder):
    """Rebuild only the calibration section of the independently retained index."""
    rows, counts = [], Counter()
    for path in evidence_zip.walk(folder):
        name = path.relative_to(folder.parent.parent).as_posix()
        require(evidence_zip.eligible(name), "unexpected calibration artifact")
        raw = evidence_zip.payload(path)
        rows.append((name, sha(raw)))
        counts[path.name] += 1
        if path.name in ("engine-log.json", "observation.json"):
            require(json.loads(raw)["version"] == cad10.VERSION, "recorded CAD version")
        if path.name == "limits.json":
            limits = json.loads(raw)
            require(limits["landlock"] >= 3 and limits["seccomp"] and limits["cpu_seconds"] == 25
                    and limits["cap_mib"] == 2560 and limits["file_bytes"] == 32 << 20,
                    "recorded isolation limits")
    index = "".join(f"{digest}  {name}\n" for name, digest in sorted(rows))
    require(sha(index.encode()) == CALIBRATION_INDEX, "p01 calibration archive index mismatch")
    return len(rows), counts


def _summary(controls, files, counts):
    totals = Counter()
    for item in controls:
        totals.update(item["counts"])
    writer, reader = counts["engine-log.json"], counts["observation.json"]
    successes = sum(item["stage"] == "pass" for item in controls)
    require(len(controls) == 33 and successes == 24 and sum(totals.values()) == 495
            and writer == counts["state.json"] == 493 and reader == counts["next.json"] == 429
            and totals["guard"] == writer - reader == 64 and totals["unreached"] == 2
            and counts["job.json"] == counts["access.json"] == counts["limits.json"] == writer + reader,
            "incomplete p01 calibration")
    return dict(controls=len(controls), passed=successes, detected_faults=len(controls) - successes,
                assigned=sum(totals.values()), writer=writer, saved=reader, reader=reader,
                guard=totals["guard"], unreached=totals["unreached"], files=files,
                index_sha256=CALIBRATION_INDEX, proofs_sha256=sha(encode(controls)))


def verify():
    """Return deterministic freeze data. No previous approval or live key is inherited."""
    run = paths.P01
    root = run / "phase2"
    with st.exclusive(run):
        # Includes the pinned interrupted session, receipt chain, original 44
        # proofs, st.verify and byte-for-byte comparison of all ordered inputs.
        stop = pilot_stop.audit(run)
        raw = source(root / "final.json")
        final = json.loads(raw)
        require(sha(raw) == source(root / "final.sha256").decode()
                and [final[k] for k in ("pilot_limit", "natural", "diagnostic")] == [1, 72, 24],
                "unexpected p01 final seal")
        environment = _environment(final["environment"])
        calibration = _summary(final["calibration"], *_calibration_files(root / "calibration"))
        return dict(run=run.name, final_sha256=sha(raw), provisional_sha256=final["provisional"],
                    requirements_sha256=final["requirements"],
                    journal_sha256=sha(source(root / "journal/live/pilot/events.jsonl")),
                    anchor_sha256=sha(source(root / "anchor/live/pilot/heads.sha256")),
                    recovery_end_sha256=stop["recovery_end_sha256"],
                    pilot=dict(stop["pilot"], pending="pilot"), natural_sent=0, diagnostic_sent=0,
                    environment=environment, calibration=calibration)
