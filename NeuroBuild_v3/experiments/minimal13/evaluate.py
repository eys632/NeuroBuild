"""Post-run experiment 13 adjudication. Offline scoring is never imported by a designer.

Run from the project root with python -B experiments/minimal13/evaluate.py --arms ABCD.
A selection and its public job record must be final before a candidate is scored.
Existing records are checked and reused, not overwritten.
"""
from __future__ import annotations

import argparse
from contextlib import closing
from datetime import datetime
from hashlib import sha256
import json
from pathlib import Path
import re
import sqlite3
import sys
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[2]
LAB = ROOT / "runtime/generalization/experiment13"
OLD = LAB.parent / "experiment12"
sys.path.insert(0, str(ROOT))
from backend import autonomous_agent as core, sandbox_runner as vm
from experiments.minimal12.rubric import measure_checks


def require(ok, message):
    if not ok:
        raise ValueError(message)


def read(path):
    return json.loads(path.read_bytes())


def digest(raw):
    return sha256(raw).hexdigest()


def hash_file(path):
    return digest(path.read_bytes())


def once(path, value):
    data = value if isinstance(value, bytes) else json.dumps(
        value, allow_nan=False, ensure_ascii=False, indent=2
    ).encode("utf-8")
    if path.exists():
        require(path.read_bytes() == data, f"{path}: archived evidence changed")
        return
    path.parent.mkdir(exist_ok=True, parents=True)
    # These scripts run on the Windows host. Use a same-volume atomic, no-replace publish.
    temporary = path.with_name("." + path.name + "-" + uuid4().hex)
    with temporary.open("xb") as f:
        f.write(data)
    try:
        path.hardlink_to(temporary)
    finally:
        temporary.unlink()


def archive_control():
    """Data-only parity check with the old sealed candidate set. No VM jobs or rescoring runs."""
    spec = read(OLD / "inputs.json")
    before = read(OLD / "views/base/measured.json")
    require(before["sha256"] == hash_file(OLD / "views/base/candidate.ifc") == spec["sha256"], "archive base")
    count = 0
    for arm in "ABCD":
        for case in read(OLD / arm / "counts.json")["cases"]:
            n = case["case"]
            for record in case["attempts"]:
                if "view" not in record:
                    continue
                p = OLD / "views" / record["view"]
                after = read(p / "measured.json")
                require(hash_file(p / "candidate.ifc") == after["sha256"] == record["ifc"], "archive candidate")
                score = measure_checks(n, before, after, spec["jobs"][n-1]["selected_ids"])
                require(score == record["checks"], "archive rubric drift")
                count += 1
    require(count == 27, "archive incomplete")
    print(f"Archived observations only: {count} candidates match experiment 12")


def observe(raw, original):
    # adjudicate.py's original bare 'from study import ...' must refer to experiment 12.
    sys.path.insert(0, str(ROOT / "experiments/minimal12"))
    try:
        from experiments.minimal12 import adjudicate
    finally:
        sys.path.pop(0)
    require(adjudicate.LAB == OLD and read(OLD / "inputs.json") == read(LAB / "inputs.json"),
            "wrong measurement bindings")
    return adjudicate.measure(raw, original)


def base_record(spec):
    folder = LAB / "views/base"
    raw = (LAB / "base.ifc").read_bytes()
    require(digest(raw) == spec["sha256"], "control IFC hash")
    path = folder / "measured.json"
    if not path.exists():
        record, scene = observe(raw, {})
        record["scene_sha256"] = digest(scene)
        once(folder / "candidate.ifc", raw)
        once(folder / "scene.json", scene)
        once(path, record)
    base = read(path)
    require(base["sha256"] == spec["sha256"] == hash_file(folder / "candidate.ifc"), "base changed")
    require(base["scene_sha256"] == hash_file(folder / "scene.json"), "base scene changed")
    return base


