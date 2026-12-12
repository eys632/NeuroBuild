"""Experiment 12 retrospective only. No imports from the agent or execution of model code.

Run from the repository root with project Python -B experiments/minimal13/forensic.py.
Reads the recorded ZIP, IFC hashes, validated guest meshes and logs. Does not open IFC
as a model, contact any services or write to any experiment 12 path. No input to agent 13.
"""
from __future__ import annotations

import argparse
from collections import Counter
import csv
from hashlib import sha256
import io
import json
import math
from pathlib import Path
import re
import struct
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[2]
LAB = ROOT / "runtime/generalization/experiment12"
OUT = LAB.parent / "experiment13/forensic"
# Recorded before this analysis. The archive binds all old calls, code and scene exports.
ARCHIVE = "e3adf9ef4320078ff0ce76ace47aaec3c90760fff26bbf5ad901f7ed99a3b11e"


def read(path):
    return json.loads(path.read_bytes())


def require(valid, *where):
    if not valid:
        raise ValueError(where)


def sha(path):
    return sha256(path.read_bytes()).hexdigest()


def relative(path):
    return path.relative_to(ROOT).as_posix()


def archive_check():
    archive = LAB.with_name("experiment12-evidence.zip")
    require(sha(archive) == ARCHIVE, archive)
    files = read(LAB / "evidence-sha256.json")
    frozen = read(LAB / "frozen.json")
    with ZipFile(archive) as z:
        require(z.testzip() is None, "zip CRC")
        require(json.loads(z.read(relative(LAB / "evidence-sha256.json"))) == files, "manifest")
        for name, expected in files.items():
            require(sha256(z.read(name)).hexdigest() == expected, name)
            require(sha(ROOT / name) == expected, name)
    for name, expected in frozen["sources"].items():
        require(sha(ROOT / name) == expected, name)
    return frozen


def compare_mesh(item, entity, physical):
    # Only old bounded viewer JSON. The 12 batch stored world alignment as
    # translations with rotation zero. Stop if a different representation appears.
    vertices, faces = item["mesh"]["vertices"], item["mesh"]["indices"]
    require(item["rotation"] == 0 and len(vertices) % 3 == len(faces) % 3 == 0, item["id"])
    points = [vertices[n:n+3] for n in range(0, len(vertices), 3)]
    area = volume = 0.
    for n in range(0, len(faces), 3):
        a, b, c = (points[k] for k in faces[n:n+3])
        u, v = ([t-s for t, s in zip(p, a)] for p in (b, c))
        normal = [u[j]*v[k]-u[k]*v[j] for j, k in ((1, 2), (2, 0), (0, 1))]
        area += math.hypot(*normal) / 2
        volume += sum(t*s for t, s in zip(a, normal)) / 6
    volume = abs(volume)
    bounds = {k: [fn(col)+item[axis] for axis, col in zip("xyz", zip(*points))]
              for k, fn in (("min", min), ("max", max))}
    out = dict(guid=item["id"], triangles=len(faces)//3, viewer_bounds=bounds,
               viewer_m3=volume, viewer_m2=area)
    for source, measured, key in (("post", entity, "volume"), ("tool", physical, "volume_m3")):
        if measured:
            out[source+"_bounds_delta_m"] = max(abs(s-t) for k in bounds
                                                 for s,t in zip(measured[k], bounds[k]))
            if measured["closed"]:
                out[source+"_volume_delta_m3"] = abs(volume-measured[key])
            if "surface_m2" in measured:
                out["tool_surface_delta_m2"] = abs(area-measured["surface_m2"])
    return out


def view(tag, digest, physical, index):
    path = LAB / "views" / tag
    m = read(path / "measured.json")
    scene = read(path / "scene.json")
    note = index[tag]
    require(sha(path / "candidate.ifc") == m["sha256"] == digest == note["note"]["sha"], tag)
    require(sha(path / "scene.json") == note["sceneSHA256"], tag)
    png = (path / "preview.png").read_bytes()
    require(png[:8] == b"\x89PNG\r\n\x1a\n", tag)
    matched = [compare_mesh(e, m["items"][e["id"]], physical.get(e["id"])) for e in scene["objects"]]
    return dict(tag=tag, directory=relative(path), ifc_sha256=digest, post_vm=m["job_id"],
                post_duration_ms=m["duration_ms"], scene_sha256=note["sceneSHA256"],
                preview_sha256=sha256(png).hexdigest(), preview_px=struct.unpack(">II", png[16:24]),
                mesh_checks=matched,
                not_rendered=sorted(set(m["items"])-{q["guid"] for q in matched}),
                measured=m)


