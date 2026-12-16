"""Read-only collection → sequential scoring and replay → private analysis.

The authorized caller owns the run lock and confirms GPU release first. No
transport or pilot callbacks enter either scoring pass.
"""

import time

import p02_paths as paths
import assess10
import breakdown
import cad10
import design10
import dispatch10
import session10
import stage10 as st
from stage10 import encode, preserve, require, sha


def fake_response(key):
    """Only for the disposable mock collector. No technical or pilot keys."""
    slots = {item["key"]: item for item in design10.schedule()}
    text = st.synthetic_response(slots[key])
    return encode(dict(model=dispatch10.MODEL, done=True, done_reason="stop",
                       message=dict(role="assistant", content=text)))


def _rate(value, total):
    return f"{value}/{total} ({100*value/total:.1f}%)" if total else "분모 없음"


def _matched(label, record):
    return (f'|{label}|{_rate(record["direct"], record["n"])}|{_rate(record["operator"], record["n"])}'
            f'|{record["both"]}|{record["recovered"]}|{record["lost"]}|{record["neither"]}|')


def _keys(rows):
    return ", ".join(rows) if rows else "없음"


def _usage(metrics):
    def describe(item):
        if not item["known"]:
            return "미관측"
        return f'{item["total"]:,.2f} / {item["median"]:,.2f} / {item["known"]}'

    labels = {"direct": "직접 작성", "operator": "연산 제공"}
    lines = ["", "## 단계별 통과와 호출 비용", "",
             "|자연어|배정|제출 실패|CAD 실패|재개방 실패|최초 실측 통과|유효 편집 통과|최종 통과|",
             "|---|---:|---:|---:|---:|---:|---:|---:|"]
    for arm, r in metrics["natural"]["arms"].items():
        failure = r["stages"]
        lines.append(f'|{labels[arm]}|{r["n"]}|{failure["submission"]}|{failure["cad"]}|'
                     f'{failure["readback"]}|{r["initial_passed"]}|{r["edits_passed"]}|{r["final"]}|')
    lines.extend(["", "|자연어 경계|상태 배정|도달|미도달|오수락 또는 오거부|해당 설계|",
                  "|---|---:|---:|---:|---:|---:|"])
    for arm, r in metrics["natural"]["arms"].items():
        for key, title in [("invalid", "무효"), ("adjacent", "인접 유효")]:
            b = r[key]
            lines.append(f'|{labels[arm]} {title}|{b["assigned"]}|{b["reached"]}|{b["unreached"]}|'
                         f'{b["errors"]}|{b["affected_designs"]}|')
    lines.extend(["", "토큰과 요청 지연은 합계 / 중앙값 / 관측 요청 수 순이다. 적재와 예비 호출은 제외했다.",
                  "", "|구분|전송 확인|전송 불명|수신|입력 토큰|출력 토큰|요청 지연(ms)|",
                  "|---|---:|---:|---:|---|---|---|"])
    for study, title in [("natural", "자연어"), ("diagnostic", "진단")]:
        for arm, r in metrics[study]["arms"].items():
            cost = "|".join(describe(r["usage"][f]) for f in ("tokens_in", "tokens_out", "latency_ms"))
            lines.append(f'|{title} {labels[arm]}|{r["sent_confirmed"]}|{r["sent_uncertain"]}|'
                         f'{r["replies"]}|{cost}|')
    return lines


