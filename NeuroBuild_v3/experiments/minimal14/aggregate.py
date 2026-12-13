"""Experiment 14 post-run tables. No inference, VM requests or new selections.
The reference comparison uses exactly the observed IFCs, never regenerated candidates.
"""
from __future__ import annotations

import argparse
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from experiments.minimal14.evaluate import (
    LAB, OLD, audit_attempts, bound_base, hash_file, protocol, read, require, subject
)
from experiments.minimal13 import aggregate as legacy
from experiments.minimal13.evaluate import once

DIMS = legacy.DIMS
BAD = legacy.BAD
INSPECT = ("inspect_candidate", "inspect_base", "inspect")
COSTS = legacy.COSTS + (
    "generation_ms", "review_ms", "after_first_met_calls", "post_candidate_investigation_ms",
    "total_tokens", "first_review_ms", "extra_measurement_ms", "after_first_met_model_ms",
)
RATIOS = {
    **legacy.RATIOS,
    "false_normal_per_job": "jobs",
    "normal_unverified": "jobs", "normal_met_given_finish": "normal",
    "first_reviewed": "first_candidates", "follow_reviewed": "follow_candidates",
    "missed_good": "good_candidates", "missed_follow_good": "follow_good",
    "missed_first_good": "first_good", "selected_unreviewed": "selection_count",
    "last_valid_met": "jobs", "last_valid_met_given_output": "jobs_with_ifc",
    "mixed_chose_good": "mixed", "mixed_last_good": "mixed",
    "gain_vs_last_valid": "jobs", "loss_vs_last_valid": "jobs",
    "bad_pair_worse": "bad_pair", "bad_pair_better": "bad_pair",
    "bad_to_worse_steps": "bad_steps", "normal_missing_review": "normal",
    "model_hold_good": "reviewed_good", "model_hold_bad": "reviewed_bad",
    "effective_hold_good": "reviewed_good", "effective_hold_bad": "reviewed_bad",
    "effective_repair_bad": "reviewed_bad", "effective_finish_good": "reviewed_good",
    "ask": "jobs", "draft": "jobs", "good_draft": "ever_met",
    "repeat_measurement_request": "typed_requests",
    "suppressed_reuse": "inspect_requests", "inspect_to_repair": "inspect_requests",
    "inspect_to_budget": "inspect_requests", "inspect_executed": "inspect_requests",
    "inspect_succeeded": "inspect_executed", "new_observation": "inspect_executed",
    "same_observation": "inspect_executed", "unchanged_evidence": "comparable_evidence",
    "inspect_changed": "inspect_comparable", "inspect_changed_all": "inspect_executed",
    "inspect_new_and_changed": "inspect_executed", "false_normal_threshold": "normal",
    "false_normal_conflict": "normal", "false_normal_proxy": "normal",
    "first_review_attempted": "first_candidates", "follow_review_attempted": "follow_candidates",
    "first_unreviewed":"first_candidates", "follow_unreviewed":"follow_candidates",
    "model_ask_good":"reviewed_good", "model_ask_bad":"reviewed_bad",
    "effective_ask_good":"reviewed_good", "effective_ask_bad":"reviewed_bad",
    "missed_delivery":"ever_met", "normal_correspondence_missing":"normal",
    "trusted_updates":"trusted_rechecks", "repeated_input_inspect":"inspect_executed",
    "remeasure_not_executed":"remeasure_calls", "successful_rechecks":"trusted_rechecks",
    "fresh_untrusted":"investigating_scripts", "same_untrusted":"investigating_scripts",
    "new_in_control":"controlled_investigations", "reported_changed":"controlled_transitions",
}
CATEGORIES = ["common", "request_proxies", "study_assumptions"]


def signature(value):
    raw = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",",":"), allow_nan=False)
    return sha256(raw.encode("utf8")).hexdigest()


def normalized(value):
    return " ".join(value.split()) if isinstance(value, str) else ""