def cuboid(item):
    if not item.get("closed"):
        return False
    ext = [hi-lo for hi,lo in zip(item["max"],item["min"])]
    return math.isclose(math.prod(ext), item["volume"], abs_tol=1e-7)


def check_probe(record, solids):
    """Analytic checks confined to the range verifiable from post-measurement records."""
    if "unknown" in record:
        return {"scope":"undefined", "detail":record["unknown"]}
    result, question = record["result"], record["query"]
    op = question["op"]
    if op == "path":
        if not all(result["endpoint_access"]):
            return {"scope":"unusable_endpoints", "detail":"No inference on travel between other points"}
        return {"scope":"one_plan_route", "detail":"Plan inset, not general circulation"}
    a = solids[result["a"]]
    if op == "pair":
        b = solids[result["b"]]
        if not (cuboid(a) and cuboid(b)):
            return {"scope":"nonbox_pair", "method":result["method"]}
        ext = [min(hi)-max(lo) for hi,lo in zip(zip(a["max"],b["max"]), zip(a["min"],b["min"]))]
        dist = math.hypot(*(min(v, 0.) for v in ext[:2]))
        inside = all(b["min"][i]-1e-7 <= a["min"][i] and a["max"][i] <= b["max"][i]+1e-7
                     for i in (0,1))
        return dict(scope="filled_box_pair", distance_delta_m=abs(dist-result["distance_xy"]),
                    volume_delta_m3=abs(math.prod(max(v,0.) for v in ext)-result["intersection_m3"]),
                    containment_agrees=inside == result["a_in_b_xy"])
    if not cuboid(a):
        return {"scope":"nonbox_"+op}
    i = "xyz".index(result["normal"])
    value = math.prod(a["max"][j]-a["min"][j] for j in range(3) if j!=i)
    if op == "section" and not (a["min"][i] < question["at"] < a["max"][i]):
        value = 0.
    return dict(scope="filled_box_"+op, area_delta_m2=abs(value-result["area"]))


def rounded(value):
    if isinstance(value, list):
        return [rounded(v) for v in value]
    if isinstance(value, dict):
        return {k:rounded(v) for k,v in value.items()}
    return round(value,6) if isinstance(value,float) else value


def traces(tag, attempt, payload, source):
    """Compare raw tool output, stored summary and the HTTP body actually sent."""
    stage = payload["stage"]
    msg = payload["body"]
    shown = msg["execution"] if stage == "observe" else msg["previous"]
    code = shown.get("code_tail", shown.get("code",""))
    require(source.endswith(code), tag, stage, "tail mismatch")
    sha_ifc = attempt.get("candidate_sha256")
    record = dict(call=payload["call"], stage=stage, prior_attempt=attempt["attempt"],
                  candidate_sha256=sha_ifc, discarded_key="discarded" in shown,
                  discarded_current=bool(sha_ifc and shown.get("discarded")==sha_ifc),
                  source_chars=len(source), sent_chars=len(code), lost_prefix_chars=len(source)-len(code),
                  truncated=[k for k,v in shown.items() if isinstance(v,dict) and v.get("truncated")],
                  investigation_truncated=msg.get("untrusted_observation",{}).get("truncated",False),
                  error_same=shown.get("error")==attempt.get("error"))
    if "measurement" not in attempt:
        return record
    m = attempt["measurement"]
    d = m["details"]["candidate"]
    summarized = m["feedback"]
    sent = shown["independent"]
    require(d["sha256"] == sha_ifc, tag)
    if stage=="observe":
        require(summarized==sent,tag,"stored feedback vs actual call")
    raw = d["queries"]
    require(attempt["requested_measurements"] == [q["query"] for q in raw],tag)
    require(rounded(raw[:len(sent["queries"])]) == sent["queries"],tag,"query mismatch")
    require(m["contradictions"] == shown["conflicts"] and m["unknown"] == shown["unknown"], tag)
    record.update(
        raw_queries=len(raw), sent_queries=len(sent["queries"]),
        missing_ops=[q["query"]["op"] for q in raw[len(sent["queries"]):]],
        omitted_flags=sent.get("omitted",[]), lost_omission_flags=sorted(
            set(summarized.get("omitted",[]))-set(sent.get("omitted",[]))),
        raw_near=len(d["pairs"]), sent_near=len(sent["near"]),
        raw_changes=len(m["details"]["delta"]["changes"]), sent_changes=len(sent["changes"]),
        sent_history=shown.get("history"), unit_label=sent.get("world_units"),
        outer_conflicts=shown.get("conflicts"), repeated_inner=sent.get("contradictions",[]),
        outer_unknown=shown["unknown"], repeated_unknown=sent.get("unknown",[]))
    return record

