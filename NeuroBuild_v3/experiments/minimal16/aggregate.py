"""Rebuild all experiment 16 tables from sealed bytes and independently scored observations."""
from __future__ import annotations

from collections import Counter, defaultdict
import re

from experiments.minimal13.aggregate import stats
from experiments.minimal14 import aggregate as v14
from experiments.minimal15 import aggregate as v15
from experiments.minimal15.aggregate import export, ratio
from .evaluate import (LAB, audit, hash_file, once, previous, protocol, read, require, subject)

EXTRA_COSTS=("interpretation_calls","interpretation_ms","interpretation_tokens","reconcile_calls","reconcile_ms")
PAIRED=v15.PAIRED+EXTRA_COSTS+("follow_reviewed","follow_unreviewed","entry_stopped","blocked_in_advance",
                   "measurement_ms","adjudicator_ms","response_met_ms","question_unrequested")
STATES=("entry","warning","empty","open","unbound")
TERMINAL=("pre_design_stop","no_ifc","none_met","unverified_without_met","ever_lost",
          "selected_withheld","normal_met","normal_miss","normal_unverified")
CODES=("first_code","first_executed","first_submission_ifc","first_valid_ifc",
       "first_mesh","selected_ifc","selected_mesh")


def transfer_record(folder, item, attachment):
    """Check the saved transfer rubric against its sealed inputs, then adapt it to v14 analytics."""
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
    require([x["attempt"] for x in external["attempts"]]==list(range(1,len(designs)+1)),
            "transfer submission omitted")
    for n, _ in enumerate(designs, 1):
        t = log["attempts"][n-1] if n <= len(log["attempts"]) else {}
        row = dict(attempt=n, status=t.get("status", log["status"]), candidate_ms=t.get("candidate_ms"),
                   outcome="failed", view=None, checks=None, self_review=t.get("self_observations", []),
                   error=t.get("error", ""), code_sha256=t.get("code_sha256"),
                   executed_sha256=t.get("executed_sha256"), not_executed=not t)
        if t.get("runner"):
            row.update(runner=t["runner"]["status"], verification=t["runner"]["verification"]["status"])
        require(found[n]["candidate_sha256"]==t.get("candidate_sha256"),"candidate mismatch")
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
                require(m["program_sha256"] == transfer.digest(transfer.prior.guest_source(
                    original["roots"], transfer.edits(item["case"])).encode()), "observation source mismatch")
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


def observations(job, log, path, choice, attempts, reviews):
    """Keep the same diagnostic field names as experiment 15."""
    require(not log.get("scene"), "unexpected extra spatial map")
    job.update(scene_supplied=False, scene_in=[], first_submission=("none" if not attempts else
               attempts[0]["outcome"] if attempts[0]["view"] else "no_ifc"))
    job["stage_error"] = (log.get("error") or "")[-600:]
    job["missing_first_submission"] = not attempts
    job["first_submission_failed_before_ifc"] = bool(attempts and not attempts[0]["view"])
    job["question_only"] = False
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
            ids = set(linked.get("jobs", ()))|set(linked.get("probes", ()))
            require(linked["base"] == job["input_sha256"] and linked["candidate"] == e["ifc"]
                    and ids <= set(m.get("job_ids", ())), "foreign evidence")
        e["binding_results"] = dict(Counter(x.get("state", "unknown") for x in linked.get("checks", [])))
        e["candidate_source_sha256"] = job["input_sha256"]
    # These lexical matches are aids to inspecting the evidence, never a test of causality.
    for t in attempts:
        n = t["attempt"]
        code = path/f"code-{n}.py"
        source = code.read_text("utf8") if code.is_file() else ""
        t["design_call"] = job["design_calls"][n-1]
        t["map_in_design"] = False
        t["coordinate_words"] = sorted(set(re.findall(
            r"\b(?:world|relative|outline|bounds|local|transform|translation|rotation|clearance)\b",
            source.lower())))
        t["source"] = str(code.relative_to(LAB).as_posix()) if code.is_file() else None
        t["recorded_status"] = (log["attempts"][n-1]["status"]
                                if n <= len(log["attempts"]) else "no_attempt")


def terminal(job,trials):
    """Mutually exclusive final outcome, independent of prior blocking."""
    if job["normal"]:
        require(sum(job[k] for k in ("normal_met","false_normal","normal_unverified"))==1,
                "invalid terminal partition")
        if job["normal_met"]:return "normal_met"
        return "normal_miss" if job["false_normal"] else "normal_unverified"
    if not trials:return "pre_design_stop"
    if not job["ifcs"]:return "no_ifc"
    if job["selected_met"]:return "selected_withheld"
    if job["ever_met"]:return "ever_lost"
    if any(t["view"] and t["outcome"]=="unverified" for t in trials):
        return "unverified_without_met"
    return "none_met"


