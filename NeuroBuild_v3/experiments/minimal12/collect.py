"""Standalone roll-up of every attempt from the locked development batch."""
from pathlib import Path
import json
import statistics
import sys

from study import LAB, SNAP, OLD, vm, read, confirm, once, digest
from rubric import measure_checks
from backend.autonomous_agent import public_code, Stopped

def aggregate(arm,fixed):
    run=read(LAB/arm/"run.json")
    assert run["end"] and run["frozen"]==digest((LAB/"frozen.json").read_bytes())
    spec=read(LAB/"inputs.json")
    base=read(LAB/"views/base/measured.json")
    expected=fixed["arms"][arm]
    assert len(run["cases"])==len(spec["jobs"]) and base["sha256"]==spec["sha256"]
    results=[]
    for i,job in enumerate(spec["jobs"],1):
        uid=run["cases"][str(i)]
        folder=LAB/arm/"jobs"/uid
        log=read(folder/"result.json")
        assert log["input_sha256"]==spec["sha256"] and log["revision"]==spec["revision"]
        assert log["selected_ids"]==job["selected_ids"] and job["request"]==log["request"]
        ident=log["model"]
        assert ident["name"]==expected["model"] and ident["digest"]==expected["digest"]
        ids={}
        def add(purpose,jobid):
            r=vm.get_job(jobid)
            assert r["job_id"]==jobid and jobid not in ids
            ids[jobid]=dict(kind=purpose,ms=r["duration_ms"],status=r["status"],limits=r["resource_violation"])
        for k in log.get("survey",{}).get("probes",[]):add("survey",k)
        if "catalog" in log:add("catalog",log["catalog"]["job_id"])
        for p in log.get("static",[]):add("diagnostic",p["job_id"])
        for p in log.get("investigations",[]):add(p["scope"],p["job_id"])
        calls=log["calls"]
        proposed=[]
        for n,c in enumerate(calls,1):
            req=read(folder/f"call-{n}.json")
            assert req["model"]==ident["name"] and c["digest"]==ident["digest"]
            assert all(req["options"][k]==v for k,v in fixed["settings"]["options"].items())
            assert job["request"] in req["messages"][1]["content"]
            if c["stage"] in ("submit","repair"):
                try:proposed.append(digest(public_code(c["public_response"]).encode()))
                except Stopped:proposed.append(None)
        rows=[]
        for r in log["attempts"]:
            no=r["attempt"]
            source=(folder/f"code-{no}.py").read_bytes()
            assert digest(source)==r["code_sha256"]==proposed[no-1]
            obs=dict(attempt=no,sha256=r["code_sha256"],status=r["status"],outcome="failed",
                     error=r.get("error",""),self_review=r.get("self_observations",[]))
            if "runner" in r:
                add("design",r["runner"]["job_id"])
                assert r["executed_sha256"]==digest((folder/f"executed-{no}.py").read_bytes())
                obs.update(runner=r["runner"]["status"],verification=r["runner"]["verification"]["status"])
            if "result_probe" in r:add("candidate_survey",r["result_probe"])
            if "measurement" in r:
                m=r["measurement"]
                assert m["input_sha256"]==spec["sha256"] and m["candidate_sha256"]==r["candidate_sha256"]
                for k in m["job_ids"]:add("paired_measurement",k)
                obs.update(conflicts=m["contradictions"],unknown=m["unknown"],queries=r["requested_measurements"])
            if "candidate_sha256" in r:
                tag=f"{arm}-{i}-{no}"
                view=LAB/"views"/tag
                assert digest((view/"candidate.ifc").read_bytes())==r["candidate_sha256"]
                assert vm.read_artifact(r["runner"]["job_id"],"scene.json")== (view/"scene.json").read_bytes()
                obs.update(view=tag,ifc=r["candidate_sha256"])
                if (view/"measured.json").exists():
                    measurements=read(view/"measured.json")
                    assert r["candidate_sha256"]==measurements["sha256"]
                    score=measure_checks(i,base,measurements,job["selected_ids"])
                    obs.update(outcome=score["verdict"],checks=score)
                else:obs["outcome"]="unverified"
            obs["finished"]=any(o["action"]=="finish" for o in obs["self_review"])
            obs["overruled"]=any(o["action"]=="finish" and o.get("effective")=="repair" for o in obs["self_review"])
            rows.append(obs)
        final=rows[-1]["outcome"] if rows and rows[-1]["attempt"]==len(proposed) else "failed"
        results.append(dict(case=i,job_id=uid,status=log["status"],verdict=final,
             agent_error=log.get("error",""),calls=len(calls),
             model_ms=sum(c["duration_ms"] for c in calls),elapsed_ms=log["duration_ms"],
             prompt=sum(c["prompt_tokens"] or 0 for c in calls),generated=sum(c["eval_count"] for c in calls),
             load_ns=sum(c["load_ns"] or 0 for c in calls),eval_ns=sum(c["eval_duration"] for c in calls),
             rates=[c["tokens_per_second"] for c in calls if c["tokens_per_second"]],
             peak=max([0]+[c["vram_bytes"] for c in calls]),written=sum(bool(h) for h in proposed),
             submissions=len(proposed),attempts=rows,vm=ids,
             design_ms=sum(v["ms"] for v in ids.values() if v["kind"]=="design"),
             total_vm_ms=sum(v["ms"] for v in ids.values())))
    attempts=[a for r in results for a in r["attempts"]]
    totals={k:sum(r[k] for r in results) for k in ("calls","written","submissions","model_ms","elapsed_ms","prompt","generated","design_ms","total_vm_ms","load_ns","eval_ns")}
    rates=[v for r in results for v in r["rates"]]
    totals.update(wrote=sum(r["written"]>0 for r in results),executed=sum(any("runner" in a for a in r["attempts"]) for r in results),
        vm_attempts=sum("runner" in a for a in attempts),
        python_ok=sum(any(a.get("runner")=="succeeded" or a.get("verification")=="failed" for a in r["attempts"]) for r in results),
        has_ifc=sum(any("ifc" in a for a in r["attempts"]) for r in results),
        artifacts=sum("ifc" in a for a in attempts),protected=sum(a.get("checks",{}).get("protected",False) for a in attempts),
        first_met=sum(bool(r["attempts"]) and r["attempts"][0]["outcome"]=="met" for r in results),
        met=sum(r["verdict"]=="met" for r in results),partial=sum(r["verdict"]=="partial" for r in results),
        recovered=sum(r["verdict"]=="met" and len(r["attempts"])>1 and r["attempts"][0]["outcome"]!="met" for r in results),
        finishes=sum(a["finished"] for a in attempts),
        false_finish=sum(a["finished"] and a["outcome"] in ("failed","partial") for a in attempts),
        not_accepted_by_model=sum(not a["finished"] and a["outcome"]=="met" and bool(a["self_review"]) for a in attempts),
        overruled=sum(a["overruled"] for a in attempts),
        median_tps=statistics.median(rates) if rates else None,vram_max=max(r["peak"] for r in results))
    return dict(arm=arm,settings=expected,totals=totals,cases=results)

if __name__=="__main__":
    frozen=confirm()
    for arm in sys.argv[1:]:
        if arm not in frozen["arms"]:raise SystemExit(2)
        result=aggregate(arm,frozen)
        out=LAB/arm/"counts.json"
        if out.exists():assert read(out)==result
        else:once(out,result)
        print(arm,result["totals"])
        for r in result["cases"]:print(r["case"],r["status"],r["verdict"],[a["status"] for a in r["attempts"]])
