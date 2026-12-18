"""Offline investigation of the interrupted W2 load. Never calls a device or transport."""
from collections import Counter
from pathlib import Path
from itertools import product
import csv
import hashlib
import io
import re
import sys

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from core import LAB, LIVE, NS, W1, decode, digest, encode, get, data, original, packets, require
import journal
import score
from policy import audit_external, check_row
from replay import numbers
from study_w2 import check_freeze
from w2 import admission, return_check

SEAL = "7fa9244d983e934be9251ab9ef359be9357efd7075935947fc015996ef45eb7c"


def verify():
    check_freeze(SEAL)
    plan=packets()
    responses,_,records,chain=journal.recover(LIVE,plan,SEAL,mock=False,partial=True)
    stop=data(LIVE/"interrupted.json")
    require(not responses and not records and not (LIVE/"completed.json").exists()
            and stop["confirmed"]==0 and stop["submitted_upper"]==1
            and stop["state"]=="dispatch_unknown","not the original technical interruption")
    event=LIVE/"events"
    require({f.name for f in event.iterdir()}=={"000.reserve","000.sent"},"unexpected event")
    key,body=next(iter(plan.items()))
    require(get(event/"000.reserve")==original._reserve(chain,0,key,body),"wrong reservation")
    sent=data(event/"000.sent")
    folder=LAB/"service"
    log=get(folder/"child.log").decode("utf-8",errors="replace")
    posts=[s for s in log.splitlines() if re.search(r'\bPOST\s+"/api/',s)]
    require(len(posts)==1 and "499" in posts[0] and '"/api/chat"' in posts[0]
            and "aborting load" in log and "offloaded 65/65" not in log,"check raw transport log")
    raw=get(folder/"samples.jsonl")
    release=data(folder/"release.json")
    initial=data(folder/"initial.json")
    known={int(p):tuple(v) for p,v in initial["background"].items()}
    obs={int(p):tuple(v) for p,v in initial["observers"].items()}
    rows, bad, sha=[],[],hashlib.sha256()
    for line in raw.splitlines(True):
        require(line.endswith(b"\n"),"torn observation")
        t=numbers(decode(line))
        if "failure" in t:
            bad.append((len(rows),t))
            continue
        require(t["seq"]==len(rows),"out of order")
        prev=rows[-1] if rows else None
        check_row(None if prev and prev["stage"]!="return" and t["stage"]=="return" else prev,t)
        sha.update(line)
        rows.append(t)
    require(len(rows)==release["samples"] and sha.hexdigest()==release["sha"],"incomplete trace")
    (idx,failure),=bad
    prev=rows[idx-1]
    require(failure["failure"]==release["monitor"]=="non-desktop engine"
            and failure["stage"]=="load" and failure["pending_post"]==0,"wrong abort")
    p,=[p for p,e in failure["identities"].items() if e[3]=="System"]
    require(not failure["departed"] and p in known and
            not set(failure["owners"]).intersection(failure["card"]["compute"]),
            "unresolved system attribution no longer matches")
    try:
        audit_external(failure,known,failure["owners"],obs)
    except RuntimeError as exc:
        require(str(exc)==release["monitor"],"different rejection")
    else:
        raise ValueError("expected rejection no longer reproduced")
    vanished=set(prev["owners"])-failure["owners"].keys()
    child,=vanished
    require(child in {p for r in release["races"] for p in r["exited_during_query"]} and
            not any(child in t["engine_pids"] or child in t["card"]["compute"] for t in rows),
            "review child lifetime")
    anchor=next(t for t in reversed(rows[:idx]) if "kernel_overlap" in t)
    idle=[r for r in rows if r["stage"]=="idle"]
    tail=[r for r in rows if r["stage"]=="return"]
    load=[t for t in rows if t["stage"]=="load"]+[failure]
    limit=admission(idle,initial["prior_delta"],idle[-1])
    require(limit==initial["limits"] and len(idle)==64,"recheck limits")
    final=return_check(tail,limit,{int(p) for p in release["births"]})
    extra=data(LAB/"hold-postflight.json")
    require(final==release["release"] and release["returned"] and release["empty"]
            and not release["errors"] and release["port_free"] and extra["freeze"]==SEAL
            and all(extra[k] is True for k in ("locks_reacquired_and_released","free_port",
                                              "verified_deployment","detached")),"release drift")
    return dict(status="load_interrupted",posts=1,confirmed=0,unknown=1,pilot=0,trials=0,
                full_trace_sha=digest(raw),accepted_sha=sha.hexdigest(),accepted=len(rows),
                stages=dict(Counter(t["stage"] for t in rows)),unconfirmed_row=idx+1,
                accepted_kernel=anchor["engine"][p]["Cuda"],kernel=failure["engine"][p]["Cuda"],
                kernel_wall_ms=(failure["wall_ns"]-sent["wall_ns"])/1e6,
                prior_wall_ms=(anchor["wall_ns"]-sent["wall_ns"])/1e6,
                monitor=release["monitor"],limits=limit,released=final,
                minimum_free=min(t["card"]["free_mib"] for t in load),
                load_used=max(t["card"]["used_mib"] for t in load),
                load_temp=max(t["card"]["temp"] for t in load),
                load_util=max(t["card"]["util"] for t in load),
                load_watts=max(t["card"]["watts"] for t in load),
                entire_used=max(t["card"]["used_mib"] for t in rows),
                entire_temp=max(t["card"]["temp"] for t in rows),
                entire_util=max(t["card"]["util"] for t in rows),
                entire_power=max(t["card"]["watts"] for t in rows),
                elapsed_s=(tail[-1]["end"]-idle[0]["start"])/NS)