def unpack_code(response):
    # Reconstruct only the public code block, matching backend.autonomous_agent.public_code.
    mark = chr(96)*3
    match = re.fullmatch(r"\s*"+mark+r"(?:python|py)?[ \t]*\r?\n(.*?)\r?\n"+mark+r"\s*",
                         response,re.I|re.S)
    require(match and response.count(mark)==2,"not one code block")
    return match[1]+"\n"


def parse_job(arm, order, row, audit, job, frozen, inputs, scenes):
    tag = arm+str(order)
    directory = LAB / arm / "jobs" / job
    path = directory / "result.json"
    log = read(path)
    expected = inputs["jobs"][order-1]
    require(log["job_id"] == audit["job"] == job == row["job_id"],tag)
    require(log["status"] == audit["status"] and row["verdict"]==audit["verdict"],tag)
    require(sha(path) == audit["log_hash"],tag)
    require(log["revision"]==inputs["revision"] and inputs["sha256"]==log["input_sha256"],tag)
    require(all(log[k]==v for k,v in expected.items()),tag,"case input")
    require(len(log["calls"])==row["calls"]==len(list(directory.glob("call-*.json"))), tag)
    model = frozen["arms"][arm]
    calls, evidence, probes, sources, attempts = [], [], [], {}, []
    diagnostic = 0
    for i,call in enumerate(log["calls"],1):
        infile = directory / f"call-{i}.json"
        req = read(infile)
        stage, version = call["stage"], call["attempt"]
        prompt, user = req["messages"]
        data = json.loads(user["content"])
        require(log["request"] == data.get("request",data.get("payload_request")), tag, i)
        require(log["selected_ids"] == data.get("selected",data.get("selected_guids")), tag, i)
        require(req["model"]==call["name"]==model["model"] and call["digest"]==model["digest"],tag)
        require(all(req["options"][k]==v for k,v in frozen["settings"]["options"].items()),tag)
        item = dict(call=i, **call, request_file=relative(infile), request_sha256=sha(infile),
                    system=prompt["content"], body=data, bytes_sent=len(user["content"].encode()),
                    num_predict=req["options"]["num_predict"])
        calls.append(item)
        if stage in ("repair","observe"):
            num = version - int(stage=="repair")
            prev = log["attempts"][num-1]
            evidence.append(traces(tag,prev,item,sources[num]["source"]))
        if stage == "investigate":
            diagnostic += 1
            inv = log["investigations"][diagnostic-1]
            raw = directory / f"investigate-{diagnostic}.py"
            executable = directory / f"probe-{diagnostic}.py"
            require(inv["source"] == unpack_code(call["public_response"]) == raw.read_bytes().decode(), tag)
            require(sha(raw)==inv["code_sha256"] and sha(executable)==inv["executed_sha256"],tag)
            require(inv["source"] in executable.read_bytes().decode() and not inv["trusted"], tag)
        if stage in ("submit","repair"):
            source = unpack_code(call["public_response"])
            key = sha256(source.encode()).hexdigest()
            prior = next((k for k,v in sources.items() if v["code_sha256"]==key),None)
            sources[version] = dict(call=i,attempt=version,source=source,code_sha256=key,duplicate_of=prior)
        if stage=="measure":
            parsed = json.loads(call["public_response"])
            target = log["attempts"][version-1]
            require(parsed["queries"]==target["requested_measurements"] and
                    parsed["assertions"]==target["model_hypotheses"],tag)
    require(sum(c["eval_count"] for c in calls)==row["generated"],tag)
    require(sum(c["prompt_tokens"] for c in calls)==row["prompt"],tag)
    require(sum(c["duration_ms"] for c in calls)==row["model_ms"],tag)
    require(len(sources)==row["submissions"],tag)
    require(len(log["attempts"])==len(row["attempts"])==len(audit["attempts"]),tag)
    for version,record in sources.items():
        code = directory / f"code-{version}.py"
        wrapped = directory / f"executed-{version}.py"
        if record["duplicate_of"]:
            require(not code.exists() and not wrapped.exists() and log["status"]=="duplicate_code",tag)
            attempts.append(dict(**record,status="duplicate_code",outcome="failed",vm_ran=False))
            continue
        a = log["attempts"][version-1]
        counted, rechecked = row["attempts"][version-1], audit["attempts"][version-1]
        require(a["attempt"]==counted["attempt"]==version,tag)
        require(sha(code)==a["code_sha256"]==record["code_sha256"]==counted["sha256"],tag)
        require(counted["outcome"]==rechecked["observed"],tag)
        item = dict(**record,status=a["status"],runner=a.get("runner"),vm_ran="runner" in a,
                    outcome=counted["outcome"],error=a.get("error"),checks=counted.get("checks"),
                    observed=a.get("observed"),model_hypotheses=a.get("model_hypotheses"),
                    raw_measurement=a.get("measurement"))
        attempts.append(item)
        if "runner" in a:
            require(sha(wrapped)==a["executed_sha256"],tag)
            linked = wrapped.read_bytes().decode()
            require(record["source"] in linked,tag)
            item.update(executed_sha256=a["executed_sha256"],executed_file=relative(wrapped))
        else:
            require(not wrapped.exists() and a["status"]=="static_error",tag)
        if not a.get("candidate_sha256"):
            continue
        require(a["runner"]["verification"]["status"]=="passed",tag)
        m = a.get("measurement",{})
        tool = m.get("details",{}).get("candidate",{})
        label = counted["view"]
        require(a["candidate_sha256"]==counted["ifc"],tag)
        observation = next(q for q in calls if q["stage"]=="observe" and q["attempt"]==version)
        chosen = json.loads(observation["public_response"])
        decision, = a["self_observations"]
        require(all(decision[k]==v for k,v in chosen.items()),tag)
        action = decision.get("effective",decision["action"])
        require(scenes[label]["note"]["action"]==chosen["action"] and
                scenes[label]["note"]["result"]==counted["outcome"],tag)
        specimen = view(label, a["candidate_sha256"], tool.get("items",{}),scenes)
        item.update(view=specimen, observe_call=observation["call"], model_action=chosen["action"],
                    explanation=chosen["evidence"], system_action=action, changed=action!=chosen["action"],
                    next_event=calls[observation["call"]]["stage"] if observation["call"]<len(calls)
                    else log["status"])
        if not m:
            continue
        require(m["input_sha256"]==inputs["sha256"] and m["candidate_sha256"]==a["candidate_sha256"],tag)
        feedback = observation["body"]["execution"]["independent"]
        for n,query in enumerate(tool["queries"]):
            ref = check_probe(query,specimen["measured"]["items"])
            probes.append(dict(tag=label, number=n+1, op=query["query"]["op"], raw=query,
                               sent=feedback["queries"][n] if n<len(feedback["queries"]) else None, check=ref))
    before = None
    for a in attempts:
        a["previous_outcome"] = before
        before = a["outcome"]
    require(before==row["verdict"],tag)
    return dict(tag=tag, job=job, folder=relative(directory), request=log["request"],
                selected=log["selected_ids"], original=log["input_sha256"], revision=log["revision"],
                plan=log.get("plan"), survey=log["survey"], status=log["status"], final=row["verdict"],
                model=log["model"], investigations=log["investigations"], static=log.get("static",[]),
                history=log.get("history",[]), stages=calls, traces=evidence, queries=probes, attempts=attempts,
                costs={k:v for k,v in row.items() if k not in ("attempts","job_id","case","verdict","status")})


