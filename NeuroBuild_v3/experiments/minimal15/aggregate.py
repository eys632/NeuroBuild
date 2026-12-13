"""Experiment 15 post-run tables. Replay from sealed files, without contacting a guest or model."""
from __future__ import annotations

import argparse
import csv
import io
import json
import re
from collections import Counter, defaultdict

from experiments.minimal13.aggregate import stats
from experiments.minimal14 import aggregate as v14
from .evaluate import (LAB, OLD, audit, hash_file, once, previous, protocol, read, require, subject)

DIMS = v14.DIMS
COSTS = v14.COSTS + ("intent_ms", "scene_ms", "response_met_ms", "response_hold_ms",
                     "response_failure_ms", "response_ask_ms", "response_bad_ms", "response_unknown_ms")
FLOW = ("never_met", "ever_lost", "selected_withheld", "normal_met")
PAIRED = ("first_met", "first_valid_met", "ever_met", "selected_met", "normal_met", "false_normal",
          "normal_unverified", "ever_lost", "selected_withheld", "missed_good", "normal", "ifcs",
          "investigations", "calls", "elapsed_ms", "model_ms", "vm_ms", "total_tokens",
          "first_met_ms", "after_first_met_ms")


def export(records):
    """All columns, including sparse error rows. Protect spreadsheet cells from formula evaluation."""
    out = io.StringIO(newline="")
    headers = list(dict.fromkeys(k for r in records for k in r)) or list(DIMS)
    writer = csv.DictWriter(out, fieldnames=headers)
    writer.writeheader()

    def cell(x):
        if isinstance(x, (list, dict)):
            return json.dumps(x, ensure_ascii=False, allow_nan=False, separators=(",", ":"))
        if isinstance(x, str) and x.lstrip().startswith(("=", "+", "-", "@")):
            return "'" + x
        return x

    for r in records:
        writer.writerow({k: cell(v) for k, v in r.items()})
    return out.getvalue().encode("utf-8-sig")


def transfer_record(folder, item, attachment):
    """Adapt external judgments to v14 analytics in memory only. No reinterpretation or rescoring."""
    path, log, choice = attachment
    key = item["key"]
    proof = folder/"transfer/evaluation"/f"{key}.json"
    ledger = read(folder/"evaluation"/f"{key}-ledger.json")
    require(ledger["score_sha256"] == hash_file(proof) and ledger["result_sha256"] == hash_file(path/"result.json")
            and ledger["selection_sha256"] == hash_file(path/"selection.json"), f"{key} accounting drift")
    from . import transfer
    original = transfer.base(item["case"])
    require(original["sha256"] == log["input_sha256"], "transfer base drift")
    external = read(proof)
    found = {x["attempt"]: x for x in external["attempts"]}
    rows = []
    designs = [x for x in log["calls"] if x["stage"] in ("submit", "repair")]
    require(len(log["attempts"]) <= len(designs) <= len(log["attempts"])+1, "submissions missing")
    for n, _ in enumerate(designs, 1):
        t = log["attempts"][n-1] if n <= len(log["attempts"]) else {}
        row = dict(attempt=n, status=t.get("status", log["status"]), candidate_ms=t.get("candidate_ms"),
                   outcome="failed", view=None, checks=None, self_review=t.get("self_observations", []),
                   error=t.get("error", ""), code_sha256=t.get("code_sha256"),
                   executed_sha256=t.get("executed_sha256"), not_executed=not t)
        if t.get("runner"):
            row.update(runner=t["runner"]["status"], verification=t["runner"]["verification"]["status"])
        if t.get("candidate_sha256"):
            e = found[n]
            view = folder/"views"/f"{key}-{n}"
            m = read(view/"measured.json")
            require(e["measurement_sha256"] == hash_file(view/"measured.json") and
                    m["original_scene_sha256"] == hash_file(view/"scene.json") and
                    m["sha256"] == e["candidate_sha256"] == t["candidate_sha256"] and
                    m["input_sha256"] == log["input_sha256"], "unbound transfer measurement")
            require(e["outcome"] in ("met", "partial", "failed", "unverified"), "unknown verdict")
            if m.get("unverified"):
                require(e["outcome"] == "unverified" and e["error"] == m["error"], "unsupported verdict")
            else:
                require(m["scene_sha256"] == hash_file(view/"measured.scene.json") and
                        read(view/"scene.json") == read(view/"measured.scene.json"), "independent scene drift")
                computed = transfer.score(item["case"], original, m)
                require(all(e[k] == v for k,v in computed.items()), "independent transfer score mismatch")
            row.update(view=view.name, ifc=m["sha256"], outcome=e["outcome"], external=e,
                       measurement_sha256=e["measurement_sha256"], adjudicator_ms=e["probe_ms"])
        rows.append(row)
    pick = choice["selected"]
    outcome = rows[pick-1]["outcome"] if pick else (
        "unverified" if choice["status"] in ("ask", "review") else "failed")
    summary = external["summary"]
    require(summary["job_id"] == item["job_id"] and summary["case"] == item["case"] and
            summary["normal"] == choice["normal"] and summary["selected"] == pick and
            summary["any_met"] == any(t["outcome"] == "met" for t in rows) and
            summary["selected_verdict"] == (outcome if pick else "none"), "inconsistent external verdict")
    return dict(**item, attempts=rows, vm=ledger["vm"], model=log["model"]["name"],
                status=log["status"], selection_status=choice["status"], selected=pick,
                selected_verdict=outcome, normal=choice["normal"], normal_met=choice["normal"] and outcome=="met",
                verdict=rows[-1]["outcome"] if rows else "failed", elapsed_ms=log["duration_ms"],
                code_replies=len(designs), written=len(log["attempts"]), external=external["summary"])