def evidence_scope(stage, candidate, request_body):
    """Fingerprint only a labeled independent packet. Model observations never count as trusted."""
    if stage != "observe":
        return None
    data = json.loads(request_body["messages"][1]["content"])
    execution = data.get("execution") or {}
    material = execution.get("independent") if isinstance(execution, dict) else None
    if material is None:
        for name in ("trusted", "measurements", "trusted_evidence", "facts", "independent"):
            if data.get(name):
                material = data[name]
                break
    return signature([candidate, material]) if material is not None else None


def numeric_reserve(log, index):
    calls = log["calls"][:index]
    limits = log["limits"]
    generated = sum(c["eval_count"] for c in calls)
    tokens = generated + sum(c.get("prompt_tokens") or 0 for c in calls)
    elapsed = calls[-1].get("end_ms")
    return dict(calls=limits["model_calls"]-index,
                generated_tokens=limits["generated_tokens"]-generated,
                total_tokens=limits["total_tokens"]-tokens,
                submissions=log["attempt_limit"]-sum(c["stage"] in ("submit","repair") for c in calls),
                investigations=4-sum(c["stage"]=="investigate" for c in calls),
                time_ms=limits["seconds"]*1000-elapsed if elapsed is not None else None)


def trace(record, log, folder):
    """Audit what actually followed each review, including the investigation-cap fall-through."""
    dims = {k:record[k] for k in DIMS}
    calls = log["calls"]
    real = {s["attempt"]:s for s in record["attempts"] if s["view"]}
    attempted = {s["attempt"]:s for s in record["attempts"]}
    stages = {i:c["stage"] for i,c in enumerate(calls,1)}
    probes = log.get("investigations", [])
    probe_idx = 0
    by_call = {}
    observations = set()
    # The old investigation logger appends to the list only after the guest returned.
    for i,call in enumerate(calls,1):
        if call["stage"] != "investigate" or probe_idx >= len(probes):
            continue
        probe = probes[probe_idx]
        probe_idx += 1
        value = normalized(probe.get("observation", ""))
        success = probe.get("status") == "succeeded"
        evidence = (probe["scope"],probe["input_sha256"],value)
        original = bool(success and value and evidence not in observations)
        repeat = bool(success and value and evidence in observations)
        by_call[i] = dict(id=probe["job_id"],scope=probe["scope"],status=probe["status"],
                          success=success, repeat=repeat, fresh=original,
                          response_hash=signature(value) if value else None)
        if value and success:
            observations.add(evidence)
    require(probe_idx == len(probes), f'{record["key"]} extra investigations')
    hits, queried, packets, measurements = Counter(), set(), set(), set()
    out = []
    for i,call in enumerate(calls,1):
        if call["stage"] != "observe":
            continue
        t = real.get(call["attempt"])
        require(t is not None, "review without valid candidate")
        n = t["attempt"]
        if hits[n] == len(t["self_review"]):
            # A model can reach the time limit or return no parseable public judgment.
            continue
        d = t["self_review"][hits[n]]
        hits[n] += 1
        meta = d.get("control") or {}
        require(meta.get("call", i) == i, "mismatched recorded review index")
        req = read(folder/f"call-{i}.json")
        independent = evidence_scope("observe", t["ifc"], req)
        repeated_input = independent in packets if independent else None
        if independent:
            packets.add(independent)
        requested = d["action"]
        effective = d.get("effective",requested)
        following = stages.get(i+1)
        investigation = by_call.get(i+1)
        following_note = meta.get("actual")
        # A secondary trusted measurement may run without another model invocation.
        ids = meta.get("measured_jobs") or []
        if ids:
            source = log["attempts"][n-1]
            require(len(set(ids))==len(ids) and not measurements.intersection(ids)
                    and set(ids)<=set(source["measurement"]["job_ids"])
                    and all(record["vm"][uid]["kind"]=="paired_measurement" for uid in ids),
                    "unbound extra measurement")
            measurements.update(ids)
            success = all(record["vm"][uid]["status"]=="succeeded" for uid in ids)
            investigation = dict(id=ids,scope="trusted",status="succeeded" if success else "failed",
                                 success=success,repeat=False,fresh=False,response_hash=None)
            actual = "measurement_executed"
        elif following == "measure":
            actual = "measurement_not_executed"
        elif following == "investigate":
            actual = "inspect_executed" if investigation else "inspect_not_executed"
        elif following == "repair":
            next_design = attempted.get(calls[i]["attempt"],{})
            actual = "repair_executed" if "runner" in next_design else "repair_not_executed"
        elif following:
            actual = following
        else:
            actual = "finish" if record["normal"] and record["selected"] == n else record["status"]
        next_i = next((j for j in range(i+1,len(calls)+1)
                       if stages[j] == "observe" and calls[j-1]["attempt"] == n),None)
        later = t["self_review"][hits[n]] if next_i and hits[n] < len(t["self_review"]) else None
        changed = repeat_packet = None
        if later is not None:
            changed = later.get("effective",later["action"]) != effective
            if independent:
                packet = evidence_scope("observe", t["ifc"], read(folder/f"call-{next_i}.json"))
                repeat_packet = packet == independent if packet is not None else None
        if ids:
            investigation["fresh"] = success and meta.get("novel") is True and repeat_packet is False
            investigation["repeat"] = success and repeat_packet is True
        probe = meta.get("probe")
        query = (t["ifc"],requested,signature(probe)) if probe else None
        repeated = query in queried if query else None
        if query:
            queried.add(query)
        out.append(dict(**dims, attempt=n, ifc=t["ifc"], outcome=t["outcome"], call=i,
                        review=hits[n], model_action=requested, effective=effective,
                        next_stage=following, terminal=record["status"], actual=actual,
                        control_actual=following_note, reason=meta.get("reason"), probe=probe,
                        remaining=meta.get("remaining"), computed_remaining=numeric_reserve(log,i),
                        query_repeated=repeated, reused=meta.get("reused"),
                        repeat_packet=repeat_packet, packet=independent, repeated_input=repeated_input,
                        inspected=investigation is not None, investigation=investigation,
                        novel=meta.get("novel"), decision_changed=changed,
                        measured_jobs=ids, extra_ms=sum(record["vm"][uid]["ms"] for uid in ids),
                        probe_call_ms=calls[i]["duration_ms"] if following in ("measure","investigate") else None,
                        control_changed=meta.get("decision_changed"), next_review=next_i,
                        call_sha256=hash_file(folder/f"call-{i}.json"), end_ms=call.get("end_ms")))
    require(all(hits[n] == len(t["self_review"]) for n,t in real.items()), "unlinked review response")
    return out


