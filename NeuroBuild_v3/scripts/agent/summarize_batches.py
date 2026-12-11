"""Audit completed local trials and report immutable evidence without model or VM access.

Run from the project root, with an optional batch UUID. Only the metrics directory
is written. No source, content, model traces, requests or free-form errors are
copied to reports. SHA-256 checks establish consistency, not digital signatures.
"""

import argparse
from collections import Counter, defaultdict
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import sqlite3
import sys
from uuid import uuid4


ROOT = Path(__file__).resolve().parents[2]
DATA = ROOT / "runtime" / "autonomous"
METRICS = DATA / "metrics"
SANDBOX = ROOT / "runtime" / "sandbox"
GUEST = SANDBOX / "runs"
BYTE_LIMIT = 64 * 1024


def digest(data):
    return hashlib.sha256(data).hexdigest()


def canonical(value):
    return isinstance(value, str) and bool(re.fullmatch(r"[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}", value))


def read_json(path):
    return json.loads(path.read_bytes())


def sha_file(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def write_report(path, data):
    temporary = path.with_name(path.name + "." + uuid4().hex + ".tmp")
    temporary.write_bytes(data)
    os.replace(temporary, path)


def percent(numerator, denominator):
    return round(100 * numerator / denominator, 2) if denominator else None


def fraction(numerator, denominator):
    return f"{numerator}/{denominator} ({percent(numerator, denominator):g}%)" if denominator else "해당 없음"


def model_metrics(calls):
    total = sum(row["eval_count"] for row in calls)
    nanoseconds = sum(row.get("eval_duration") or 0 for row in calls)
    sizes = [row["vram_bytes"] for row in calls if row.get("vram_bytes") is not None]
    ram = [row["ram_used"] for row in calls if row.get("ram_used") is not None]
    return {
        "calls": len(calls), "prompt_tokens": sum(row.get("prompt_tokens") or 0 for row in calls),
        "generated_tokens": total, "model_ms": sum(row.get("duration_ms", 0) for row in calls),
        "load_ms": round(sum(row.get("load_ns") or 0 for row in calls) / 1e6, 2),
        "eval_tokens_per_second": round(1e9 * total / nanoseconds, 2) if nanoseconds else None,
        "max_vram_bytes": max(sizes, default=None), "peak_host_ram_used_bytes": max(ram, default=None),
        "partial_gpu_residency_calls": sum(row.get("resident_bytes", 0) > row.get("vram_bytes", 0)
                                           for row in calls if row.get("vram_bytes") is not None),
        "contexts": sorted({row["context_length"] for row in calls if row.get("context_length")}),
        "stop_reasons": dict(Counter(row["done_reason"] for row in calls)),
        "stages": dict(Counter(row["stage"] for row in calls)),
        "think_false_requests": sum(row.get("think_requested") is False for row in calls),
        "thinking_field_present": sum(bool(row.get("thinking_field_present")) for row in calls),
    }


def artifact(job_id, expected, issues, prefix):
    if not canonical(job_id):
        issues.append(prefix + "_id")
        return {}
    folder = GUEST / job_id
    meta = read_json(folder / "result.json")
    if meta["job_id"] != job_id:
        issues.append(prefix + "_identity")
    if expected:
        if (meta.get("status") != "succeeded" or meta["verification"]["status"] != "passed"
                or meta.get("artifact_available") is not True or
                meta["file_hashes"].get("candidate.ifc") != expected or
                sha_file(folder / "candidate.ifc") != expected or
                sha_file(folder / "scene.json") != meta["file_hashes"].get("scene.json")):
            issues.append(prefix + "_artifact")
    return meta


def submission(public, structured):
    if structured:
        return json.loads(public)["code"].encode()
    block = re.fullmatch(r"\s*\x60{3}(?:python|py)?[ \t]*\r?\n(.*?)\r?\n\x60{3}\s*", public, re.I | re.S)
    return (block[1] + "\n").encode() if block and public.count("\x60" * 3) == 2 else None


def audit_attempt(path, batch, fixture, result, attempt, events):
    index = attempt["attempt"]
    source = (path / f"code-{index}.py").read_bytes()
    issues = []
    expected = digest(source)
    code_events = [data for tag, data in events if tag == "code"]
    if (expected != attempt["code_sha256"] or len(code_events) != 1 or
            code_events[0]["source"].encode() != source or code_events[0]["code_sha256"] != expected):
        issues.append("submission_hash")
    replay = batch.get("replay_source") if index == 1 else None
    if replay:
        if not canonical(replay) or sha_file(ROOT / "runtime/agent-experiments" / replay / "code.py") != expected:
            issues.append("replay_hash")
    else:
        calls = [c for c in result["calls"] if c["attempt"] == index and c["stage"] in ("submit", "repair")]
        if not calls or submission(calls[-1]["public_response"], result.get("structured")) != source:
            issues.append("public_submission")
    linked = source
    if attempt.get("library_hash"):
        library = (path.parent / "source/backend/agent_probes/bimkit.py").read_text(encoding="utf-8").encode()
        linked = (path / f"executed-{index}.py").read_bytes()
        if (digest(library) != attempt["library_hash"] or attempt["library_hash"] != result.get("library_hash")
                or linked != library + b"\n# Model submission follows\n" + source):
            issues.append("linked_library")
    if digest(linked) != attempt.get("executed_sha256", expected) or len(linked) > BYTE_LIMIT:
        issues.append("linked_hash")
    run = attempt.get("runner") or {}
    verdict = attempt.get("validation") or {}
    sha = attempt.get("candidate_sha256")
    execution = [data for kind, data in events if kind == "execution"]
    validations = [data for kind, data in events if kind == "validation"]
    if execution != ([run] if run else []) or validations != ([verdict] if verdict else []):
        issues.append("event_result_binding")
    if run:
        producer = artifact(run["job_id"], sha, issues, "producer")
        if any(producer.get(key) != value for key, value in run.items()):
            issues.append("producer_metadata")
    structure = bool(run and run.get("status") == "succeeded" and run["verification"]["status"] == "passed")
    exit_ok = bool(run and run["verification"]["status"] in ("failed", "passed"))
    checker = verdict.get("checker_job_id")
    if verdict and not (verdict.get("evaluation_error") or verdict.get("unverified")):
        if not sha or not structure or not checker or checker == run["job_id"]:
            issues.append("independent_checker")
        else:
            raw = artifact(checker, sha, issues, "checker")
            lines = [line.removeprefix("NB_REQUIREMENTS=") for line in raw["stdout"].splitlines()
                     if line.startswith(("NB_REQUIREMENTS=", "{"))]
            measured = json.loads(lines[0]) if len(lines) == 1 else {}
            for field in ("checks", "measurements", "input_sha256", "candidate_sha256"):
                if measured.get(field) != verdict.get(field):
                    issues.append("checker_" + field)
            if (verdict["candidate_sha256"] != sha or verdict["input_sha256"] != fixture["input_sha256"]
                    or verdict["checker_sha256"] != fixture["checker_sha256"]):
                issues.append("validation_identity")
    checks = verdict.get("checks", {})
    independent = bool(checks and all(v is True for v in checks.values()) and not verdict.get("unverified")
                       and not verdict.get("evaluation_error") and structure and sha and checker)
    if independent != verdict.get("passed", False):
        issues.append("independent_verdict")
    errors = re.findall(r"(?m)^([A-Za-z]+(?:Error|Exception)):", run.get("stderr", ""))
    review = attempt.get("review", {}).get("action")
    if review and review not in ("accept", "revise", "clarify"):
        issues.append("unknown_review")
    return {
        "attempt": index, "origin": "archive" if replay else "model", "status": attempt["status"],
        "code_sha256": expected, "executed_sha256": digest(linked), "library_sha256": attempt.get("library_hash"),
        "runner_job_id": run.get("job_id"), "runner_ms": run.get("duration_ms") or 0,
        "python_returned_candidate": exit_ok, "structural_pass": structure, "requirements_pass": independent,
        "review": review, "candidate_sha256": sha, "unchanged": bool(sha and sha == fixture["input_sha256"]),
        "checker_job_id": checker, "checker_ms": verdict.get("checker_duration_ms") or 0,
        "checker_sha256": verdict.get("checker_sha256"), "failed_checks": [k for k, v in checks.items() if not v],
        "resource_violation": run.get("resource_violation"), "exception": errors[-1] if errors else None,
        "issues": issues,
    }


def audit_job(folder, batch, row, database, model_calls):
    job_id, key = row["job_id"], row["case"]
    fixture = batch["fixtures"][key]
    path = folder / job_id
    result = read_json(path / "result.json")
    issues = []
    if (result["job_id"] != job_id or result["seed"] != row["seed"] or result["status"] != row["status"]
            or result["duration_ms"] != row["duration_ms"] or any(result[field] != fixture[field]
                for field in ("revision", "input_sha256", "request", "selected_ids", "conditions"))):
        issues.append("trial_identity")
    events = defaultdict(list)
    tools = Counter()
    callers = []
    probes = {}
    event_kinds = Counter()
    sql = "SELECT seq,revision,input_hash,role,recipient,kind,attempt,data FROM events WHERE job_id=? ORDER BY seq"
    for n, event in enumerate(database.execute(sql, (job_id,)), 1):
        seq, revision, sha, role, recipient, kind, index, data = event
        if seq != n or revision != fixture["revision"] or sha != fixture["input_sha256"]:
            issues.append("event_identity")
        obj = json.loads(data)
        events[index].append((kind, obj))
        event_kinds[kind] += 1
        if kind == "tool":
            tools[obj["name"]] += 1
            observed = obj["result"]
            if observed.get("input_sha256", sha) != sha or observed.get("revision", revision) != revision:
                issues.append("tool_revision")
            probe = observed.get("probe_job_id") or observed.get("probe")
            if probe and probe not in probes:
                metadata = artifact(probe, sha, issues, "probe")
                probes[probe] = metadata.get("duration_ms", 0)
            if observed.get("library_sha256") and observed["library_sha256"] != result.get("library_hash"):
                issues.append("tool_library_hash")
        if kind == "model":
            callers.append((role, obj))
        if kind == "finish" and obj["status"] != result["status"]:
            issues.append("terminal_state")
    if event_kinds["finish"] != 1 or [obj for _, obj in callers] != result["calls"]:
        issues.append("event_completeness")
    call_facts = []
    for i, (role, call) in enumerate(callers, 1):
        identity = batch.get("reviewer") if role == "review" else batch["model"]
        request_bytes = (path / f"call-{i}.json").read_bytes()
        request = json.loads(request_bytes)
        if (not identity or role not in ("design", "review") or
                identity["name"] != request["model"] or identity["name"] != call["name"] or
                identity["digest"] != call["digest"] or request["options"]["seed"] != row["seed"]):
            issues.append("model_identity")
        model_calls[role].append(call)
        call_facts.append({"role": role, "stage": call["stage"], "attempt": call["attempt"],
                           "model_digest": call["digest"], "request_sha256": digest(request_bytes),
                           "duration_ms": call["duration_ms"], "output_cap": request["options"]["num_predict"]})
    attempts = [audit_attempt(path, batch, fixture, result, a, events[a["attempt"]]) for a in result["attempts"]]
    first = bool(attempts and attempts[0]["requirements_pass"])
    passed = row["status"] == "passed"
    if passed and (not attempts or not attempts[-1]["requirements_pass"] or
                   (batch.get("reviewer") and attempts[-1]["review"] != "accept") or
                   any(result.get(k) != result["attempts"][-1].get(k)
                       for k in ("candidate_sha256", "code_sha256", "runner", "validation", "status"))):
        issues.append("unverified_success")
    if (len(attempts) > result.get("attempt_limit", 1) or
            [a["attempt"] for a in attempts] != list(range(1, len(attempts) + 1))):
        issues.append("attempt_budget")
    if any(a["issues"] for a in attempts):
        issues.append("attempt_evidence")
    calls = result["calls"]
    limits = result["limits"]
    if (len(calls) > limits["model_calls"] or sum(c["eval_count"] for c in calls) > limits["generated_tokens"]
            or sum(c["eval_count"] + (c["prompt_tokens"] or 0) for c in calls) > limits["total_tokens"]):
        issues.append("model_budget")
    return {
        "job_id": job_id, "case": key, "seed": row["seed"], "status": row["status"],
        "input_sha256": fixture["input_sha256"], "revision": fixture["revision"],
        "duration_ms": result["duration_ms"], "first_pass": first, "final_pass": passed,
        "recovered": passed and not first and len(attempts) > 1, "attempts": attempts,
        "events": dict(event_kinds), "tools": dict(tools), "cost": model_metrics(calls),
        "model_requests": call_facts, "probe_jobs_ms": probes, "result_sha256": sha_file(path / "result.json"),
        "repair_cost": model_metrics([c for c in calls if c["attempt"] > 1]),
        "issues": sorted(set(issues)),
    }


def counts(rows):
    attempts = [a for row in rows for a in row["attempts"]]
    n = len(rows)
    first = sum(row["first_pass"] for row in rows)
    passed = sum(row["final_pass"] for row in rows)
    recovered = sum(row["recovered"] for row in rows)
    repaired = sum(len(row["attempts"]) > 1 for row in rows)
    def any_stage(key):
        return sum(any(a[key] for a in row["attempts"]) for row in rows)
    repair_ms = sum(row["repair_cost"]["model_ms"] for row in rows) + sum(
        a["runner_ms"] + a["checker_ms"] for a in attempts if a["attempt"] > 1)
    return {
        "completed": n, "submitted_jobs": sum(bool(row["attempts"]) for row in rows),
        "vm_jobs": any_stage("runner_job_id"), "returned_candidate_jobs": any_stage("python_returned_candidate"),
        "structure_jobs": any_stage("structural_pass"), "first_pass": first, "final_pass": passed,
        "first_percent": percent(first, n), "final_percent": percent(passed, n),
        "initial_unmet": n - first, "recovered": recovered, "recovery_percent": percent(recovered, n - first),
        "resubmitted_jobs": repaired, "submissions": len(attempts),
        "vm_executions": sum(bool(a["runner_job_id"]) for a in attempts),
        "structure_passes": sum(a["structural_pass"] for a in attempts),
        "independent_passes": sum(a["requirements_pass"] for a in attempts),
        "unchanged_candidates": sum(a["unchanged"] for a in attempts),
        "resource_violations": sum(bool(a["resource_violation"]) for a in attempts),
        "total_job_ms": sum(row["duration_ms"] for row in rows),
        "total_runner_ms": sum(a["runner_ms"] for a in attempts),
        "total_checker_ms": sum(a["checker_ms"] for a in attempts),
        "extra_calls": sum(row["repair_cost"]["calls"] for row in rows),
        "extra_generated_tokens": sum(row["repair_cost"]["generated_tokens"] for row in rows),
        "extra_measured_ms": repair_ms, "extra_mean_per_request_ms": round(repair_ms / n, 2) if n else None,
        "outcomes": dict(Counter(row["status"] for row in rows)),
        "python_errors": dict(Counter(a["exception"] for a in attempts if a["exception"])),
        "failed_requirements": dict(Counter(name for a in attempts for name in a["failed_checks"])),
        "review_actions": dict(Counter(a["review"] for a in attempts if a["review"])),
        "tool_calls": dict(sum((Counter(row["tools"]) for row in rows), Counter())),
    }


def inspect_batch(folder):
    manifest = (folder / "batch.json").read_bytes()
    batch = json.loads(manifest)
    issues = []
    if batch["id"] != folder.name:
        issues.append("batch_id")
    sources = batch.get("sources", {})
    for name, expected in sources.items():
        path = (folder / "source" / name).resolve()
        if not path.is_relative_to(folder / "source") or not path.is_file() or sha_file(path) != expected:
            issues.append("source_hash")
    isolation = batch.get("isolation", {})
    smoke_path = SANDBOX / isolation.get("file", "")
    if (not re.fullmatch(r"phase1-smoke-[0-9a-f-]+\.json", smoke_path.name)
            or not smoke_path.is_file() or smoke_path.resolve().parent != SANDBOX
            or sha_file(smoke_path) != isolation.get("sha256") or read_json(smoke_path)["allPassed"] is not True):
        issues.append("isolation_evidence")
    fixtures = batch.get("fixtures", {})
    if sources:
        frozen = folder / "source" / "backend"
        knowledge = b"".join((frozen / name).read_bytes() for name in
                              ("agent_tools.py", "agent_guest_inspect.py", "agent_api_knowledge.py"))
        if digest(knowledge) != batch["knowledge"]:
            issues.append("tool_source_digest")
        baseline_checker = (frozen / "agent_probes" / "requirements.py").read_bytes()
    for key, fixture in fixtures.items():
        if not re.fullmatch(r"[A-Z][0-9]{0,3}", key) or sha_file(folder / f"{key}.ifc") != fixture["input_sha256"]:
            issues.append("fixture_hash")
        if sources:
            checker = baseline_checker
            if key[:1] in ("H", "V", "N"):
                checker += b"\n\n" + (frozen / "quality_probes" / "measure.py").read_bytes()
            if digest(checker) != fixture.get("checker_sha256"):
                issues.append("checker_version")
    plan = {(key, seed) for key in fixtures for seed in batch["seeds"]}
    actual = {(row["case"], row["seed"]) for row in batch["results"]}
    if not actual <= plan or len(actual) != len(batch["results"]) or (
            batch["status"] == "finished" and (plan != actual or not fixtures or not sources)):
        issues.append("incomplete_or_duplicate_trials")
    ids = [row["job_id"] for row in batch["results"]]
    if len(ids) != len(set(ids)):
        issues.append("reused_job_id")
    model_calls = defaultdict(list)
    jobs = []
    if batch["results"]:
        db_uri = (folder / "events.sqlite3").as_uri() + "?mode=ro"
        with sqlite3.connect(db_uri, uri=True, timeout=3) as db:
            db.execute("PRAGMA query_only=ON")
            if batch["status"] == "finished" and set(ids) != {x[0] for x in db.execute("SELECT DISTINCT job_id FROM events")}:
                issues.append("unbound_event_jobs")
            for row in batch["results"]:
                if not canonical(row["job_id"]):
                    raise ValueError("Noncanonical job ID")
                job = audit_job(folder, batch, row, db, model_calls)
                jobs.append(job)
                if job["issues"]:
                    issues.append("job_evidence")
    summary = counts(jobs)
    identities = {}
    for key, role in (("model", "design"), ("reviewer", "review")):
        if batch.get(key):
            identities[role] = {k: batch[key].get(k) for k in (
                "name", "digest", "quantization", "size_bytes", "ollama_version")}
    costs = {role: model_metrics(calls) for role, calls in model_calls.items()}
    return {
        "id": batch["id"], "label": batch.get("label"), "status": batch["status"],
        "snapshot_utc": datetime.now(timezone.utc).isoformat(), "started": batch["started"],
        "finished": batch.get("finished"), "manifest_sha256": digest(manifest),
        "planned": len(plan), "not_completed": sorted(plan - actual), "active": batch.get("active"),
        "issues": sorted(set(issues)), "verified_complete": batch["status"] == "finished" and not issues,
        "replay_source": batch.get("replay_source"), "sources_checked": len(sources),
        "frozen_source_sha256": sources, "isolation": isolation, "limits": batch["limits"], "options": batch["options"],
        "summary": summary, "model_identities": identities, "cost_by_role": costs,
        "per_case": {key: counts([job for job in jobs if job["case"] == key]) for key in fixtures},
        "jobs": jobs,
    }


def text_cell(value):
    return re.sub(r"[^0-9A-Za-z가-힣 ._:/+-]", "_", str(value))[:100]


def counters(data):
    return ", ".join(f"{text_cell(k)} {n}" for k, n in sorted(data.items())) or "없음"


def stage_counts(summary):
    n = summary["completed"]
    return (f'{summary["submitted_jobs"]} / {summary["vm_jobs"]} / {summary["returned_candidate_jobs"]} / '
            f'{summary["structure_jobs"]} | {fraction(summary["first_pass"], n)} | '
            f'{fraction(summary["final_pass"], n)} | {fraction(summary["recovered"],summary["initial_unmet"])}')


def markdown(report):
    batch_id = report["id"]
    info = report["summary"]
    integrity = "일치" if not report["issues"] else "불일치 · " + ", ".join(report["issues"])
    lines = [
        f'# {text_cell(report["label"])} · 실험 기록 대조',
        "",
        f'기록 시각 {report["snapshot_utc"]}. 상태 {report["status"]}, 계획 {report["planned"]}건 중 '
        f'{info["completed"]}건 종료. 해시 및 이벤트 대조 결과는 **{integrity}**. '
        f'[배치 원기록](../{batch_id}/batch.json) · [회차별 해시·측정값]({batch_id}.json) · [집계 해시]({batch_id}.sha256)',
        "",
        "| 과제 | 종료 | 제출 / VM / 후보 반환 / 구조 통과 | 최초 요구사항 통과 | 최종 통과 | 회복 |",
        "| --- | ---: | ---: | ---: | ---: | ---: |",
    ]
    for key, summary in [("전체", info), *report["per_case"].items()]:
        lines.append(f'| {key} | {summary["completed"]} | {stage_counts(summary)} |')
    lines.extend([
        "",
        "종료한 요청 전체를 분모로 계산한다. 한 단계에 여러 번 도달해도 요청별로 한 번만 집계한다. "
        "최초 통과는 첫 제출의 독립 검사, 최종 통과는 검토와 종료 상태를 포함한다. "
        "회복은 첫 검사 미통과 및 미제출 전체 중 다시 제출해 최종 통과한 비율이다. "
        "후보 반환은 브로커가 별도 IFC 검사까지 진행한 기록으로 확인한 하한이다.",
        "",
        f'종료 상태별 건수는 {counters(info["outcomes"])}. Python 예외는 {counters(info["python_errors"])}. '
        f'리뷰 결정은 {counters(info["review_actions"])}. 도구별 호출은 {counters(info["tool_calls"])}.',
        "",
        f'반복을 포함한 전체 제출 {info["submissions"]}회, VM 실행 {info["vm_executions"]}회, '
        f'구조 통과 {info["structure_passes"]}회, 요구사항 통과 {info["independent_passes"]}회. '
        f'원본과 같은 후보 {info["unchanged_candidates"]}개, 자원 제한 위반 {info["resource_violations"]}회. '
        f'격리 회귀와 소스 {report["sources_checked"]}개를 SHA-256으로 대조했다. 전자서명은 제공되지 않는다.',
        "",
        "| 역할 | 모델 · 양자화 | 호출 수 | 입력 / 생성 토큰 | 생성 tok/s | 호출 합계 s | 최대 상주 VRAM GiB |",
        "| --- | --- | ---: | ---: | ---: | ---: | ---: |",
    ])
    for role, metadata in report["model_identities"].items():
        c = report["cost_by_role"].get(role) or model_metrics([])
        vram = round(c["max_vram_bytes"] / 2**30, 3) if c["max_vram_bytes"] is not None else "미측정"
        designation = "설계" if role == "design" else "기획·검토"
        lines.append(f'| {designation} | {text_cell(metadata["name"])} · {text_cell(metadata["quantization"])} | '
                     f'{c["calls"]} | {c["prompt_tokens"]} / {c["generated_tokens"]} | '
                     f'{c["eval_tokens_per_second"] or "미측정"} | {c["model_ms"] / 1000:g} | {vram} |')
    lines.extend([
        "",
        f'요청 경과 시간의 합은 {info["total_job_ms"] / 1000:g}초, 코드 실행 {info["total_runner_ms"] / 1000:g}초, '
        f'요구사항 검사 {info["total_checker_ms"] / 1000:g}초다. 재제출 요청 {info["resubmitted_jobs"]}건, '
        f'두 번째 시도부터 모델 추가 호출 {info["extra_calls"]}회, 생성 {info["extra_generated_tokens"]}토큰, '
        f'추가 모델·실행·검사 시간 합계 {info["extra_measured_ms"] / 1000:g}초다. '
        '추가 시간에는 도구 조회와 대기 시간이 제외된다. VRAM은 Ollama가 호출 후 보고한 모델 상주량이다.',
        "",
        "| 과제 | 시드 | 상태 | 시도 | 경과 s | 대조 | 증거 |",
        "| --- | ---: | --- | ---: | ---: | --- | --- |",
    ])
    for job in report["jobs"]:
        job_id = job["job_id"]
        links = [f'[기록](../{batch_id}/{job_id}/result.json)']
        for attempt in job["attempts"]:
            n = attempt["attempt"]
            links.append(f'[코드{n}](../{batch_id}/{job_id}/code-{n}.py)')
            if attempt["library_sha256"]:
                links.append(f'[결합{n}](../{batch_id}/{job_id}/executed-{n}.py)')
            if attempt["candidate_sha256"] and canonical(attempt["runner_job_id"]):
                links.append(f'[IFC{n}](../../sandbox/runs/{attempt["runner_job_id"]}/candidate.ifc)')
            if canonical(attempt["checker_job_id"]):
                links.append(f'[판정{n}](../../sandbox/runs/{attempt["checker_job_id"]}/result.json)')
        lines.append(f'| {job["case"]} | {job["seed"]} | {text_cell(job["status"])} | {len(job["attempts"])} | '
                     f'{job["duration_ms"] / 1000:g} | {"불일치" if job["issues"] else "일치"} | {" · ".join(links)} |')
    return "\n".join(lines) + "\n"


def publish(report):
    name = report["id"]
    json_bytes = json.dumps(report, ensure_ascii=False, indent=2, allow_nan=False).encode()
    md_bytes = markdown(report).encode()
    write_report(METRICS / f"{name}.json", json_bytes)
    write_report(METRICS / f"{name}.md", md_bytes)
    sidecar = f"{digest(json_bytes)}  {name}.json\n{digest(md_bytes)}  {name}.md\n"
    write_report(METRICS / f"{name}.sha256", sidecar.encode())


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("uuid", nargs="?")
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--batch")
    group.add_argument("--all", action="store_true")
    args = parser.parse_args()
    target = args.batch or args.uuid
    if args.uuid and (args.batch or args.all) or target is not None and not canonical(target):
        parser.error("Pass one canonical batch UUID, or --all.")
    folders = [DATA / target] if target else sorted(
        p for p in DATA.iterdir() if canonical(p.name) and (p / "batch.json").is_file())
    if not folders:
        parser.error("No local experiments were found.")
    METRICS.mkdir(exist_ok=True)
    lines = ["# 실험 배치별 감사 기록", "", "서로 다른 모델·조건의 실험을 개별 집계했다.", "",
             "| 배치 | 상태 | 종료 / 계획 | 제출 / VM / 후보 반환 / 구조 통과 | 최초 | 최종 | 회복 | 대조 |",
             "| --- | --- | ---: | ---: | ---: | ---: | ---: | --- |"]
    failures = 0
    for folder in folders:
        try:
            report = inspect_batch(folder)
            publish(report)
        except (KeyError, IndexError, ValueError, TypeError, OSError, sqlite3.Error) as exc:
            failures += 1
            print(folder.name, "audit_error", type(exc).__name__)
            lines.append(f"| {folder.name} | 감사 실패 | — | — | — | — | — | {type(exc).__name__} |")
            continue
        summary = report["summary"]
        print(folder.name, report["status"], summary["completed"], "final", summary["final_pass"],
              "recovered", summary["recovered"], "issues", report["issues"])
        failures += bool(report["issues"])
        lines.append(f'| [{text_cell(report["label"])} · {folder.name[:8]}]({folder.name}.md) | {report["status"]} | '
                     f'{summary["completed"]}/{report["planned"]} | {stage_counts(summary)} | '
                     f'{"불일치" if report["issues"] else "일치"} |')
    if not target:
        write_report(METRICS / "index.md", ("\n".join(lines) + "\n").encode())
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