def extend(job,lines,events,log,choice,path,score):
    from .forensic import classify15
    from .intent import classify
    observations(job,log,path,choice,lines,events)
    reach=log["reachability"]
    require(reach["state"] in STATES and type(reach["blocked"]) is bool and
            isinstance(reach.get("reasons"),list),"missing design entry audit")
    initial={k:log.get(k) for k in ("intent","entry")}
    replay=(classify15 if job["arm"]=="B" else classify)(initial)
    require(all(reach[k]==replay[k] for k in ("blocked","state")),"prior classification changed")
    selected=choice.get("selected")
    introduced=log.get("intent") or {}
    first=next(iter(lines),{})
    final=terminal(job,lines)
    interpretation=[c for c in log["calls"] if c["stage"] in ("intent","lookup","reconcile")]
    recheck=[c for c in interpretation if c["stage"]=="reconcile"]
    # A transport failure may occur after the request body is saved, before telemetry exists.
    call_files=sorted(p.name for p in path.glob("call-*.json") if re.fullmatch(r"call-[0-9]+\.json",p.name))
    missing=sorted(set(call_files)-{f"call-{i}.json" for i in range(1,len(log["calls"])+1)})
    job.update(
        call_bodies=len(call_files),missing_responses=len(missing),calls_without_response=missing,
        interpretation_calls=len(interpretation),interpretation_ms=sum(c["duration_ms"] for c in interpretation),
        interpretation_tokens=sum((c.get("prompt_tokens") or 0)+c["eval_count"] for c in interpretation),
        reconcile_calls=len(recheck),reconcile_ms=sum(c["duration_ms"] for c in recheck),
        reachability=reach,entry_state=reach["state"],entry_stopped=reach["state"]=="entry",
        blocked_in_advance=reach["blocked"],blocked_but_delivered=reach["blocked"] and job["normal"],
        blocked_after_entry=reach["blocked"] and reach["state"]!="entry",
        initial=log.get("entry"),authorized=introduced.get("permissions"),new_objects=introduced.get("additions"),
        requirements=introduced.get("requirements"),intent_seal=introduced.get("seal"),
        selected_reason=choice.get("reason"),final_class=final,
        first_code=first.get("code_sha256"),first_executed=first.get("executed_sha256"),
        observed_ids=[a["ifc"] for a in lines if a["ifc"]],original_job=f'jobs/{job["job_id"]}/result.json',
        independent_file=("evaluation/" if job["subset"]=="main" else "transfer/evaluation/")+job["key"]+".json",
        request_hash=v14.signature(job["request"]),ifc_outcomes=[a["outcome"] for a in lines if a["ifc"]],
        mixed_candidates=job["ever_met"] and any(a["ifc"] and a["outcome"] in ("failed","partial") for a in lines))
    for line,trial in zip(lines,score["attempts"],strict=True):
        n=line["attempt"]
        rec=log["attempts"][n-1] if n<=len(log["attempts"]) else {}
        measurement=rec.get("measurement") or {}
        ext=trial.get("external")
        if ext:
            line["unmet"]=ext["unmet"]
        line.update(independent=trial.get("checks") or ext,untrusted_model_claims=rec.get("model_hypotheses"),
                    change_observation=rec.get("observed"),measurement=measurement,score_file=job["independent_file"],
                    measured_delta=(measurement.get("details") or {}).get("delta"),
                    design_failed_without_ifc=not bool(line["view"]),agent_error=rec.get("error"),
                    post_measurement=f'views/{line["view"]}/measured.json' if line["view"] else None)
    require(not job["normal"] or selected and lines[selected-1]["chosen_normal"],"normal selection missing")


def cohorts(r):
    a,c,subset=r["arm"],r["case"],r["subset"]
    prefix=f"{subset}/{a}"
    group=("1-3" if c<=3 else "4-5") if subset=="main" else f"pair-{(int(c[1:])+1)//2}"
    return [f"all/{a}",prefix,f"{prefix}/{group}",f"{prefix}/case-{c}" if subset=="main" else f"{prefix}/{c}"]


