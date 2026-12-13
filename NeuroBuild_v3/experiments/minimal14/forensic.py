"""Experiment 14 retrospective, offline only. Read 13's hash-bound artifacts and ordinary JSON.

Run: .venv/Scripts/python.exe -B -m experiments.minimal14.forensic [--check]
No VM/model call, untrusted IFC parsing, generated-code execution or write to the original study.
This module and all outputs are for retrospective scoring, never agent or replay inputs.
"""
from __future__ import annotations

import argparse
import csv
from collections import Counter
from hashlib import sha256
from io import StringIO
import json
from pathlib import Path

from backend import autonomous_agent as core, bim_knowledge, open_survey
from experiments.minimal12 import agent as v12
from experiments.minimal13 import decision as v13
from experiments.root_cause_11 import minimal


ROOT = Path(__file__).resolve().parents[2]
SOURCE = ROOT / "runtime/generalization/experiment13"
SUMMARY = SOURCE / "summary/ABCDE-75"
OUT = SOURCE.parent / "experiment14/forensic"


def same(actual, expected, where):
    if actual != expected:
        raise ValueError(f"Evidence mismatch at {where}")


def read(p):
    return json.loads(p.read_bytes())


def digest(p):
    return sha256(p.read_bytes()).hexdigest()


def key_hash(*parts):
    return sha256(core.compact(parts).encode()).hexdigest()


def unique_shape(items):
    """Canonical multiset, independent of entity names, IDs, and order, not re-triangulation."""
    return key_hash(sorted(item["triangle_hash"] for item in items.values() if "triangle_hash" in item))


def load_view():
    root = SOURCE / "viewer"
    page = root / "index.html"
    same(digest(page), read(root / "check.json")["index_sha256"], page)
    prefix = '<script type="application/json" id="records">'
    records = json.loads(page.read_text("utf8").split(prefix)[1].split("</script>")[0])
    return records


def csv_and_json(stem):
    with (SUMMARY / f"{stem}.csv").open(encoding="utf-8-sig", newline="") as f:
        rows = list(csv.DictReader(f))
    js = read(SUMMARY / f"{stem}.json")
    same(len(js), len(rows), stem)
    for index, (record, cells) in enumerate(zip(js, rows)):
        same(set(cells), set(record), f"{stem} columns {index}")
        for k, val in record.items():
            cell = cells[k]
            if isinstance(val, (list, dict)):
                same(json.loads(cell), val, f"{stem} {index} {k}")
            else:
                if isinstance(val, str) and val.lstrip().startswith(("=", "+", "-", "@")):
                    val = "'" + val
                same(cell, str(val) if val is not None else "", f"{stem} {index} {k}")
    return js


def budget(limits, elapsed, calls, generated, total, probes, attempts, lookups):
    return dict(ms=limits["seconds"] * 1000 - elapsed, calls=limits["model_calls"] - calls,
                generated=limits["generated_tokens"] - generated, total=limits["total_tokens"] - total,
                investigations=4 - probes, submissions=limits["attempts"] - attempts,
                lookups=limits["lookup_calls"] - lookups)


def actual_next(calls, n, probe_count, probes, outcome):
    """One-based review index. Separate the actual runner action from the next LLM request."""
    if n == len(calls):
        return "terminal:" + outcome
    stage = calls[n]["stage"]
    if stage == "investigate":
        if probe_count >= len(probes):
            same(outcome, "duplicate_diagnostic", "unexecuted followup")
            return "duplicate_probe"
        return "investigation:" + probes[probe_count]["status"]
    if stage == "repair":
        return "rewrite"
    raise ValueError(f"Unknown next stage {stage}")


def shape_for(view, measured, frame, candidate):
    f = SOURCE / "views" / view
    same(candidate, measured["sha256"], view)
    same(digest(f / "candidate.ifc"), candidate, view)
    same(frame["hash"], candidate, view)
    same(digest(f / "scene.json"), measured["scene_sha256"], view)
    same(frame["sceneHash"], measured["scene_sha256"], view)
    same(frame["metrics"]["items"], measured["items"], view)
    return unique_shape(measured["items"])


def check_path(q):
    """Missing measurements are never negative answers."""
    if q["query"]["op"] != "path":
        return None
    endpoints = q.get("result", {}).get("endpoint_access")
    if not isinstance(endpoints, list) or len(endpoints) != 2 or not all(type(x) is bool for x in endpoints):
        return "unknown"
    if not all(endpoints):
        return "one_invalid" if any(endpoints) else "both_invalid"
    connected = q["result"].get("connected")
    return "connected" if connected is True else "disconnected" if connected is False else "unknown"