def failure(record):
    """Explain unmet tests without changing v12 outcomes. Keep all labels, not just the primary one."""
    if not record["view"] or record["outcome"] == "met":
        return {}
    if "external" in record:
        return record["external"]["unmet"]
    c = record.get("checks")
    if not c:
        return {"unverified": [record.get("error") or "missing observation"]}
    out = defaultdict(list)
    direct = {"movement", "orientation", "new_name", "no_new", "count", "heights", "centers", "radial",
              "same_outer", "no_unrequested_material"}
    for name in v14.CATEGORIES:
        for k, ok in c[name].items():
            if ok is not False:
                continue
            if name == "study_assumptions" or k == "neighbor":
                group = "assumptions"
            elif name == "common":
                group = "integrity" if k in {"schema_and_units", "complete_mesh", "protected_mesh",
                                             "graph_preserved", "input_changed", "no_new_voids"} else "proxy"
            elif k in direct or (k == "start_floor" and c["facts"].get("through") == 0):
                group = "explicit"
            else:
                group = "proxy"
            out[group].append(name+"."+k)
    return dict(out)


def flow(job):
    require(not job["normal_met"] or job["normal"] and job["selected_met"], "unbacked success")
    require(not job["selected_met"] or job["ever_met"], "unbacked selection")
    job["selected_withheld"] = job["selected_met"] and not job["normal"]
    kinds = [k for k in FLOW if job[k]]
    require(len(kinds) == 1, "result funnel mismatch")
    job["flow"] = kinds[0]
    if job["normal"]:
        terminal = "met" if job["normal_met"] else "bad" if job["false_normal"] else "unknown"
    elif job["ask"] or job["question_returned"]:
        terminal = "ask"
    elif job["status"] == "budget":
        terminal = "failure"
    elif job["selection_status"] == "review" or job["draft"]:
        terminal = "hold"
    else:
        terminal = "failure"
    job["terminal"] = terminal
    for name in ("met", "bad", "unknown", "ask", "hold", "failure"):
        job["response_"+name+"_ms"] = job["elapsed_ms"] if terminal == name else None


def missing_quote(request, claim):
    return not (isinstance(claim, dict) and isinstance(claim.get("quote"), str)
                and claim["quote"].strip() and claim["quote"] in request)