def paired_rows(rows):
    index={(r["arm"],r["case"],r["seed"]):r for r in rows}
    require(len(index)==len(rows),"duplicate comparison row")
    pairs=[]
    for r in rows:
        if r["arm"]!="V":continue
        c,s=r["case"],r["seed"]
        left=index["B",c,s]
        require(all(left[x]==r[x] for x in ("request","input_sha256","revision","selected_ids","subset")),
                "mismatched design subjects")
        result=dict(contrast=f'{r["subset"]}/BV',before=left["key"],after=r["key"],case=c,seed=s,
                    request=r["request"],input_sha256=r["input_sha256"],selected_ids=r["selected_ids"],
                    state_B=left["entry_state"],state_V=r["entry_state"],
                    terminal_B=left["final_class"],terminal_V=r["final_class"])
        for metric in PAIRED:
            result[metric]=r[metric]-left[metric] if None not in (left[metric],r[metric]) else None
        for metric in CODES:
            result[metric+"_equal"]=left[metric]==r[metric] if left[metric] and r[metric] else None
        pairs.append(result)
    require(len(pairs)*2==len(rows),"unmatched trials")
    return pairs


def matched(pairs):
    clusters=defaultdict(list)
    for p in pairs:
        name=p["contrast"]
        clusters["all/BV"].append(p)
        clusters[name].append(p)
        if name=="main/BV":
            clusters[name+("/1-3" if p["case"]<=3 else "/4-5")].append(p)
        else:
            clusters[name+"/pair-"+str((int(p["case"][1:])+1)//2)].append(p)
    out={}
    for k,part in sorted(clusters.items()):
        out[k]={}
        for metric in PAIRED:
            xs=[p[metric] for p in part if p[metric] is not None]
            out[k][metric]=dict(positive=sum(x>0 for x in xs),negative=sum(x<0 for x in xs),
                                tied=xs.count(0),missing=len(part)-len(xs),**stats(xs))
        for metric in (m+"_equal" for m in CODES):
            xs=[p[metric] for p in part]
            out[k][metric]=dict(same=xs.count(True),different=xs.count(False),missing=xs.count(None))
    return out


def distribution(rows,attempts):
    """Do not equate byte identity, equal triangle multisets, and the same requested change."""
    dims={"request":"request_hash","case":"case","input":"input_sha256","subject":"subject_sha256"}
    groups={name:dict(Counter(str(r[k]) for r in rows)) for name,k in dims.items()}
    for prefix,subset in (("candidate",[a for a in attempts if a["ifc"]]),
                          ("normal_met",[a for a in attempts if a["chosen_normal"] and a["outcome"]=="met"])):
        for field in ("ifc","mesh_hash"):
            groups[prefix+"_"+field]=dict(Counter(a[field] or "unknown" for a in subset))
    return groups


def detail(rows,attempts,reviews):
    group=v15.outcomes(rows,attempts,reviews)
    group["costs"].update({k:stats(r[k] for r in rows) for k in EXTRA_COSTS})
    group["distribution"]=distribution(rows,attempts)
    group["covered_by_delivery"]=dict(
        cases=dict(Counter(str(r["case"]) for r in rows if r["normal_met"])),
        requests=dict(Counter(r["request_hash"] for r in rows if r["normal_met"])),
        subjects=dict(Counter(r["subject_sha256"] for r in rows if r["normal_met"])))
    group["funnel"]={k:sum(r["final_class"]==k for r in rows) for k in TERMINAL}
    require(sum(group["funnel"].values())==len(rows),"double counting in final outcomes")
    group["states"]={}
    for state in STATES:
        subset=[r for r in rows if r["entry_state"]==state]
        group["states"][state]=dict(tasks=len(subset),**{k:sum(r[k] for r in subset) for k in (
            "blocked_in_advance","jobs_with_ifc","ever_met","selected_met","normal","normal_met","false_normal")})
    require(sum(g["tasks"] for g in group["states"].values())==len(rows),"pre-design counting error")
    group["audit"]={k:sum(r[k] for r in rows) for k in (
        "normal_gate_violation","missing_review","scene_supplied","unsupported_grant_warnings",
        "missing_first_submission","first_submission_failed_before_ifc","question_missing",
        "question_returned","question_unrequested","published","blocked_but_delivered")}
    group["issues"]=dict(Counter(k for r in rows if r["false_normal"] for k,v in
                                 (r["selected_violated"] or {}).items() if v))
    counts=group["totals"]
    for k in ("first_candidates","follow_candidates","first_reviewed","follow_reviewed","mixed_candidates",
              "first_good","follow_good","follow_unreviewed","entry_stopped","blocked_in_advance",
              "blocked_after_entry","call_bodies","missing_responses"):
        counts[k]=sum(r[k] for r in rows)
    for n,d in (("first_reviewed","first_candidates"),("follow_reviewed","follow_candidates"),
                ("follow_good","follow_candidates"),("followup_met","jobs"),
                ("entry_stopped","jobs"),("blocked_in_advance","jobs")):
        group["ratios"][n]=ratio(counts[n],counts[d])
    return group


def trace_rows(jobs,attempts,reviews):
    """One row per submission, or a row with empty candidate data if the job stopped earlier."""
    output=[]
    for j in jobs:
        rows=[a for a in attempts if a["key"]==j["key"]]
        for t in rows or [{}]:
            events=[e for e in reviews if e["key"]==j["key"] and e["attempt"]==t.get("attempt")]
            last=events[-1] if events else {}
            judgement=last.get("effective")
            score=t.get("outcome") if t.get("view") else None
            base={k:j[k] for k in ("key","job_id","arm","case","seed","request","input_sha256",
                "selected_ids","revision","initial","authorized","new_objects","requirements","reachability")}
            output.append(dict(**base,attempt=t.get("attempt"),candidate=t.get("ifc"),source=t.get("source"),
                change=t.get("measured_delta"),measurement=t.get("measurement_sha256"),
                reviews=[{k:e[k] for k in ("call","model_action","effective","actual","binding","reason")}
                         for e in events],reviewed=bool(events),last_effective=judgement,
                chosen=bool(t.get("chosen")),delivered=bool(t.get("chosen_normal")),
                independent_verdict=score,independent_details=t.get("independent"),
                final_class=j["final_class"],job_source=j["original_job"],score_source=j["independent_file"],
                met_not_delivered=score=="met" and not t.get("chosen_normal"),
                finish_on_miss=judgement=="finish" and score in ("partial","failed")))
    require(len(output)==len(attempts)+sum(j["missing_first_submission"] for j in jobs),"missing traces")
    return output


def collect():
    study=protocol()
    baseline=previous.bound_base(LAB)
    jobs,attempts,reviews,calls=[],[],[],[]
    for item in study["order"]:
        attachment=subject(LAB,item,study)
        path,log,choice=attachment
        if item["subset"]=="main":
            score=audit(LAB,study,item,baseline,attachment)
        else:
            score=transfer_record(LAB,item,attachment)
        job,lines,events,ledger=v15.enrich(score,log,path)
        extend(job,lines,events,log,choice,path,score)
        jobs.append(job)
        attempts.extend(lines)
        reviews.extend(events)
        calls.extend(ledger)
    pairs=paired_rows(jobs)
    require(len(jobs)==58 and len(pairs)==29,"incomplete paired study")
    groups={}
    for name in sorted({name for j in jobs for name in cohorts(j)}):
        rows=[r for r in jobs if name in cohorts(r)]
        keys={r["key"] for r in rows}
        groups[name]=detail(rows,[t for t in attempts if t["key"] in keys],[e for e in reviews if e["key"] in keys])
    metrics=dict(archive=False,complete=True,frozen_sha256=hash_file(LAB/"frozen.json"),
                 sealed_sha256=hash_file(LAB/"sealed.json"),groups=groups,paired=matched(pairs),
                 tasks=len(jobs),main_experiment=len(jobs))
    incidents=[r for r in jobs if any(r[k] for k in
               ("false_normal","normal_unverified","normal_gate_violation","blocked_but_delivered","published"))]
    facts=[dict(key=e["key"],attempt=e["attempt"],call=e["call"],ifc=e["ifc"],item=item)
           for e in reviews for item in e["binding"].get("checks",[])]
    return metrics,dict(jobs=jobs,attempts=attempts,review_chain=reviews,calls=calls,
                        pairs=pairs,incidents=incidents,review_facts=facts,
                        trace=trace_rows(jobs,attempts,reviews))


def main():
    target=LAB/"summary"
    metrics,tables=collect()
    for name,table in tables.items():
        once(target/(name+".json"),table)
        once(target/(name+".csv"),export(table))
    once(target/"metrics.json",metrics)
    groups=metrics["groups"]
    for name,k in (("rates","ratios"),("costs","costs")):
        once(target/(name+".csv"),export([dict(group=g,metric=key,**value)
             for g,x in groups.items() for key,value in x[k].items()]))
    once(target/"pre_design.csv",export([dict(group=g,state=state,**value)
             for g,x in groups.items() for state,value in x["states"].items()]))
    once(target/"funnel.csv",export([dict(group=g,**x["funnel"]) for g,x in groups.items()]))
    print(target,"rows",{k:len(v) for k,v in tables.items()})
    for arm in ("all/B","all/V"):
        print(arm,groups[arm]["states"],groups[arm]["funnel"])


if __name__=="__main__":
    main()
