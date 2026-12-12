"""Summarize only completed, immutable post-run scores. No inference or VM calls.

The snapshots in summary/<arms>-<n>/ are cumulative. Ratios use explicit denominators.
A paired comparison uses only matching tasks and seeds. Repeats do not create new tasks.
"""
from __future__ import annotations

import argparse
from collections import Counter
import csv
from io import StringIO
import json
from pathlib import Path
import statistics
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from experiments.minimal13.evaluate import LAB, OLD, execution_times, hash_file, once, read, require, reviewed_calls

COSTS = ("elapsed_ms", "model_ms", "calls", "prompt_tokens", "generated_tokens",
         "tokens_per_second", "load_ms", "vm_ms", "design_ms", "measurement_ms",
         "adjudicator_ms", "vram_peak_bytes", "ram_peak_bytes", "first_valid_ms",
         "first_met_ms", "after_first_met_ms")
BAD = ("failed", "partial")
DIMS = ("key", "arm", "case", "seed", "job_id")
# Denominator absent means no ratio, never a zero percentage for a missing sample.
RATIOS = {
    "first_met": "jobs", "first_valid_met": "jobs_with_ifc", "ever_met": "jobs",
    "submitted_met": "jobs", "selected_met": "jobs", "normal_met": "jobs",
    "verified_met": "jobs", "selected_partial": "jobs", "selected_failed": "jobs",
    "selected_unverified": "jobs", "no_selection": "jobs",
    "changed_ifcs": "measured", "preserved": "measured", "static_rejected": "static_checked",
    "written": "code_replies", "python_ok": "vm_designs", "ifcs": "vm_designs",
    "investigations_ok": "investigations", "catalog_ok": "jobs",
    "ever_lost": "ever_met", "recovered_submission": "first_failed",
    "recovered_selection": "first_failed", "regressed_submission": "first_met",
    "regressed_selection": "first_met", "selection_changed": "jobs",
    "wrong_choice_with_good": "ever_met", "normal_without_good": "never_met",
    "model_reject_good": "reviewed_good", "model_finish_bad": "reviewed_bad",
    "model_finish_good": "reviewed_good", "model_repair_bad": "reviewed_bad",
    "effective_accept_bad": "reviewed_bad", "effective_reject_good": "reviewed_good",
    "false_normal": "normal", "false_verified": "verified", "budget_exhausted": "jobs",
    "selected_good_given_available": "ever_met", "met_multi": "multi_with_good",
    "wrote": "jobs", "investigated": "jobs", "executed": "jobs", "jobs_with_ifc": "jobs",
    "duplicate": "jobs", "api_lookup": "jobs", "invalid_endpoints": "paths",
    "unmeasured_candidates": "ifcs", "submitted_partial": "jobs", "submitted_failed": "jobs",
    "submitted_unverified": "jobs", "selection_rescue": "jobs", "selection_damage": "jobs",
    "any_python_ok": "jobs", "normal": "jobs", "verified": "jobs",
}


def stats(items):
    values = [x for x in items if x is not None]
    return dict(n=len(values), mean=statistics.mean(values) if values else None,
                median=statistics.median(values) if values else None,
                min=min(values, default=None), max=max(values, default=None),
                sum=sum(values) if values else None)


def group(rows):
    # Missing metric events count as zero in the sum, not as missing jobs.
    total = Counter()
    for row in rows:
        total.update({k:int(v) for k,v in row.items()
                      if k not in COSTS + DIMS and type(v) in (int,bool)})
    ratios = {}
    for k, denominator in RATIOS.items():
        n, d = total[k],total[denominator]
        require(0 <= n <= d, f"{k}: {n} outside denominator {d}")
        ratios[k] = dict(n=n,d=d,rate=n/d if d else None)
    return dict(tasks=len(rows), totals=dict(total), ratios=ratios,
                costs={k:stats(x[k] for x in rows) for k in COSTS})


def test_changes(before, after):
    """Only compare independently checked phenomena on both candidates."""
    def flags(attempt):
        return {family+"."+k:v for family in ("common","request_proxies","study_assumptions")
                for k,v in attempt["checks"][family].items()}
    if not before or not before.get("checks") or not after.get("checks"):
        return None
    x,y = flags(before), flags(after)
    return dict(gained=sorted(k for k,v in x.items() if not v and y.get(k) is True),
                lost=sorted(k for k,v in x.items() if v and y.get(k) is False))


