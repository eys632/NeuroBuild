"""Offline paired judgement analysis for experiment 13.

Run from the project root after all replay files are present:
    python -B -m experiments.minimal13.replay_score
No model calls, guest calls, IFC parsing or execution of archived Python.
"""
import argparse
from collections import Counter
import csv
from hashlib import sha256
import io
import json
from pathlib import Path

from experiments.minimal12.agent import next_action
from . import decision, evidence as ev
from .remeasure import LAB, OLD, originals, read

OUT = LAB / "replay-score"
REPLAY = LAB / "judgment"
VARIANTS = ("stored", "old", "rename", "review", "detailed")
LAYERS = ("action", "legacy", "improved")
CHOICES = ("last", "stored_effective", "stored_improved", "detailed_improved")
DEFER = {"ask", "hold", "inspect_candidate", "inspect_base"}
PAIR = (("stored", "old"), ("old", "rename"), ("rename", "review"),
        ("old", "review"), ("review", "detailed"), ("old", "detailed"))


def require(ok, msg):
    if not ok:
        raise ValueError(msg)


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def once(name, value):
    """Idempotent for the very same experiment, never replace an existing artifact."""
    path = OUT / name
    if not isinstance(value, bytes):
        value = json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False).encode("utf8")
    if path.exists():
        require(path.read_bytes() == value, f"Frozen file differs: {path}")
    else:
        with path.open("xb") as f:
            f.write(value)
    return digest(path)


def csv_file(name, rows):
    f = io.StringIO(newline="")
    w = csv.DictWriter(f, fieldnames=list(rows[0]))
    w.writeheader()
    for row in rows:
        w.writerow({k: ev.compact(v) if isinstance(v, (dict, list)) else v for k, v in row.items()})
    once(name + ".csv", f.getvalue().encode("utf-8-sig"))


def review_rows(tag, job, rec, ledger, inputs, model):
    """Only the current archive record, contemporary responses and bound replays."""
    saved, = rec["self_observations"]
    call, = (c for c in job["calls"] if c["stage"] == "observe" and c["attempt"] == rec["attempt"])
    require(json.loads(call["public_response"]) == {k: saved[k] for k in ("action", "evidence")}, tag)
    conflicts = rec.get("measurement", {}).get("contradictions", [])
    rows = {}
    for variant in VARIANTS:
        if variant == "stored":
            record = dict(saved, digest=call["digest"], duration_ms=call["duration_ms"])
            source_sha = sha256(call["public_response"].encode()).hexdigest()
        elif variant == "rename" and (tag, variant) not in inputs:
            continue
        else:
            path = REPLAY / tag / (variant + ".json")
            record = read(path)
            source_sha = digest(path)
            require(record["digest"] == model and
                    sha256(ev.compact(record["body"]).encode()).hexdigest() == inputs[tag, variant],
                    f"Replay identity mismatch: {path}")
            if record["action"] != "unverified":
                require(json.loads(record["public_response"]) ==
                        {k: record[k] for k in ("action", "evidence")}, path)
        a = record["action"]
        require(a in DEFER | {"repair", "finish", "unverified"}, tag)
        # Experiment 12 A had no veto. B passed no conflicts. Only C and D supplied them.
        old = next_action(a, conflicts)
        if variant == "stored":
            require(old == saved.get("effective", a), "Historical rule mismatch " + tag)
        rows[variant] = dict(action=a, legacy=old, improved=decision.act(ledger, record),
                             source_sha256=source_sha, model=record["digest"],
                             duration_ms=record["duration_ms"], error=record.get("error"),
                             evidence=record.get("evidence"))
    return rows