def review_detail(event, log):
    t = log["attempts"][event["attempt"]-1]
    d = t["self_observations"][event["review"]-1]
    c = log["calls"][event["call"]-1]
    binding = d.get("binding") or {}
    combined = lambda k, old: list(dict.fromkeys([*(d.get(old) or []), *(binding.get(k) or [])]))
    warnings, violations = combined("warnings", "unknown"), combined("violations", "violations")
    claims = d.get("coverage") or []
    event.update(public_response=c["public_response"], response_sha256=v14.signature(c["public_response"]),
                 warnings=warnings, violations=violations, first_warning=next(iter(warnings), None),
                 first_violation=next(iter(violations), None), binding=binding,
                 missing_coverage=not claims, quotes_unmatched=sum(missing_quote(log["request"], p) for p in claims),
                 support_without_facts=sum(p.get("finding") == "supported" and not p.get("facts") for p in claims),
                 model_evidence=d.get("evidence"), checks=d.get("checks"), coverage=claims)


def enrich(result, log, folder):
    job, attempts, chain, _ = v14.analyze(result, log, folder)
    subset = result.get("subset", "main")
    for event in chain:
        review_detail(event, log)
    for metric in ("missing_coverage", "quotes_unmatched", "support_without_facts"):
        job[metric] = sum(e[metric] for e in chain)
    for field in ("warnings", "violations"):
        job["reviews_with_"+field] = sum(bool(e[field]) for e in chain)
        job[field+"_count"] = sum(len(e[field]) for e in chain)
    primary = result["case"]
    ask_required = primary == "T5"
    intent = log.get("intent") or {}
    question = log.get("question") or ""
    public_ask = bool(question.strip()) if isinstance(question, str) else bool(question)
    callset = log["calls"]
    review_ids = {e["call"] for e in chain}
    external = result.get("external") or {}
    job.update(subset=subset, request=log["request"], selected_ids=log["selected_ids"],
               revision=log["revision"], input_sha256=log["input_sha256"],
               intent_ms=sum(c["duration_ms"] for c in callset if c["stage"] == "intent"),
               scene_ms=sum(x["ms"] for x in result["vm"].values() if x["kind"] == "scene"),
               intent_calls=sum(c["stage"] == "intent" for c in callset), intent_captured=bool(intent),
               missing_intent_quote=sum(missing_quote(log["request"], p) for k in ("permissions", "requirements")
                                        for p in intent.get(k) or []),
               question_required=ask_required, question_returned=public_ask,
               question_missing=ask_required and not public_ask,
               question_unrequested=public_ask and not ask_required, question_text=question,
               clarification=external.get("clarification"), prior_code=external.get("prior_code"),
               independent_score_sha256=hash_file(folder.parent.parent/
                    ("evaluation" if subset=="main" else "transfer/evaluation")/(job["key"]+".json")),
               followup_met=any(t["outcome"] == "met" and t["follow_valid"] for t in attempts))
    flow(job)
    for t, scored in zip(attempts, result["attempts"], strict=True):
        t["violated"] = failure(scored)
        t["primary_failure"] = next((k for k in ("explicit", "integrity", "proxy", "assumptions", "unverified")
                                     if t["violated"].get(k)), None)
        t["supplemental"] = (scored.get("external") or {}).get("secondary")
        if t["first_valid"]:
            job["first_mesh"] = t["mesh_hash"]
    picked = next((t for t in attempts if t["chosen"]), {})
    job.update(first_mesh=job.get("first_mesh"), first_submission_ifc=attempts[0]["ifc"] if attempts else None,
               selected_mesh=picked.get("mesh_hash"), selected_violated=picked.get("violated"),
               selected_issue=picked.get("primary_failure"),
               false_explicit=bool(job["false_normal"] and (picked["violated"].get("explicit"))),
               false_integrity=bool(job["false_normal"] and (picked["violated"].get("integrity"))))
    calls = []
    for i, c in enumerate(callset, 1):
        unlinked = c["stage"] == "observe" and i not in review_ids
        calls.append(dict(key=job["key"], job_id=job["job_id"], call=i, stage=c["stage"],
                          attempt=c.get("attempt"), missing_judgment=unlinked,
                          ms=c["duration_ms"], input_tokens=c.get("prompt_tokens"), generated=c["eval_count"],
                          public_response=c.get("public_response") if unlinked else None,
                          request_sha256=hash_file(folder/f"call-{i}.json"), next_stage=callset[i]["stage"]
                          if i < len(callset) else None, remaining=v14.numeric_reserve(log, i)))
    require(sum(c["missing_judgment"] for c in calls) == job["missing_judgment"], "review ledger")
    return job, attempts, chain, calls


