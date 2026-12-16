"""Independent p02 reconciliation and private Korean CSV export, after release only.

Consumes saved bytes, state judgments and receipts. No calls to the collector,
evaluator, CAD bridge, GPU tools or model. Re-running checks existing exports
without replacing them.
"""

from collections import Counter
import csv
from hashlib import sha256
from io import StringIO
from itertools import product
import json
import os
from pathlib import Path
from statistics import median

RUN = Path(__file__).resolve().parents[2] / "runtime/foundations/10/s10-20261216-p02"
SEAL = "696dee11fac57612240b361744f824ae9373696c368fd49dd43465ea41c4b59e"
BUDGET = dict(preload=1, pilot=1, natural=72, diagnostic=24)
SETUP = ["preload-p02", "pilot-p02"]
STUDIES = {"natural": "자연어", "diagnostic": "계산 진단"}
ARMS = {"direct": "직접 작성", "operator": "연산 제공"}
NAMES = {"natural": ["차음판", "통풍구", "차양", "배수로", "T자 개구부", "선반"],
         "diagnostic": ["X 중심", "Y 최대", "Z 최소", "Z 중심"]}
SEEDS = [101, 202, 303]
INTENTS = {"natural": ["a", "b"], "diagnostic": ["single"]}
BASE = ["unreached", "uncertain", "no_response", "submission", "initial", "edit", "pass"]
STEPS = "start x xy ux home1 y yx uy home2 extra1 extra2 edge near bad far".split()
PROBES = "start move size both restore".split()
MEASURED = {"initial", "edit", "invalid", "pass"}
INITIAL = {"edit", "invalid", "pass"}
EDITED = {"invalid", "pass"}
COSTS = ["tokens_in", "tokens_out", "latency_ms"]
STAGES = {"pass": "통과", "submission": "제출 실패", "initial": "최초 판정 실패", "edit": "유효 편집 실패",
          "invalid": "무효 입력 실패", "cad": "CAD 생성 실패", "readback": "재개방 실패"}
OUTCOMES = {(True, True): "양쪽 성공", (False, True): "회복", (True, False): "손실", (False, False): "양쪽 실패"}


def check(condition, error):
    if not condition:
        raise ValueError(error)


def sha(data):
    return sha256(data).hexdigest()


def read(path, digest=None):
    check(path.resolve(strict=True) == path and path.is_file() and path.is_relative_to(RUN),
          "not a local evidence file")
    data = path.read_bytes()
    if digest is not None:
        check(sha(data) == digest, "digest mismatch " + path.name)
    return data


def slots():
    """Enumerate the complete units of comparison independently of dispatch order."""
    for study in STUDIES:
        for family, intent, seed, arm in product(range(1, len(NAMES[study])+1), INTENTS[study], SEEDS, ARMS):
            yield f"{study}-{family}-{intent}-{seed}-{arm}", (study, family, intent, seed, arm)


def receipts(plan, lane, pins, logs, anchors, read_response):
    """Rebuild the chained hashes and bind confirmed request costs to response bytes."""
    lines = logs.splitlines(keepends=True)
    pairs = [[k, h] for k, _, h in plan]
    check(len(lines) == 1+3*len(plan) and json.loads(lines[0]) == ["study10-v1", "live", lane, SEAL, pairs],
          "incomplete or reordered journal")
    links = [b""]
    for line in lines:
        links.append(sha(links[-1]+line).encode()+b"\n")
    check(anchors == b"".join(links) and pins == {"events": sha(logs), "anchor": sha(anchors)},
          "journal or anchor changed")
    results = {}
    for i, (key, fingerprint) in enumerate(pairs):
        reserve, event, confirm = lines[1+3*i:4+3*i]
        raw = read_response(i)
        receipt = json.loads(event)
        elapsed = receipt[-1]
        check(json.loads(reserve) == ["reserve", i, key, fingerprint]
              and receipt == ["receipt", i, "received", 200, sha(raw), elapsed]
              and type(elapsed) is int and elapsed >= 0
              and json.loads(confirm) == ["confirm", i, sha(event), None], "incomplete receipt " + key)
        obj = json.loads(raw)
        check(obj["done"] is True and obj["model"] == "qwen3.5:27b", "response envelope " + key)
        reason = obj["done_reason"]
        if key == SETUP[0]:
            check(reason == "load" and not obj.get("eval_count") and not obj.get("prompt_eval_count"),
                  "generated during preload")
        else:
            check(reason in ("stop", "length") and (key != SETUP[1] or reason == "stop"), "generation " + key)
        data = dict(latency_ms=elapsed/1e6, reason=reason, response_sha256=sha(raw))
        if reason == "stop":
            text = obj["message"]["content"]
            data["text_sha"] = sha(text.encode())
            if key.startswith("diagnostic-") and key.endswith("-operator"):
                # A malformed response is a possible study outcome. Only
                # numeric state records require a parseable relation below.
                try:
                    data["relation"] = json.loads(text)["start"]
                except (ValueError, KeyError, TypeError, RecursionError, OverflowError):
                    data["relation"] = None
        for source, field in [("eval_count", "tokens_out"), ("prompt_eval_count", "tokens_in")]:
            val = obj.get(source)
            if type(val) is int and 0 <= val <= 16384:
                data[field] = val
        results[key] = data
    return results