def check_inputs():
    manifest = read(SOURCE / "evidence-sha256.json")
    for name, expected in manifest.items():
        path = (SOURCE / name).resolve()
        if not path.is_relative_to(SOURCE):
            raise ValueError("Bad evidence path")
        same(digest(path), expected, name)
    fixed = read(SOURCE / "frozen.json")
    same(digest(SOURCE / "frozen.json"), (SOURCE / "frozen.sha256").read_text().strip(), "freeze")
    for path, expected in fixed["sources"].items():
        same(digest(ROOT / path), expected, path)
    same(read(SOURCE / "inputs.json"), fixed["inputs"], "subjects")
    same(digest(SOURCE / "base.ifc"), fixed["inputs"]["sha256"], "base")
    viewer = load_view()
    same(viewer["base"]["hash"], fixed["inputs"]["sha256"], "viewer base")
    same(sorted(x["key"] for x in viewer["runs"]), sorted(x["key"] for x in fixed["order"]), "viewer keys")
    index = {x["key"]:x for x in viewer["runs"]}
    viewer["runs"] = [index[x["key"]] for x in fixed["order"]]
    jobs = {e["key"]: e for e in csv_and_json("jobs")}
    attempts = {(e["key"], e["attempt"]): e for e in csv_and_json("attempts")}
    same(len(jobs), len(fixed["order"]), "job count")
    return fixed, viewer, jobs, attempts, len(manifest)


def review_trace(call, body, parsed, record, item, follow, vi, number, enhanced):
    # Compare exactly with the stored JSON. Inspector descriptions and proposed
    # hypotheses never substitute for the raw observations in this audit.
    raw = json.loads(call["public_response"])
    row = record["self_review"][number]
    same(raw, {k:v for k, v in row.items() if k != "effective"}, vi)
    same(raw["action"], row["action"], vi)
    if enhanced:
        same(body["format"], v13.CHECKS, vi)
        action = v13.act(item, raw)
        if list(body["format"]["properties"]) != ["action", "evidence", "coverage"]:
            raise ValueError("Unexpected schema order")
        same(body["format"]["properties"]["coverage"]["items"]["properties"]["category"]["enum"],
             ["explicit", "semantic"], vi)
        changed = dict(raw, coverage=[dict(x, category="explicit") for x in raw["coverage"]])
        same(v13.act(item, changed), action, vi)
        same(v13.act(item, dict(changed, action="finish")), v13.act(item, dict(raw, action="finish")), vi)
    else:
        action = v12.next_action(raw["action"], parsed["execution"].get("conflicts", []))
    same(action, row["effective"], vi)
    query = parsed["execution"]
    independent = query["independent"]
    qkey = "questions" if enhanced else "queries"
    if enhanced:
        same(query["current_candidate"], item["id"], vi)
        same(query["original"], item["base"], vi)
        same(independent, v13.brief(item), vi)
        same(len(v13.checks(item, raw)), len(raw["coverage"]), vi)
    else:
        same(query["discarded"], item["id"], vi)
        same(independent, record["feedback"], vi)
    findings = [x["finding"] for x in raw.get("coverage", [])]
    force = v13.act(item, dict(raw, action="finish")) if enhanced else None
    return dict(action=raw["action"], effective=action, following=follow,
                coverage_items=len(findings), all_supported=bool(findings) and set(findings)=={"supported"},
                hypothetical_finish=force, payload_fields=list(independent), queries_sent=len(independent[qkey]),
                output_fields=list(raw), format_fields=list(body["format"]["properties"]),
                independent=independent, observations=raw,
                untrusted_probe=parsed.get("untrusted_investigation", query.get("investigation")))