def followup_metrics(chain):
    requested = [r for r in chain if r["model_action"] in INSPECT]
    ran = [r for r in requested if r["inspected"]]
    extra = [r for r in ran if r.get("measured_jobs")]
    scripts = [r for r in ran if not r.get("measured_jobs")]
    fresh = lambda r: r["investigation"]["fresh"]
    return dict(
        inspect_requests=len(requested), inspect_executed=len(ran),
        trusted_rechecks=len(extra), trusted_updates=sum(fresh(r) for r in extra),
        successful_rechecks=sum(r["investigation"]["success"] for r in extra),
        remeasure_calls=sum(r["next_stage"]=="measure" for r in requested),
        remeasure_not_executed=sum(r["actual"]=="measurement_not_executed" for r in requested),
        investigating_scripts=len(scripts), fresh_untrusted=sum(fresh(r) for r in scripts),
        same_untrusted=sum(r["investigation"]["repeat"] for r in scripts),
        controlled_investigations=sum(r.get("novel") is not None for r in ran),
        new_in_control=sum(r.get("novel") is True for r in ran),
        controlled_transitions=sum(r.get("control_changed") is not None for r in ran),
        reported_changed=sum(r.get("control_changed") is True for r in ran),
        repeated_input_inspect=sum(r.get("repeated_input") is True for r in ran),
        extra_measurement_ms=sum(r["extra_ms"] for r in extra),
        typed_requests=sum(r["query_repeated"] is not None for r in requested),
        repeat_measurement_request=sum(r["query_repeated"] is True for r in requested),
        suppressed_reuse=sum(r["reused"] is True for r in requested),
        inspect_to_repair=sum(not r["inspected"] and r["next_stage"]=="repair" for r in requested),
        inspect_to_budget=sum(not r["inspected"] and r["actual"]=="budget" for r in requested),
        inspect_succeeded=sum(r["investigation"]["success"] for r in ran),
        new_observation=sum(fresh(r) for r in ran),
        same_observation=sum(r["investigation"]["repeat"] for r in ran),
        inspect_comparable=sum(r["decision_changed"] is not None for r in ran),
        inspect_changed=sum(r["decision_changed"] is True for r in ran),
        inspect_changed_all=sum(r["decision_changed"] is True for r in ran),
        inspect_new_and_changed=sum(fresh(r) and r["decision_changed"] is True for r in ran),
        comparable_evidence=sum(r["repeat_packet"] is not None for r in ran),
        unchanged_evidence=sum(r["repeat_packet"] is True for r in ran),
        implicit_rewrite=sum(r["effective"] in INSPECT and not r["inspected"]
                             and r["next_stage"]=="repair" for r in chain),
        implicit_stop=sum(r["effective"] in INSPECT and r["actual"]=="budget" for r in chain),
        effective_repairs=sum(r["effective"]=="repair" for r in chain),
        repair_executions=sum(r["actual"]=="repair_executed" for r in chain),
        asks_requested=sum(r["model_action"]=="ask" for r in chain),
        holds_requested=sum(r["model_action"]=="hold" for r in chain),
        changed_to_hold=sum(r["model_action"]!="hold" and r["effective"]=="hold" for r in chain),
        unresolved_inspections=sum(r["next_review"] is None for r in ran),
    )