def independently_stage(study, doc):
    """Recover first failure in protocol order, including invalid versus adjacent trials."""
    states = doc["states"]
    stages = STEPS if study == "natural" else PROBES
    failed_submission = doc["response_stage"] != "ok" or doc.get("first") == "parse"
    check(set(states) == (set() if failed_submission and study == "diagnostic" else set(stages)),
          "state denominator")
    if failed_submission:
        return "submission"
    passed = "passed" if study == "natural" else "ok"
    first = next((s for s in stages if not states[s][passed]), None)
    check(doc.get("first") == first, "first failure mismatch")
    if first is None:
        return "pass"
    if first != "start":
        return "invalid" if first in ("bad", "far") else "edit"
    if study == "diagnostic":
        return "submission" if "error" in states[first] else "initial"
    status = states[first]["status"]
    if status in ["numeric", "guard"]:
        return "submission"
    return {"geometry": "initial", "readback": "readback"}.get(status, "cad")


def measure_docs(docs, calls):
    """Use proofs for both arms. Do not interpret a missing field as false or zero."""
    rows = {}
    coordinates = {}
    operations = Counter()
    for key, doc in docs.items():
        row, call = doc["row"], calls[key]
        study = key.split("-")[0]
        check(key == row["key"] and row["stage"] == independently_stage(study, doc)
              and doc["response_stage"] == ("ok" if call["reason"] == "stop" else "truncated")
              and doc.get("text_sha") == call.get("text_sha")
              and all(row.get(c) == call.get(c) for c in COSTS), "verdict, text or cost " + key)
        states = doc["states"]
        if study == "natural":
            for field, keys in [("adjacent", ["near"]), ("invalid", ["bad", "far"])]:
                check(row[field] == [states[k]["boundary"] for k in keys], "boundary " + key)
            trace = doc.get("trace", {}).get("placements", [])
            if "connected" in row:
                check(row.get("selected") is True and row["connected"] is any(p["outputs"] for p in trace),
                      "static connection " + key)
            operations.update(p["connection"] for p in trace)
            for state in states.values():
                for position in state.get("placements", []):
                    if not position["spans"]:
                        operations["span_unavailable"] += 1
                    for span in position["spans"]:
                        operations[{True: "size_same", False: "size_different",
                                    None: "size_unknown"}[span["size_match"]]] += 1
                        if span["direction"] == "-":
                            operations["negative_sweep"] += 1
        else:
            for state in states.values():
                coord = None if "error" in state else abs(state["start"] - state["truth"]["start"]) <= 1e-9
                if "error" not in state and key.endswith("-operator"):
                    truth = state["truth"]
                    spec = call["relation"]
                    operands = state["operands"][0]
                    copied = (all(spec[k] == truth[k] for k in ("axis", "align"))
                              and all(abs(operands[k]-truth[k]) <= 1e-9 for k in ("base", "offset", "size")))
                    check(state["copied"] is copied, "relation transcription " + key)
                check(state["coordinate"] is coord and state["ok"] is (coord is True and state["copied"] is not False),
                      "diagnostic verdict " + key)
            coordinates[key] = all(s["coordinate"] is True for s in states.values()) if states else None
            check(doc.get("coordinates") is coordinates[key], "coordinate summary " + key)
        rows[key] = row
    return rows, coordinates, dict(operations)


def usage(rows, field):
    values = [r[field] for r in rows if field in r]
    return dict(known=len(values), total=sum(values) if values else None, median=median(values) if values else None)


