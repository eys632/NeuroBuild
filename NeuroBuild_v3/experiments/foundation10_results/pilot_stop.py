"""Read-only audit of the first recovery window. No dispatch, review or hardware calls."""
import argparse
import csv
import io
import json
import os
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "foundation10_recovery"))
import resume
import design10
import dispatch10
import evidence
import numeric10
import session10
import stage10 as st
from stage10 import require, source, sha, encode

# Commitments only. Verification needs the original, private deployment.
END_PIN = "35588fd264c0b4088bbf03f0b42b4778a67971502e717e3617e8886346bd1e40"
NA = "미관측"


def verify_stop(pilot, main, sent, release, raw_request, events):
    """A slot is spent even without proof of server-side generation."""
    require(not main and set(pilot) == {"pilot"}, "unexpected study or pilot lane")
    row = pilot["pilot"]
    require(row["key"] == sent["key"] == release["pending"] == "pilot"
            and row["request_sha"] == sha(raw_request) and row["hold"] is True
            and row["state"] == row["stage"] == "no_response"
            and row["response_sha"] is None and row["status"] is None
            and release["returned"] is True and release["monitor_ok"] is False
            and release["pilot_sha256"] is None, "different receipt or release")
    lines = events.splitlines(keepends=True)
    require(len(lines) == 3 and json.loads(lines[1]) == ["reserve", 0, "pilot", row["request_sha"]]
            and sha(lines[2]) == row["receipt_sha"], "reservation or receipt mismatch")
    receipt = json.loads(lines[2])
    require(receipt[:5] == ["receipt", 0, "no_response", None, None] and len(receipt) == 6
            and type(receipt[5]) is int and row["latency_ms"] == receipt[5] / 1e6, "receipt duration")
    clock = sent["window"]
    require(set(clock) == {"start", "wall_ns", "sent", "end"}
            and clock["start"] <= clock["sent"] < clock["end"]
            and clock["end"] - clock["start"] <= receipt[5], "incomplete client send evidence")
    return dict(reserved=1, client_sent=1, headers=0, responses=0, confirmed=0,
                receipt=row["stage"], receipt_sha256=row["receipt_sha"], hold=True,
                remaining=0, receipt_ms=row["latency_ms"],
                client_http_ms=(clock["end"] - clock["start"]) / 1e6,
                generation_completed=None, generation_ms=None, tokens_in=None, tokens_out=None)


def control_rows():
    controls = numeric10.controls()
    rows = []
    for family, states in controls.items():
        require(tuple(states) == numeric10.STEPS, "diagnostic states")
        for name, state in states.items():
            truth = state["truth"]
            require(state["ok"] and state["copied"] and state["coordinate"], "control failed")
            rows.append(dict(source="hand_control", family=family, step=name,
                             inputs=encode(state["inputs"]).decode(), axis=truth["axis"],
                             alignment=truth["align"], base=truth["base"], offset=truth["offset"],
                             size=truth["size"], expected_start=truth["start"],
                             calculated_start=state["start"], delta=state["start"] - truth["start"]))
    require(len(rows) == 20, "unexpected control count")
    return rows