def assess(view, t, spec, base):
    folder = LAB / "views" / view
    raw = (folder / "candidate.ifc").read_bytes()
    scene = (folder / "scene.json").read_bytes()
    job = t["runner"]["job_id"]
    require(raw == vm.read_artifact(job, "candidate.ifc") and digest(raw) == t["candidate_sha256"],
            f"{view}: input differs from verified output")
    require(scene == vm.read_artifact(job, "scene.json"), f"{view}: scene mismatch")
    path = folder / "measured.json"
    if not path.exists():
        try:
            after, verified_scene = observe(raw, base["roots"])
        except ValueError as exc:
            # For an unmeasurable candidate keep the measurement failure, never infer success.
            # A stale VM or isolation failure propagates to stop this evaluator.
            core.check_isolation()
            if not re.match(r"^[0-9a-f-]{36}\b", str(exc)):
                raise
            after = {"sha256": digest(raw), "unverified": str(exc)[:450]}
        else:
            require(json.loads(verified_scene) == json.loads(scene), f"{view}: remeshed scene differs")
            after["changed_mesh"] = [k for k, v in base["items"].items()
                                     if v.get("triangle_hash") != after["items"].get(k, {}).get("triangle_hash")]
            after["graph_match"] = after["original_graph"] == base["original_graph"]
            after["scoped_graph_match"] = after["edited_scope_graph"] == base["edited_scope_graph"]
        after.update(scene_sha256=digest(scene), input_sha256=base["sha256"])
        once(path, after)
    after = read(path)
    require(after["sha256"] == digest(raw) and after["scene_sha256"] == digest(scene)
            and after["input_sha256"] == base["sha256"], f"{view}: foreign observations")
    if after.get("unverified"):
        return dict(outcome="unverified", error=after["unverified"])
    try:
        scores = measure_checks(spec["case"], base, after, spec["selected_ids"])
    except (KeyError, TypeError, IndexError, ValueError, ArithmeticError) as exc:
        return dict(outcome="unverified", error=f"rubric {type(exc).__name__} {str(exc)[:120]}")
    changed = bool(after["changed_mesh"] or after["new_roots"] or after["missing"] or not after["graph_match"])
    return dict(outcome=scores["verdict"], checks=scores, protected=scores["protected"],
                changed=changed, mesh_changed=bool(after["changed_mesh"] or after["new_solids"]),
                adjudicator_ms=after["duration_ms"], adjudicator_job=after["job_id"])


def execution_times(record, path):
    out = {}
    if path.is_file():
        with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)) as con:
            rows = con.execute("SELECT attempt, utc FROM events WHERE job_id=? AND kind='execution'",
                               [record["job_id"]])
            for index, stamp in rows:
                delta = datetime.fromisoformat(stamp) - datetime.fromisoformat(record["created_at"])
                out[index] = round(delta.total_seconds() * 1000)
    return out


def snapshots(job, log, choices):
    return dict(frozen_sha256=hash_file(LAB / "frozen.json"),
                result_sha256=hash_file(job / "result.json"),
                selection_sha256=hash_file(job / "selection.json"),
                request=log["request"], selected_ids=log["selected_ids"],
                selected=choices["selected"], selection_status=choices["status"],
                normal=choices["normal"], reason=choices.get("reason", ""))


def reviewed_calls(folder, log, expected, options):
    proposed = []
    for n, c in enumerate(log["calls"], 1):
        req = read(folder / f"call-{n}.json")
        require(c["digest"] == expected["digest"] and req["model"] == expected["model"], "model drift")
        require(all(req["options"].get(k) == v for k,v in options.items()), "changed sampling")
        require(log["request"] in req["messages"][1]["content"], "missing request")
        if c["stage"] in ("submit", "repair"):
            try:
                proposed.append(digest(core.public_code(c["public_response"]).encode()))
            except core.Stopped:
                proposed.append(None)
    return proposed