def classify(checks):
    """Describe which pre-existing tests failed, never alter a verdict.
    A semantic proxy is not proof of a user's real acceptance or rejection.
    """
    if not checks or checks["verdict"] not in BAD:
        return None
    common, proxies, assumptions = (
        {k for k,v in checks[kind].items() if not v} for kind in CATEGORIES
    )
    # Some 'request_proxies' rely on the evaluator's own dimensional cutoff.
    if not common and not (proxies - {"neighbor"}):
        return "threshold_only" if assumptions or proxies else "unresolved"
    hard = {"no_new","movement","new_name","count","centers","heights","radial",
            "nonoverlap","orientation","no_collision","no_unrequested_material","same_outer"}
    if common.intersection({"protected_mesh","graph_preserved","schema_and_units","input_changed",
                            "no_new_voids","support"}) or hard.intersection(proxies):
        return "conflict"
    facts = checks["facts"]
    if "start_floor" in proxies and facts.get("through") == 0:
        return "conflict"
    if "connected_corner" in proxies and any(len(r)>1 for r in facts.get("sections",{}).values()):
        return "conflict"
    return "semantic_or_scope_proxy"


def reference(stages, chosen):
    """Last valid IFC means all VM-valid items, not last code submission or accepted proposal."""
    real = [s for s in stages if s["view"]]
    last = real[-1] if real else {}
    last_outcome = last.get("outcome")
    picked = next((s for s in real if s["attempt"] == chosen), {})
    outcome = picked.get("outcome")
    mixed = (any(s["outcome"] == "met" for s in real) and any(s["outcome"] in BAD for s in real))
    bad = last_outcome in BAD and outcome in BAD and last.get("attempt") != chosen
    improving_pairs = [(a["outcome"],b["outcome"]) for a,b in zip(real,real[1:])
                       if a["outcome"] in BAD and b["outcome"] in BAD]
    return dict(
        last_valid_attempt=last.get("attempt"), last_valid_outcome=last_outcome, last_valid_ifc=last.get("ifc"),
        last_valid_met=last_outcome=="met", last_valid_met_given_output=last_outcome=="met",
        last_valid_failed=last_outcome=="failed", last_valid_partial=last_outcome=="partial",
        last_valid_differs=bool(last and chosen is not None and chosen!=last["attempt"]),
        gained_from_missing_submission=bool(outcome=="met" and last_outcome=="met" and
                                            stages[-1]["outcome"] in BAD),
        gain_vs_last_valid=bool(outcome=="met" and last_outcome in BAD),
        loss_vs_last_valid=bool(last_outcome=="met" and outcome!="met"),
        missed_last_valid=bool(last_outcome=="met" and not picked),
        mixed=mixed, mixed_chose_good=mixed and outcome=="met", mixed_last_good=mixed and last_outcome=="met",
        mixed_missed=mixed and outcome!="met", bad_pair=bad,
        bad_pair_worse=bad and last_outcome=="partial" and outcome=="failed",
        bad_pair_better=bad and last_outcome=="failed" and outcome=="partial",
        bad_steps=len(improving_pairs), bad_to_worse_steps=improving_pairs.count(("partial","failed")),
        bad_to_better_steps=improving_pairs.count(("failed","partial")),
    )


