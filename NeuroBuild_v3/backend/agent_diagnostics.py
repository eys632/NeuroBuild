"""Read-only, loopback diagnostics for locally recorded Phase 2 attempts."""

import hashlib
import json
import os
import re
from pathlib import Path

from fastapi import APIRouter, HTTPException, Query, Response
from fastapi.responses import JSONResponse

from backend import sandbox_runner as sandbox
from backend.sandbox_diagnostics import NO_STORE


router = APIRouter(prefix="/api/agent-experiments", tags=["agent diagnostics"])
ARCHIVE = Path(__file__).resolve().parents[1] / "runtime" / "agent-experiments"
MAX_ATTEMPT_BYTES = 2 * 1024 * 1024
MAX_DIRECTORY_ENTRIES = 8192
DIGEST = re.compile(r"[0-9a-f]{64}\Z")
STATES = {
    "pending", "model_failed", "tool_failed", "generation_failed", "format_error",
    "python_failed", "ifc_failed", "requirements_failed", "requirements_unassessed", "validation_failed",
    "passed", "preflight_failed",
}
DETAIL_FIELDS = (
    "job_id", "attempt_id", "case_id", "repeat", "created_at", "status", "request",
    "revision", "input_sha256", "plan", "code", "code_sha256",
    "candidate_sha256", "validation", "model_ms", "execution_ms", "error", "custom_request",
    "conditions", "selected_ids", "batch_id",
)
MODEL_FIELDS = (
    "name", "digest", "quantization", "quantization_level", "ollama_version",
    "num_ctx", "context_length", "tokens_per_second", "vram_bytes", "size_bytes", "parameters",
)
RUN_FIELDS = (
    "job_id", "status", "duration_ms", "stdout", "stderr", "error",
    "resource_violation", "verification", "artifact_available",
)


def archive_root() -> Path:
    for directory in (ARCHIVE.parent.parent, ARCHIVE.parent, ARCHIVE):
        sandbox._directory(directory)
    return ARCHIVE


def _read_record(job_id: str) -> dict:
    sandbox._uuid_text(job_id)
    directory = archive_root() / job_id
    sandbox._directory(directory)
    record = sandbox._decode_json(sandbox._bounded_file(directory / "attempt.json", MAX_ATTEMPT_BYTES))
    if (record.get("job_id") != job_id or record.get("status") not in STATES
            or not isinstance(record.get("case_id"), str) or not 1 <= len(record["case_id"]) <= 32
            or type(record.get("repeat")) is not int):
        raise ValueError("Invalid experiment identity or state")
    sandbox._uuid_text(record.get("attempt_id"))
    return record


def _record_or_error(job_id: str) -> dict:
    try:
        sandbox._uuid_text(job_id)
    except ValueError as exc:
        raise HTTPException(422, "실험 작업 ID 형식이 올바르지 않습니다.") from exc
    try:
        return _read_record(job_id)
    except FileNotFoundError as exc:
        raise HTTPException(404, "실험 기록을 찾을 수 없습니다.") from exc
    except (OSError, sandbox.SandboxError, TypeError, ValueError) as exc:
        raise HTTPException(409, "실험 기록의 형식 또는 저장 상태를 확인해 주세요.") from exc


def _project(value, keys: tuple[str, ...]) -> dict:
    return {key: value[key] for key in keys if key in value} if isinstance(value, dict) else {}


@router.get("")
def list_attempts(offset: int = Query(0, ge=0, le=MAX_DIRECTORY_ENTRIES), limit: int = Query(24, ge=1, le=32)):
    dated = []
    try:
        with os.scandir(archive_root()) as entries:
            for index, entry in enumerate(entries):
                if index >= MAX_DIRECTORY_ENTRIES:
                    raise HTTPException(503, "실험 저장소의 디렉터리 조회 한도를 초과했습니다.")
                try:
                    sandbox._uuid_text(entry.name)
                except ValueError:
                    continue
                dated.append((entry.stat(follow_symlinks=False).st_mtime_ns, entry.name))
    except FileNotFoundError:
        pass
    except (OSError, sandbox.SandboxError) as exc:
        raise HTTPException(409, "실험 저장소를 확인할 수 없습니다.") from exc

    rows = []
    for _, job_id in sorted(dated, reverse=True)[offset:offset + limit]:
        try:
            record = _read_record(job_id)
            rows.append(_project(record, ("job_id", "batch_id", "case_id", "repeat", "created_at", "status", "custom_request")))
        except (OSError, sandbox.SandboxError, TypeError, ValueError):
            rows.append({"job_id": job_id, "status": "archive_error"})
    return JSONResponse({"attempts": rows, "total": len(dated)}, headers=NO_STORE)