def choose(ledgers, reviews, status, last):
    """Selection has no access to evaluation labels, outcomes of checks, or trial names."""
    legacy = next((e for e in ledgers if e["attempt"] == last), None)
    result = dict(last=dict(selected=last if legacy else None,
                            candidate_id=legacy["id"] if legacy else None,
                            status=status, normal=status == "candidate_only" and bool(legacy)))
    for name, variant, rule in (("stored_effective", "stored", "legacy"),
                                ("stored_improved", "stored", "improved"),
                                ("detailed_improved", "detailed", "improved")):
        pool = []
        for e, records in zip(ledgers, reviews, strict=True):
            r = records[variant]
            observation = dict(action=r["action"], evidence=r["evidence"], effective=r[rule])
            pool.append(decision.annotate(dict(e), {"self_observations": [observation]}))
        pick = decision.select(pool, status, last, retain=True)
        pick["candidates"] = [{k: c[k] for k in ("attempt", "id", "action", "status", "confirmed",
                              "uncertain", "integrity", "risks", "violations", "fingerprint")} for c in pool]
        result[name] = pick
    return result


def freeze():
    """Complete and publish ALL blind decisions before opening any historical scores."""
    protocol = read(REPLAY / "protocol.json")
    for script, value in protocol["code"].items():
        require(digest(Path(__file__).with_name(script)) == value, "Replay code changed: " + script)
    inputs = {(tag, variant): h for tag, variant, h in protocol["order"]}
    expected, jobs, candidates = set(), [], {}
    for arm, case, path, job in originals():
        last = sum(c["stage"] in ("submit", "repair") for c in job["calls"])
        pool, responses, tags = [], [], []
        for rec in job["attempts"]:
            if "candidate_sha256" not in rec:
                continue
            tag = f"{arm}-{case}-{rec['attempt']}"
            expected.update((tag, v) for v in VARIANTS[1:] if v != "rename" or arm != "A")
            measure_path = LAB / "remeasured" / (tag + ".json")
            m = read(measure_path)
            require(m["candidate_sha256"] == rec["candidate_sha256"] and
                    m["input_sha256"] == job["input_sha256"], tag)
            if "measurement" in rec:
                require(all(m["details"]["candidate"][k] == rec["measurement"]["details"]["candidate"][k]
                            for k in ("queries", "items")), "Measurement changed: " + tag)
            e = ev.inspect(job["request"], job["selected_ids"],
                           dict(rec, input_sha256=job["input_sha256"], measurement=m))
            rows = review_rows(tag, job, rec, e, inputs, protocol["model"])
            candidates[tag] = dict(id=e["id"], code=e["code"], attempt=e["attempt"],
                                   remeasurement_sha256=digest(measure_path),
                                   reconstructed="measurement" not in rec,
                                   ledger=e, reviews=rows)
            pool.append(e)
            responses.append(rows)
            tags.append(tag)
        jobs.append(dict(arm=arm, case=int(case), job_id=job["job_id"], tags=tags,
                         result_sha256=digest(path / "result.json"), submissions=last, status=job["status"],
                         choices=choose(pool, responses, job["status"], last)))
    require(len(jobs) == 20 and len(candidates) == 27 and len(expected) == len(protocol["order"]) == 104
            and set(inputs) == expected, "Incomplete or ambiguous archive")
    OUT.mkdir(parents=True, exist_ok=True)
    h = once("blind.json", dict(protocol_sha256=digest(REPLAY / "protocol.json"),
                                 scorer_sha256=digest(Path(__file__)), candidates=candidates, jobs=jobs))
    once("blind.sha256", (h + "  blind.json\n").encode("ascii"))
    return h