def analyze():
    frozen = archive_check()
    inputs = read(LAB / "inputs.json")
    scenes = {s["key"]:s for s in read(LAB / "views/mesh-comparison.json")}
    original = view("base",inputs["sha256"],{},scenes)
    jobs = []
    for arm in "ABCD":
        suite = LAB / arm
        run, counts, audit = (read(suite/f"{k}.json") for k in ("run","counts","audit"))
        require(run["frozen"]==sha(LAB/"frozen.json"),arm)
        require(counts["arm"]==audit["arm"]==arm,arm)
        for i,job in run["cases"].items():
            n = int(i)
            jobs.append(parse_job(arm,n,counts["cases"][n-1],audit["jobs"][n-1],job,frozen,inputs,scenes))
    seen = [a["view"]["tag"] for j in jobs for a in j["attempts"] if "view" in a]
    require(len(jobs)==20 and len(seen)==27 and set(seen)==set(scenes)-{"base"}, "coverage")
    return dict(source=relative(LAB), zip_sha256=ARCHIVE,input=inputs,base=original,jobs=jobs)


def compact(x):
    return json.dumps(x, ensure_ascii=False, allow_nan=False, separators=(",",":"))


def as_table(rows):
    # CSV is for inspection only. No LLM code or private prompt data as executable cells.
    buf = io.StringIO(newline="")
    keys = list(dict.fromkeys(k for r in rows for k in r))
    writer = csv.DictWriter(buf, fieldnames=keys, lineterminator="\n")
    writer.writeheader()
    for r in rows:
        safe = {k:compact(v) if isinstance(v,(dict,list)) else v for k,v in r.items()}
        writer.writerow({k:"'"+v if isinstance(v,str) and v.startswith(("=","+","-","@")) else v
                         for k,v in safe.items()})
    return buf.getvalue().encode("utf-8-sig")