def csv_bytes(items):
    stream=io.StringIO(newline="")
    writer=csv.DictWriter(stream,fieldnames=items[0].keys())
    writer.writeheader()
    writer.writerows(items)
    return stream.getvalue().encode("utf-8-sig")


def export():
    outcome=verify()
    bundle=score.scene_data()
    trials,states=[],[]
    for s in score.schedule():
        row=dict(**s,design=bundle["scenes"][s["family"]]["name"],status="미전송")
        trials.append(dict(**row,format_ok=None,initial=None,final=None))
        for edit,v in bundle["truth"][str(s["family"])][s["intent"]].items():
            states.append(dict(**row,edit=edit,**v["inputs"],expected_lo=v["lo"],expected_hi=v["hi"],
                               measured_lo=None,measured_hi=None,error=None,passed=None))
    groups=[dict(arm=a,assigned=72,submitted=0,pairs_assigned=36,received=0,rate=None,
                 status="기술 중단 · 성적 없음") for a in "ABCD"]
    pairs=[dict(family=f,seed=s,A=None,B=None,C=None,D=None,status="양쪽 의도 미전송")
           for f,s in product(range(1,13),(101,202,303))]
    require(len(trials)==288 and len(states)==4896 and len(pairs)==36,"inventory mismatch")
    tables=dict(arms=groups,trials=trials,states=states,pairs=pairs,
                common_d=[dict(key=t["key"],status="원응답 없음",original=None,common_d=None,
                               quoted=None) for t in trials],
                failures=[dict(phase="load",status="전송 미확정",reason=outcome["monitor"],
                               service_http=499,client="WinError 10053")])
    files={k+".csv":csv_bytes(v) for k,v in tables.items()}
    files["interruption.json"]=encode(outcome)
    directory=LAB/"hold-tables"
    directory.mkdir(exist_ok=True)
    for k,raw in files.items():
        p=directory/k
        if not p.exists():
            with p.open("xb") as f:
                f.write(raw)
        require(get(p)==raw,"different replay output")
    print(encode(outcome).decode().strip())
    print("tables",digest(encode({k:digest(v) for k,v in files.items()})))


if __name__=="__main__":
    export()