def judgment(t, source):
    """Use the final review per candidate; do not count an intermediate inspection as a rejection."""
    reviews = t["self_review"]
    last = reviews[-1] if reviews else {}
    a = last.get("action")
    b = last.get("effective",a)
    good = t["outcome"] == "met"
    bad = t["outcome"] in BAD
    changed = a != b
    m = source.get("measurement", {})
    q = m.get("details", {}).get("candidate", {}).get("queries", [])
    conflicts = m.get("contradictions", [])
    return dict(
        reviews=len(reviews), reviewed_good=bool(reviews) and good, reviewed_bad=bool(reviews) and bad,
        review_unknown=bool(reviews) and not (good or bad),
        model_finish_good=a=="finish" and good, model_reject_good=a=="repair" and good,
        model_finish_bad=a=="finish" and bad, model_repair_bad=a=="repair" and bad,
        model_defer=bool(reviews) and a not in ("repair","finish"),
        effective_accept_bad=b=="finish" and bad, effective_reject_good=b=="repair" and good,
        effective_hold_good=b=="hold" and good, effective_hold_bad=b=="hold" and bad,
        effective_hold_unknown=b=="hold" and not (bad or good),
        overrides=sum(x.get("effective", x["action"]) != x["action"] for x in reviews),
        final_overrides=changed, veto_helped=changed and a=="finish" and bad,
        veto_hurt=changed and a=="finish" and good, overrides_unverified=changed and not (good or bad),
        questions=len(source.get("requested_measurements", [])),
        unresolved_questions=sum("unknown" in x for x in q),
        invalid_endpoints=sum(x["query"].get("op")=="path" and False in
                              x.get("result",{}).get("endpoint_access", []) for x in q),
        paths=sum(x["query"].get("op")=="path" for x in q),
        hypothesis_conflicts=sum(x.startswith(("Model hypothesis ", "Measured ")) for x in conflicts),
        conflicts=len(conflicts), unknowns=len(m.get("unknown", [])),
    )