def _artifact_job(record: dict) -> str | None:
    runner = record.get("runner")
    digest = record.get("candidate_sha256")
    if (record["status"] not in {"passed", "requirements_failed", "requirements_unassessed", "validation_failed"}
            or not isinstance(digest, str) or not DIGEST.fullmatch(digest)
            or not isinstance(runner, dict) or runner.get("status") != "succeeded"
            or runner.get("artifact_available") is not True
            or not isinstance(runner.get("verification"), dict)
            or runner["verification"].get("status") != "passed"):
        return None
    try:
        return sandbox._uuid_text(runner.get("job_id"))
    except ValueError:
        return None


@router.get("/{job_id}")
def detail(job_id: str):
    record = _record_or_error(job_id)
    result = _project(record, DETAIL_FIELDS)
    calls = record.get("tools")
    metrics = record.get("model_calls", [])
    if not isinstance(calls, list) or not isinstance(metrics, list):
        raise HTTPException(409, "도구 기록의 형식을 확인해 주세요.")
    # Only a completed final answer whose entire body is the submitted code is public.
    # Older experiments can contain interrupted model responses in the archive.
    result["raw_response"] = ""
    code = record.get("code")
    if (isinstance(code, str) and code and hashlib.sha256(code.encode()).hexdigest() == record.get("code_sha256")
            and metrics and isinstance(metrics[-1], dict) and metrics[-1].get("stage") == "submit_code"
            and metrics[-1].get("done_reason") == "stop"):
        raw = record.get("raw_response", "")
        if isinstance(raw, str):
            fenced = re.fullmatch(r"\s*```(?:python|py)[ \t]*\r?\n(.*?)\r?\n```\s*", raw, re.I | re.S)
            if fenced and fenced[1] + "\n" == code:
                result["raw_response"] = raw
            elif raw.lstrip().startswith("{"):
                try:
                    pairs = json.loads(raw, object_pairs_hook=list)
                except (ValueError, RecursionError):
                    pairs = []
                if len(pairs) == 2 and dict(pairs) == {"code": code, "clarification": ""}:
                    result["raw_response"] = raw
    result.update(
        model=_project(record.get("model"), MODEL_FIELDS),
        model_calls=[_project(call, ("stage", "wall_ms", "eval_count", "eval_duration", "vram_bytes",
                                     "context_length", "done_reason")) for call in metrics],
        tools=[_project(call, ("origin", "name", "arguments", "result", "error")) for call in calls],
        runner=_project(record.get("runner"), RUN_FIELDS) or None,
        has_candidate=_artifact_job(record) is not None,
    )
    return JSONResponse(result, headers=NO_STORE)


def _bound_artifact(job_id: str, name: str) -> bytes:
    record = _record_or_error(job_id)
    runner_job = _artifact_job(record)
    if runner_job is None:
        raise HTTPException(404, "구조 검증을 통과한 IFC 후보가 없습니다.")
    try:
        candidate = sandbox.read_artifact(runner_job, "candidate.ifc")
        if hashlib.sha256(candidate).hexdigest() != record["candidate_sha256"]:
            raise HTTPException(409, "검증 IFC와 실험에 기록된 SHA-256이 일치하지 않습니다.")
        return candidate if name == "candidate.ifc" else sandbox.read_artifact(runner_job, name)
    except (OSError, sandbox.SandboxError, ValueError) as exc:
        raise HTTPException(409, "검증 IFC 또는 해당 형상 데이터를 확인할 수 없습니다.") from exc


@router.get("/{job_id}/scene")
def scene(job_id: str):
    return Response(_bound_artifact(job_id, "scene.json"), media_type="application/json", headers=NO_STORE)


@router.get("/{job_id}/ifc")
def download_ifc(job_id: str):
    return Response(
        _bound_artifact(job_id, "candidate.ifc"), media_type="application/octet-stream",
        headers={**NO_STORE, "Content-Disposition": f'attachment; filename="candidate-{job_id}.ifc"'},
    )