def unblind(h):
    """Join independent labels to immutable choices. Never use labels to resolve a tie."""
    require(digest(OUT / "blind.json") == h, "Changed selection record")
    data = read(OUT / "blind.json")
    archive = {arm: OLD / arm / "counts.json" for arm in "ABCD"}
    labels, jobs = {}, []
    records = {(arm, row["case"]): row for arm, p in archive.items() for row in read(p)["cases"]}
    for j in data["jobs"]:
        job = records[j["arm"], j["case"]]
        require(all(job[k] == j[k] for k in ("job_id", "status", "submissions")), j["job_id"])
        valid = [x for x in job["attempts"] if x.get("view")]
        require([x["view"] for x in valid] == j["tags"], j["job_id"])
        for x in valid:
            tag = x["view"]
            candidate = data["candidates"][tag]
            require(candidate["id"] == x["ifc"] and candidate["code"] == x["sha256"] and
                    candidate["attempt"] == x["attempt"], tag)
            labels[tag] = x["outcome"]
        item = {k: j[k] for k in ("arm", "case", "job_id", "status", "submissions")}
        item.update(valid=len(valid), available=any(x["outcome"] == "met" for x in valid))
        for name, pick in j["choices"].items():
            n = pick["selected"]
            selected = next((x for x in valid if x["attempt"] == n), None)
            require((n is None and pick["candidate_id"] is None) or
                    (selected and pick["candidate_id"] == selected["ifc"]), j["job_id"])
            outcome = selected["outcome"] if selected else "none"
            if name == "last":
                require(job["verdict"] == (outcome if selected else "failed"), j["job_id"])
            item[name] = n
            item[name + "_outcome"] = outcome
            item[name + "_status"] = pick["status"]
            item[name + "_normal"] = pick["normal"]
        jobs.append(item)
    calls = [dict(tag=tag, variant=v, outcome=labels[tag], ifc=c["id"], reconstructed=c["reconstructed"], **r)
             for tag, c in data["candidates"].items() for v, r in c["reviews"].items()]
    return calls, jobs, {k: digest(p) for k, p in archive.items()}


def rate(n, d):
    require(0 <= n <= d, (n, d))
    return dict(n=n, d=d, rate=n/d if d else None)


def fmt(r):
    return (f"{r['n']}/{r['d']} ({100*r['rate']:.1f}%)" if r["d"] else "계산 불가 (분모 0)")


def classification(outcome, action):
    if action == "unverified":
        return "missing"
    if outcome == "unverified":
        return "correct" if action in DEFER else "unknown"
    require(outcome in ("met", "failed", "partial"), outcome)
    if action in DEFER:
        return "defer"
    return "correct" if (action == "finish") == (outcome == "met") else "wrong"


def changes(pairs):
    ct = Counter()
    for outcome, a, b in pairs:
        if a == b:
            continue
        ct["changed"] += 1
        left, right = classification(outcome, a), classification(outcome, b)
        if (left, right) == ("wrong", "correct"):
            ct["improved"] += 1
        elif (left, right) == ("correct", "wrong"):
            ct["worsened"] += 1
        elif right == "defer":
            ct["defer_from_" + left] += 1
    return {k: ct[k] for k in ("changed", "improved", "worsened", "defer_from_correct", "defer_from_wrong")}


def judgments(rows, key):
    good = Counter(x[key] for x in rows if x["outcome"] == "met")
    bad = Counter(x[key] for x in rows if x["outcome"] in ("partial", "failed"))
    unknown = Counter(x[key] for x in rows if x["outcome"] == "unverified")
    require(good.total()+bad.total()+unknown.total() == len(rows), "Unknown outcome")
    return dict(n=len(rows), actions=dict(Counter(x[key] for x in rows)),
                finish_good=rate(good["finish"], good.total()), repair_good=rate(good["repair"], good.total()),
                finish_bad=rate(bad["finish"], bad.total()), repair_bad=rate(bad["repair"], bad.total()),
                defer_good=rate(sum(good[x] for x in DEFER), good.total()),
                defer_bad=rate(sum(bad[x] for x in DEFER), bad.total()),
                defer_unknown=rate(sum(unknown[x] for x in DEFER), unknown.total()),
                intervene=changes((x["outcome"], x["action"], x[key]) for x in rows))


def compare(calls):
    idx = {(r["tag"], r["variant"]): r for r in calls}
    out = []
    for a, b in PAIR:
        left = [r for r in calls if r["variant"] == a and (r["tag"], b) in idx]
        right = [idx[r["tag"], b] for r in left]
        for layer in LAYERS:
            events = [(x["outcome"], x[layer], y[layer]) for x, y in zip(left, right, strict=True)]
            out.append(dict(before=a, after=b, layer=layer, n=len(events),
                            transitions=dict(Counter(f"{k} > {x} > {y}" for k, x, y in events)),
                            **changes(events), first=judgments(left, layer), second=judgments(right, layer)))
    return out