def arm_summary(study, arm, rows, coordinates):
    n = len(rows)
    counts = Counter(r["stage"] for r in rows)
    stages = BASE + (["invalid", "cad", "readback"] if study == "natural" else [])
    measured = sum(r["stage"] in MEASURED for r in rows)
    summary = dict(n=n, sent_confirmed=n, sent_uncertain=0, replies=n, final=counts["pass"],
                   stages={s: counts[s] for s in stages}, initial_measured=measured, initial_unreached=n-measured,
                   initial_passed=sum(r["stage"] in INITIAL for r in rows),
                   edits_passed=sum(r["stage"] in EDITED for r in rows),
                   usage={field: usage(rows, field) for field in COSTS})
    if study == "diagnostic":
        diagnoses = Counter(r.get("diagnosis", "unresolved") for r in rows if r["stage"] != "pass")
        flags = [coordinates[r["key"]] for r in rows]
        summary.update(diagnoses={s: diagnoses[s] for s in ["expression", "relation", "conversion", "unresolved"]},
                       coordinate_only=dict(n=n, correct=flags.count(True), unknown=flags.count(None)))
    else:
        summary["first_saved"] = measured+counts["readback"]
        for name, error, size in [("invalid", "accepted", 2), ("adjacent", "rejected", 1)]:
            trials = Counter(s for r in rows for s in r[name])
            check(sum(trials.values()) == n*size, "boundary denominator " + name)
            summary[name] = dict(known_designs=n, assigned=n*size, reached=n*size-trials["unreached"],
                                 errors=trials[error], affected_designs=sum(error in r[name] for r in rows),
                                 **{k: trials[k] for k in ["accepted", "rejected", "other", "unreached"]})
        if arm == "operator":
            summary["operation"] = dict(n=n, selection_known=sum("selected" in r for r in rows),
                                        selected=sum(r.get("selected") is True for r in rows),
                                        connection_known=sum("connected" in r for r in rows),
                                        connected=sum(r.get("connected") is True for r in rows))
    return summary


def paired(population, direct, operator):
    a, b = set(direct), set(operator)
    check(a | b <= population, "unassigned outcome")
    return dict(n=len(population), direct=len(a), operator=len(b), delta=len(b)-len(a), both=len(a & b),
                recovered=len(b-a), lost=len(a-b), neither=len(population-(a | b)))


def results(study, groups, families):
    """Set algebra over (family, intent, seed) avoids matching across seeds."""
    units = set(product(families, INTENTS[study], SEEDS))
    success = {}
    for metric, accepted in [("initial", INITIAL), ("edits", EDITED), ("individual", {"pass"})]:
        hits = [units & {u for u, r in group.items() if r["stage"] in accepted} for group in groups]
        success[metric] = paired(units, *hits)
    if study == "natural":
        pairs = set(product(families, SEEDS))
        both = [{(f, s) for f, s in pairs if (f, "a", s) in h and (f, "b", s) in h} for h in hits]
        success["pairs"] = paired(pairs, *both)
        for label, rule in [("families_all", all), ("families_any", any)]:
            success[label] = paired(families, *[{f for f in families if rule((f, s) in h for s in SEEDS)}
                                               for h in both])
    return success


def reconstruct(rows, coordinates):
    metadata = dict(slots())
    check(rows.keys() == metadata.keys(), "missing assignment")
    summaries = {}
    for study in STUDIES:
        families = set(range(1, len(NAMES[study])+1))
        groups = {arm: {} for arm in ARMS}
        for key, row in rows.items():
            name, f, intent, seed, arm = metadata[key]
            if name == study:
                groups[arm][f, intent, seed] = row
        summary = results(study, groups.values(), families)
        summary["arms"] = {arm: arm_summary(study, arm, list(group.values()), coordinates)
                           for arm, group in groups.items()}
        summary["by_family"] = {str(f): results(study, groups.values(), {f}) for f in families}
        if study == "natural":
            summary["leave_one_out"] = {str(f): results(study, groups.values(), families-{f}) for f in families}
        summaries[study] = summary
    return summaries