def _report(analysis):
    """Render only fixed labels, assigned keys and aggregates, never model text."""
    natural, diag = (analysis["metrics"][name] for name in ("natural", "diagnostic"))
    primary = natural["pairs"]
    extra = analysis["exploratory"]
    op = natural["arms"]["operator"]["operation"]
    table = ["|지표|직접 작성|연산 제공|공동 성공|회복|손실|공동 실패|",
             "|---|---:|---:|---:|---:|---:|---:|"]
    title = ("모의 응답과 합성 관측 검산 전용 · 실제 성적 미측정" if analysis["mode"] == "mock"
             else "저장 응답의 독립 실측과 재현 결과")
    lines = [f"# 연구 10 · {title}", "", "## 자연어 설계", "",
             f'같은 종류와 시드의 두 의도를 모두 통과한 수의 차이는 연산 제공군 기준 '
             f'{primary["delta"]:+d}쌍({100*primary["delta"]/primary["n"]:+.1f}%p)이다. '
             "세 시드는 같은 설계의 반복이다. 연산 선택권과 추가 설명을 함께 제공한 효과를 관찰한다. "
             "여섯 설계 밖으로 일반화하거나 연산을 선택한 응답만으로 효과를 판단하지 않는다.", "",
             *table, _matched("주 지표 · 두 의도 동시", primary),
             _matched("개별 최종", natural["individual"]), _matched("최초", natural["initial"]),
             _matched("유효 편집", natural["edits"]),
             _matched("한 시드 이상 두 의도 성공한 종류", natural["families_any"]),
             _matched("모든 시드에서 두 의도 성공한 종류", natural["families_all"])]
    for number, group in natural["by_family"].items():
        lines.append(_matched(f"설계 {number} 동시", group["pairs"]))
        lines.append(_matched(f"설계 {number} 제외 동시", natural["leave_one_out"][number]["pairs"]))
    lines.extend(["", "회복은 연산 제공군만 성공한 경우, 손실은 직접 작성군만 성공한 경우다. "
                  "개별 사례의 원인을 확정하지 않는다.", "",
                  f'- 연산 제공군에서 `place` 선택은 {_rate(op["selected"], op["n"])}이며 '
                  f'선택 불명은 {op["n"]-op["selection_known"]}건이다.',
                  f'- 최종 입체까지의 정적 참조 연결은 {_rate(op["connected"], op["n"])}이며 '
                  f'선택한 응답 중에서는 {_rate(op["connected"], op["selected"])}이다. '
                  f'선택 후 연결 불명은 {op["selected"]-op["connection_known"]}건이다.',
                  f'- 연결과 최종 통과를 함께 확인한 응답은 {extra["connected_and_passed"]}건이다. '
                  "정적 경로는 연산 결과가 입체를 실제로 변화시켰는지까지 보장하지 않는다.",
                  "", "## 계산 진단", "",
                  "관계를 명시한 수치 진단은 자유로운 설계 관계 선택을 평가하지 않는다. 자연어 성적과 합산하지 않는다.",
                  "", *table, _matched("최초", diag["initial"]), _matched("편집 포함 최종", diag["individual"])])
    for number, group in diag["by_family"].items():
        lines.append(_matched(f"진단 {number} 최종", group["individual"]))
    for arm, label in zip(design10.ARMS, ["직접 작성", "연산 제공"]):
        coord = diag["arms"][arm]["coordinate_only"]
        lines.extend(["", f'{label}의 전 상태 좌표 일치는 {_rate(coord["correct"], coord["n"])}이며 '
                      f'미집계는 {coord["unknown"]}건이다. 직접식의 내부 관계 선택은 확인할 수 없다.'])
    lines.extend(_usage(analysis["metrics"]))
    lines.extend(["", "## 탐색적 분석", "",
                  "아래 항목은 동결 판정 및 주 지표에 영향을 주지 않는다. "
                  "자연어 설계의 대표 기준점·정렬·부호·크기와 다른 식도 같은 배치가 될 수 있다. "
                  "이동·경사·다른 구성으로 직접 대조할 수 없거나 원인이 겹치면 미확정으로 남긴다.",
                  "", "|비교한 응답 수 중 해당 차이가 한 번 이상 나타난 건수|자연어 대표 표현 차이|진단 명시 관계 차이|",
                  "|---|---:|---:|"])
    for field, label in [("axis", "축"), ("base", "기준점"), ("align", "정렬"),
                         ("offset", "거리"), ("direction", "거리 부호"), ("size", "크기")]:
        a, b = (extra["field_differences"][group].get(field, 0) for group in ("natural", "diagnostic"))
        lines.append(f"|{label}|{a}|{b}|")
    coverage = extra["operand_coverage"]
    lines.extend(["", f'자연어 연산 제공군 36건 중 {coverage.get("natural", 0)}건에서 '
                  "대응하는 축에 직접 연결한 직교 돌출의 인수를 한 상태 이상 대조했다. "
                  "벡터 축 충돌은 펼침 전에도 식별하므로 별도 포함했다. "
                  f'계산 진단 연산 제공군 12건 중 {coverage.get("diagnostic", 0)}건에서 축 또는 관계를 대조했다. '
                  "해석할 수 없는 항목은 미확정이며 같은 응답에서 여러 차이가 관측될 수 있다.",
                  "", "### 위치와 실제 형상", "",
                  "첫 실패 상태에서 핵심 사각 돌출의 한 축 명령 구간은 모두 요구와 일치했으나 "
                  "독립 형상 판정을 통과하지 못한 조립 오류 후보는 다음과 같다. 다른 축·절삭·접합 등 세부 원인은 "
                  "개별 실측 근거로 확인해야 한다.", "", _keys(extra["assembly_candidates"]), "",
                  "### 최초 통과 후 유효 편집 실패", "", _keys(extra["valid_edit_losses"]), "",
                  "### 직접 작성 성공 후 연산 제공에서 잃은 개별 설계", "",
                  _keys([p["keys"][1] for p in analysis["comparisons"]["natural"] if p["outcome"] == "lost"]),
                  "", "## 검산 자료", "",
                  "최초와 재현의 요청별 증거 96건과 전체 집계가 일치했다. "
                  "analysis.json에는 두 연구의 개별 판정·쌍별 비교·단계별 실패·경계 조건·토큰 수와 요청 지연을 담았다. "
                  "primary 및 replay의 evidence 하위 파일에는 상태별 수치와 측정 근거가 있다.", ""])
    return "\n".join(lines)