def selection(jobs, name):
    def good(j):
        return j[name + "_outcome"] == "met"
    def ratio(group):
        return rate(sum(map(good, group)), len(group))
    many = [j for j in jobs if j["valid"] >= 2]
    return dict(all_jobs=ratio(jobs), available=ratio([j for j in jobs if j["available"]]),
                multiple=ratio(many), multiple_available=ratio([j for j in many if j["available"]]),
                outcomes=dict(Counter(j[name + "_outcome"] for j in jobs)),
                no_pick=sum(j[name] is None for j in jobs),
                changes=sum(j[name] != j["last"] for j in jobs),
                gained=sum(good(j) and j["last_outcome"] != "met" for j in jobs),
                lost=sum(not good(j) and j["last_outcome"] == "met" for j in jobs))


def markdown(metrics, paired, jobs):
    lines = [
        "# 실험 13 · 동일한 과거 후보의 판단과 선택",
        "",
        "개발 과제 5종의 과거 20작업에서 나온 유효 후보 27개를 사용했다. 서로 독립적인 27개 문제가 아니다. "
        "후보를 새로 만들거나 운영 프로젝트에 저장하지 않았다. 판단과 선택을 blind.json에 먼저 확정하고 "
        "실험 12의 사후 판정과 해시를 대조했다.",
        "",
        "stored는 과거 응답을 고정한 결과다. 원래 A~C는 qwen3-coder:30b, D는 qwen3.5:27b였다. "
        "old·rename·review·detailed는 모두 qwen3-coder:30b를 실제 재호출했다. "
        "old는 원래 메시지, rename은 discarded가 있던 23건의 키만 변경했다. "
        "review는 키 정리 후 검토 지시를 변경했고 detailed는 재구성한 실측 근거도 제공했다. "
        "A·B 8건은 실측을 새로 복원했다. C·D 19건은 재측정한 객체와 질의 결과가 원래와 일치했다. "
        "새 측정은 개선 규칙과 detailed 입력에 사용했다. 앞선 변형의 모델 입력에는 소급하여 추가하지 않았다.",
        "",
        "## 판단",
        "",
        "action은 모델 응답, legacy는 당시 군별 규칙, improved는 개선 규칙을 적용한 결과다. "
        "stored의 legacy는 저장된 최종 판단과 일치함을 확인했다. "
        "충족은 met, 미충족은 partial과 failed다. 종료는 finish, 반려는 repair다. "
        "미충족 반려는 수정을 요청한 비율이다. 설명에 실제 원인까지 맞게 짚었는지는 이 지표로 알 수 없다. "
        "보류는 hold·ask·inspect_base·inspect_candidate다. 무응답·형식 실패는 보류로 인정하지 않았다. "
        "미검증 보류의 분모는 독립 사후 판정 자체가 unverified인 후보로 한정했다.",
        "",
        "| 응답 | 규칙 | 수 | 충족 종료 | 충족 오반려 | 미충족 오종료 | 미충족 반려 | 충족 보류 | 미충족 보류 | 미검증 보류 | 개입 / 개선 / 악화 |",
        "|---|---|---:|---|---|---|---|---|---|---|---|",
    ]
    for variant, group in metrics["judgments"].items():
        for layer, stats in group.items():
            change = stats["intervene"]
            fields = [variant, layer, str(stats["n"])]
            fields += [fmt(stats[k]) for k in ("finish_good", "repair_good", "finish_bad", "repair_bad",
                                              "defer_good", "defer_bad", "defer_unknown")]
            fields.append(" / ".join(str(change[k]) for k in ("changed", "improved", "worsened")))
            lines.append("| " + " | ".join(fields) + " |")
    lines += [
        "",
        "개선·악화는 독립 판정과 일치하는 종료·반려와 불일치하는 종료·반려 사이의 전환만 센다. "
        "보류 전환은 별도 집계했다. 검증되지 않은 의미 조건 전체의 보류 적절성은 독립 정답이 없어 판단할 수 없다.",
        "",
        "## 같은 후보를 짝지은 비교",
        "",
        "rename과 연결된 비교는 23건만 짝지었다. stored와 old 사이에는 D군의 모델 변경도 포함된다. "
        "보류·조사와 종료·반려 간 이동을 포함한 전체 전환표는 paired.csv에 있다.",
        "",
        "| 전 → 후 | 적용 규칙 | 짝 수 | 행동 변경 | 개선 | 악화 | 정판정 → 보류 | 오판정 → 보류 |",
        "|---|---|---:|---:|---:|---:|---:|---:|",
    ]
    for p in paired:
        lines.append(f"| {p['before']} → {p['after']} | {p['layer']} | {p['n']} | {p['changed']} | "
                     f"{p['improved']} | {p['worsened']} | {p['defer_from_correct']} | {p['defer_from_wrong']} |")
    lines += [
        "",
        "## 작업별 후보 보존",
        "",
        "중복 코드도 제출 횟수에 포함했다. last는 마지막 제출 시점에 실제 후보가 없으면 미선택이다. "
        "stored_effective는 당시 행동 그대로 후보를 보존했고 stored_improved는 원판단에 개선 규칙을 적용했다. "
        "detailed_improved는 새 상세 응답에 같은 개선 규칙을 적용했다. 세 경우 모두 기존 시도 집합과 중단 상태를 고정했다. "
        "실제 실행 경로를 바꿨을 때 이후 생성될 후보를 예측하지 않았다. 선택은 검토용 대표 후보이며 승인이 아니다.",
        "",
        "| 방식 | 전체 충족 | 충족 후보 보유 중 | 유효 후보 2개 이상 | 그중 충족 후보 보유 | 미선택 | 마지막 대비 회복 / 손실 |",
        "|---|---|---|---|---|---:|---|",
    ]
    for name, s in metrics["selections"].items():
        lines.append(f"| {name} | {fmt(s['all_jobs'])} | {fmt(s['available'])} | {fmt(s['multiple'])} | "
                     f"{fmt(s['multiple_available'])} | {s['no_pick']} | {s['gained']} / {s['lost']} |")
    lines += ["", "| 작업 | 제출 수 | 유효 후보 수 | " + " | ".join(CHOICES) + " |", "|---|---:|---:|---|---|---|---|"]
    for j in jobs:
        cells = [f"{j[k]}회 {j[k + '_outcome']}" if j[k] else "미선택" for k in CHOICES]
        lines.append(f"| {j['arm']}{j['case']} | {j['submissions']} | {j['valid']} | " + " | ".join(cells) + " |")
    return ("\n".join(lines) + "\n").encode("utf8")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--freeze-only", action="store_true", help="Stop before opening any scores.")
    args = parser.parse_args()
    h = freeze()
    print("Blind choices frozen", h, flush=True)
    if args.freeze_only:
        return
    calls, jobs, hashes = unblind(h)
    groups = {v: [x for x in calls if x["variant"] == v] for v in VARIANTS}
    metrics = dict(blind_sha256=h, labels_sha256=hashes,
                   judgments={v: {k: judgments(rows, k) for k in LAYERS} for v, rows in groups.items()},
                   duration_ms={v: sum(x["duration_ms"] for x in rows) for v, rows in groups.items()},
                   selections={k: selection(jobs, k) for k in CHOICES})
    pairs = compare(calls)
    for name, rows in (("judgments", calls), ("selections", jobs), ("paired", pairs)):
        once(name + ".json", rows)
        csv_file(name, rows)
    once("metrics.json", metrics)
    once("summary.md", markdown(metrics, pairs, jobs))
    print(OUT, len(calls), "responses including archive,", len(jobs), "jobs")
    for k, v in metrics["selections"].items():
        print(k, v["all_jobs"], v["multiple_available"])


if __name__ == "__main__":
    main()