def tables(study):
    jobs, probes, transfers, attempts, stages = [], [], [], [], []
    for j in study["jobs"]:
        case = j["tag"]
        cost = j["costs"]
        jobs.append(dict(job=case, uid=j["job"], request=j["request"], selected=j["selected"],
                         original=j["original"], revision=j["revision"], plan=j["plan"],
                         first=j["attempts"][0]["outcome"], progression=[a["outcome"] for a in j["attempts"]],
                         final=j["final"], stop=j["status"], result=j["folder"]+"/result.json",
                         **{k:cost[k] for k in ("calls","generated","prompt","model_ms","elapsed_ms",
                                               "design_ms","total_vm_ms","peak")}))
        for t in j["traces"]:
            transfers.append(dict(job=case, **t))
        for q in j["queries"]:
            probes.append(dict(job=case, **q))
        for s in j["stages"]:
            stages.append(dict(job=case, **{k:s[k] for k in (
                "call","stage","attempt","request_file","request_sha256","bytes_sent","done_reason",
                "num_predict","prompt_tokens","eval_count","tokens_per_second","duration_ms","ram_used",
                "vram_bytes")}, response_sha256=sha256(s["public_response"].encode()).hexdigest()))
        for a in j["attempts"]:
            c = a.get("view",{})
            response = a.get("runner") or {}
            attempts.append(dict(job=case, **{k:a.get(k) for k in (
                "attempt","call","status","code_sha256","executed_sha256","duplicate_of","vm_ran",
                "previous_outcome","outcome","observe_call","model_action","system_action","changed","next_event",
                "explanation","error")}, vm_id=response.get("job_id"), verification=response.get("verification"),
                candidate=c.get("tag"), ifc_sha256=c.get("ifc_sha256"), folder=c.get("directory"),
                post_vm=c.get("post_vm"), post_facts=(a.get("checks") or {}).get("facts")))
    return {"jobs":jobs,"attempts":attempts,"calls":stages,"transfers":transfers,"probes":probes}