def cause(log, chain, job):
    """Record exhausted limits and the responsible stage, not a counterfactual."""
    calls = log["calls"]
    left = numeric_reserve(log, len(calls)) if calls else {}
    last = chain[-1] if chain else {}
    limits = log["limits"]
    causes = [k for k,v in left.items() if v is not None and v<=0]
    if job["elapsed_ms"] >= 1000*limits["seconds"] and "time_ms" not in causes:
        causes.append("time_ms")
    return dict(stop_at=calls[-1]["stage"] if calls else None,
                budget_reason=log.get("error","")[:240] if job["budget_stop"] else None,
                end_reserve=left, limits_reached=causes, terminal_control=last.get("reason"),
                budget_unknown=job["budget_stop"] and not causes,
                calls_exhausted="calls" in causes, submission_cap="submissions" in causes,
                generation_cap="generated_tokens" in causes, context_bill_cap="total_tokens" in causes,
                wall_clock_cap="time_ms" in causes)


def analyze(record, log, folder):
    job, attempts = legacy.analyze(record, log)
    stages = record["attempts"]
    real = [s for s in stages if s["view"]]
    chain = trace(record, log, folder)
    job.update(followup_metrics(chain))
    job.update(reference(stages, job["selected"]))
    job.update(cause(log, chain, job))
    calls = log["calls"]
    observations = [c for c in calls if c["stage"]=="observe"]
    hit = job["first_met_ms"]
    after = [c for c in calls if hit is not None and c.get("begin_ms") is not None and c["begin_ms"]>=hit]
    asked = {c["attempt"] for c in observations}
    dim = [log["request"],log["selected_ids"],log["input_sha256"]]
    job.update(
        total_tokens=job["generated_tokens"]+job["prompt_tokens"],
        generation_ms=sum(c.get("eval_duration") or 0 for c in calls)/1e6,
        review_ms=sum(c["duration_ms"] for c in observations),
        first_review_ms=chain[0]["end_ms"] if chain else None,
        after_first_met_calls=len(after) if hit is not None else None,
        after_first_met_model_ms=sum(c["duration_ms"] for c in after) if hit is not None else None,
        post_candidate_investigation_ms=sum(r["probe_call_ms"] or 0 for r in chain),
        review_calls=len(observations), missing_judgment=len(observations)-len(chain),
        first_attempt=stages[0]["attempt"] if stages else None,
        first_valid_attempt=real[0]["attempt"] if real else None,
        first_met_attempt=next((s["attempt"] for s in real if s["outcome"]=="met"),None),
        first_valid_ifc=real[0]["ifc"] if real else None,
        subject_sha256=signature(dim),
    )
    # One candidate = one independently checked design submission, regardless of review count.
    good = lambda t: t["outcome"] == "met"
    reviewed = lambda t: bool(t["self_review"])
    picked = next((s for s in real if job["selected"]==s["attempt"]),{})
    first = real[:1]
    later = real[1:]
    ask = job["selection_status"]=="ask"
    draft = bool(picked) and not job["normal"]
    job.update(
        first_candidates=len(first), follow_candidates=len(later),
        first_review_attempted=sum(s["attempt"] in asked for s in first),
        follow_review_attempted=sum(s["attempt"] in asked for s in later),
        first_reviewed=sum(map(reviewed,first)), follow_reviewed=sum(map(reviewed,later)),
        first_unreviewed=sum(not reviewed(s) for s in first), follow_unreviewed=sum(not reviewed(s) for s in later),
        first_good=sum(map(good,first)), follow_good=sum(map(good,later)),
        missed_good=sum(good(s) and not reviewed(s) for s in real),
        missed_first_good=sum(good(s) and not reviewed(s) for s in first),
        missed_follow_good=sum(good(s) and not reviewed(s) for s in later),
        selection_count=bool(picked), selected_unreviewed=bool(picked) and not reviewed(picked),
        normal_missing_review=job["normal"] and not reviewed(picked),
        selected_ifc=picked.get("ifc"), selected_reviews=len(picked.get("self_review",[])),
        normal_met_given_finish=job["normal_met"], false_normal_per_job=job["false_normal"],
        missed_delivery=job["ever_met"] and not job["normal_met"],
        draft=draft, good_draft=draft and good(picked), bad_draft=draft and picked["outcome"] in BAD,
        ask=ask, ask_despite_good=ask and job["ever_met"], hold_despite_good=(job["selection_status"]=="review"
                                                                         and job["ever_met"]),
        asked_without_met=ask and not job["ever_met"], normal_correspondence_missing=False,
    )
    job.update({k:0 for k in (
        "model_hold_good","model_hold_bad","effective_repair_bad","effective_finish_good",
        "effective_ask_good","effective_ask_bad","model_ask_good","model_ask_bad")})
    idx = 0
    failure_type = None
    for t,s in zip(attempts,stages):
        rows = [r for r in chain if r["attempt"]==s["attempt"]]
        last = rows[-1] if rows else {}
        issue = classify(s.get("checks"))
        valid = bool(s["view"])
        idx += valid
        if t["chosen"] and job["false_normal"]:
            failure_type = issue
        measurements = read(folder.parent.parent/"views"/s["view"]/"measured.json") if valid else {}
        triangles = [m["triangle_hash"] for m in measurements.get("items",{}).values() if m.get("triangle_hash")]
        t.update(
            valid_index=idx if valid else None, first_valid=valid and idx==1,
            follow_valid=valid and idx>1, last_valid=valid and idx==len(real), reviewed=bool(rows),
            unreviewed_reason=(job["status"] if valid and not rows else None),
            missed_good=valid and good(s) and not rows, failure_type=issue,
            review_attempted=t["attempt"] in asked, mesh_hash=signature(sorted(triangles)) if triangles else None,
            subject_ifc_hash=signature(dim+[s["ifc"]]) if valid else None,
            code_sha256=s["code_sha256"], executed_sha256=s.get("executed_sha256"),
            measurement_sha256=s.get("measurement_sha256"),
            chosen_normal=t["chosen"] and job["normal"], selection_status=job["selection_status"],
            review_calls=[r["call"] for r in rows], requested_actions=[r["model_action"] for r in rows],
            effective_actions=[r["effective"] for r in rows], actual_steps=[r["actual"] for r in rows],
            actual=last.get("actual"), remaining=last.get("remaining"), reason=last.get("reason"),
            final_reserve=last.get("computed_remaining"), stop=job["status"],
        )
        if t["chosen"] and job["normal"]:
            job["normal_correspondence_missing"] = t["effective"]!="finish"
        if not valid or not rows or s["outcome"]=="unverified":
            continue
        suffix = "good" if good(s) else "bad"
        for mode, field in (("model","model_action"),("effective","effective")):
            metric = f"{mode}_{t[field]}_{suffix}"
            if metric in ("model_hold_good","model_hold_bad","model_ask_good","model_ask_bad",
                          "effective_ask_good","effective_ask_bad","effective_repair_bad","effective_finish_good"):
                job[metric]+=1
    job.update(false_normal_type=failure_type,
               false_normal_threshold=failure_type=="threshold_only",
               false_normal_conflict=failure_type=="conflict",
               false_normal_proxy=failure_type=="semantic_or_scope_proxy")
    incident = None
    if job["false_normal"] or job["normal_unverified"]:
        incident = dict(**{k:job[k] for k in DIMS}, outcome=job["selected_verdict"],
                        attempt=job["selected"], ifc=picked["ifc"], view=picked["view"],
                        failure_type=failure_type or "unverified", unmet=attempts[job["selected"]-1]["unmet"],
                        facts=(picked.get("checks") or {}).get("facts"), reviews=job["selected_reviews"],
                        source_score=f'evaluation/{job["key"]}.json')
    require(job["reviews"]==len(chain), "unaccounted review")
    require(job["ifcs"] == job["first_candidates"]+job["follow_candidates"], "candidate split changed")
    require(job["good_candidates"]==job["reviewed_good"]+job["missed_good"], "missing pass")
    return job, attempts, chain, incident