def analyze(record, log):
    dims = {k:record[k] for k in DIMS}
    stages = record["attempts"]
    real = [s for s in stages if s["view"]]
    all_good = [s for s in real if s["outcome"]=="met"]
    first = stages[0]["outcome"] if stages else "failed"
    last = record["verdict"]
    sel = record["selected"]
    selected = record["selected_verdict"]
    active = record["selection_status"]
    normal = record["normal"]
    submitted = stages[-1]["attempt"] if stages else None
    differs = sel is not None and sel != submitted
    attempts = []
    # Keep an identical set of columns even when the task stopped before a first submission.
    events = Counter(dict.fromkeys(judgment({"self_review":[], "outcome":None}, {}), 0))
    events.update(new_error_after_candidate=0,changed_ifcs=0,mesh_changes=0,preserved=0)
    sources = {s["attempt"]:s for s in log.get("attempts",[])}
    previous = previous_ifc = None
    for s in stages:
        raw = sources.get(s["attempt"], {})
        reviews = s["self_review"]
        last_review = reviews[-1] if reviews else {}
        metrics = judgment(s,raw)
        events.update(metrics)
        events["new_error_after_candidate"] += int(previous_ifc is not None and not s["view"])
        events["changed_ifcs"] += int(bool(s.get("changed")))
        events["mesh_changes"] += int(bool(s.get("mesh_changed")))
        events["preserved"] += int(bool(s.get("protected")))
        delta = test_changes(previous_ifc,s)
        unmet = {group:[k for k,v in s["checks"][group].items() if v is False]
                 for group in ("common","request_proxies","study_assumptions")} if s.get("checks") else None
        attempts.append(dict(**dims, attempt=s["attempt"], status=s["status"], outcome=s["outcome"],
            model_action=last_review.get("action"), effective=last_review.get("effective", last_review.get("action")),
            prior=previous["outcome"] if previous else None, prior_candidate=previous_ifc["attempt"] if previous_ifc else None,
            chosen=sel==s["attempt"], last=submitted==s["attempt"], changes=delta,
            candidate_ms=s["candidate_ms"], ifc=s.get("ifc"), view=s["view"],
            unmet=unmet, substantive_diff=s.get("changed"), protected=s.get("protected"), **metrics))
        previous = s
        if s["view"]:
            previous_ifc = s
    calls, jobs = log["calls"],record["vm"]
    probes, static = log.get("investigations",[]),log.get("static",[])
    out_tokens = sum(c["eval_count"] for c in calls)
    gen_ns = sum(c.get("eval_duration") or 0 for c in calls)
    def vm_time(kind=None):
        return sum(v["ms"] for v in jobs.values() if kind is None or v["kind"]==kind)
    first_valid = real[0] if real else {}
    first_hit = all_good[0] if all_good else {}
    hit_ms = first_hit.get("candidate_ms")
    python_ok = sum(s.get("runner")=="succeeded" or s.get("verification")=="failed" for s in stages)
    elapsed = record["elapsed_ms"]
    checked = sum(s["outcome"]!="unverified" for s in real)
    cap = len(stages) >= log["attempt_limit"]
    # A duplicated reply at the cap is a duplicate, not necessarily a stop caused by the cap.
    exhausted = record["status"]=="budget" or (cap and record["status"] in
                 ("unresolved","python_failed","ifc_failed","static_error"))
    job = dict(**dims, jobs=1, status=record["status"], model=record["model"], verdict=last,
        selected=sel, selected_verdict=selected, selection_status=active, first_outcome=first,
        first_valid_outcome=first_valid.get("outcome"), last_attempt=submitted,
        verified=active=="verified", normal=normal, normal_met=record["normal_met"],
        verified_met=active=="verified" and selected=="met",
        false_normal=normal and selected in BAD, false_verified=active=="verified" and selected in BAD,
        normal_unverified=normal and selected=="unverified", no_selection=sel is None,
        first_met=first=="met", first_failed=first in BAD, first_valid_met=first_valid.get("outcome")=="met",
        ever_met=bool(all_good), never_met=not all_good, ever_lost=bool(all_good) and selected!="met",
        submitted_met=last=="met", submitted_partial=last=="partial", submitted_failed=last=="failed",
        submitted_unverified=last=="unverified", selected_met=selected=="met", selected_partial=selected=="partial",
        selected_failed=selected=="failed", selected_unverified=selected=="unverified",
        recovered_submission=first in BAD and last=="met", recovered_selection=first in BAD and selected=="met",
        regressed_submission=first=="met" and last in BAD, regressed_selection=first=="met" and selected in BAD,
        selection_changed=differs, selection_rescue=differs and last in BAD and selected=="met",
        selection_damage=differs and last=="met" and selected in BAD,
        wrong_choice_with_good=bool(all_good) and selected in BAD, normal_without_good=normal and not all_good,
        selected_good_given_available=bool(all_good) and selected=="met",
        multi_candidates=len(real)>1, multi_with_good=len(real)>1 and bool(all_good),
        met_multi=len(real)>1 and selected=="met",
        duplicate=record["status"]=="duplicate_code", duplicate_probe=record["status"]=="duplicate_diagnostic",
        budget_stop=record["status"]=="budget", at_attempt_cap=cap, budget_exhausted=exhausted,
        repeated_history=sum(x.get("occurrences",0)>1 for x in log.get("history",[])),
        code_replies=record["code_replies"], written=record["written"], wrote=record["written"]>0,
        investigations=len(probes), investigations_ok=sum(r["status"]=="succeeded" for r in probes),
        investigated=any(r["status"]=="succeeded" for r in probes), catalog_ok=bool(log.get("catalog")),
        api_lookup=bool(log.get("plan",{}).get("symbols")), static_checked=len(static),
        static_rejected=sum(bool(d["errors"]) for d in static),
        ifcs=len(real), jobs_with_ifc=bool(real), measured=checked, unmeasured_candidates=len(real)-checked,
        good_candidates=len(all_good),
        vm_jobs=len(jobs), vm_designs=sum("runner" in s for s in stages),
        resource_violations=sum(bool(v["limits"]) for v in jobs.values()), executed=any("runner" in s for s in stages),
        python_ok=python_ok, any_python_ok=python_ok>0, elapsed_ms=elapsed, calls=len(calls),
        model_ms=sum(c["duration_ms"] for c in calls), prompt_tokens=sum(c.get("prompt_tokens") or 0 for c in calls),
        generated_tokens=out_tokens, tokens_per_second=out_tokens*1e9/gen_ns if gen_ns else None,
        load_ms=sum(c.get("load_ns") or 0 for c in calls)/1e6, vm_ms=vm_time(), design_ms=vm_time("design"),
        measurement_ms=vm_time("paired_measurement"),
        adjudicator_ms=sum(s.get("adjudicator_ms",0) for s in real) if checked==len(real) else None,
        vram_peak_bytes=max((c["vram_bytes"] for c in calls if c.get("vram_bytes") is not None),default=None),
        ram_peak_bytes=max((c["ram_used"] for c in calls if c.get("ram_used") is not None),default=None),
        first_valid_ms=first_valid.get("candidate_ms"), first_met_ms=hit_ms,
        after_first_met_ms=elapsed-hit_ms if hit_ms is not None else None, **events)
    return job, attempts