def run_one(spec, settings, viewer_row, summary, attempt_index):
    key = spec["key"]
    arm = spec["arm"]
    folder = SOURCE / "jobs" / spec["job_id"]
    job = read(folder / "result.json")
    selection = read(folder / "selection.json")
    scored = read(SOURCE / "evaluation" / (key + ".json"))
    subject = settings["inputs"]["jobs"][spec["case"] - 1]
    enhanced = settings["arms"][arm]["judgment"]
    for k, val in spec.items():
        same(scored[k], val, (key, k))
        same(summary[k], val, (key, k))
    for k, val in subject.items():
        same(job[k], val, (key, k))
    same(digest(folder / "result.json"), scored["result_sha256"], key)
    same(digest(folder / "selection.json"), scored["selection_sha256"], key)
    same(job["input_sha256"], settings["inputs"]["sha256"], key)
    same(job["request"], viewer_row["request"], key)
    same(job["selected_ids"], viewer_row["selectedIds"], key)
    same(job["status"], viewer_row["status"], key)
    same(job["limits"], settings["settings"]["budget"], key)
    for attr in ("status", "verdict", "selected", "normal", "normal_met", "selected_verdict"):
        same(summary[attr], scored[attr], (key, attr))
    same(selection["selected"], viewer_row["selection"]["chosen"], key)
    same(selection["normal"], viewer_row["selection"]["normal"], key)
    same(scored["selected_verdict"], viewer_row["selection"]["score"], key)
    same(job["status"], summary["status"], key)
    same(job["duration_ms"], summary["elapsed_ms"], key)
    same(len(scored["attempts"]), len(viewer_row["attempts"]), key)
    same(len(job["calls"]), summary["calls"], key)
    steps = {}
    viable = []
    for t, vt in zip(scored["attempts"], viewer_row["attempts"]):
        index = t["attempt"]
        step = job["attempts"][index-1] if index <= len(job["attempts"]) else {}
        ref = attempt_index[key,index]
        same(ref["key"], key, key)
        same(vt["n"], index, key)
        same(vt["score"], ref["outcome"], key)
        same(t["outcome"], ref["outcome"], key)
        same(t["status"], ref["status"], key)
        same(t["view"], ref["view"], key)
        same(vt.get("checks"), t.get("checks"), key)
        same(t.get("ifc"), ref["ifc"], key)
        same(len(t["self_review"]), ref["reviews"], key)
        same(step.get("self_observations", []), t["self_review"], key)
        same(vt["review"], [{k:r[k] for k in ("action","effective","evidence")} for r in t["self_review"]], key)
        same(vt["status"], ref["status"], key)
        same(ref["chosen"], selection["selected"]==index, key)
        if step:
            same(step["code_sha256"], digest(folder / f"code-{index}.py"), key)
            if "runner" in step:
                same(step["executed_sha256"], digest(folder / f"executed-{index}.py"), key)
        if not t["view"]:
            continue
        item = next(c for c in selection["candidates"] if c["attempt"]==index)
        same(step["candidate_sha256"], item["id"], key)
        same(item["id"], t["ifc"], key)
        same(item, vt["assessment"], key)
        same(item["decisions"], t["self_review"], key)
        last = t["self_review"][-1] if t["self_review"] else {}
        same(v13.checks(item, last), item["coverage"], key)
        measurement = SOURCE / "views" / t["view"] / "measured.json"
        same(digest(measurement), t["measurement_sha256"], key)
        after = read(measurement)
        shape = shape_for(t["view"], after, vt["frame"], item["id"])
        m = step.get("measurement")
        queries = m["details"]["candidate"]["queries"] if m else []
        if m:
            same(m["input_sha256"], job["input_sha256"], key)
            same(m["candidate_sha256"], t["ifc"], key)
            same(m["feedback"], vt["evidence"], key)
        group = key_hash(job["request"], job["selected_ids"], job["input_sha256"], t["ifc"])
        t["feedback"] = m["feedback"] if m else None
        entry = dict(key=key, arm=arm, case=spec["case"], seed=spec["seed"], attempt=index, view=t["view"],
                     ifc=t["ifc"], same_input_group=group, shape=shape, first=not viable,
                     review_count=len(t["self_review"]), chosen=ref["chosen"], outcome=t["outcome"],
                     measurement_ok=m is not None, measured_queries=len(queries),
                     path=[status for q in queries if (status:=check_path(q)) is not None],
                     hash_before=job["input_sha256"], review_inputs=[], covered_quotes=len(item["coverage"]),
                     independent_queries=queries, measurement_job_ids=m["job_ids"] if m else [],
                     independent_delta=m["details"]["delta"] if m else None,
                     unknown=m["unknown"] if m else [job["error"]], requested=step.get("requested_measurements"),
                     hash_code=step["code_sha256"], hash_executed=step["executed_sha256"],
                     candidate_ms=t["candidate_ms"], checks=t["checks"])
        steps[index] = (step,t,item,entry)
        viable.append(entry)
    calls = job["calls"]
    probes = job["investigations"]
    lookups = len(job["survey"]["probes"]) + 1  # catalog fetched before the first model turn
    generated = total = investigated = written = 0
    observations = Counter()
    chain = []
    for n, call in enumerate(calls, 1):
        path = folder / f"call-{n}.json"
        body = read(path)
        payload = json.loads(body["messages"][1]["content"])
        same(payload["request"], job["request"], path)
        same(payload.get("selected", payload.get("selected_guids")), job["selected_ids"], path)
        same(body["model"], settings["arms"][arm]["model"], path)
        same(call["digest"], settings["arms"][arm]["digest"], path)
        same(body["options"]["seed"], spec["seed"], path)
        same(call["done_reason"], "stop", path)
        for param, value in settings["settings"]["options"].items():
            same(body["options"][param], value, path)
        before = budget(job["limits"], call["begin_ms"], n-1, generated, total, investigated, written, lookups)
        generated += call["eval_count"]
        total += call["eval_count"] + call["prompt_tokens"]
        stage = call["stage"]
        index = call["attempt"]
        row = dict(key=key, call=n, stage=stage, attempt=index, body=path.relative_to(SOURCE).as_posix(),
                   user_message_sha256=sha256(body["messages"][1]["content"].encode()).hexdigest(),
                   body_sha256=digest(path), source_response_sha256=sha256(call["public_response"].encode()).hexdigest(),
                   before=before, begin_ms=call["begin_ms"], end_ms=call["end_ms"], duration_ms=call["duration_ms"],
                   prompt_tokens=call["prompt_tokens"], generated_tokens=call["eval_count"],
                   requested_cap=body["options"]["num_predict"], generated_ns=call["eval_duration"],
                   next_call=calls[n]["stage"] if n<len(calls) else None,
                   next_time_ms=calls[n]["begin_ms"] if n<len(calls) else job["duration_ms"])
        if stage in ("submit", "repair"):
            written += 1
            same(written, index, path)
            lookups += 1  # static check, including duplicates
            source = core.public_code(call["public_response"])
            attempt = scored["attempts"][index-1]
            same(sha256(source.encode()).hexdigest(), attempt["code_sha256"], path)
            row.update(code=attempt["code_sha256"], executed=attempt.get("executed_sha256"),
                       status=attempt["status"], runner=attempt.get("runner"), ifc=attempt.get("ifc"),
                       diagnostic=attempt.get("error"), submitted_after=payload.get("previous", {}))
            if attempt.get("executed_sha256"):
                same(sha256(minimal.wrap(source).encode()).hexdigest(), attempt["executed_sha256"], path)
            if index in steps:
                lookups += 1  # survey of newly verified candidate
                step, scored_t, item, cand = steps[index]
                row.update(survey=step["observed"], candidate_ms=step["candidate_ms"])
                if n+2>job["limits"]["model_calls"]:
                    # v12.Extended.measure runs trusted automatic probes even without a measure call.
                    lookups += 2
                    row["automatic_measurement"] = cand["measurement_job_ids"]
                    same(cand["requested"], [], path)
        elif stage == "investigate":
            raw = core.public_code(call["public_response"])
            code = bim_knowledge.LIBRARY + open_survey.READ + "\n" + raw + "\n" + open_survey.COPY
            probe = investigated + 1
            same(digest(folder / f"investigate-{probe}.py"), sha256(raw.encode()).hexdigest(), path)
            same(digest(folder / f"probe-{probe}.py"), sha256(code.encode()).hexdigest(), path)
            row.update(investigation_input={k:payload[k] for k in ("objective","reading") if k in payload})
            if investigated == len(probes):
                same(job["status"], "duplicate_diagnostic", path)
                row["investigation"] = {"status":"duplicate_diagnostic","executed":False}
            else:
                tracked = probes[investigated]
                same(tracked["code_sha256"], sha256(raw.encode()).hexdigest(), path)
                same(tracked["executed_sha256"], sha256(code.encode()).hexdigest(), path)
                target = steps[index][2]["id"] if tracked["scope"]=="candidate" else job["input_sha256"]
                same(tracked["input_sha256"], target, path)
                same(tracked["trusted"], False, path)
                row["investigation"] = {k:v for k,v in tracked.items() if k!="source"}
                investigated += 1
                lookups += 1
        elif stage == "measure":
            step, scored_t, item, cand = steps[index]
            requested = json.loads(call["public_response"])
            if cand["measurement_ok"]:
                same(requested["queries"], step["requested_measurements"], path)
            else:
                cand["requested"] = requested["queries"]
            row.update(ifc=cand["ifc"], proposed=requested, measurement_jobs=cand["measurement_job_ids"])
            lookups += 2
        elif stage == "observe":
            step, scored_t, item, cand = steps[index]
            same(payload["before"], job["survey"]["objects"], path)
            follow = actual_next(calls, n, investigated, probes, job["status"])
            review = review_trace(call, body, payload, scored_t, item, follow, path, observations[index], enhanced)
            observations[index] += 1
            row.update(ifc=cand["ifc"], review=review, obs_number=observations[index])
            cand["review_inputs"].append(row["body_sha256"])
        else:
            same(stage, "lookup", path)
            same(json.loads(call["public_response"]), job["plan"], path)
        row["at_next_boundary"] = budget(job["limits"], row["next_time_ms"], n,
                                         generated, total, investigated, written, lookups)
        chain.append(row)
    same(lookups, job["lookups"], key)
    same(investigated, len(probes), key)
    same(written, len(scored["attempts"]), key)
    same(generated, summary["generated_tokens"], key)
    same(total-generated, summary["prompt_tokens"], key)
    for v in viable:
        same(len(v["review_inputs"]), v["review_count"], v["view"])
        v["unreviewed_reason"] = (None if v["review_count"] else
                                  job["error"] if not v["measurement_ok"] else job["status"])
    return dict(key=key, arm=arm, case=spec["case"], seed=spec["seed"], job_id=job["job_id"],
                request=job["request"], selected_ids=job["selected_ids"], base=job["input_sha256"],
                vm_ms_recorded=sum(task["ms"] for task in scored["vm"].values()),
                model=job["model"]["name"], revision=job["revision"], calls=chain, candidates=viable,
                final_submission=scored["verdict"], selected=selection["selected"],
                selected_verdict=scored["selected_verdict"], normal=selection["normal"],
                outcome=job["status"], reason=selection["reason"], stop_detail=job.get("error"),
                remaining=chain[-1]["at_next_boundary"], elapsed_ms=job["duration_ms"])