def distinct(attempts):
    """IFC bytes, rendered triangle multisets and request-specific observations differ."""
    valid = [s for s in attempts if s["view"]]
    groups = {}
    for t in valid:
        groups.setdefault(t["subject_ifc_hash"], set()).add(t["outcome"])
    return dict(candidates=len(valid), ifc=len({s["ifc"] for s in valid}),
                meshes=len({s["mesh_hash"] for s in valid if s["mesh_hash"]}),
                missing_mesh=sum(not s["mesh_hash"] for s in valid),
                subject_ifc=len(groups), inconsistent=sum(len(v)>1 for v in groups.values()),
                unique_outcomes=dict(Counter(next(iter(v)) for v in groups.values() if len(v)==1)))


def group(rows):
    total = Counter()
    for row in rows:
        total.update({k:int(v) for k,v in row.items()
                      if k not in COSTS + DIMS and type(v) in (int,bool)
                      and k not in ("selected","selected_reviews") and not k.endswith("_attempt")})
    ratios = {}
    for k, denominator in RATIOS.items():
        n, d = total[k],total[denominator]
        require(0<=n<=d, f"{k}: {n} outside denominator {d}")
        ratios[k] = dict(n=n,d=d,rate=n/d if d else None, denominator=denominator)
    return dict(tasks=len(rows), totals=dict(total), ratios=ratios,
                costs={k:legacy.stats(x[k] for x in rows) for k in COSTS})


