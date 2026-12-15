"""Read-only authentication of the *first* stopped attempt, including after a resume."""
import json
import re

from bootstrap import HERE, HOST, INCIDENT
import incident
import stage10 as st
from stage10 import encode, require, sha, source

# Commitment to the single authorized dataset. No host paths, service IDs or logs.
COMMITMENT = "46ad6f4cbfb1f4b6db25d8d3668fbb5feb09d8a327924308a725a2b5c17f35d9"
VERSION = "study10-pre-dispatch-v1"


def names(folder):
    return {f.name for f in incident.directory(folder).iterdir()}


def pins(run):
    files = (run / "phase1/provisional.json", run / "phase2/final.json",
             run / "operations/pre-dispatch-evidence.json", run / "operations/start-01.log",
             HOST / "session_host.py", run / "phase1/files.sha256")
    return {"run": run.name, **{p.name: sha(incident.small(p)) for p in files}}


def layer():
    """Keep the additional execution code separate from both historical seals."""
    files = {p.name: sha(source(p)) for p in sorted(HERE.glob("*.py")) if not p.name.startswith("test_")}
    for name in ("incident.py", "local.py", "device.py"):
        files["implementation_gpu/" + name] = sha(source(INCIDENT / name))
    return dict(version=VERSION, files=files, sha256=sha(encode(files)))


def original(run, *, pristine):
    """Never relax incident.load's first-attempt-only policy or scan other attempts as originals."""
    expected = pins(run)
    require(sha(encode(expected)) == COMMITMENT, "wrong run, freeze, adapter or incident")
    require(st.verify(run) == expected["provisional.json"], "changed provisional")
    phase = run / "phase2"
    index = json.loads(incident.small(run / "operations/pre-dispatch-evidence.json"))
    if pristine:
        # Deliberately first, before creating the recovery folder or any launch evidence.
        incident.check_evidence(incident.load(run))
    service, window = index["service_folder"], index["window"]
    require(all(re.fullmatch("[0-9a-f]{32}", key) for key in (service, window)), "unsafe identity")
    first, old = phase / "service" / service, phase / "windows" / window
    require(incident.PHASE_FILES <= names(phase), "lost initial layout")
    incident.check_layout(incident.PHASE_FILES, names(first), names(old))
    files = [phase / key for key in ("final.json", "provisional.sha256", "final.sha256")]
    files += [first / key for key in incident.SERVICE_FILES] + [old / key for key in incident.WINDOW_FILES]
    data = {p.name: incident.small(p) for p in files}
    hashes = {p.relative_to(phase).as_posix(): sha(data[p.name]) for p in files}
    data["start-01.log"] = incident.small(run / "operations/start-01.log")
    summary = incident.check_evidence(data)
    final = json.loads(data["final.json"])
    require(summary["final_sha256"] == expected["final.json"] == index["final"]
            == data["final.sha256"].decode() and final["parent"] == st.PARENT
            and final["provisional"] == data["provisional.sha256"].decode() == expected["provisional.json"]
            and final["requirements"] == st.REQUIREMENTS
            and final["environment"]["inventory"]["sha256"] == expected["session_host.py"], "freeze mismatch")
    require(index["before_request"] is True and index["confirmed"] == index["unresolved"] == 0
            and index["returned"] is True and index["monitor_status"] == "failed"
            and index["error"] == json.loads(data["monitor-failure.json"])
            and index["active_monitor_samples"] == summary["monitoring"]["samples"]
            and index["release_time"] == summary["end_kst"], "inconsistent interruption index")
    end = json.loads(data["end.json"])
    require(end["status"] == "returned" and end["services"] == [
        dict(returned=True, monitor_ok=False, samples=index["active_monitor_samples"],
             pending=None, remaining=[])], "unknown cleanup or reservation")
    controls = final["calibration"]
    keys = {item["key"] for item in controls}
    folder = phase / "calibration"
    require(len(controls) == len(keys) == 33 and names(folder) == keys | {"evidence"}
            and names(folder / "evidence") == {k + ".json" for k in keys}, "control set")
    for item in controls:
        key = item["key"]
        path = folder / "evidence" / (key + ".json")
        raw = incident.small(path)
        doc = json.loads(raw)
        first_failure = next((k for k, state in doc["states"].items() if not state["passed"]), None)
        require(sha(raw) == item["proof"] and doc["row"]["key"] == key
                and doc["row"]["stage"] == item["stage"] and len(doc["states"]) == 15
                and first_failure == item["expected_first"] == doc.get("first"), "calibration mismatch")
        hashes[path.relative_to(phase).as_posix()] = sha(raw)
    require(len(hashes) == 44 and index["sha256"] == hashes and pins(run) == expected,
            "original evidence missing or changed")
    frozen = {name: sha(source(st.HERE / name)) for name in
              ("session10.py", "stage10.py", "guard10.py", "dispatch10.py", "assess10.py", "release10.py")}
    return dict(pins=expected, frozen=frozen, commitment=COMMITMENT, service=service, window=window,
                files=len(hashes), calibration=len(keys), original_monitor_ok=False,
                original_returned=True, original_pending=None, original_reservations=0,
                limits=summary["remaining"], authorization=False)