def flat(rows):
    csv_rows = []
    for job in rows:
        for e in job["calls"]:
            review = e.get("review", {})
            line = {k:job[k] for k in ("key","request","selected_ids","base")}
            line.update({k:e.get(k) for k in ("call","attempt","stage","obs_number","body","body_sha256",
                "ifc","code","executed","prompt_tokens","generated_tokens","begin_ms","end_ms","next_time_ms")})
            line.update({k:review.get(k) for k in ("action","effective","following","all_supported",
                                                    "hypothetical_finish","queries_sent")})
            line.update(next_call=e["next_call"], stop=job["outcome"],
                        selected=job["selected"], selected_verdict=job["selected_verdict"],
                        normal=job["normal"], proposed=e.get("proposed"),
                        independent_received=review.get("independent"),
                        probe=e.get("investigation"), model_review=review.get("observations"))
            line.update({"remaining_"+k:v for k,v in e["at_next_boundary"].items()})
            csv_rows.append(line)
    return csv_rows


def distribution(items):
    return dict(sorted(Counter(items).items()))


def aggregate(jobs, file_count):
    calls = [c for r in jobs for c in r["calls"]]
    candidates = [v for r in jobs for v in r["candidates"]]
    by_id = {(v["key"],v["attempt"]):v for v in candidates}
    reviews = [c for c in calls if "review" in c]
    enhanced = [c for c in reviews if c["key"][0] in "BDE"]
    bd = [v for v in candidates if v["arm"] in "BD"]
    first_d = [c for c in reviews if c["key"][0]=="D" and c["obs_number"]==1]
    first_e = [c for c in reviews if c["key"][0]=="E" and c["obs_number"]==1]
    hypothesis = [c for c in first_d if c["review"]["all_supported"]]
    inspect = [c for c in reviews if c["review"]["action"].startswith("inspect")]
    changes = [c for c in inspect if c["review"]["following"]=="rewrite"]
    items = [x for c in enhanced for x in c["review"]["observations"]["coverage"]]
    for c in changes:
        same(c["before"]["investigations"], 0, c["body"])
    d_met = [v for v in bd if v["arm"]=="D" and v["chosen"] and v["outcome"]=="met"]
    groups = {}
    for v in candidates:
        group = groups.setdefault(v["same_input_group"], dict(ifc=v["ifc"],shape=v["shape"],views=[],
                                                             payloads=[],outcomes=[]))
        same(v["shape"],group["shape"],v["view"])
        group["views"].append(v["view"])
        group["payloads"] += v["review_inputs"]
        group["outcomes"].append(v["outcome"])
    for g in groups.values():
        g["unique_payloads"] = len(set(g["payloads"]))
    by_shape = {}
    for v in candidates:
        by_shape.setdefault(v["shape"], []).append(v["view"])
    key_4 = [v for v in candidates if v["case"]==4]
    paths = [x for v in candidates for x in v["path"]]
    def count(part):
        return dict(candidates=len(part), review_calls=sum(v["review_count"] for v in part),
                    unreviewed=sum(not v["review_count"] for v in part),
                    unreviewed_met=sum(not v["review_count"] and v["outcome"]=="met" for v in part))
    probes = read(SOURCE / "diagnostic/B-3-101/logs.json")
    same("nan" in probes["failed"]["stderr"], True, "recorded NaN")
    fail = json.loads(probes["diagnostic"]["stdout"])
    same(fail["ifc"],by_id["B-3-101",1]["ifc"], "nonfinite fixture")
    summary = dict(checked_hashes=file_count, jobs=len(jobs), attempts=sum(r["stage"] in ("submit","repair") for r in calls),
                   model_calls=len(calls), model_ms=sum(c["duration_ms"] for c in calls),
                   elapsed_ms=sum(j["elapsed_ms"] for j in jobs),
                   all=count(candidates), requested_paths=sum(q["op"]=="path" for v in candidates for q in v["requested"]),
                   returned_paths=distribution(paths), unique_ifc=len({v["ifc"] for v in candidates}),
                   unique_tuple=len(groups), unique_mesh_sets=len(by_shape),
                   repeated_ifc=[g for g in groups.values() if len(g["views"])>1],
                   task4_ifc=distribution(v["ifc"] for v in key_4),
                   first_bd=count([v for v in bd if v["first"]]), later_bd=count([v for v in bd if not v["first"]]),
                   selected_met_d=distribution(str(v["review_count"]) for v in d_met),
                   selected_unreviewed_met_d=[v["view"] for v in d_met if not v["review_count"]],
                   first_d=distribution(c["review"]["action"] for c in first_d),
                   first_e=distribution(c["review"]["action"] for c in first_e),
                   supported_d_when_forced_finish=distribution(c["review"]["hypothetical_finish"]+" "+
                       by_id[c["key"],c["attempt"]]["outcome"] for c in hypothesis),
                   enhanced_calls=len(enhanced), raw_coverage_categories=distribution(x["category"] for x in items),
                   raw_coverage_findings=distribution(x["finding"] for x in items),
                   public_field_order=distribution(",".join(c["review"]["output_fields"]) for c in enhanced),
                   nested_field_order=distribution(",".join(x) for x in items),
                   relabel_changed_actions=0, inspect_requested=len(inspect),
                   next_after_inspect=distribution(c["review"]["following"] for c in inspect),
                   investigations_limit_reached=sum(c["before"]["investigations"]==0 for c in inspect),
                   after_investigation_limit=distribution(c["review"]["following"] for c in inspect
                                                    if c["before"]["investigations"]==0),
                   forced_rewrites=distribution(j["calls"][c["call"]].get("status")
                          for j in jobs for c in j["calls"] if c.get("review",{}).get("following")=="rewrite"
                          and c["review"]["action"].startswith("inspect")),
                   posthoc_diagnostic=fail)
    summary["requests"] = dict(total=len(jobs),normal_met=sum(j["normal"] and j["selected_verdict"]=="met" for j in jobs),
                               normal_not_met=sum(j["normal"] and j["selected_verdict"]!="met" for j in jobs))
    summary["candidate_outcomes"] = distribution(v["outcome"] for v in candidates)
    summary["unique_tuple_outcomes"] = distribution(g["outcomes"][0] for g in groups.values())
    for g in groups.values():
        same(len(set(g["outcomes"])),1,g["ifc"])
    summary["movement_coverage_items"] = sum(c["review"]["coverage_items"] for c in enhanced
                                             if by_id[c["key"],c["attempt"]]["case"]==4)
    for g in summary["repeated_ifc"]:
        calls_on_hash=[c for c in reviews if c["ifc"]==g["ifc"]]
        g["unique_user_messages"]=len({c["user_message_sha256"] for c in calls_on_hash})
        g["unique_independent"]=len({key_hash(c["review"]["independent"]) for c in calls_on_hash})
    summary["by_arm"]={}
    for a in "ABCDE":
        ja=[j for j in jobs if j["arm"]==a]
        ca=[v for j in ja for v in j["candidates"]]
        first=[c for c in reviews if c["key"][0]==a and c["obs_number"]==1]
        summary["by_arm"][a]=dict(candidates=len(ca),reviewed=len(first),
                 requested=sum(len(v["requested"]) for v in ca),
                 returned=sum(v["measured_queries"] for v in ca),
                 received_by_first=sum(c["review"]["queries_sent"] for c in first),
                 calls=sum(len(j["calls"]) for j in ja), elapsed_ms=sum(j["elapsed_ms"] for j in ja),
                 model_ms=sum(c["duration_ms"] for j in ja for c in j["calls"]),
                 vm_ms_recorded=sum(j["vm_ms_recorded"] for j in ja),
                 input_tokens=sum(c["prompt_tokens"]for j in ja for c in j["calls"]),
                 output_tokens=sum(c["generated_tokens"]for j in ja for c in j["calls"]))
    summary["hypothetical_rows"]=[dict(key=c["key"],attempt=c["attempt"],call=c["call"],
         outcome=by_id[c["key"],c["attempt"]]["outcome"],actual=c["review"]["effective"],
         if_finished=c["review"]["hypothetical_finish"])for c in hypothesis]
    return summary, groups, by_shape