def breakdown(rows):
    clusters = {}
    for x in rows:
        for name in (x["arm"], f'{x["arm"]}/case/{x["case"]}', f'{x["arm"]}/seed/{x["seed"]}'):
            clusters.setdefault(name, []).append(x)
    return {k:group(v) for k,v in sorted(clusters.items())}


def matched(rows):
    pairs = legacy.pair_rows(rows)
    idx = {r["key"]:r for r in rows}
    stats = {}
    for pair in pairs:
        left,right = idx[pair["before"]], idx[pair["after"]]
        for k in ("first_valid_met","last_valid_met","first_candidates","first_reviewed","follow_candidates",
                  "follow_reviewed","follow_unreviewed","normal","good_draft","budget_exhausted",
                  "missed_good","missed_delivery","inspect_requests","inspect_executed","same_observation",
                  "vm_ms","total_tokens","after_first_met_ms","first_met_ms"):
            pair[k] = right[k]-left[k] if None not in (right[k],left[k]) else None
    for name in sorted({p["contrast"] for p in pairs}):
        part = [p for p in pairs if p["contrast"]==name]
        stats[name]={}
        for k in list(part[0])[7:]:
            values=[p[k] for p in part if p[k] is not None]
            metric = legacy.stats(values)
            metric.update(positive=sum(x>0 for x in values),negative=sum(x<0 for x in values),
                          unchanged=sum(x==0 for x in values))
            if k in ("submitted_met","selected_met","normal_met","verified_met","first_valid_met","last_valid_met"):
                metric.update(gained=metric["positive"], lost=metric["negative"])
            stats[name][k]=metric
    return pairs, stats