def audit():
    root = RUN / "phase2"

    def load(path, digest=None):
        return json.loads(read(root / path, digest))

    completed = load("completed.json")
    result = completed["result"]
    check(completed["seal"] == SEAL and result["mode"] == "live", "requires completed p02")
    release = load("window/end.json", completed["release_sha256"])
    check(release["returned"] and release["monitor_ok"], "release unverified")
    frozen = json.loads(read(RUN / "phase1/freeze.json", SEAL))
    ledger = completed["p02"]
    ordered = frozen["ordered"]
    labels = [key for key, _, _ in ordered]
    check(len(labels) == 98 and labels[:2] == SETUP and set(labels[2:]) == set(dict(slots()))
          and ledger["states"] == dict.fromkeys(labels, "confirmed") and not ledger["hold"]
          and ledger["charged"] == frozen["budget"] == BUDGET
          and ledger["remaining"] == dict.fromkeys(BUDGET, 0), "not a complete run")
    calls = {}
    for (lane, entries), pins in zip([("pilot", ordered[:2]), ("main", ordered[2:])],
                                     ledger["journals"], strict=True):
        folder = root/"journal/live"/lane
        calls.update(receipts(entries, lane, pins, read(folder/"events.jsonl"),
                              read(root/"anchor/live"/lane/"heads.sha256"),
                              lambda i: read(folder / f"{i:03}.response")))

    primary = load("primary.json")
    reproduced = dict(different=[], equal=96, same_scores=True, same_summary=True)
    check(load("replay.json") == primary and result["replay"] == load("reproduction.json") == reproduced
          and set(primary["proofs"]) == set(labels[2:]), "incomplete reproduction")
    docs = {}
    for key in labels[2:]:
        proof = primary["proofs"][key]
        docs[key] = load(f"primary/evidence/{key}.json", proof)
        read(root / f"replay/evidence/{key}.json", proof)
    rows, coords, operations = measure_docs(docs, calls)
    metrics = reconstruct(rows, coords)
    rebuilt = dict(metrics=metrics, scores=list(rows.values()), coordinate_only=coords,
                   operations=operations, proofs=primary["proofs"])
    check(primary == rebuilt, "independent aggregation differs from scores")
    analysis = load("analysis.json", result["analysis_sha256"])
    read(root / "report.md", result["report_sha256"])
    check(analysis["mode"] == "live" and analysis["metrics"] == metrics and analysis["operations"] == operations
          and result["paired"] == metrics["natural"]["pairs"]
          and result["diagnostic"] == metrics["diagnostic"]["individual"]
          and analysis["replay"] == reproduced, "published metrics differ")
    for study in STUDIES:
        subset = [k for k in docs if k.startswith(study+"-")]
        for key, item in zip(subset, analysis["judgments"][study], strict=True):
            check(item["key"] == key and item["stage"] == rows[key]["stage"]
                  and item["proof"] == primary["proofs"][key], "judgment mismatch " + key)
    return metrics, docs, calls


def flag(val):
    return {True: "예", False: "아니요", None: "미확정"}[val]