def stats(study, rows):
    candidates = [a for a in rows["attempts"] if a["candidate"]]
    verdicts = {}
    for arm in ("A","B","C","D","all"):
        group = [r for r in candidates if arm=="all" or r["job"].startswith(arm)]
        counts = Counter()
        for a in group:
            yes = a["outcome"]=="met"
            counts["met" if yes else "nonmet"]+=1
            for label,field in (("model","model_action"),("effective","system_action")):
                counts[label+"_"+("met" if yes else "nonmet")+"_"+a[field]]+=1
            counts["changed"]+=a["changed"]
        verdicts[arm] = counts
    limits = {}
    for stage in ("observe","repair"):
        ts = [t for t in rows["transfers"] if t["stage"]==stage]
        limits[stage] = dict(
            n=len(ts), discarded=sum(t["discarded_key"] for t in ts),
            discarded_matching_hash=sum(t["discarded_current"] for t in ts),
            missing_source=sum(t["lost_prefix_chars"]>0 for t in ts),
            history_truncated=sum("history" in t["truncated"] for t in ts),
            investigation_truncated=sum(t["investigation_truncated"] for t in ts),
            omitted=Counter(op for t in ts for op in t.get("missing_ops",[])),
            lost_omission_flags=sum(bool(t.get("lost_omission_flags")) for t in ts),
            **{k:sum(t.get(k,0) for t in ts) for k in (
                "raw_near","sent_near","raw_changes","sent_changes","raw_queries","sent_queries")})
    meshes = [m for j in study["jobs"] for a in j["attempts"] if "view" in a for m in a["view"]["mesh_checks"]]
    geometry = {}
    for values in (meshes,[q["check"] for q in rows["probes"]]):
        for k in sorted({k for v in values for k in v if "delta_" in k}):
            data=[v[k] for v in values if k in v]
            geometry[k]=dict(n=len(data),max=max(data))
    items = [t for t in rows["transfers"] if t["stage"]=="observe"]
    issues = [v for t in items for v in t.get("outer_conflicts",[])]
    def category(msg):
        if msg.startswith("Measured "):
            return "model_probe"
        if msg.startswith("Model hypothesis "):
            return "model_assertion"
        return "geometry_or_identity"
    return dict(verdicts=verdicts, transfer=limits, geometry=geometry,
                all_stages=Counter(c["stage"] for c in rows["calls"]),
                completion_reasons=Counter(c["done_reason"] for c in rows["calls"]),
                review_len_500=sum(len(c["explanation"])==500 for c in candidates),
                conflicts=Counter(map(category,issues)),
                repeated_inside=sum(len(t.get("repeated_inner",[])) for t in items),
                unknown=sum(len(t.get("outer_unknown",[])) for t in items),
                query_scope=Counter(q["check"]["scope"] for q in rows["probes"]),
                disagreement_box_containment=sum(q["check"].get("containment_agrees")==False
                                                 for q in rows["probes"]))