def pair_rows(rows):
    index = {(r["arm"],r["case"],r["seed"]):r for r in rows}
    require(len(index)==len(rows),"duplicate arm/case/seed")
    result = []
    for case,seed in sorted({(r["case"],r["seed"]) for r in rows}):
        for left,right in ("AB","AC","BD","CD","AD","DE"):
            x,y = index.get((left,case,seed)),index.get((right,case,seed))
            if x is None or y is None:
                continue
            measures = ("first_met","ever_met","submitted_met","selected_met","normal_met","verified_met",
                        "false_normal","model_reject_good","model_finish_bad","elapsed_ms","model_ms",
                        "calls","generated_tokens")
            result.append(dict(case=case, seed=seed, contrast=left+right, before=x["key"], after=y["key"],
                    before_verdict=x["selected_verdict"], after_verdict=y["selected_verdict"],
                    **{name:y[name]-x[name] for name in measures}))
    return result


def breakdown(records):
    analyses = {}
    for x in records:
        for name in (x["arm"], f'{x["arm"]}/case/{x["case"]}', f'{x["arm"]}/seed/{x["seed"]}'):
            analyses.setdefault(name,[]).append(x)
    return {name:group(rows) for name,rows in sorted(analyses.items())}


def csv_bytes(rows):
    # No prompts or model-authored prose in the numeric exports.
    def cell(x):
        if isinstance(x, (dict,list)):
            return json.dumps(x, ensure_ascii=False, separators=(",",":"))
        if isinstance(x,str) and x.lstrip().startswith(("=", "+", "-", "@")):
            return "'" + x
        return x
    out = StringIO(newline="")
    fields = list(dict.fromkeys(k for r in rows for k in r))
    writer = csv.DictWriter(out, fieldnames=fields)
    writer.writeheader()
    for row in rows:
        writer.writerow({k:cell(v) for k,v in row.items()})
    return out.getvalue().encode("utf-8-sig")