def adjudicate_job(spec, archive, item, frozen, job, log, choice):
    key, i = item["key"], item["case"]
    subject = spec["jobs"][i-1]
    expected = frozen["arms"][item["arm"]]
    require(log["input_sha256"] == spec["sha256"] and log["revision"] == spec["revision"]
            and log["request"] == subject["request"] and log["selected_ids"] == subject["selected_ids"]
            and log["job_id"] == item["job_id"] and log["seed"] == item["seed"], f"{key}: case drift")
    require(log["model"]["digest"] == expected["digest"] and log["model"]["name"] == expected["model"],
            f"{key}: model mismatch")
    require(not log.get("verified_for_approval"), "no publication allowed")
    options = dict(frozen["settings"]["options"], seed=item["seed"])
    proposed = reviewed_calls(job, log, expected, options)
    times = execution_times(log, job.parent / "events.sqlite3")
    jobs = {}

    def add(kind, uid):
        rec = vm.get_job(uid)
        require(rec["job_id"] == uid and uid not in jobs, f"{key}: bad job reference")
        jobs[uid] = dict(kind=kind, ms=rec["duration_ms"], status=rec["status"],
                         limits=rec["resource_violation"])
        return rec

    for uid in log.get("survey", {}).get("probes", []):
        add("survey", uid)
    if log.get("catalog"):
        add("catalog", log["catalog"]["job_id"])
    for diag in log.get("static", []):
        add("diagnostic", diag["job_id"])
    for n, probe in enumerate(log.get("investigations", []), 1):
        add("investigate_" + probe["scope"], probe["job_id"])
        require(hash_file(job/f"investigate-{n}.py") == probe["code_sha256"]
                and hash_file(job/f"probe-{n}.py") == probe["executed_sha256"], "changed investigation")

    rows = []
    for t in log["attempts"]:
        n = t["attempt"]
        require(n == len(rows) + 1 and proposed[n-1] == t["code_sha256"] == hash_file(job / f"code-{n}.py"),
                f"{key}: source attribution")
        row = dict(attempt=n, status=t["status"], code_sha256=t["code_sha256"], view=None,
                   checks=None, outcome="failed", self_review=t.get("self_observations", []),
                   error=t.get("error", ""), candidate_ms=None)
        if "runner" in t:
            require(hash_file(job/f"executed-{n}.py") == t["executed_sha256"], "executed source changed")
            rec = add("design", t["runner"]["job_id"])
            require(rec["status"] == t["runner"]["status"]
                    and rec["verification"] == t["runner"]["verification"], "design metadata mismatch")
            row.update(runner=rec["status"], verification=rec["verification"]["status"],
                       executed_sha256=t["executed_sha256"])
        if "result_probe" in t:
            add("candidate_survey", t["result_probe"])
        if t.get("measurement"):
            m = t["measurement"]
            require(m["input_sha256"] == spec["sha256"] and m["candidate_sha256"] == t["candidate_sha256"],
                    "unbound measurements")
            for uid in m["job_ids"]:
                add("paired_measurement", uid)
        if t.get("candidate_sha256"):
            view = f"{key}-{n}"
            row.update(view=view, ifc=t["candidate_sha256"], candidate_ms=t.get("candidate_ms", times.get(n)))
            row.update(assess(view, t, dict(subject, case=i), archive))
            row["measurement_sha256"] = hash_file(LAB/"views"/view/"measured.json")
        rows.append(row)

    # A duplicate or malformed final response is a failed submission even when no VM job was created.
    if len(proposed) > len(rows):
        require(len(proposed) == len(rows)+1, "unexplained gap between code replies and attempts")
        rows.append(dict(attempt=len(proposed), status=log["status"], code_sha256=proposed[-1],
                         view=None, checks=None, outcome="failed", self_review=[],
                         error=log.get("error",""), candidate_ms=None, not_executed=True))
    valid = {r["attempt"]:r for r in rows if r["view"]}
    selected = choice["selected"]
    require(selected is None or type(selected) is int and selected in valid, "foreign selection")
    if selected is not None:
        require(choice.get("candidate_id", valid[selected]["ifc"]) == valid[selected]["ifc"],
                "selected IFC and recorded candidate disagree")
    require(not choice.get("verified_for_approval"), "unexpected publication flag")
    require(not choice["normal"] or selected is not None, "normal exit without a candidate")
    fallback = "unverified" if choice["status"] in ("review","ask") else "failed"
    outcome = valid[selected]["outcome"] if selected is not None else fallback
    return dict(**item, **snapshots(job,log,choice), attempts=rows, vm=jobs, model=expected["model"],
                status=log["status"], agent_error=log.get("error",""), elapsed_ms=log["duration_ms"],
                code_replies=len(proposed), written=sum(bool(x) for x in proposed),
                verdict=rows[-1]["outcome"] if rows else "failed", selected_verdict=outcome,
                normal_met=choice["normal"] and outcome=="met")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--arms", default="ABCDE")
    parser.add_argument("--check-archive", action="store_true")
    parser.add_argument("--base-only", action="store_true")
    args = parser.parse_args()
    if args.check_archive:
        return archive_control()
    require(args.arms and set(args.arms) <= set("ABCDE"), "invalid arms")
    spec, fixed = read(LAB/"inputs.json"), read(LAB/"frozen.json")
    require(spec == read(OLD/"inputs.json"), "subject drift")
    base = base_record(spec)
    if args.base_only:
        print("Verified baseline",base["sha256"])
        return
    total = pending = 0
    for row in fixed["order"]:
        if row["arm"] not in args.arms:
            continue
        key = row["key"]
        require(key == f'{row["arm"]}-{row["case"]}-{row["seed"]}' and 1 <= row["case"] <= 5 and
                row["seed"] in (101,202,303) and re.fullmatch("[a-f0-9]{32}",row["job_id"]), "invalid case")
        job = LAB / "jobs" / row["job_id"]
        target = LAB / "evaluation" / f"{key}.json"
        if not (job/"selection.json").exists() or not (job/"result.json").exists():
            pending += 1
            continue
        log, choice = read(job/"result.json"), read(job/"selection.json")
        if log["status"]=="running" or not log.get("finished_at"):
            pending += 1
            continue
        if target.exists():
            old = read(target)
            require(all(old[k] == v for k,v in snapshots(job,log,choice).items()), "archived selection changed")
            for t in old["attempts"]:
                if t["view"]:
                    folder = LAB/"views"/t["view"]
                    require(hash_file(folder/"measured.json") == t["measurement_sha256"],
                            "archived observation changed")
        else:
            files = [LAB/"views"/f'{key}-{t["attempt"]}'/name
                     for t in log["attempts"] if t.get("candidate_sha256") for name in ("candidate.ifc","scene.json")]
            if not all(p.is_file() for p in files):
                print(key, "pending candidate archive", flush=True)
                pending += 1
                continue
            result = adjudicate_job(spec, base, row, fixed, job, log, choice)
            once(target, result)
            print(key, result["verdict"], result["selected_verdict"], result["normal_met"], flush=True)
        total += 1
    print(f"Adjudicated {total} tasks. Pending {pending}.")


if __name__ == "__main__":
    main()
