"""Persistent, sequential design and review jobs."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
import json
import logging
from threading import Event, Thread
from time import monotonic
from typing import Annotated, Any, Literal
from uuid import uuid4

from fastapi import APIRouter, HTTPException, Request, Response
from pydantic import BaseModel, ConfigDict, Field

from backend import autonomous_web
from backend.bim import (
    WINDOW_HEIGHT,
    WINDOW_SILL,
    WINDOW_WIDTH,
    AddExteriorWindowsCommand,
    ChangeRequest,
    Command,
    CreateLayoutCommand,
    MoveCommand,
    exterior_walls,
    get_project,
    preview_change,
)
from backend.model_gateway import ModelError, gateway
from backend.store import connect, now


router = APIRouter(prefix="/api", tags=["jobs and operations"])
logger = logging.getLogger(__name__)
stopping = Event()
wake = Event()
worker: Thread | None = None
MAX_REVISIONS = 2
SESSION_TTL = timedelta(seconds=45)
STALE_REVISION = "현재 리비전이 변경됐습니다. 작업실을 새로고침한 뒤 다시 요청하세요."
Summary = Annotated[str, Field(min_length=1, max_length=1000)]
DemoScenario = Literal["move", "create_layout"]
DEMO_TITLES = {
    "move": "선택 가구 X축 +1 m 이동 예제",
    "create_layout": "8 × 6 m 단층 배치 예제",
}
DEMO_REQUEST_HELP = "DEMO에서는 고정 예제 버튼을 선택하세요. 문장으로 요청하려면 실제 LLM 모드를 사용하세요."
UNSUPPORTED_REQUEST = (
    "지원 범위는 단층 개념 배치, 가구 한 개의 X/Y 이동, 생성한 단층 배치의 외벽당 창문 하나 추가입니다. "
    "문 생성 및 다른 창문 배치 규칙은 지원 범위에 포함되지 않습니다."
)


class SubmitJob(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    project_id: str = Field(min_length=1, max_length=80)
    base_revision: int = Field(ge=1)
    prompt: str | None = Field(default=None, min_length=1, max_length=4000)
    selected_object_id: str | None = Field(default=None, max_length=80)
    mode: Literal["demo", "live", "agent"] = "demo"
    demo_scenario: DemoScenario | None = None
    session_id: str | None = Field(default=None, max_length=80)


class PauseRequests(BaseModel):
    paused: bool


class SessionHeartbeat(BaseModel):
    id: str = Field(min_length=12, max_length=80, pattern=r"^[A-Za-z0-9_-]+$")


class Requirements(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    summary: Summary
    objective: Literal["move", "create_layout", "add_exterior_windows", "unsupported"]
    constraints: list[Summary] = Field(max_length=12)


class Proposal(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    summary: Summary
    command: Command


class MoveProposal(Proposal):
    command: MoveCommand


class LayoutProposal(Proposal):
    command: CreateLayoutCommand


class ExteriorWindowsProposal(Proposal):
    command: AddExteriorWindowsCommand


class Review(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    summary: Summary
    approved: bool
    revisions: list[Summary] = Field(max_length=12)


def initialize() -> None:
    global worker
    with connect() as db:
        db.executescript("""
            CREATE TABLE IF NOT EXISTS jobs (
                id TEXT PRIMARY KEY,
                project_id TEXT NOT NULL,
                base_revision INTEGER NOT NULL,
                mode TEXT NOT NULL CHECK(mode IN ('demo', 'live')),
                demo_scenario TEXT,
                prompt TEXT NOT NULL,
                selected_object_id TEXT,
                session_id TEXT,
                status TEXT NOT NULL CHECK(status IN ('queued', 'running', 'completed', 'failed', 'cancelled')),
                created_at TEXT NOT NULL,
                started_at TEXT,
                finished_at TEXT,
                command TEXT,
                error TEXT,
                FOREIGN KEY(project_id, base_revision) REFERENCES project_revisions(project_id, revision)
            );
            CREATE INDEX IF NOT EXISTS jobs_status_created ON jobs(status, created_at);
            CREATE TABLE IF NOT EXISTS agent_events (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                job_id TEXT NOT NULL REFERENCES jobs(id),
                timestamp TEXT NOT NULL,
                sender TEXT NOT NULL,
                recipient TEXT NOT NULL,
                kind TEXT NOT NULL,
                summary TEXT NOT NULL,
                payload TEXT,
                proposal_version INTEGER,
                role TEXT,
                model TEXT,
                model_call INTEGER NOT NULL DEFAULT 0,
                duration_ms INTEGER,
                tokens_per_second REAL
            );
            CREATE INDEX IF NOT EXISTS agent_events_job ON agent_events(job_id, id);
            CREATE TABLE IF NOT EXISTS operations_settings (
                id INTEGER PRIMARY KEY CHECK(id = 1),
                paused INTEGER NOT NULL DEFAULT 0
            );
            INSERT OR IGNORE INTO operations_settings(id, paused) VALUES (1, 0);
            CREATE TABLE IF NOT EXISTS browser_sessions (
                id TEXT PRIMARY KEY,
                last_seen TEXT NOT NULL
            );
        """)
        db.execute("BEGIN IMMEDIATE")
        if "demo_scenario" not in {column["name"] for column in db.execute("PRAGMA table_info(jobs)")}:
            db.execute("ALTER TABLE jobs ADD COLUMN demo_scenario TEXT")
        autonomous_web.initialize(db)
        lost = db.execute("SELECT id FROM jobs WHERE status = 'running'").fetchall()
        for entry in lost:
            message = "서버가 다시 시작되어 진행 중이던 요청을 종료했습니다."
            db.execute(
                "UPDATE jobs SET status = 'failed', finished_at = ?, error = ? WHERE id = ?",
                (now(), message, entry["id"]),
            )
            add_event(db, entry["id"], "system", "user", "failed", message)
    if worker is None or not worker.is_alive():
        stopping.clear()
        worker = Thread(target=process_queue, name="neurobuild-jobs", daemon=True)
        worker.start()


def shutdown() -> None:
    stopping.set()
    wake.set()
    if worker is not None:
        worker.join(timeout=1)


def add_event(
    db, job_id: str, sender: str, recipient: str, kind: str, summary: str,
    *, payload: dict | None = None, proposal_version: int | None = None,
    role: str | None = None, model: str | None = None, model_call: bool = False,
    duration_ms: int | None = None, tokens_per_second: float | None = None,
) -> None:
    db.execute("""
        INSERT INTO agent_events (
            job_id, timestamp, sender, recipient, kind, summary, payload, proposal_version,
            role, model, model_call, duration_ms, tokens_per_second
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
    """, (
        job_id, now(), sender, recipient, kind, summary,
        json.dumps(payload, ensure_ascii=False) if payload is not None else None,
        proposal_version, role, model, model_call, duration_ms, tokens_per_second,
    ))


def record(job_id: str, sender: str, recipient: str, kind: str, summary: str, **details) -> None:
    if stopping.is_set():
        raise JobStopped
    with connect() as db:
        db.execute("BEGIN IMMEDIATE")
        entry = db.execute("SELECT status FROM jobs WHERE id = ?", (job_id,)).fetchone()
        if entry["status"] != "running":
            raise JobStopped
        add_event(db, job_id, sender, recipient, kind, summary, **details)


def event_view(row) -> dict:
    event = dict(row)
    event["id"] = str(event["id"])
    event["model_call"] = bool(event["model_call"])
    if event["payload"] is not None:
        event["payload"] = json.loads(event["payload"])
    return event


def job_view(row, model_calls: dict, events: list[dict] | None = None) -> dict:
    result = dict(row)
    if result["command"] is not None:
        result["command"] = json.loads(result["command"])
    result["events"] = events or []
    result["model_calls"] = {role: model_calls.get(role, 0) for role in ("design", "review")}
    return result


def require_job(db, job_id: str):
    entry = db.execute("SELECT * FROM jobs WHERE id = ?", (job_id,)).fetchone()
    if entry is None:
        raise HTTPException(404, "요청을 찾을 수 없습니다.")
    return entry


@router.get("/jobs")
def list_jobs(http: Request) -> list[dict]:
    with connect() as db:
        db.execute("BEGIN")
        rows = db.execute("SELECT * FROM jobs ORDER BY rowid DESC").fetchall()
        model_calls: dict[str, dict] = {}
        for row in db.execute("""
            SELECT job_id, role, COUNT(*) AS calls FROM agent_events
            WHERE model_call = 1 GROUP BY job_id, role
        """):
            model_calls.setdefault(row["job_id"], {})[row["role"]] = row["calls"]
        jobs = [job_view(row, model_calls.get(row["id"], {})) for row in rows]
        autonomous_web.decorate(db, jobs, http.cookies.get(autonomous_web.COOKIE))
        return jobs


@router.get("/jobs/{job_id}")
def get_job(job_id: str, http: Request) -> dict:
    return job_detail(job_id, http.cookies.get(autonomous_web.COOKIE))


def job_detail(job_id: str, token: str | None = None) -> dict:
    with connect() as db:
        db.execute("BEGIN")
        entry = require_job(db, job_id)
        autonomous_web.check_owner(db, job_id, token)
        events = [event_view(row) for row in db.execute(
            "SELECT * FROM agent_events WHERE job_id = ? ORDER BY id", (job_id,),
        )]
        calls = {role: sum(event["model_call"] and event["role"] == role for event in events)
                 for role in ("design", "review")}
        job = job_view(entry, calls, events)
        autonomous_web.decorate(db, [job], token)
        return job


@router.post("/jobs", status_code=202)
def submit_job(request: SubmitJob, http: Request, response: Response) -> dict:
    if request.mode == "demo":
        if request.demo_scenario is None or request.prompt is not None:
            raise HTTPException(422, DEMO_REQUEST_HELP)
        prompt = DEMO_TITLES[request.demo_scenario]
    else:
        if request.prompt is None or request.demo_scenario is not None:
            raise HTTPException(422, "실제 LLM 모드에서는 설계 요청 문장을 입력하세요.")
        prompt = request.prompt
    project = get_project(request.project_id)
    selected_id = None if request.demo_scenario == "create_layout" else request.selected_object_id
    validate_snapshot(project, request.base_revision, selected_id)
    if request.mode == "agent":
        return autonomous_web.enqueue(project, prompt, selected_id, http, response, session_id=request.session_id)
    token = autonomous_web.browser_token(http, response) if autonomous_web.enabled() else None
    if request.demo_scenario == "move" and not any(
        obj["id"] == selected_id and obj.get("movable") for obj in project["objects"]
    ):
        raise HTTPException(422, "이동 예제를 실행하려면 작업실에서 이동 가능한 가구를 선택하세요.")
    job_id = uuid4().hex
    with connect() as db:
        db.execute("BEGIN IMMEDIATE")
        if db.execute("SELECT paused FROM operations_settings WHERE id = 1").fetchone()["paused"]:
            raise HTTPException(503, "신규 AI 요청이 일시 중지되었습니다.")
        db.execute("""
            INSERT INTO jobs (
                id, project_id, base_revision, mode, demo_scenario, prompt, selected_object_id, session_id, status, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'queued', ?)
        """, (
            job_id, request.project_id, request.base_revision, request.mode,
            request.demo_scenario, prompt, selected_id, request.session_id, now(),
        ))
        if token:
            db.execute("INSERT INTO local_job_owners VALUES (?,?)", (job_id, autonomous_web.owner_hash(token)))
        summary = "고정 시나리오 DEMO 요청 접수" if request.mode == "demo" else "Ollama 모델 요청 접수"
        add_event(db, job_id, "user", "system", "queued", summary)
    wake.set()
    return job_detail(job_id, token)


@router.post("/jobs/{job_id}/cancel")
def cancel_job(job_id: str, http: Request) -> dict:
    token = http.cookies.get(autonomous_web.COOKIE)
    with connect() as db:
        db.execute("BEGIN IMMEDIATE")
        entry = require_job(db, job_id)
        autonomous_web.check_owner(db, job_id, token)
        if entry["status"] in ("queued", "running"):
            db.execute("UPDATE jobs SET status = 'cancelled', finished_at = ? WHERE id = ?", (now(), job_id))
            add_event(db, job_id, "user", "system", "cancelled", "사용자가 작업을 취소했습니다.")
        elif entry["status"] != "cancelled":
            raise HTTPException(409, "이미 종료된 작업입니다.")
    return job_detail(job_id, token)


def session_expiration() -> str:
    return (datetime.now(timezone.utc) - SESSION_TTL).isoformat(timespec="milliseconds")


@router.post("/operations/session", status_code=204)
def register_session(data: SessionHeartbeat) -> Response:
    with connect() as db:
        db.execute("DELETE FROM browser_sessions WHERE last_seen < ?", (session_expiration(),))
        db.execute("""
            INSERT INTO browser_sessions(id, last_seen) VALUES (?, ?)
            ON CONFLICT(id) DO UPDATE SET last_seen = excluded.last_seen
        """, (data.id, now()))
    return Response(status_code=204)


@router.get("/operations")
def operations() -> dict:
    with connect() as db:
        db.execute("BEGIN")
        paused = bool(db.execute("SELECT paused FROM operations_settings WHERE id = 1").fetchone()["paused"])
        counts = dict.fromkeys(("queued", "running", "completed", "failed", "cancelled"), 0)
        for entry in db.execute("SELECT status, COUNT(*) AS count FROM jobs GROUP BY status"):
            counts[entry["status"]] = entry["count"]
        counts["total"] = sum(counts.values())
        sessions = [dict(entry) for entry in db.execute(
            "SELECT id, last_seen FROM browser_sessions WHERE last_seen >= ? ORDER BY last_seen DESC",
            (session_expiration(),),
        )]
        return {"paused": paused, "sessions": sessions, "counts": counts}


@router.post("/operations/pause")
def change_pause(data: PauseRequests) -> dict:
    with connect() as db:
        db.execute("UPDATE operations_settings SET paused = ? WHERE id = 1", (data.paused,))
    return operations()


class JobStopped(Exception):
    pass


def ensure_running(job_id: str) -> None:
    if stopping.is_set():
        raise JobStopped
    with connect() as db:
        if require_job(db, job_id)["status"] != "running":
            raise JobStopped


def claim_job() -> dict | None:
    with connect() as db:
        db.execute("BEGIN IMMEDIATE")
        entry = db.execute("SELECT * FROM jobs WHERE status = 'queued' ORDER BY rowid LIMIT 1").fetchone()
        if entry is None:
            return None
        job_id = entry["id"]
        db.execute("UPDATE jobs SET status = 'running', started_at = ? WHERE id = ?", (now(), job_id))
        add_event(db, job_id, "system", "review", "started", "요구 사항 정리를 시작했습니다.")
        job = dict(entry)
        if autonomous_web.enabled():
            extra = db.execute("SELECT base_sha256, direct_move FROM ifc_jobs WHERE job_id=?", (job_id,)).fetchone()
            if extra is not None:
                job.update(dict(extra), mode="agent")
        return job


def finish_job(job_id: str, *, command: dict | None = None, error: str | None = None) -> None:
    if stopping.is_set():
        return
    with connect() as db:
        db.execute("BEGIN IMMEDIATE")
        if command is not None:
            revisions = db.execute("""
                SELECT j.base_revision, p.revision FROM jobs j
                JOIN projects p ON p.id = j.project_id WHERE j.id = ?
            """, (job_id,)).fetchone()
            if revisions["base_revision"] != revisions["revision"]:
                command = None
                error = STALE_REVISION
        status = "failed" if error is not None else "completed"
        updated = db.execute("""
            UPDATE jobs SET status = ?, finished_at = ?, command = ?, error = ?
            WHERE id = ? AND status = 'running'
        """, (status, now(), json.dumps(command) if command is not None else None, error, job_id))
        if updated.rowcount:
            message = error if error is not None else "변경 계획을 제시했습니다. 적용하려면 작업실에서 승인하세요."
            add_event(db, job_id, "system", "user", status, message)


def process_queue() -> None:
    while not stopping.is_set():
        try:
            wake.clear()
            job = claim_job()
            if job is None:
                wake.wait(timeout=1)
                continue
            try:
                if job["mode"] == "agent":
                    autonomous_web.execute(job)
                    continue
                command = run_job(job)
                finish_job(job["id"], command=command)
            except JobStopped:
                continue
            except (ModelError, HTTPException) as error:
                detail = error.detail if isinstance(error, HTTPException) else str(error)
                finish_job(job["id"], error=str(detail))
            except Exception:
                logger.exception("Job %s failed", job["id"])
                finish_job(job["id"], error="작업을 처리하는 중 서버 오류가 발생했습니다.")
        except Exception:
            logger.exception("Could not process the design job queue")
            stopping.wait(timeout=1)


def validate_snapshot(project: dict, base_revision: int, selected_id: str | None) -> None:
    if project["revision"] != base_revision:
        raise HTTPException(409, STALE_REVISION)
    autonomous_web.require_bound_scene(project)
    if selected_id is not None and all(obj["id"] != selected_id for obj in project["objects"]):
        raise HTTPException(422, "선택한 객체가 현재 리비전에 없습니다.")


def saved_payload(job_id: str, kind: str, version: int | None = None) -> dict:
    with connect() as db:
        row = db.execute("""
            SELECT payload FROM agent_events
            WHERE job_id = ? AND kind = ? AND proposal_version IS ? ORDER BY id DESC LIMIT 1
        """, (job_id, kind, version)).fetchone()
        if row is None:
            raise RuntimeError("Workflow event missing")
        return json.loads(row["payload"])


def call_role(job: dict, role: str, instruction: str, payload: dict, schema: type[BaseModel], version=None):
    model = gateway.name(role)
    job_id = job["id"]
    next_check = 0.0

    def checkpoint() -> None:
        nonlocal next_check
        tick = monotonic()
        if tick >= next_check:
            ensure_running(job_id)
            next_check = tick + 0.25

    record(job_id, "system", role, "request", "Ollama 모델 호출", proposal_version=version,
           role=role, model=model, model_call=True)
    try:
        return gateway.generate(role, instruction, payload, schema, checkpoint)
    except ModelError as error:
        with gateway.lock:
            duration = gateway.results.get(role, {}).get("duration_ms")
        record(job_id, role, "system", "failed", str(error), proposal_version=version,
               role=role, model=model, duration_ms=duration)
        raise


def record_result(job: dict, role: str, recipient: str, kind: str, result, metrics: dict, version=None) -> None:
    record(job["id"], role, recipient, kind, result.summary, payload=result.model_dump(mode="json"),
           proposal_version=version, role=role, model=gateway.name(role) if job["mode"] == "live" else None,
           duration_ms=metrics.get("duration_ms"), tokens_per_second=metrics.get("tokens_per_second"))


def run_job(job: dict) -> dict:
    job_id = job["id"]
    project = get_project(job["project_id"])
    validate_snapshot(project, job["base_revision"], job["selected_object_id"])
    movable = [
        {key: obj[key] for key in ("id", "name", "x", "y", "width", "depth")}
        for obj in project["objects"] if obj.get("movable") is True
    ]
    selection = next((obj for obj in project["objects"] if obj["id"] == job["selected_object_id"]), None)
    selected = selection if selection and selection.get("movable") else None
    targets = {f"furniture-{index}": obj for index, obj in enumerate(movable, start=1)}
    target_alias = next((alias for alias, obj in targets.items() if obj["id"] == job["selected_object_id"]), None)
    context = {
        "project_id": job["project_id"], "base_revision": job["base_revision"],
        "selected_object_id": target_alias,
        "movable_objects": [obj | {"id": alias, "ifc_id": obj["id"]} for alias, obj in targets.items()],
        "prompt": job["prompt"],
    }
    selection_details = {"name": selection["name"], "movable": bool(selected)} if selection else None
    wall_names = [wall["name"] for wall in exterior_walls(project)]
    is_demo = job["mode"] == "demo"
    if is_demo:
        scenario = job["demo_scenario"]
        if scenario is None:
            raise ModelError(DEMO_REQUEST_HELP)
        if scenario == "move" and selected is None:
            raise ModelError("이동 예제를 실행하려면 작업실에서 이동 가능한 가구를 선택하세요.")
        record(job_id, "system", "review", "demo_step", "DEMO 요구 사항 정리", role="review")
        requirements = Requirements(
            summary="DEMO 고정 예제 요구 사항을 전달했습니다.",
            objective=scenario,
            constraints=["선택 가구를 X 방향으로 1m 이동합니다."] if scenario == "move" else ["8m × 6m 단층 개념 배치를 생성합니다."],
        )
        metrics = {}
    else:
        gateway.validate_configuration()
        requirements_context = {
            "prompt": job["prompt"],
            "selected_object": selection_details,
            "movable_object_names": [obj["name"] for obj in movable],
            "exterior_wall_names": wall_names,
        }
        requirements, metrics = call_role(
            job, "review", REQUIREMENTS_INSTRUCTION, requirements_context, Requirements,
        )
    record_result(job, "review", "design", "requirements", requirements, metrics)
    if requirements.objective == "unsupported":
        raise ModelError(UNSUPPORTED_REQUEST)
    layout_requested = requirements.objective == "create_layout"
    windows_requested = requirements.objective == "add_exterior_windows"
    if windows_requested:
        design_instruction = WINDOW_DESIGN_INSTRUCTION
        proposal_schema = ExteriorWindowsProposal
        review_instruction = WINDOW_REVIEW_INSTRUCTION
        review_context = {
            "exterior_walls": wall_names,
            "windows_per_wall": 1,
            "width_m": WINDOW_WIDTH,
            "height_m": WINDOW_HEIGHT,
            "sill_m": WINDOW_SILL,
        }
        design_context = {"prompt": job["prompt"], **review_context}
    elif layout_requested:
        design_instruction = LAYOUT_DESIGN_INSTRUCTION
        proposal_schema = LayoutProposal
        review_instruction = LAYOUT_REVIEW_INSTRUCTION
        review_context = {}
        design_context = {"prompt": job["prompt"]}
    else:
        design_instruction = DESIGN_INSTRUCTION
        proposal_schema = MoveProposal
        review_instruction = REVIEW_INSTRUCTION
        review_context = {"selected_object": selection_details}
        design_context = context
    requirements_payload = saved_payload(job_id, "requirements")
    previous_review = None
    previous_proposal = None
    for version in range(1, MAX_REVISIONS + 2):
        ensure_running(job_id)
        if is_demo:
            record(job_id, "system", "design", "demo_step", "DEMO 설계안 작성", role="design", proposal_version=version)
            proposal, metrics = demo_proposal(None if layout_requested else selected, version), {}
        else:
            proposal, metrics = call_role(job, "design", design_instruction, {
                **design_context, "requirements": requirements_payload,
                "previous_proposal": previous_proposal, "review": previous_review,
            }, proposal_schema, version)
            if isinstance(proposal.command, MoveCommand) and proposal.command.object_id in targets:
                target = targets[proposal.command.object_id]
                proposal.command = proposal.command.model_copy(update={"object_id": target["id"]})
        record_result(job, "design", "review", "proposal", proposal, metrics, version)
        proposal_payload = saved_payload(job_id, "proposal", version)
        plan = proposal_payload["command"]
        validation_error = validate_plan(job, selected, requirements, plan)
        if windows_requested and validation_error:
            raise ModelError(validation_error)
        if is_demo:
            record(job_id, "system", "review", "demo_step", "DEMO 설계안 검토", role="review", proposal_version=version)
            approved = version > 1
            review = Review(
                summary=("DEMO 최종안이 고정 예제 요구 사항에 일치합니다." if approved
                         else "DEMO 최초 제안에 수정 요청을 전달했습니다."),
                approved=approved,
                revisions=[] if approved else list(requirements.constraints),
            )
            metrics = {}
        else:
            review_command = dict(plan)
            target_id = review_command.pop("object_id", None)
            target_name = next((obj["name"] for obj in movable if obj["id"] == target_id), None)
            review_proposal = {"command": review_command}
            if requirements.objective == "move":
                review_proposal["target_name"] = target_name
            review, metrics = call_role(job, "review", review_instruction, {
                **review_context,
                "prompt": job["prompt"],
                "requirements": requirements_payload,
                "proposal": review_proposal,
                "validation_error": validation_error,
            }, Review, version)
        record_result(job, "review", "design", "review", review, metrics, version)
        if review.approved and not validation_error and not review.revisions:
            record(job_id, "system", "user", "validated", "변경 명령과 기준 리비전 검증을 통과했습니다.",
                   payload={"command": plan}, proposal_version=version)
            return plan
        if version > MAX_REVISIONS:
            raise ModelError(validation_error or "최대 2회 수정 후에도 검토가 승인되지 않았습니다.")
        record(job_id, "review", "design", "revision_request", validation_error or review.summary,
               payload={"revisions": review.revisions, "validation_error": validation_error}, proposal_version=version,
               role="review", model=gateway.name("review") if not is_demo else None)
        previous_proposal = proposal_payload
        previous_review = {
            **saved_payload(job_id, "review", version),
            **saved_payload(job_id, "revision_request", version),
        }
    raise RuntimeError("Design iteration limit exceeded")


def validate_plan(job: dict, selected: dict | None, requirements: Requirements, command: dict) -> str | None:
    if command["type"] != requirements.objective:
        return "변경 명령 유형이 정리된 요구 사항과 다릅니다."
    if command["type"] == "move" and job["selected_object_id"] is not None:
        if selected is None or command["object_id"] != selected["id"]:
            return "이동 대상은 현재 선택된 이동 가능 가구여야 합니다."
    try:
        preview_change(job["project_id"], ChangeRequest(base_revision=job["base_revision"], command=command))
    except HTTPException as error:
        if error.status_code in (400, 422):
            return str(error.detail)
        raise
    return None


def demo_proposal(selected: dict | None, version: int) -> Proposal:
    if selected:
        distance = 1.5 if version == 1 else 1
        return Proposal(
            summary=f"DEMO: 선택 가구 X축 {distance:g}m 이동안을 작성했습니다.",
            command=MoveCommand(type="move", object_id=selected["id"], dx=distance, dy=0),
        )
    width = 7 if version == 1 else 8
    return Proposal(
        summary=f"DEMO: {width}m × 6m 단층 개념 배치안을 작성했습니다.",
        command=CreateLayoutCommand(type="create_layout", width=width, depth=6),
    )


REQUIREMENTS_INSTRUCTION = (
    "당신은 기획·검토팀입니다. 제공된 사용자 요청을 한 개의 작업으로 요약하세요. "
    "objective는 가구 한 개의 X/Y 이동은 move, 직사각형 단층 개념 배치는 create_layout, "
    "외벽 창문을 외벽당 하나 추가하는 요청은 add_exterior_windows입니다. "
    "외벽당 기본 창문은 폭 1.2m, 높이 1m, 창 하단 높이 0.9m입니다. "
    "문이나 다른 창문 배치 규칙 또는 다른 창문 치수 요청은 unsupported입니다. "
    "선택 객체가 있으면 이동 대상을 그 객체로 제한하세요. selected_object.movable이 false인 객체는 이동할 수 없습니다. "
    "대상은 객체 이름 또는 선택한 객체로 표현하세요. 수치, 부호, 축과 크기 조건을 사용자 요청 그대로 보존하세요. "
    "constraints에는 사용자가 요구한 변경 조건만 적으세요. "
    "지원되지 않거나 모호한 요구는 objective를 unsupported로 표시하고 제약 사항을 정리하세요. "
    "업무 결과 JSON만 반환하세요."
)
DESIGN_INSTRUCTION = (
    "당신은 건축설계팀입니다. 요구 사항과 이전 검토를 반영해 하나의 지원되는 변경 명령을 작성하세요. "
    "이동 명령의 object_id에는 movable_objects의 id 별칭을 쓰세요. ifc_id는 도면 내 참조값입니다. "
    "selected_object_id가 있으면 해당 별칭에 해당하는 객체를 이동 대상으로 사용하세요. "
    "거리 및 크기는 미터입니다. 간결한 작업 요약과 도면 변경 명령 JSON만 반환하세요."
)
LAYOUT_DESIGN_INSTRUCTION = (
    "당신은 건축설계팀입니다. 단층 직사각형 개념 배치의 너비(width)와 깊이(depth)를 미터로 정하세요. "
    "사용자가 지정한 치수와 방향을 그대로 사용하세요. 너비가 주어지지 않으면 8m, 깊이가 주어지지 않으면 6m를 사용하세요. "
    "command.type은 create_layout입니다. 배치 치수를 summary에 쓰고 JSON만 반환하세요."
)
WINDOW_DESIGN_INSTRUCTION = (
    "당신은 건축설계팀입니다. 사용자가 요청한 대로 exterior_walls의 외벽 객체마다 기본 창문 하나를 제안하세요. "
    "summary에 외벽 수와 창문 크기를 적으세요. command는 type이 add_exterior_windows인 객체입니다. JSON만 반환하세요."
)
REVIEW_INSTRUCTION = (
    "당신은 기획·검토팀입니다. 사용자 요청과 제안의 대상 이름, 명령 유형, 수치를 비교하세요. "
    "summary에 수치 또는 대상이 일치하는지 한 문장으로 쓰세요. +0.5와 0.5는 같은 값입니다. "
    "validation_error가 null이고 대상과 수치가 요청과 일치하면 approved는 true, revisions는 빈 배열입니다. "
    "실제 차이 또는 validation_error가 있으면 approved는 false로 표시하고 구체적인 차이를 revisions에 적으세요. "
    "검토 결과 JSON만 반환하세요."
)
LAYOUT_REVIEW_INSTRUCTION = (
    "당신은 기획·검토팀입니다. 단층 배치의 너비(width)와 깊이(depth)를 사용자 요청과 비교하세요. "
    "치수가 생략되면 너비 기본값은 8m, 깊이 기본값은 6m입니다. "
    "validation_error가 null이고 배치 치수가 요청과 일치하면 approved는 true, revisions는 빈 배열입니다. "
    "다른 치수나 validation_error를 발견하면 approved는 false로 표시하고 구체적인 차이를 revisions에 쓰세요. "
    "summary에 배치 치수와 검토 결과를 적고 JSON만 반환하세요."
)
WINDOW_REVIEW_INSTRUCTION = (
    "당신은 기획·검토팀입니다. add_exterior_windows 명령은 exterior_walls에 나열된 외벽 객체마다 기본 창문 하나를 생성합니다. "
    "validation_error가 null이고 요청한 외벽 창문 추가와 일치하면 approved는 true, revisions는 빈 배열입니다. "
    "다른 요구 또는 오류가 확인되면 approved는 false로 표시하고 구체적인 차이를 revisions에 적으세요. "
    "summary에 외벽 수와 검토 결과를 적고 JSON만 반환하세요."
)