def report(study, rows, metrics, annotations):
    if annotations is None:
        return None
    out = [
        "# 실험 12의 기록을 이용한 자기 수정 과정 대조",
        "",
        "실험 13의 분석용 부록이다. 기존에 저장된 기록을 확인했으며 모델 호출이나 VM 재측정은 이 부록의 범위에 포함하지 않았다. 개발 판정은 고정된 실험 12 기준이다. 가구 크기나 이동 여유 등 개발자가 채점에 사용한 수치와 실제 사용자 요구를 구별한다.",
        "",
        "## 증거 경계",
        "",
        f"- ZIP SHA-256은 {ARCHIVE}이다. CRC와 518개 파일 해시, 디스크 사본, 고정 소스 19개를 확인했다. 20개 요청과 134개 호출 각각에서 모델과 설정, 원문과 선택 객체를 확인했다.",
        "- 설계 응답 42개 중 4개는 앞선 프로그램과 같은 해시여서 재실행하지 않았다. 저장된 프로그램 38개 중 2개는 정적 반려였다. 36개 실행본 및 조사 31개에서 공개 응답의 코드와 실제 링크한 소스가 일치했다. 평가 프로그램이나 과거 코드를 실행하지 않았다.",
        "- 발행 대상이 없는 실험이다. 모델의 finish를 배포·저장으로 해석하지 않는다. 27개 후보는 다섯 과제에서 관측된 반복 자료다.",
        "",
        "## 전송 중 잃어버린 정보",
        "",
        "- 실제 observe 27건에서 B~D의 23건에 현재 후보 해시가 discarded에 실렸다. B는 그래도 4회 모두 종료를 택했다. 라벨의 단독 효과는 이 기록만으로 알 수 없다. 기존 WRITE 뒤 TYPED의 이전 오류 분석 문구는 첫 설계에도 붙고, C·D 재작성에는 MEMORY가 폐기한 시도라고 서술한다. observe 자체에는 이 시스템 문구가 없다. observe가 읽은 JSON에는 discarded가 있다.",
        "- C·D의 19개 후보에서 72개 질의 중 64개 세부 결과가 observe에 도달했다. 누락은 pair 2, section 1, projection 2, path 3개다. 후보의 변화 정보는 31/31, 자동 근접 쌍은 11/84가 전달됐다. physics._brief의 2,350바이트 제한은 레코드를 통째로 뺀다. retry_data에서 모순과 미확인을 다시 싣기 때문에 요약 안팎에 중복이 발생한다.",
        "- 모순 29개 중 24개는 측정에 붙인 모델 기대와 불일치, 3개는 인용이 달린 가설, 2개는 D3 마지막 후보에서 보인 개구와 대상 형상의 불일치였다. 원문 일부가 포함돼도 가설이 사용자 제약이 되진 않는다. 이 목록과 별개로 IFC 독립 검사에 실패한 B3의 두 제출은 observe 전에 차단됐다.",
        "- C1 첫 제출, C3 두 번째, D1 첫·두 번째, D5 첫 제출 이후의 repair 입력에서 이미 존재하던 queries 누락 표시가 near만 남기도록 덮였다. D5의 첫 observe는 경로 결과가 누락된 채 경로 기대와 다르다는 문장만 받았다. 모델이 종료를 요청했지만 next_action의 강제 전환으로 재작성했다. 이에 비해 C는 모델이 스스로 9번 모두 수정을 골랐다.",
        "- 코드 앞부분은 observe 7/27, repair 8/22에서 생략됐다. D3 2차 6,432자 코드가 observe에 3,100자, 다음 repair에 1,205자만 남았다. 같은 repair에서 history도 발췌됐다. 모든 호출의 done_reason은 stop이므로 이를 추론 토큰 소진으로 단정할 수 없다. 자기검토 설명 8개가 500자 상한과 일치했다.",
        "",
        "## 기하 및 측정 한계",
        "",
        "- 기록된 유효 IFC의 해시, 장면 파일 해시, PNG 해시와 크기를 대조했다. 검증된 삼각망에 평행이동을 적용해 좌표·삼각형 면적·부호 있는 사면체 체적합을 별도로 계산했다. 이 묶음의 회전 값은 전부 0이었다. 개구 요소 4개는 별도 물리 메시로 표시되지 않아 대상 벽을 측정해야 했다.",
        "- 후보 장면 275개 물체에서 독립 사후 측정과 최대 좌표 차이 4.06×10⁻⁷m 이내, 체적 차이 1.254×10⁻⁶㎥ 이내였다. 실측 도구가 동작한 194개 물체의 최대 표면적 차이는 3.51×10⁻⁶㎡ 이내였다. 두 경로 모두 게스트의 IFC 형상에 의존한다. 수치 일치가 IFC 엔진의 무오류를 증명하지는 않는다.",
        "- 양의 닫힌 체적과 경계상자 체적이 같은 단순 입체에서 쌍 30개, 투영 9개, 단면 7개를 산술 대조했다. 거리 차이 최대 8.89×10⁻¹⁶m, 체적·면적 차이 0, XY 포함 불일치 0건이다. 상자끼리 실제 양의 체적이 겹치는 질의의 검출력은 이 통계로 입증할 수 없다. 일반 형상 교차의 9단면 추정 2개는 확정값으로 취급하지 않았다.",
        "- 모서리에서 절단한 단면 2건은 불확실하다고 회신했다. 경로 9건 중 7건은 양 끝점 모두 접근 불가였고 2건은 유효한 끝점 사이에 연결이 있었다. 유효한 두 끝점이 단절된 실례는 없어 이 경우의 질은 계산 불가다. 침범된 끝점의 부적합, 유효 지점 사이의 단절, 요청한 공간 전체의 이동 불가능은 서로 다른 명제다.",
        "- 그래프 지문과 메시 비교는 허용된 편집까지 변경으로 보고할 수 있다. D4의 authorized edits 경고와 C4 2차의 불필요한 새 속성 관계를 구분해야 한다. 비교한 범위에서 잘못된 수치 계산을 직접 확인하지 못했다. 단면·관계·통행·면적의 모든 계산이 정확하다고 보증하지 않는다.",
        "",
        "## 20개 작업별 최초와 후속 문제",
        "",
        "아래는 관찰에 근거한 사후 해석이다. 과제별 수치와 근거는 attempts.csv 및 evidence.json에 연결했다.",
        "",
        "|작업|최초 관찰|후속 판단 또는 오류|사후 확인|",
        "|---|---|---|---|",
    ]
    for j in study["jobs"]:
        tag=j["tag"]
        out.append("|"+"|".join([tag,*annotations["jobs"][tag]])+"|")
    out.extend(["","## 후보 27개와 다음 행동","",
                "|후보|실측 판정|모델|결정 규칙 적용 후|다음 호출 또는 상태|질의 전달|코드 전달 문자수|",
                "|---|---|---|---|---|---|---|"])
    for j in study["jobs"]:
        for a in j["attempts"]:
            if "view" not in a:
                continue
            t=next(q for q in j["traces"] if q["call"]==a["observe_call"])
            coverage=f"{t['sent_queries']}/{t['raw_queries']}" if "raw_queries" in t else "해당 없음"
            out.append("|"+"|".join([a["view"]["tag"],a["outcome"],a["model_action"],
                                       a["system_action"],a["next_event"],coverage,
                                       f"{t['sent_chars']}/{t['source_chars']}"])+"|")
    out.extend(["","## 파일 안내", "",
                "evidence.json에는 모델 입력 본문·공개 응답, 코드·해시와 실행 경로, 실측 원문 및 사후 판정, 수정 전후 상태를 저장했다. jobs.csv는 작업별, attempts.csv는 중복 포함 제출별, calls.csv는 실제 모델 호출별 기록이다. transfers.csv는 진단 전달 내용, probes.csv는 개별 질의의 원본·전달본과 검사 범위를 담았다. summary.json은 재계산한 수치다. review_notes.json은 원문과 사후 분류를 대조하는 수동 주석이며 채점기로 쓰지 않는다."])
    return ("\n".join(out)+"\n").encode()


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check",action="store_true",help="Recompute, compare files, write nothing")
    args=parser.parse_args()
    study=analyze()
    rows=tables(study)
    metrics=stats(study,rows)
    annotations=read(OUT/"review_notes.json") if (OUT/"review_notes.json").exists() else None
    if annotations:
        for j in study["jobs"]:
            j["review_only"]=dict(intent=annotations["intent"][int(j["tag"][1:])-1],
                                  causal_notes=annotations["jobs"][j["tag"]])
    files={k+".csv":as_table(v) for k,v in rows.items()}
    for name,data in (("evidence",study),("summary",metrics)):
        files[name+".json"]=(json.dumps(data,indent=2,ensure_ascii=False,allow_nan=False)+"\n").encode()
    if annotations:
        files["findings.md"]=report(study,rows,metrics,annotations)
    if not args.check:
        OUT.mkdir(parents=True,exist_ok=True)
    for name,body in files.items():
        path=OUT/name
        if path.exists() or args.check:
            require(path.read_bytes()==body,name,"evidence drift")
        else:
            with path.open("xb") as output:
                output.write(body)
    print({k:len(v) for k,v in rows.items()})
    print(metrics["verdicts"]["all"])
    print(relative(OUT))


if __name__=="__main__":
    main()