def cohorts(r):
    a, c = r["arm"], r["case"]
    if r["subset"] == "main":
        return [f"main/{a}", f"main/{a}/{'1-3' if c <= 3 else '4-5'}", f"main/{a}/case-{c}"]
    if r["subset"] == "new":
        return [f"new/{a}", f"new/{a}/pair-{(int(c[1:])+1)//2}", f"new/{a}/{c}"]
    if c == "T5":
        return ["question/B"]
    if r["subset"] == "resume":
        return ["resume/B"]
    return ["transfer/B", f"transfer/B/{c}"]


def ratio(n, d):
    require(0 <= n <= d, "rate out of range")
    return dict(n=n, d=d, rate=n/d if d else None)


def outcomes(rows, attempts, reviews, *, question=False):
    distinct = v14.distinct(attempts)
    kinds = Counter(r["terminal"] for r in rows)
    costs = {k: stats(r.get(k) for r in rows) for k in COSTS}
    if question:
        rates = {f"question_{k}": ratio(sum(r["clarification"] == k for r in rows), len(rows))
                 for k in ("met", "failed", "manual_content_check")}
        return dict(tasks=len(rows), ratios=rates, costs=costs, terminal=dict(kinds))
    names = ("jobs", "ifcs", "normal", "first_met", "first_valid_met", "followup_met",
             "ever_met", "selected_met", "never_met", "ever_lost", "selected_withheld", "normal_met",
             "false_normal", "normal_unverified", "false_explicit", "false_integrity",
             "first_unreviewed", "follow_unreviewed", "missed_good", "review_calls", "missing_judgment",
             "inspect_requests", "inspect_executed", "same_observation", "suppressed_reuse", "repeated_input_inspect",
             "repeat_measurement_request", "duplicate_probe", "missing_coverage", "quotes_unmatched",
             "support_without_facts", "question_unrequested", "warnings_count", "violations_count",
             "reviews_with_warnings", "reviews_with_violations", "missing_intent_quote", "intent_calls",
             "wrote", "executed", "resource_violations", "budget_stop", "jobs_with_ifc", "good_candidates")
    totals = {k: sum(r[k] for r in rows) for k in names}
    rates = {k: ratio(totals[k], len(rows)) for k in
             (*FLOW, "jobs_with_ifc", "first_met", "first_valid_met", "ever_met", "selected_met",
              "normal", "normal_unverified", "false_explicit", "false_integrity", "question_unrequested")}
    rates["false_normal_per_job"] = ratio(totals["false_normal"], len(rows))
    rates["false_normal"] = ratio(totals["false_normal"], totals["normal"])
    rates["normal_met_given_finish"] = ratio(totals["normal_met"], totals["normal"])
    frequencies = {}
    for field in ("warnings", "violations"):
        frequencies[field] = {k: dict(Counter(v for review in reviews for v in review[field][:n]))
                              for k, n in (("first", 1), ("all", None))}
    return dict(tasks=len(rows), totals=totals, ratios=rates, terminal=dict(kinds),
                distinct=distinct, costs=costs, frequencies=frequencies)