def collect(folder, arms):
    require(arms and set(arms)<=set("ABCDE"),"invalid arms")
    study = protocol(folder)
    base = bound_base(folder)
    rows, attempts, chain, incidents = [], [], [], []
    order = [i for i in study["order"] if i["arm"] in arms]
    require(all((folder/"evaluation"/(i["key"]+".json")).is_file() for i in order),
            "wait for the requested post-run evaluation to be complete")
    require(len(order)==len(set(arms))*15, "partial design")
    for item in order:
        attachment = subject(folder,item,study)
        record = read(folder/"evaluation"/(item["key"]+".json"))
        audit_attempts(folder,record,item,attachment,base)
        path,log,_=attachment
        job, designs, reviews, incident = analyze(record,log,path)
        rows.append(job)
        attempts.extend(designs)
        chain.extend(reviews)
        if incident:
            incidents.append(incident)
    pairs, paired = matched(rows)
    summary = dict(frozen_sha256=hash_file(folder/"frozen.json"), arms="".join(sorted(set(arms))),
                   complete=True, pending=[], groups=breakdown(rows), paired=paired,
                   distinct=distinct(attempts),
                   distinct_by_arm={a:distinct([t for t in attempts if t["arm"]==a]) for a in sorted(set(arms))})
    return summary, dict(jobs=rows, attempts=attempts, paired=pairs, review_chain=chain, incidents=incidents)


def archive_control():
    summary, tables = collect(OLD,"ABCDE")
    for name in ("jobs","attempts","paired"):
        old = read(OLD/"summary/ABCDE-75"/(name+".json"))
        new = tables[name]
        require(len(old)==len(new) and all(all(n.get(k)==v for k,v in o.items())
                    for o,n in zip(old,new)), f"experiment 13 {name} drift")
    totals = {k:summary["groups"][k]["totals"] for k in "ABCDE"}
    both = Counter(totals["B"])+Counter(totals["D"])
    for k,n in dict(first_candidates=29,first_reviewed=28,follow_candidates=13,missed_good=7,
                    reviews=109,inspect_requests=108,inspect_executed=81,inspect_to_repair=22,
                    inspect_to_budget=4).items():
        require(both[k]==n, f"historical {k} mismatch: {both[k]} vs {n}")
    require(len(tables["incidents"])==4,"unreported historical false positive")
    require([summary["distinct"][k] for k in ("candidates","ifc","subject_ifc","meshes")]==[110,93,93,64],
            "historical unique candidates changed")
    print("Read-only archive check: all historical job, submission, pairing and B+D transition controls match")


def report(arms):
    summary,tables = collect(LAB,arms)
    output = LAB/"summary"/f'{summary["arms"]}-{len(tables["jobs"])}'
    for name,table in tables.items():
        once(output/(name+".json"),table)
        # Make the absence of false finishes explicit in a header-only incident file.
        raw = legacy.csv_bytes(table) if table else (
            "\ufeffkey,arm,case,seed,job_id,attempt,ifc,outcome,failure_type\r\n".encode("utf8")
            if name=="incidents" else b"\xef\xbb\xbfkey,arm,case,seed,job_id\r\n")
        once(output/(name+".csv"),raw)
    once(output/"metrics.json",summary)
    for filename,field in (("rates","ratios"),("costs","costs")):
        once(output/(filename+".csv"),legacy.csv_bytes([
            dict(group=name,metric=k,**v)
            for name,details in summary["groups"].items() for k,v in details[field].items()]))
    print(output)
    for arm in summary["arms"]:
        row=summary["groups"][arm]
        print(arm, {k:row["ratios"][k] for k in ("normal_met","false_normal_per_job","false_normal")})
        print(arm, {k:row["totals"][k] for k in ("ever_met","selected_met","missed_good","follow_unreviewed")},
              "elapsed_ms",row["costs"]["elapsed_ms"])


if __name__ == "__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--arms",default="ABCD")
    parser.add_argument("--check-archive",action="store_true")
    args=parser.parse_args()
    if args.check_archive:
        archive_control()
    else:
        report(args.arms)