def finish(root, rows, allowed, *, mock=False, reread):
    """Reopen a signed collection separately for each pass. Never convert tool errors into design failures."""
    require(type(mock) is bool and root.resolve(strict=True) == root, "invalid scoring root")
    if mock:
        require(root.parent == paths.P02/"phase1/tmp", "mock evidence outside scratch folder")
    else:
        require(root == paths.P02/"phase2", "live scoring folder")
    require(callable(reread) and allowed(), "inactive scoring window")
    session10.hold_check(rows)
    require(list(rows) == [s["key"] for s in design10.schedule()]
            and all(row["state"] == "confirmed" for row in rows.values()), "incomplete confirmed rows")
    digest = sha(encode(rows))
    preserve(root/"collection.sha256", digest.encode())

    def gated(*args, **kwargs):
        require(allowed(), "exclusive authorization ended before CAD job")
        return cad10.run(*args, **kwargs)

    def progress(*args):
        require(allowed(), "scoring interrupted")
        if not mock:
            st.progress(*args)

    timing = {}
    for name in ("primary", "replay"):
        require(allowed(), "scoring interrupted before "+name)
        saved = reread()
        require(saved == rows and sha(encode(saved)) == digest, "changed collection before "+name)
        summary = root/(name+".json")
        if not summary.exists():
            start = time.monotonic_ns() if not mock else None
            result = assess10.score(saved, root/name, assess10.simulated if mock else gated,
                                    progress, st.checkpoint)
            preserve(summary, encode(result))
            if not mock:
                preserve(root/(name+"-time.json"), encode(dict(elapsed_ns=time.monotonic_ns()-start)))
        session10.saved_report(root, name)
        if not mock:
            path = root/(name+"-time.json")
            timing[name] = session10.read(path)["elapsed_ns"] if path.exists() else None
    if not mock:
        preserve(root/"timing.json", encode(dict(assessment_ns=timing)))
    primary = session10.saved_report(root, "primary")
    replay = st.compare(primary, session10.saved_report(root, "replay"))
    preserve(root/"reproduction.json", encode(replay))
    require(replay["same_summary"] and replay["equal"] == 96, "disagreement saved, analysis held")
    docs = {k: session10.read(root/"primary/evidence"/(k+".json")) for k in primary["proofs"]}
    analysis = breakdown.analyze(primary, docs, rows)
    analysis.update(mode="mock" if mock else "live", collection_sha256=digest, replay=replay)
    detail = preserve(root/"analysis.json", encode(analysis))
    report = preserve(root/"report.md", _report(analysis).encode())
    return dict(mode=analysis["mode"], replay=replay, collection_sha256=digest,
                analysis_sha256=detail, report_sha256=report,
                paired=primary["metrics"]["natural"]["pairs"],
                diagnostic=primary["metrics"]["diagnostic"]["individual"])