def report(arms):
    require(arms and set(arms)<=set("ABCDE"),"invalid arms")
    tag="".join(sorted(set(arms)))
    freeze = hash_file(LAB / "frozen.json")
    order = read(LAB / "frozen.json")["order"]
    rows, attempts, pending = [], [], []
    for item in order:
        if item["arm"] not in arms:
            continue
        path = LAB / "evaluation" / (item["key"]+".json")
        if not path.exists():
            pending.append(item["key"])
            continue
        record = read(path)
        base = LAB / "jobs" / item["job_id"]
        require(record["frozen_sha256"]==freeze and record["result_sha256"]==hash_file(base/"result.json")
                and record["selection_sha256"]==hash_file(base/"selection.json")
                and all(record[k]==item[k] for k in DIMS), "archive identity mismatch")
        for t in record["attempts"]:
            if t["view"]:
                view = LAB / "views" / t["view"]
                m = read(view/"measured.json")
                require(t["measurement_sha256"]==hash_file(view/"measured.json")
                        and t["ifc"]==m["sha256"]==hash_file(view/"candidate.ifc")
                        and hash_file(view/"scene.json")==m["scene_sha256"], "candidate archive mismatch")
        job, versions = analyze(record,read(base / "result.json"))
        rows.append(job)
        attempts.extend(versions)
    if not rows:
        print("No finished independent evaluations yet")
        return
    pairs = pair_rows(rows)
    groups = breakdown(rows)
    summary = dict(frozen_sha256=freeze, arms=tag, complete=not pending, pending=pending,
                   groups=groups, paired={})
    for name in sorted({p["contrast"] for p in pairs}):
        part = [p for p in pairs if p["contrast"]==name]
        summary["paired"][name] = {k:stats(p[k] for p in part)
                                   for k in list(part[0])[7:]}
        for k in ("submitted_met","selected_met","normal_met","verified_met"):
            summary["paired"][name][k].update(
                gained=sum(p[k]>0 for p in part), lost=sum(p[k]<0 for p in part),
                unchanged=sum(p[k]==0 for p in part))
    output = LAB/"summary"/f"{tag}-{len(rows)}"
    for name, data in (("jobs",rows), ("attempts",attempts), ("paired",pairs)):
        once(output / (name+".json"), data)
        once(output / (name+".csv"),csv_bytes(data))
    once(output / "metrics.json",summary)
    once(output / "rates.csv",csv_bytes([
        dict(group=name, metric=k, **values)
        for name,row in groups.items() for k,values in row["ratios"].items()]))
    once(output / "costs.csv",csv_bytes([
        dict(group=name, metric=k, **values)
        for name,row in groups.items() for k,values in row["costs"].items()]))
    print(output, len(rows),"jobs,",len(pending),"pending")
    for label in tag:
        if label in groups:
            data=groups[label]["totals"]
            print(label,{k:data[k] for k in ("jobs","first_met","ever_met","submitted_met",
                       "selected_met","normal_met","verified_met","false_normal","ever_lost")})


def archive_control():
    """Check aggregation of the original logs only, without modeling new selections."""
    fixed=read(OLD/"frozen.json")
    checks={"submitted_met":"met","first_met":"first_met","model_finish_bad":"false_finish",
            "ifcs":"artifacts","overrides":"overruled","model_reject_good":"not_accepted_by_model",
            "vm_designs":"vm_attempts","any_python_ok":"python_ok","written":"written"}
    for arm in "ABCD":
        data=read(OLD/arm/"counts.json")
        rows=[]
        for c in data["cases"]:
            folder=OLD/arm/"jobs"/c["job_id"]
            log=read(folder/"result.json")
            calls=reviewed_calls(folder, log, fixed["arms"][arm],fixed["settings"]["options"])
            times=execution_times(log,folder.parent/"events.sqlite3")
            attempts=[dict(t, view=t.get("view"),candidate_ms=times.get(t["attempt"]) if t.get("view") else None)
                      for t in c["attempts"]]
            if len(calls)>len(attempts):
                attempts.append(dict(attempt=len(calls),status=log["status"],view=None,
                                     outcome="failed",self_review=[],candidate_ms=None))
            normal=log["status"]=="candidate_only"
            old=dict(c,attempts=attempts,key="archive",arm=arm,seed=log["seed"],
                     selected_verdict=c["verdict"],selection_status="not_applicable",
                     selected=None,model=log["model"]["name"],code_replies=len(calls),
                     normal=normal,normal_met=normal and c["verdict"]=="met")
            rows.append(analyze(old,log)[0])
        total=group(rows)
        for field, prior in checks.items():
            require(total["totals"][field]==data["totals"][prior], f"{arm}: {field} changed")
        require(total["ratios"]["false_verified"]["rate"] is None, "missing denominator")
        print(f"Experiment 12 {arm}: {len(rows)} recorded jobs, {len(checks)} historical counters agree")


if __name__ == "__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--arms",default="ABCDE")
    parser.add_argument("--check-archive",action="store_true")
    args=parser.parse_args()
    if args.check_archive:
        archive_control()
    else:
        report(args.arms)