def exports(metrics, docs, calls):
    metadata = dict(slots())
    tables = {
        "requests": [["연구", "과제", "의도", "시드", "조건", "요청 키", "본시험 순번", "최초 통과",
                      "유효 편집 통과", "최종 판정", "첫 실패 상태", "근거", "place 선택", "최종 입체 정적 연결",
                      "인접 유효 오거부", "무효 오수락", "입력 토큰", "출력 토큰", "요청 지연(ms)"]],
        "comparison": [["연구", "범위", "지표", "분모", "직접 성공", "연산 성공", "직접(%)", "연산(%)",
                        "연산−직접(%p)", "양쪽 성공", "회복", "손실", "양쪽 실패"]],
        "matched": [["연구", "과제", "시드", "의도", "직접 성공", "연산 성공", "비교", "직접 키", "연산 키"]],
        "costs": [["연구", "조건", "전송", "수신", "단위", "관측 건수", "합계", "중앙값"]],
        "boundaries": [["조건", "경계", "배정", "도달", "미도달", "수락", "거부", "기타",
                        "오수락 또는 오거부", "영향 설계 수"]],
        "states": [["요청 키", "상태", "구분", "선행 상태", "입력(mm)", "도달", "재개방 완료", "상태 통과",
                    "판정", "수락·거부", "명시 거부로 전환된 비교", "실측 불일치 수"]],
        "failures": [["요청 키", "최초 실패 단계", "상태", "상태 판정", "상세 근거", "입체",
                      "측정 항목", "단위", "실측", "기대", "실측−기대", "허용 절대차"]],
        "diagnostic": [["요청 키", "상태", "기대 시작(mm)", "계산 시작(mm)", "차이(mm)", "좌표 일치",
                        "관계 전사", "통과", "진단"]],
        "place": [["요청 키", "상태", "유효성 구분", "표현 경로", "정적 연결", "축", "정렬", "기준",
                   "부호 거리", "크기", "기록 시작", "인수 재계산 시작", "기록−재계산(mm)"]],
    }
    tags = dict(individual="개별 최종", initial="최초", edits="유효 편집", pairs="두 의도 동시",
                families_any="한 시드 이상 동시 성공한 종류", families_all="모든 시드 동시 성공한 종류")
    for study, title in STUDIES.items():
        result, names = metrics[study], NAMES[study]
        for cohort, group in [("전체", result),
                              *((name, result["by_family"][str(i)]) for i, name in enumerate(names, 1)),
                              *((names[int(k)-1]+" 제외", v) for k, v in result.get("leave_one_out", {}).items())]:
            for tag, label in tags.items():
                if tag in group:
                    r = group[tag]
                    rates = [round(100*r[k]/r["n"], 4) for k in ("direct", "operator", "delta")]
                    tables["comparison"].append([title, cohort, label, r["n"], r["direct"], r["operator"],
                                                 *rates, r["both"], r["recovered"], r["lost"], r["neither"]])
        for arm, a in result["arms"].items():
            if study == "natural":
                for k, text in [("invalid", "무효"), ("adjacent", "인접 유효")]:
                    b = a[k]
                    tables["boundaries"].append([ARMS[arm], text, b["assigned"], b["reached"], b["unreached"],
                                                  b["accepted"], b["rejected"], b["other"], b["errors"],
                                                  b["affected_designs"]])
            for k, label in zip(COSTS, ["입력 토큰", "출력 토큰", "요청 지연(ms)"]):
                c = a["usage"][k]
                tables["costs"].append([title, ARMS[arm], a["sent_confirmed"], a["replies"], label,
                                        c["known"], c["total"], c["median"]])
        for (f, name), seed in product(enumerate(names, 1), SEEDS):
            for intents in ([["a"], ["b"], ["a", "b"]] if study == "natural" else [["single"]]):
                ids = [[f"{study}-{f}-{i}-{seed}-{arm}" for i in intents] for arm in ARMS]
                success = tuple(all(docs[key]["row"]["stage"] == "pass" for key in keys) for keys in ids)
                tables["matched"].append([title, name, seed, "두 의도 동시" if len(intents) == 2 else intents[0],
                                          *map(flag, success), OUTCOMES[success], *(" / ".join(k) for k in ids)])

    for n, (key, doc) in enumerate(docs.items(), 1):
        study, f, intent, seed, arm = metadata[key]
        row = doc["row"]
        stage = row["stage"]
        first = doc.get("first", "")
        state = doc["states"].get(first, {})
        reason = doc.get("reason") or state.get("reason") or state.get("status") or row.get("diagnosis", "")
        op = study == "natural" and arm == "operator"
        tables["requests"].append([
            STUDIES[study], NAMES[study][f-1], intent, seed, ARMS[arm], key, n, flag(stage in INITIAL),
            flag(stage in EDITED), STAGES[stage], first, reason, flag(row.get("selected")) if op else "",
            flag(row.get("connected")) if op and row.get("selected") is not False else "",
            row["adjacent"].count("rejected") if "adjacent" in row else "",
            row["invalid"].count("accepted") if "invalid" in row else "", *(row.get(c) for c in COSTS)])
        if stage == "submission" and not any(s.get("status") != "unreached" for s in doc["states"].values()):
            tables["failures"].append([key, STAGES[stage], first, doc.get("issue"), reason] + [""]*7)
        if study == "diagnostic":
            for step in PROBES:
                s = doc["states"].get(step, {})
                lo, value = s.get("truth", {}).get("start"), s.get("start")
                tables["diagnostic"].append([key, step, lo, value, value-lo if value is not None else "",
                                             flag(s.get("coordinate")),
                                             flag(s.get("copied")) if arm == "operator" else "",
                                             flag(s.get("ok")), s.get("diagnosis") or s.get("error")])
                if s and not s["ok"]:
                    tables["failures"].append([key, STAGES[stage], step, s["diagnosis"], s.get("reason"),
                                               "", "시작 좌표", "mm", value, lo, value-lo if value is not None else "", 1e-9])
            continue
        trace = {item["path"]: item for item in doc.get("trace", {}).get("placements", [])}
        for step in STEPS:
            s = doc["states"][step]
            reached = s["status"] != "unreached"
            role = {"initial": "최초", "edit": "편집", "restore": "복원", "invalid": "무효",
                    "adjacent": "인접 유효"}.get(s.get("role"), "미도달")
            boundary = {"accepted": "수락", "rejected": "명시 거부", "other": "판정 불가",
                        "unreached": "미도달"}[s["boundary"]]
            tables["states"].append([key, step, role, s.get("parent"),
                                     ", ".join(f"{k}={v}" for k, v in s.get("inputs", {}).items()),
                                     flag(reached), flag(s.get("saved")) if reached else "",
                                     flag(s["passed"]) if reached else "", s["status"], boundary,
                                     ", ".join(s.get("flips", [])),
                                     len(s["discrepancies"]) if "discrepancies" in s else ""])
            if not s["passed"] and s["status"] != "unreached":
                prefix = [key, STAGES[stage], step, s["status"], s.get("reason")]
                if not s.get("discrepancies"):
                    tables["failures"].append(prefix + [""]*7)
                for d in s.get("discrepancies", []):
                    tables["failures"].append(prefix + [d["object"], d["label"], d["unit"], d["actual"], d["target"],
                                                       d["actual"]-d["target"], d["tolerance"]])
            for p in s.get("placements", []):
                spec = trace[p["path"]]
                axis, align = spec["raw"]["axis"], spec["raw"]["align"]
                recalc = p["base"] + p["offset"] - {"min": 0, "center": .5, "max": 1}[align]*p["size"]
                tables["place"].append([key, step, s["role"], p["path"], spec["connection"], axis, align,
                                        p["base"], p["offset"], p["size"], p["start"], recalc, p["start"]-recalc])
    for key, title in zip(SETUP, ["무생성 적재", "예비 생성"]):
        for field, label in zip(COSTS, ["입력 토큰", "출력 토큰", "요청 지연(ms)"]):
            value = calls[key].get(field)
            tables["costs"].append(["준비", title, 1, 1, label, int(value is not None), value, value])
    return tables