def audit(run):
    require(run.parent == st.LAB and dispatch10.RUN.fullmatch(run.name), "private study path")
    root, recovery = run / "phase2", run / resume.RECOVERY
    proof = evidence.original(run, pristine=False)
    require(resume._records(recovery) == 1 and sha(source(recovery / "0001.end.json")) == END_PIN,
            "not the preserved first recovery stop")
    require(evidence.names(root) == resume.incident.PHASE_FILES | {"anchor", "journal"},
            "unexpected additional activity")
    for name in ("anchor", "journal"):
        require(evidence.names(root / name / "live") == {"pilot"}, "main lane already exists")
    try:
        resume.inspect(run)  # checks layer, basis, chain, session snapshot and return
    except dispatch10.Hold as hold:
        require(hold.key == "pilot", "different interruption")
    else:
        raise ValueError("pilot no longer on hold")
    service, = evidence.names(root / "service") - {proof["service"]}
    window, = evidence.names(root / "windows") - {proof["window"]}
    folder = root / "service" / service
    end = session10.read(root / "windows" / window / "end.json")
    require(end["monitor_status"] == "failed" and end["returned"] is True
            and end["devices_returned"] is True, "different return state")
    seal = proof["pins"]["final.json"]
    pilot, plan = st.plans()
    evidence_row = verify_stop(
        session10.lane(root, pilot, seal, True), session10.lane(root, plan, seal, False),
        session10.read(folder / "pending.json"), session10.read(folder / "released.json"),
        pilot[0][1], source(root / "journal/live/pilot/events.jsonl"))
    require(not {"pilot-after.json", "pilot.json", "pilot.sha256"} & evidence.names(folder),
            "unexpected success evidence")
    return dict(pilot=evidence_row, start_kst=end["start_kst"], end_kst=end["end_kst"],
                initial_evidence=proof["files"], prior_calibration=proof["calibration"],
                recovery_end_sha256=END_PIN, main_reserved=0, main_received=0, main_evaluated=0,
                main_execution_allowed=False, primary_effect_pp=None, replay_completed=False)


def unobserved_tables():
    """Preserve all original denominators without generating fictional score rows."""
    slots, groups, pairs = [], [], []
    for n, slot in enumerate(design10.schedule(), 1):
        slots.append(dict(order=n, **slot, reserved=0, sent=0, response=0,
                          collection="미시도", result=NA, reason="예비 감시 중단"))
        if slot["arm"] == "direct":
            pairs.append(dict(study=slot["study"], unit="intent" if slot["study"] == "natural"
                              else "calculation", family=slot["family"], intent=slot["intent"],
                              seed=slot["seed"], planned=1, evaluated=0, contrast=NA))
    for family in range(1, 7):
        for seed in design10.SEEDS:
            pairs.append(dict(study="natural", unit="both_intents", family=family,
                              intent="a+b", seed=seed, planned=1, evaluated=0, contrast=NA))
        pairs.append(dict(study="natural", unit="omit_family", family=family,
                          intent="a+b", seed="", planned=15, evaluated=0, contrast=NA))
    for study in ("natural", "diagnostic"):
        for arm in design10.ARMS:
            planned = sum(s["study"] == study and s["arm"] == arm for s in slots)
            natural = study == "natural"
            groups.append(dict(study=study, arm=arm, planned=planned, sent=0, received=0,
                               assessed=0, final=NA, pairs_planned=18 if natural else None,
                               family_count=6 if natural else 4, pairs_passed=NA if natural else None,
                               model_tokens_in=NA, model_tokens_out=NA, model_duration=NA,
                               model_cad_duration=NA if natural else None))
    return {"assignments": slots, "groups": groups, "comparisons": pairs}


def checked_tables(run):
    report = audit(run)
    tables = dict(unobserved_tables(), hand_controls=control_rows())
    report["hand_control_states"] = len(tables["hand_controls"])
    return report, tables


def csv_bytes(rows):
    stream = io.StringIO(newline="")
    writer = csv.DictWriter(stream, fieldnames=list(rows[0]))
    writer.writeheader()
    writer.writerows(rows)
    return stream.getvalue().encode("utf-8-sig")


def write_report(run, out):
    require(out.is_relative_to(run) and len(out.relative_to(run).parts) == 2
            and out.parent.name.startswith("analysis-") and out.parent.resolve(strict=True) == out.parent
            and out.resolve() == out and not out.exists(), "choose an unused private analysis folder")
    with st.exclusive(run):
        report, tables = checked_tables(run)
        out.mkdir(mode=0o700)
        for name, rows in tables.items():
            with (out / (name + ".csv")).open("xb") as stream:
                stream.write(csv_bytes(rows))
        with (out / "audit.json").open("xb") as stream:
            stream.write(encode(report))
        return report


if __name__ == "__main__":
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run", required=True, type=Path)
    parser.add_argument("--out", required=True, type=Path)
    args = parser.parse_args()
    print(json.dumps(write_report(args.run.absolute(), args.out.absolute()), indent=2))