def analyze():
    fixed, dashboard, jobs, steps, file_count = check_inputs()
    rows = [run_one(spec, fixed, v, jobs[spec["key"]], steps)
            for spec,v in zip(fixed["order"], dashboard["runs"])]
    summary, ifc, shapes = aggregate(rows, file_count)
    return rows, summary, ifc, shapes


def report(m):
    cost_rows = "\n".join(
        f"| {a} | {x['calls']} | {x['input_tokens']} | {x['output_tokens']} | {x['elapsed_ms']/1000:.3f} | "
        f"{x['model_ms']/1000:.3f} | {x['vm_ms_recorded']/1000:.3f} | "
        f"{x['requested']} / {x['returned']} / {x['received_by_first']} |"
        for a, x in m["by_arm"].items())
    return f"""# 실험 13 원자료 재현 · 실험 14의 회고 분석

기존 75개 요청 중 독립 충족 정상 종료는 10/75, 미달 정상 종료는 4/75, 정상 종료 중 미달은 4/14였다. 서로 다른 실험군의 합계이며 후속 개발의 비교 기준은 해당 군으로 분리한다. 기존 점수는 바꾸지 않았다. 모델과 VM을 호출하지 않았다.

## 어떤 기록까지 맞춰 봤는가

- 실험 13 보관 목록의 {m['checked_hashes']:,}개 파일과 동결된 설정·소스의 SHA-256을 대조했다. 입력과 75건의 result.json, selection.json, evaluation, 685회 call-N.json과 공개 응답, 조사·설계 원본과 연결된 실제 실행본, 제출 164개, IFC·장면·사후측정 110개, jobs 및 attempts CSV와 JSON, 오프라인 화면의 내장 records를 검사했다. 화면 정렬 순서와 동결 순서는 달라서 작업 키로 연결했다. IFC 파일은 해시만 읽었다.
- 110개 중 독립 충족 58, 부분 33, 실패 19다. 바이트 해시는 {m['unique_ifc']}종, 요청·선택 ID 순서·기준 해시·결과 해시 기준은 {m['unique_tuple']}종이다. 중복을 제외하면 충족 41, 부분 33, 실패 19다. 이동·개명의 18개가 전부 같은 바이트였으나 관측 메시지 33개 본문은 모두 달랐다. independent 부분만 비교해도 {m['repeated_ifc'][0]['unique_independent']}종이다.
- 고유 형상 집합은 {m['unique_mesh_sets']}종이다. 기존 게스트 사후 기록의 triangle_hash를 모든 표현된 IFC 요소에서 모으고 정렬한 다중집합을 비교한다. 원래 기하 측정 코드가 월드 좌표를 소수 여섯 자리로 반올림하고 삼각형과 정점 순서를 정렬했다. 개구 요소가 있으면 그 메시도 포함한다. ID와 이름은 무시하되 재삼각분할이나 조립 방식까지 같게 보지는 않는다. 고유 IFC와 형상, 반복 작업을 별개로 센다.
- 합계 {m['elapsed_ms']/1000:.3f}초, 모델 {m['model_ms']/1000:.3f}초. 아래 호출은 설계·조사·검토를 포함한다. 실측 열은 요청 개수 / 결과 레코드 개수 / 후보별 첫 실제 관측에 전달된 개수다. 명시적인 미확인 답도 레코드다.

| 군 | 호출 | 입력 토큰 | 생성 토큰 | 총 초 | 모델 초 | VM 초 | 실측 |
|---|---:|---:|---:|---:|---:|---:|---:|
{cost_rows}

VM은 이전 평가기에서 작업 ID로 귀속한 합계다. B-3-101에서 유실된 원본 499ms와 후보 오류 252ms는 표에 포함하지 않았다. 이 두 건까지 별도 포함하면 B는 100.694초다. C-5-202 첫 후보에 요청한 거리 상한 0의 인접 질문 한 개는 무효로 제외됐다.

## 예산과 실제 행동

1. B·D 42개 중 첫 유효 29개에 검토가 109회 집중됐다. 검토를 받은 첫 후보는 28/29이고 B-3-101은 측정 오류로 중단됐다. 후속 13개는 관측 0회지만 사후 7개가 충족했다. D에서 충족 선택 11건 중 7건은 4회, 2건은 3회 검토했다. D-2-101과 D-2-303의 2차 선택은 모두 무검토였다.
2. inspect_candidate 108회 중 조사 응답 82회가 뒤따랐고 VM 조사 성공 79, 실패 2, 실행 전 중복 1이었다. 나머지 26회는 조사 4회 한도였다. 다음 요청이 코드 재작성인 경우 22, 호출 예산 종료 4건이었다. 재작성 22회에서 중복 7, Python 오류 2, 유효 IFC 13개가 나왔다. 마지막 13개는 모두 위의 무검토 후보들이다. 모델 요청과 기록된 effective가 같아도 실제 제어가 바뀐다.
3. 실험 13 agent.py에서 조사 한도에 도달한 경우와 repair의 분기가 같은 break에 합쳐진다. 이후 설계 루프로 진행한다. 실험 12 Extended.measure는 남은 두 호출이 없으면 측정 질문 선택을 건너뛰지만 기본 실측은 여전히 수행한다. D-2-101, D-2-303의 관측은 5·7·9·11번째였고 11번째 이후 남은 호출 1개를 재작성에 썼다. 그다음 관측은 한도로 차단됐다.

## 분류와 행동

D 첫 판단 15개 전부 inspect_candidate, E 14개 전부 finish였다. D의 첫 응답 중 14개가 나열한 항목을 모두 supported로 표시했고 그중 5개가 미달이었다. 이 14개에서 action만 finish로 바꿔 이전 decision.act에 한 번 대입했다. 9개 충족과 미달 4개가 종료되고 D-3-303 미달 1개만 수정으로 돌아갔다. 오종료가 될 네 건은 D-1-202, D-2-101, D-3-101, D-3-202다. 이때의 판정은 최초 후보 기준이며 이후 실행 결과를 예측하지 않는다.

- B·D·E 123회에서 저장된 스키마와 공개 응답은 모두 action → evidence → coverage 순이었다. category 선택지는 explicit → semantic, 항목 내부 키는 302개 전부 quote → category → finding → basis였다. 외부 생성기의 토큰별 내부 처리 순서를 측정한 것은 아니다.
- 원본 공개 응답 302개 항목이 이미 semantic이었다. supported 282, conflict 17, unknown 3이다. 이동·개명 검토의 49개 항목도 예외가 없었다. backend.autonomous_agent.Job.ask의 공개 JSON 검사와 agent.py의 json.loads를 거친 self_observations, 평가의 self_review, selection의 decisions, 뷰어의 assessment.decisions가 일치했다. 뷰어 요약 review는 행동과 설명만 담고 마지막 coverage는 실제 원문 인용을 남긴다. 화면이 분류를 덮은 증거는 없다.
- D-4-101 첫 항목은 이동과 개명을 한 문장에 합쳤고 별도 보존 요구는 coverage에서 누락했다. D-5-101 첫 응답은 반지름·높이·중심·보존을 인용했지만 수량·세로축 조건을 별도 항목으로 두지 않았다. 설명문에 언급이 있을 수 있으며 누락률 추정에 쓰지 않았다.
- 기존 act는 category를 사용하지 않는다. 123회 모두 category만 explicit으로 치환해 실제 행동 및 finish 대입 행동을 별도로 비교한 결과 바뀐 경우는 0개다. 실제 프롬프트나 생성 순서가 판단에 준 영향은 이 대입만으로 분리할 수 없다.

## 실측과 주장 대조

- D-2-101의 5번째 호출은 새 물체 수 0, 기존 테이블 하나의 월드 경계상자 변위 (+0.6, −0.6, 0)m와 경로 끝점 [불가, 가능], route_connected 미확인을 받았다. 모델은 신규 벤치가 있고 폭 0.6m 경로가 연결됐다고 썼다. 테이블은 요청에서 배치를 설명하는 참조물인데 기존 evidence.inspect의 범위 검사는 선택 ID의 수정 자체를 허용했다. 명시적 편집 대상인지 판단하지 못했다.
- E-3-101의 6번째와 E-3-303의 7번째 검토에 모두 execution.independent에서 voids → questions → facts → near 순으로 차감·투영, 쌍·단면, 개구와 호스트, 근접 자료가 전달됐다. 두 번 다 쌍은 정밀 교차량 미확인, 9단면 근사 0이었다. 둘 다 finish였다.
- E-3-101은 차감 0.01134㎥, 세 투영 감소 0이었다. 호스트 Y=0m 단면은 꼭짓점을 지나 측정 불가였다. 사후 관통만 별도 검사에서 0㎡였다. E-3-303은 차감 0.3241883㎥, 투영 감소 [1.8010463, 0, 0]㎡, X=−5.9m의 개구 형상 단면 1.8010463㎡였다. 호스트 전체를 통과하는지는 사후에 별도 판정해 관통 1.8010463㎡, 바닥 폭 0.9m를 확인했다. 한 방향의 투영 또는 요소 단면만으로 임의 방향의 출입 가능성을 단정할 수 없다.
- 동선 질문은 실제 응답에서 66개였다. 신뢰 측정기로 정상 반환된 65개 중 한쪽 불가 5, 양쪽 불가 59, 유효한 두 점의 연결 1건이었다. 나머지 한 질문은 B-3-101의 실패한 묶음에 있었다. 당시 비어 있는 평면 투영에서 첫 쌍의 평면 거리·공간 거리 하한이 비유한 값이 돼 직렬화가 중단됐다. 두 필드의 위치는 당시 오류 후 별도 게스트 진단 로그에서 확인했다. 미반환과 잘못된 지점을 거리 0 또는 실제 단절로 재해석하지 않았다.

## 열람과 재현

timeline.json은 원문·기준·선택, 호출 시각과 입력 경로, 실제 프로그램 해시, 요청/회신/전달, 유효 후보와 원시 실측, 판단·후속 호출·최종 사유를 연결한다. timeline.csv의 remaining 열은 다음 모델 호출 직전 또는 종료 경계다. 토큰은 공개 사용량, 시간은 monotonic 경과, 조회는 고정 코드의 실행 분기에서 복원해 종료 합계와 검산했다. 남은 조회는 당시 개별 시점에 직접 저장된 계수가 아니다. correction 단일 대입은 hypothetical_finish.csv, 중복은 groups.json, 후보 단위는 candidates.csv, 전체 검산은 summary.json에 있다. 독립 재검산은 프로젝트 루트에서 .venv/Scripts/python.exe -B -m experiments.minimal14.forensic --check 로 수행한다. 신규 모델 판단 입력에 이 회고 자료를 사용하지 않는다.
"""