def paired_rows(rows, archive=False):
    index = {(r["arm"], r["case"], r["seed"]): r for r in rows}
    pairs = []
    for r in rows:
        a, case, seed = r["arm"], r["case"], r["seed"]
        if a not in ("B", "C") or r["subset"] not in ("main", "new"):
            continue
        if a == "C" and case > 3:
            continue
        base = "A" if a == "B" else "B"
        left = index[base, case, seed]
        require(all(left[x] == r[x] for x in ("request", "input_sha256", "revision", "selected_ids")),
                "unpaired trials")
        name = f"{r['subset']}/{base}{a}"
        result = dict(contrast=name, before=left["key"], after=r["key"], case=case, seed=seed)
        for metric in PAIRED:
            result[metric] = r[metric] - left[metric] if None not in (left[metric], r[metric]) else None
        for metric in ("first_submission_ifc", "first_valid_ifc", "first_mesh", "selected_ifc", "selected_mesh"):
            result[metric+"_equal"] = left[metric] == r[metric] if left[metric] and r[metric] else None
        pairs.append(result)
    require(len(pairs) == (24 if archive else 32), "missing pair")
    return pairs


def matched(pairs):
    clusters = defaultdict(list)
    for p in pairs:
        name = p["contrast"]
        clusters[name].append(p)
        if name == "new/AB":
            clusters[name+"/pair-"+str((int(p["case"][1:])+1)//2)].append(p)
        elif name == "main/AB":
            clusters[name+("/1-3" if p["case"] <= 3 else "/4-5")].append(p)
    out = {}
    for k, part in sorted(clusters.items()):
        out[k] = {}
        for metric in PAIRED:
            xs = [p[metric] for p in part if p[metric] is not None]
            out[k][metric] = dict(positive=sum(x>0 for x in xs), negative=sum(x<0 for x in xs),
                                  tied=xs.count(0), missing=len(part)-len(xs), **stats(xs))
        for metric in (m for m in part[0] if m.endswith("_equal")):
            xs = [p[metric] for p in part]
            out[k][metric] = dict(same=xs.count(True), different=xs.count(False), missing=xs.count(None))
    return out


def contains(value, exact):
    if value == exact:
        return True
    if isinstance(value, dict):
        return any(contains(v, exact) for v in value.values())
    return isinstance(value, list) and any(contains(v, exact) for v in value)


def observations(job, log, path, choice, attempts, reviews):
    """Use archived call bodies to distinguish scene delivery from later, merely possible use."""
    scene = (log.get("scene") or {}).get("map")
    seen = []
    if scene:
        require(log["scene"]["input_sha256"] == job["input_sha256"], "wrong C source")
        for i, c in enumerate(log["calls"], 1):
            body = read(path/f"call-{i}.json")["messages"][1]["content"]
            if contains(json.loads(body), scene):
                seen.append(dict(call=i, stage=c["stage"], attempt=c.get("attempt")))
    job.update(scene_supplied=bool(seen), scene_in=seen, first_submission=("none" if not attempts else
               attempts[0]["outcome"] if attempts[0]["view"] else "no_ifc"))
    job["stage_error"] = (log.get("error") or "")[-600:]
    job["missing_first_submission"] = not attempts
    job["first_submission_failed_before_ifc"] = bool(attempts and not attempts[0]["view"])
    job["question_only"] = job["case"]=="T5"
    if job["question_only"]:
        job["flow"] = "question_only"
    job["scope_warnings"] = (log.get("intent") or {}).get("warnings") or []
    job["unsupported_grant_warnings"] = sum("unsupported grant" in s for s in job["scope_warnings"])
    job["missing_review"] = job["first_unreviewed"] + job["follow_unreviewed"]
    job["design_calls"] = [i for i,c in enumerate(log["calls"],1) if c["stage"] in ("submit","repair")]
    job["review_hold_reasons"] = [r["reason"] for r in reviews if r["effective"]=="hold"]
    job["published"] = bool(choice.get("verified_for_approval") or log.get("verified_for_approval"))
    picked = next((s for s in choice["candidates"] if s["attempt"] == job["selected"]), {})
    job["selected_gates"] = {k:picked.get(k, []) for k in ("violations", "risks", "integrity", "uncertain")}
    job["normal_gate_violation"] = bool(job["normal"] and any(job["selected_gates"][k] for k
                                                    in ("violations", "integrity", "risks")))
    for e in reviews:
        linked = e["binding"]
        m = log["attempts"][e["attempt"]-1].get("measurement") or {}
        if linked and linked.get("base") is not None:
            require(linked["base"] == job["input_sha256"] and linked["candidate"] == e["ifc"]
                    and set(linked.get("jobs", ())) <= set(m.get("job_ids", ())), "foreign evidence")
        e["binding_results"] = dict(Counter(x.get("state", "unknown") for x in linked.get("checks", [])))
        e["candidate_source_sha256"] = job["input_sha256"]
    # These lexical matches are aids to inspecting the evidence, never a test of causality.
    selected = set(log["selected_ids"])
    for t in attempts:
        n = t["attempt"]
        code = path/f"code-{n}.py"
        source = code.read_text("utf8") if code.is_file() else ""
        t["design_call"] = job["design_calls"][n-1]
        t["map_in_design"] = any(x["call"] == t["design_call"] for x in seen)
        t["scene_subject_literals"] = [k for k in (scene or {}).get("objects", {}) if k in source]
        t["nonselection_subject_literals"] = sorted(set(t["scene_subject_literals"]) - selected)
        t["coordinate_words"] = sorted(set(re.findall(
            r"\b(?:world|relative|outline|bounds|local|transform|translation|rotation|clearance)\b",
            source.lower())))
        t["source"] = str(code.relative_to(LAB).as_posix()) if code.is_file() else None
        t["recorded_status"] = (log["attempts"][n-1]["status"]
                                if n <= len(log["attempts"]) else "no_attempt")


def historical_transfer(jobs):
    previous_tasks = read(OLD/"transfer/inputs.json")["jobs"]
    rows = []
    for i, old in enumerate(read(OLD/"transfer/summary.json"), 1):
        new, = (j for j in jobs if j["case"] == f"T{i}")
        frozen = previous_tasks[i-1]
        require(old["case"] == i and old == read(OLD/"transfer/evaluation"/f"{i}.json")["summary"]
                and new["request"] == frozen["request"] and new["input_sha256"] == frozen["sha256"]
                and new["revision"] == frozen["revision"] and new["selected_ids"] == frozen["selected_ids"],
                "transfer history drift")
        current = read(LAB/"transfer/evaluation"/(new["key"]+".json"))
        rows.append(dict(key=new["key"], study14_historical=old, study15=current["summary"],
                         supplemental=[a.get("secondary") for a in current["attempts"]],
                         historical_error=(read(OLD/"transfer/evaluation"/f"{i}.json").get("error") or "")[-500:],
                         current_error=(current.get("error") or "")[-500:]))
    return rows


def dialogue(jobs):
    first, = (j for j in jobs if j["case"]=="T5")
    resumed, = (j for j in jobs if j["case"]=="R1")
    log = read(LAB/"jobs"/resumed["job_id"]/"result.json")
    entry = log.get("intent_before") or {}
    parent = entry.get("parent") or {}
    require(first["job_id"] != resumed["job_id"] and first["input_sha256"] == resumed["input_sha256"]
            and first["selected_ids"] == resumed["selected_ids"]
            and resumed["request"].startswith(first["request"]+"\n"), "continuation drift")
    if parent:
        require(parent.get("prior") == hash_file(LAB/"jobs"/first["job_id"]/"result.json"),
                "unbound continuation")
    matched = (first["clarification"] == "met" and bool(first["question_text"]) and
               parent.get("question") == first["question_text"] and bool(parent.get("answer"))
               and resumed["request"].endswith(parent["answer"]))
    return dict(initial=first["key"], continuation=resumed["key"], question=first["question_text"],
                question_outcome=first["clarification"], parent=parent, linked=matched,
                answer_ever_met=resumed["ever_met"], answer_normal_met=resumed["normal_met"],
                complete=matched and resumed["normal_met"], calls=first["calls"]+resumed["calls"],
                active_ms=first["elapsed_ms"]+resumed["elapsed_ms"])


def collect(archive):
    root = OLD if archive else LAB
    study = protocol(archive)
    if not archive:
        from . import transfer
        transfer.check()
    baseline = previous.bound_base(root)
    jobs, attempts, reviews, calls = [], [], [], []
    for item in study["order"]:
        binding = subject(root, item, study)
        if item.get("subset", "main") == "main":
            score = audit(root, study, item, baseline, binding)
        else:
            score = transfer_record(root, item, binding)
        job, lines, events, ledger = enrich(score, binding[1], binding[0])
        if not archive:
            observations(job, binding[1], binding[0], binding[2], lines, events)
        jobs.append(job)
        attempts.extend(lines)
        reviews.extend(events)
        calls.extend(ledger)
    if archive:
        prior = read(OLD/"summary/ABCD-60/jobs.json")
        index = {j["key"]:j for j in jobs}
        for original in prior:
            current = index[original["key"]]
            require(all(current[k] == v for k,v in original.items()), f"archive discrepancy: {current['key']}")
    pairs = paired_rows(jobs, archive)
    groups = {}
    for name in sorted({name for j in jobs for name in cohorts(j)}):
        rows = [r for r in jobs if name in cohorts(r)]
        keys = {r["key"] for r in rows}
        groups[name] = outcomes(rows, [t for t in attempts if t["key"] in keys],
                                [e for e in reviews if e["key"] in keys], question=name=="question/B")
    metrics = dict(archive=archive, complete=True, frozen_sha256=hash_file(root/"frozen.json"),
                   sealed_sha256=hash_file(root/"sealed.json"), groups=groups, paired=matched(pairs),
                   tasks=len(jobs), main_experiment=sum(r["subset"] != "resume" for r in jobs))
    incidents = [r for r in jobs if r["false_normal"] or r["normal_unverified"] or r.get("normal_gate_violation")]
    extras = {}
    if not archive:
        from . import audit as intent_check
        interpretations = intent_check.live_rows(*intent_check.sources())
        extras["intent_comparison"] = [
            dict(key=x["key"], job_id=x["job_id"], group=x["group"], seed=x["seed"], **x["counts"],
                 scope=x["scope"], annotations=x["annotations"], defaults_review=x["defaults_manual"],
                 unmatched=x["wrong_fields"], interpretation_seal=x["interpretation_seal"])
            for x in interpretations]
        metrics["dialogue"] = dialogue(jobs)
        extras["historical_transfer"] = historical_transfer(jobs)
        extras["review_facts"] = [
            dict(key=e["key"], attempt=e["attempt"], call=e["call"], ifc=e["ifc"], **{"item":item})
            for e in reviews for item in e["binding"].get("checks", [])]
        for name, group in groups.items():
            rows = [r for r in jobs if name in cohorts(r)]
            keys = {r["key"] for r in rows}
            judged = [r for r in interpretations if r["key"] in keys]
            if judged:
                group["intent"] = intent_check.group(judged)
            group["audit"] = {k:sum(r[k] for r in rows) for k in (
                "normal_gate_violation", "missing_review", "scene_supplied", "unsupported_grant_warnings",
                "missing_first_submission", "first_submission_failed_before_ifc", "question_missing",
                "question_returned", "question_unrequested", "published")}
            group["initial_warnings"] = dict(Counter(w for r in rows for w in r["scope_warnings"]))
            group["issues"] = dict(Counter(k for r in rows if r["false_normal"]
                                           for k,v in (r["selected_violated"] or {}).items() if v))
    return metrics, dict(jobs=jobs, attempts=attempts, review_chain=reviews, calls=calls,
                         pairs=pairs, incidents=incidents, **extras)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check-archive", action="store_true")
    args = parser.parse_args()
    target = LAB / ("viewer-test/tables" if args.check_archive else "summary")
    metrics, tables = collect(args.check_archive)
    for name, table in tables.items():
        once(target/(name+".json"), table)
        once(target/(name+".csv"), export(table))
    once(target/"metrics.json", metrics)
    for name, k in (("rates", "ratios"), ("costs", "costs")):
        once(target/(name+".csv"), export([dict(group=g, metric=key, **value)
            for g, x in metrics["groups"].items() for key,value in x[k].items()]))
    print(target, "rows", {k:len(v) for k,v in tables.items()})
    for key, group in metrics["groups"].items():
        if key.count("/") == 1:
            print(key, {k:v["n"] for k,v in group["ratios"].items()}, "/", group["tasks"])


if __name__ == "__main__":
    main()
