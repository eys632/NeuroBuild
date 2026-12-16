"""Immutable execution overlay. No model, CAD or host probe in any preparation operation."""
import json
import re

import p02_paths as paths
import baseline
import collection_p02 as ledger
import local
import offline
from packets import LIMITS, packets, setup
from stage10 import encode, preserve, require, sha, source

RUN = paths.P02
STAGE = RUN / "phase1"
LIVE = RUN / "phase2"


def implementation():
    files = [*paths.HERE.glob("*.py"), paths.HERE / "protocol.md",
             *(paths.INCIDENT / f"{m}.py" for m in ("device", "jobs", "local", "preload_check", "incident")),
             *(paths.RESULTS / f"{m}.py" for m in ("pilot_stop", "evidence_zip")),
             paths.HOST / "session_host.py"]
    return {p.relative_to(paths.ROOT).as_posix(): sha(source(p)) for p in sorted(files)}


def technical():
    """Read only the preceding independent budget, charges and recorded outcomes."""
    previous = local.BASE / "preload-check-v1"
    budget = local.read(previous / "budget.json")
    require(budget["model"] == local.PIN and [budget[k] for k in ("trials", "preloads", "generations")]
            == [3, 3, 3], "unexpected technical validation")
    runs = {}
    for i in range(1, 4):
        a, b = (local.read(previous / f"{i}.{part}.json") for part in ("start", "end"))
        name = a["run"]
        require(name == b["run"] and re.fullmatch("[a-f0-9]{32}", name) and name not in runs
                and b["ok"] and b["returned"] and b["trial"] == i and b["posts"] == 2,
                "incomplete technical validation")
        path = local.BASE / "runs" / name
        end = local.read(path / "end.json")
        result = end["summary"]
        require(result["monitor_ok"] and result["ownership_ok"] and result["returned"]
                and result["completed"] == 1 and end["preload_verified"] and end["digest"] == local.PIN
                and end["positive_overlap_samples"] > 0, "unverified technical return")
        runs[name] = sha(encode([a, b, end]))
    return dict(preloads=3, synthetic=3, research=0, index_sha256=sha(encode([budget, runs])))


def material(plan, exercise):
    require(exercise["mock_only"] is True and exercise["mock_slots"] == LIMITS
            and exercise["synthetic_replay"]["equal"] == 96 and exercise["synthetic_replay"]["same_summary"]
            and exercise["real_calls"] == exercise["real_cad"] == 0, "missing offline rehearsal")
    local.config()  # Validate private pins only. No inventory, listener or model files.
    old = baseline.verify()
    return dict(version="foundation10-p02-v1", run=RUN.name, previous=old,
                technical=technical(), budget=LIMITS, authorization_inherited=False,
                setup_packets=list(setup()), ordered=[[key, len(raw), sha(raw)] for key, raw in plan.items()],
                sources=implementation(), mock=exercise,
                private_config={name: sha(source(local.BASE / "config" / name))
                                for name in ("local.json", "store.json")})


def prepare():
    """One-time publication. An interrupted freeze never silently initializes another journal."""
    for folder in (RUN, STAGE, STAGE / "tmp"):
        local.safe(folder, True, True)
    require(not LIVE.exists() and not LIVE.is_symlink() and
            {p.name for p in STAGE.iterdir()} == {"tmp"}, "already prepared or incomplete")
    initial = implementation()
    plan = packets()
    exercise = offline.exercise(plan)
    bundle = material(plan, exercise)
    require(initial == bundle["sources"], "execution layer changed during validation")
    for key, raw in setup().items():
        preserve(STAGE / (key + ".request"), raw)
    seal = preserve(STAGE / "freeze.json", encode(bundle))
    preserve(STAGE / "freeze.sha256", seal.encode())
    LIVE.mkdir(mode=0o700)
    state = ledger.status(LIVE, seal, plan, create=True)
    require(state["remaining"] == LIMITS and not state["states"], "unexpected reservation")
    preserve(STAGE / "prepared.json", encode(dict(seal=seal, initial=state)))
    return inspect()[0]


def inspect():
    for folder in (RUN, STAGE, LIVE):
        local.safe(folder, True, True)
    raw = source(STAGE / "freeze.json")
    seal = sha(raw)
    require(source(STAGE / "freeze.sha256") == seal.encode(), "p02 seal mismatch")
    for key, body in setup().items():
        require(source(STAGE / (key + ".request")) == body, "setup body changed")
    doc = json.loads(raw)
    plan = packets()
    require(raw == encode(material(plan, doc["mock"])), "source, p01 evidence or settings changed")
    ready = json.loads(source(STAGE / "prepared.json"))
    require(ready["seal"] == seal and ready["initial"]["remaining"] == LIMITS, "wrong preparation")
    current = ledger.status(LIVE, seal, plan)
    pristine = (not current["states"] and current == ready["initial"] and {p.name for p in LIVE.iterdir()} == {"journal", "anchor"}
                and all({p.name for p in (LIVE / k).iterdir()} == {"live"} for k in ("journal", "anchor")))
    if not current["states"]:
        require(current == ready["initial"], "changed empty journal")
    history = dict(p01=doc["previous"]["pilot"], technical=doc["technical"],
                   p02_charged=current["charged"], p02_remaining=current["remaining"], p02=current["usage"],
                   research_sent={phase: entry["sent"] + (doc["previous"]["pilot"]["client_sent"]
                                  if phase == "pilot" else 0) for phase, entry in current["usage"].items()})
    return dict(run=RUN.name, seal=seal, authorized=False, pristine=pristine,
                previous=doc["previous"]["run"], calibration=doc["previous"]["calibration"],
                history=history, hold=current["hold"], states=current["states"], mock=doc["mock"]), plan