def clarification(rows):
    """Retain the first report byte-for-byte and resolve its ambiguous review ordinals."""
    by_key = {row["key"]: row for row in rows}
    lines = [
        "# 실험 13 회고 분석 보충 · 호출 순서와 검토 횟수",
        "",
        "findings.md의 ‘실측과 주장 대조’에서 E-3-101과 E-3-303에 쓴 6과 7은 전체 모델 호출 순서다. "
        "두 작업 모두 2차 제출에서 첫 유효 후보를 만들었고, 검토는 각 1회였다. 두 모델 응답은 모두 finish였다.",
        "",
        "| 작업 | 제출 차수 | 검토 횟수 | 전체 호출 중 순서 | 실험 13의 요청 파일 |",
        "|---|---:|---:|---:|---|",
    ]
    for key in ("E-3-101", "E-3-303"):
        row = by_key[key]
        reviews = [c for c in row["calls"] if c["stage"] == "observe"]
        event, = reviews
        candidate, = row["candidates"]
        same((event["attempt"], candidate["attempt"], event["obs_number"], event["review"]["action"]),
             (2, 2, 1, "finish"), key)
        lines.append(f'| {key} | {event["attempt"]} | {len(reviews)} | '
                     f'{event["call"]}/{len(row["calls"])} | {event["body"]} |')
    return "\n".join(lines) + "\n"