def csv_bytes(rows):
    def safe(cell):
        if isinstance(cell, str):
            text = " ".join(cell.replace("\x00", "").splitlines()).strip()
            if text.startswith(("=", "+", "-", "@")):
                return "'" + text
            return text
        return cell

    buf = StringIO(newline="")
    writer = csv.writer(buf)
    for row in rows:
        check(len(row) == len(rows[0]), "ragged CSV " + rows[0][0])
        writer.writerow([safe(cell) for cell in row])
    return buf.getvalue().encode("utf-8-sig")


def snapshot(metrics, docs, calls):
    tables = exports(metrics, docs, calls)
    files = {name+".csv": csv_bytes(rows) for name, rows in tables.items()}
    info = {name+".csv": dict(sha256=sha(files[name+".csv"]), records=len(rows)-1)
            for name, rows in tables.items()}
    placements = tables["place"][1:]
    natural = metrics["natural"]
    return files, dict(seal=SEAL, confirmed=len(calls), verified_evidence=len(docs),
                       primary=natural["pairs"], diagnostic=metrics["diagnostic"]["individual"],
                       families_any=natural["families_any"], families_all=natural["families_all"],
                       operation=natural["arms"]["operator"]["operation"],
                       exploratory_natural_place=dict(
                           states_with_operands=len({(r[0], r[1]) for r in placements}),
                           request_count=len({r[0] for r in placements}),
                           instance_count=len({(r[0], r[3]) for r in placements}),
                           instance_states=len(placements),
                           max_abs_mm=max((abs(r[-1]) for r in placements), default=None),
                           over_1e_9=sum(abs(r[-1]) > 1e-9 for r in placements)),
                       files=info)


def main():
    os.umask(0o077)
    files, summary = snapshot(*audit())
    folder = RUN / "operations/tables"
    check(folder.resolve() == folder and folder.parent.is_dir(), "missing or linked operations")
    folder.mkdir(mode=0o700, exist_ok=True)
    check(folder.is_dir() and folder.stat().st_uid == os.getuid() and not folder.stat().st_mode & 0o077,
          "nonprivate export")
    files["verification.json"] = json.dumps(summary, allow_nan=False, indent=2).encode()
    for name, data in files.items():
        path = folder / name
        if not path.exists():
            with path.open("xb") as f:
                f.write(data)
        check(read(path) == data, "refusing to replace " + name)
    print(json.dumps(summary, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
