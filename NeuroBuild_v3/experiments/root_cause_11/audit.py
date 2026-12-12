"""Offline experiment integrity & timings. No inference, IFC parsing or DB writes."""
from contextlib import closing
import sqlite3
from trial import HERE, LAB, SNAP, PROTOCOL, vm, json, digest

def read(p):
    return json.loads(p.read_bytes())

def arm_path(arm,i):
    if arm=="C":return LAB/arm/str(i)
    return LAB/arm/"web-jobs"/read(LAB/arm/"run.json")["jobs"][str(i)]

def report(arm,i,expected):
    folder=arm_path(arm,i)
    d=read(folder/"result.json")
    for field in ("request","revision","selected_ids","input_sha256"):
        assert d[field]==expected[field],field
    calls=d["calls"]
    vm_jobs={}
    def add(uid,reason):
        job=vm.get_job(uid)
        assert not job["resource_violation"] and job["job_id"]==uid
        assert uid not in vm_jobs
        vm_jobs[uid]=dict(purpose=reason,status=job["status"],ms=job["duration_ms"])
    if arm!="C":
        assert d["previous"]==expected["previous"] if "previous" in d else not expected["previous"]
        assert d["seed"]==101
        for uid in d["survey"]["probes"]:add(uid,"survey")
        for probe in d["investigations"]:add(probe["job_id"],probe["scope"])
        with closing(sqlite3.connect((folder.parent/"events.sqlite3").as_uri()+"?mode=ro",uri=True)) as db:
            for payload, in db.execute("select data from events where job_id=? and kind='tool'",(d["job_id"],)):
                add(json.loads(payload)["result"]["probe_job_id"],"api")
        meta=read(LAB/arm/"run.json")
        assert meta["protocol"]==digest((LAB/"protocol.json").read_bytes())
        assert all(digest((HERE/k).read_bytes())==v for k,v in meta["sources"].items())
        for j,c in enumerate(calls,1):
            body=read(folder/f"call-{j}.json")
            rel=read(SNAP/"release.json")
            assert body["model"]==rel["ollama"]["design"] and c["digest"]==rel["ollama"]["digest"]
            assert all(body["options"][k]==v for k,v in rel["execution"]["options"].items())
            assert expected["request"] in body["messages"][-1]["content"]
    for rec in d["attempts"]:
        n=rec["attempt"]
        original=(folder/f"code-{n}.py").read_bytes()
        assert digest(original)==rec["code_sha256"]
        assert digest((folder/f"executed-{n}.py").read_bytes())==rec["executed_sha256"]
        if arm=="B":
            assert any(original.decode().strip() in row["public_response"] for row in calls if row["stage"] in ("submit","repair"))
        add(rec["runner"]["job_id"],"design")
        if "result_probe" in rec:add(rec["result_probe"],"result")
        if "candidate_sha256" in rec:
            view=LAB/"views"/f"{arm}-{i}-{n}"
            assert rec["candidate_sha256"]==digest((view/"candidate.ifc").read_bytes())!=expected["input_sha256"]
            assert digest((view/"measured.json").read_bytes())==read(LAB/"measurements.json")["results"][view.name]["record"]
    return dict(path=folder.relative_to(LAB).as_posix(),model_calls=len(calls),
                infer_ms=sum(c["duration_ms"] for c in calls),
                eval_ns=sum(c["eval_duration"] for c in calls),
                load_ns=sum(c["load_ns"] for c in calls),
                generated=sum(c["eval_count"] for c in calls),
                input_tokens=sum(c["prompt_tokens"] for c in calls),
                elapsed_ms=d.get("duration_ms") if arm!="C" else sum(a["elapsed_ms"] for a in d["attempts"]),
                probes=len(d.get("investigations",[])),attempts=len(d["attempts"]),
                candidates=sum("candidate_sha256" in rec for rec in d["attempts"]),
                design_ms=sum(j["ms"] for j in vm_jobs.values() if j["purpose"]=="design"),
                vm_ms=sum(j["ms"] for j in vm_jobs.values()),jobs=vm_jobs)
if __name__=="__main__":
    for path,sha in read(LAB/"snapshot.json").items():assert digest((SNAP/path).read_bytes())==sha
    report_data={}
    for arm in "ABC":
        entries=[]
        for i,expected in enumerate(PROTOCOL["cases"],1):
            record=report(arm,i,expected)
            report_data[arm+str(i)]=record
            print(arm,i,*[v for k,v in record.items() if k not in ("jobs","path")])
            entries.append(record)
        print(arm,"sum",*[sum(item[k] for item in entries) for k in entries[0] if k not in ("jobs","path")])
    serialized=json.dumps(report_data,ensure_ascii=False,indent=2)
    result=LAB/"audit.json"
    if result.exists():assert read(result)==report_data
    else:
        with result.open("x",encoding="utf8") as f:f.write(serialized)