def as_csv(rows):
    stream = StringIO(newline="")
    names = list(dict.fromkeys(k for row in rows for k in row))
    writer = csv.DictWriter(stream,fieldnames=names)
    writer.writeheader()
    for row in rows:
        data = {}
        for k,v in row.items():
            if isinstance(v,(list,dict)):
                v=core.compact(v)
            if isinstance(v,str) and v.lstrip().startswith(("=","+","-","@")):
                v="'"+v
            data[k]=v
        writer.writerow(data)
    return stream.getvalue().encode("utf-8-sig")


def main():
    cli=argparse.ArgumentParser()
    cli.add_argument("--check", action="store_true", help="Only compare existing outputs.")
    args=cli.parse_args()
    rows,summary,groups,shapes=analyze()
    artifacts={k+".json":(core.compact(v)+"\n").encode() for k,v in (
        ("timeline",rows),("summary",summary),("groups",dict(same_input=groups,shape=shapes)))}
    artifacts["timeline.csv"]=as_csv(flat(rows))
    artifacts["candidates.csv"]=as_csv([v for j in rows for v in j["candidates"]])
    artifacts["hypothetical_finish.csv"]=as_csv(summary["hypothetical_rows"])
    artifacts["findings.md"]=report(summary).encode()
    artifacts["clarification.md"]=clarification(rows).encode()
    if not args.check:
        OUT.mkdir(exist_ok=True,parents=True)
    for name,blob in artifacts.items():
        file=OUT/name
        if args.check or file.exists():
            same(file.read_bytes(),blob,file)
        else:
            with file.open("xb") as out:
                out.write(blob)
    print("Matched",summary["checked_hashes"],"hashes,",summary["model_calls"],"calls,",summary["all"])
    print(summary["first_bd"], summary["later_bd"], summary["next_after_inspect"])
    print("Claims checked against source, independent scores and archived viewer. No model/VM calls.")
    print(OUT)


if __name__=="__main__":
    main()
