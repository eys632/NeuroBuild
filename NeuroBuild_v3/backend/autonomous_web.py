"""Local IFC workbench. Only the opt-in scratch database acquires agent tables."""

from __future__ import annotations

from contextlib import closing, contextmanager
from datetime import datetime, timedelta, timezone
from hashlib import sha256
from hmac import compare_digest
import json
import logging
import os
from pathlib import Path
import re
import secrets
import sqlite3
import time
from uuid import uuid4

from fastapi import APIRouter, HTTPException, Request, Response
from pydantic import BaseModel, ConfigDict, Field

from . import bim, sandbox_runner as runner
from .store import ROOT, connect, now


router = APIRouter(prefix="/api/agent", tags=["local IFC workbench"])
logger = logging.getLogger(__name__)
COOKIE = "nb_ifc_owner"
WARNING = "구조 안전·법규·시공 가능성은 전문 검토가 필요합니다."
MAX_PENDING = 8
TTL = timedelta(hours=1)


def digest(data: bytes) -> str:
    return sha256(data).hexdigest()


def enabled() -> bool:
    return os.environ.get("NEUROBUILD_AUTONOMOUS") == "1"


def check_runtime():
    """Fail before opening any DB if an opt-in service targets the live workspace."""
    if not enabled():
        return
    configured = ROOT / os.environ.get("NEUROBUILD_RUNTIME_DIR", "runtime")
    parent = ROOT / "runtime" / "autonomous"
    resolved = configured.resolve()
    if resolved == parent or not resolved.is_relative_to(parent):
        raise RuntimeError("Use a separate runtime/autonomous/<workspace> database for the IFC workbench.")
    for name in ("neurobuild.sqlite3", "workbench.lock"):
        target = resolved / name
        if target.resolve() != target or (target.exists() and target.stat().st_nlink != 1):
            raise RuntimeError("The IFC workbench requires an unaliased, private database and lock.")


@contextmanager
def service_lock():
    """Prevent a second local worker from treating a running queue as abandoned."""
    if not enabled():
        yield
        return
    check_runtime()
    path = ROOT / os.environ["NEUROBUILD_RUNTIME_DIR"]
    path.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(path / "workbench.lock", timeout=0)) as lock:
        try:
            lock.execute("BEGIN EXCLUSIVE")
        except sqlite3.OperationalError as exc:
            raise RuntimeError("IFC workspace is already active or cannot be locked.") from exc
        yield


def require_enabled():
    if not enabled():
        raise HTTPException(409, "코드 생성 작업은 별도 로컬 IFC 작업 서버에서 사용하세요.")


def initialize(db):
    if not enabled():
        if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='ifc_jobs'").fetchone():
            raise RuntimeError("The IFC workbench database requires NEUROBUILD_AUTONOMOUS=1.")
        return
    check_runtime()
    # jobs.mode is constrained to demo/live in existing databases. This table
    # identifies the code-generating subset of live jobs without rewriting history.
    db.execute("""CREATE TABLE IF NOT EXISTS ifc_jobs (
        job_id TEXT PRIMARY KEY REFERENCES jobs(id),
        owner_hash TEXT NOT NULL, base_sha256 TEXT NOT NULL,
        direct_move TEXT, request_sha256 TEXT NOT NULL
    )""")
    db.execute("""CREATE TABLE IF NOT EXISTS local_job_owners (
        job_id TEXT PRIMARY KEY REFERENCES jobs(id), owner_hash TEXT NOT NULL
    )""")
    db.execute("""CREATE TABLE IF NOT EXISTS ifc_revisions (
        project_id TEXT NOT NULL, revision INTEGER NOT NULL, ifc_sha256 TEXT NOT NULL, objects_sha256 TEXT,
        PRIMARY KEY(project_id, revision),
        FOREIGN KEY(project_id,revision) REFERENCES project_revisions(project_id,revision)
    )""")
    if not any(row[1] == "objects_sha256" for row in db.execute("PRAGMA table_info(ifc_revisions)")):
        # Scratch workspaces only. Never certify pre-existing display data retroactively.
        db.execute("ALTER TABLE ifc_revisions ADD COLUMN objects_sha256 TEXT")
    db.execute("""CREATE TABLE IF NOT EXISTS ifc_candidates (
        id TEXT PRIMARY KEY, job_id TEXT NOT NULL UNIQUE REFERENCES ifc_jobs(job_id),
        status TEXT NOT NULL CHECK(status IN ('pending','approved','rejected')),
        created_at TEXT NOT NULL, expires_at TEXT NOT NULL,
        sha256 TEXT NOT NULL, scene_sha256 TEXT NOT NULL,
        runner_id TEXT NOT NULL, checker_id TEXT NOT NULL,
        checks TEXT NOT NULL, changes TEXT NOT NULL, versions TEXT NOT NULL,
        approved_revision INTEGER
    )""")


UNBOUND_SCENE = "검증 기록이 없는 이전 IFC 화면은 읽기 전용입니다. 원본 IFC를 내려받아 다시 가져온 뒤 편집하거나 복원하세요."


def check_revision_hash(db, project_id: str, revision: int, sha: str) -> sqlite3.Row | None:
    row = db.execute("SELECT ifc_sha256,objects_sha256 FROM ifc_revisions WHERE project_id=? AND revision=?",
                     (project_id, revision)).fetchone()
    if row and row["ifc_sha256"] != sha:
        raise HTTPException(409, "저장된 IFC의 검증 해시가 일치하지 않습니다.")
    if row and row["objects_sha256"] is not None and row["objects_sha256"] != _objects_hash(db,project_id,revision):
        raise HTTPException(409, "저장된 IFC의 표시 데이터가 변경되었습니다. 백업을 확인해 주세요.")
    return row


def native_revision(db, project_id: str, revision: int, snapshot: dict) -> bool:
    evidence = check_revision_hash(db, project_id, revision, snapshot["ifc_sha256"])
    # A missing provenance row can mean an older import. Only the original
    # generated layouts have our own mesh-free floor and wall identities.
    if evidence is None and (not snapshot["objects"] or bim.exterior_walls(snapshot)):
        return False
    snapshot["ifc_scene_bound"] = evidence is not None and evidence["objects_sha256"] is not None
    if not snapshot["ifc_scene_bound"]:
        # Keep history and the IFC download intact. Never certify stored JSON
        # by hashing it during a migration or a revert.
        snapshot["warnings"].append(UNBOUND_SCENE)
        for obj in snapshot["objects"]:
            obj["movable"] = False
    return True


def require_bound_scene(project: dict):
    if project.get("ifc_native") and project.get("ifc_scene_bound") is not True:
        raise HTTPException(409, UNBOUND_SCENE)


def _objects_hash(db, project_id, revision):
    row = db.execute("SELECT objects FROM project_revisions WHERE project_id=? AND revision=?",
                     (project_id,revision)).fetchone()
    return digest(row["objects"].encode("utf-8"))


def mark_native(db, project_id: str, revision: int, content: bytes):
    db.execute("INSERT INTO ifc_revisions(project_id,revision,ifc_sha256,objects_sha256) VALUES (?,?,?,?)",
               (project_id, revision, digest(content), _objects_hash(db,project_id,revision)))


def owner_hash(token: str | None) -> str:
    return digest(token.encode("ascii")) if token and re.fullmatch("[0-9a-f]{64}", token) else ""


def browser_token(http: Request, response: Response) -> str:
    token = http.cookies.get(COOKIE)
    if not owner_hash(token):
        token = secrets.token_hex(32)
        response.set_cookie(COOKIE, token, httponly=True, samesite="strict", path="/api", max_age=86400 * 30)
    response.headers["Cache-Control"] = "no-store"
    return token


@router.get("/status")
def status(http: Request, response: Response):
    if enabled():
        browser_token(http, response)
    return {"enabled": enabled(), "models": {
        "design": os.getenv("NEUROBUILD_DESIGN_MODEL") or "qwen3-coder:30b",
        "review": os.getenv("NEUROBUILD_REVIEW_MODEL") or "qwen3:4b",
    }}


def check_owner(db, job_id, token):
    if not enabled():
        return
    row = db.execute("""SELECT owner_hash FROM ifc_jobs WHERE job_id=?
                         UNION ALL SELECT owner_hash FROM local_job_owners WHERE job_id=?""",
                     (job_id, job_id)).fetchone()
    if not row or not compare_digest(row["owner_hash"], owner_hash(token)):
        raise HTTPException(403, "작업을 요청한 브라우저에서만 접근할 수 있습니다.")


def candidate_state(row):
    if row["status"] != "pending":
        return row["status"]
    if row["expires_at"] <= now():
        return "expired"
    if row["base_revision"] != row["head"]:
        return "stale"
    return "draft" if json.loads(row["versions"]).get("stage") == "draft" else "pending"


def decorate(db, jobs: list[dict], token: str | None):
    if not enabled() or not jobs:
        return
    wanted = {job["id"]: job for job in jobs}
    query = """SELECT j.id AS job_id,COALESCE(a.owner_hash,o.owner_hash) AS owner_hash,
        a.base_sha256,a.direct_move,c.id,c.status,
        c.expires_at,c.sha256,c.checks,c.changes,c.versions,c.approved_revision,
        j.base_revision,p.revision AS head,
        (SELECT e.payload FROM agent_events e WHERE e.job_id=j.id AND e.kind='contract'
         ORDER BY e.id LIMIT 1) AS contract_event,
        (SELECT e.payload FROM agent_events e WHERE e.job_id=j.id
         AND e.kind IN ('verdict','finish') ORDER BY e.id DESC LIMIT 1) AS last_result
        FROM jobs j JOIN projects p ON p.id=j.project_id
        LEFT JOIN ifc_jobs a ON a.job_id=j.id LEFT JOIN local_job_owners o ON o.job_id=j.id
        LEFT JOIN ifc_candidates c ON c.job_id=a.job_id"""
    args = ()
    if len(jobs) == 1:
        query += " WHERE j.id=?"
        args = (jobs[0]["id"],)
    for row in db.execute(query, args):
        job = wanted[row["job_id"]]
        authorized = bool(row["owner_hash"]) and compare_digest(row["owner_hash"], owner_hash(token))
        job["authorized"] = authorized
        if row["base_sha256"]:
            job.update(mode="agent", direct_move=bool(row["direct_move"]))
            if authorized and row["last_result"]:
                try:
                    job["agent_result_status"] = json.loads(row["last_result"]).get("status")
                except (AttributeError, TypeError, ValueError, RecursionError):
                    job["agent_result_status"] = "unverified"
            if authorized and row["contract_event"]:
                try:
                    event = json.loads(row["contract_event"])
                    job["contract"] = _public_contract(event["contract"], event["contract_sha256"])
                except (AttributeError, TypeError, KeyError, ValueError, RecursionError, OverflowError):
                    job["contract"] = None
        if not authorized:
            job.update(prompt="다른 브라우저의 작업", session_id=None, selected_object_id=None, error=None, command=None)
        elif row["id"]:
            job["candidate"] = {
                **{key: row[key] for key in ("id", "sha256", "base_sha256", "expires_at", "approved_revision")},
                **{key: json.loads(row[key]) for key in ("checks", "changes", "versions")},
                "status": candidate_state(row), "authorized": authorized,
            }
            if candidate_state(row) == "draft" and row["last_result"]:
                job["candidate"]["unverified"] = json.loads(row["last_result"]).get("unverified", [])


def enqueue(project, prompt, selected, http, response, *, session_id=None, direct=None):
    from . import workflows

    require_enabled()
    if len(prompt) > 2000:
        raise HTTPException(422, "코드 생성 요청은 2,000자까지 입력할 수 있습니다.")
    if not project["objects"]:
        raise HTTPException(422, "먼저 단층 기본 배치를 만들거나 표시 가능한 IFC를 가져오세요. 빈 IFC는 검증할 수 없습니다.")
    token = browser_token(http, response)
    owner = owner_hash(token)
    key = digest(json.dumps([project["id"], project["revision"], prompt, selected, direct],
                            sort_keys=True).encode())
    with connect() as db:
        db.execute("BEGIN IMMEDIATE")
        if db.execute("SELECT paused FROM operations_settings WHERE id=1").fetchone()[0]:
            raise HTTPException(503, "신규 AI 요청이 일시 중지되었습니다.")
        row = db.execute("SELECT revision FROM projects WHERE id=?", (project["id"],)).fetchone()
        bim._check_revision(row["revision"], project["revision"])
        duplicate = db.execute("""SELECT job_id FROM ifc_jobs JOIN jobs ON jobs.id=ifc_jobs.job_id
            WHERE owner_hash=? AND request_sha256=? AND status IN ('running','queued')""",
            (owner, key)).fetchone()
        if duplicate:
            job_id = duplicate["job_id"]
        else:
            if db.execute("SELECT count(*) FROM jobs WHERE status IN ('running','queued')").fetchone()[0] >= MAX_PENDING:
                raise HTTPException(429, "대기열이 가득 찼습니다. 진행 중인 작업을 확인하세요.")
            job_id = uuid4().hex
            db.execute("""INSERT INTO jobs
                (id, project_id, base_revision, mode, prompt, selected_object_id, session_id, status, created_at)
                VALUES (?, ?, ?, 'live', ?, ?, ?, 'queued', ?)""",
                (job_id, project["id"], project["revision"], prompt, selected, session_id, now()))
            db.execute("INSERT INTO ifc_jobs VALUES (?,?,?,?,?)", (
                job_id, owner, project["ifc_sha256"], json.dumps(direct) if direct else None, key))
            workflows.add_event(db, job_id, "user", "system", "queued",
                                "IFC 직접 이동 요청" if direct else "코드 생성 요청",
                                payload={"revision": project["revision"], "input_sha256": project["ifc_sha256"]})
    workflows.wake.set()
    return workflows.job_detail(job_id, token)


@router.post("/projects/{project_id}/move", status_code=202)
def move(project_id: str, change: bim.ChangeRequest, http: Request, response: Response):
    require_enabled()
    project = bim.get_project(project_id)
    bim._check_revision(project["revision"], change.base_revision)
    require_bound_scene(project)
    command = change.command
    if not isinstance(command, bim.MoveCommand) or max(abs(command.dx), abs(command.dy)) < 1e-6:
        raise HTTPException(422, "X 또는 Y 이동값을 입력하세요.")
    if not any(item["id"] == command.object_id and item["movable"] for item in project["objects"]):
        raise HTTPException(422, "단독으로 이동할 수 있는 가구를 선택하세요.")
    return enqueue(project, f"선택 가구 이동 · X {command.dx:+g} m · Y {command.dy:+g} m",
                   command.object_id, http, response, direct=command.model_dump())


def _scene(job_id):
    raw = runner.read_artifact(job_id, "scene.json")
    scene = json.loads(raw)
    if scene["warnings"] or not scene["objects"]:
        raise HTTPException(422, "모든 객체의 형상 변환을 확인하지 못했습니다. 누락된 형상이 있는 후보는 저장할 수 없습니다.")
    for item in scene["objects"]:
        item["movable"] = item["kind"] == "furniture"
    return scene | {"warnings": [WARNING]}, digest(raw)


def _ready():
    from .code_agent import preflight

    # One retry is limited to transient transport errors before any job exists.
    # The guest performs another isolation probe immediately before execution.
    try:
        preflight()
    except RuntimeError as error:
        if not re.search(r"timed out|WinError (?:10054|10060|10061)|closed an incomplete response", str(error)):
            raise
        logger.warning("IFC broker readiness transport unavailable; retrying once")
        time.sleep(0.5)
        preflight()


def verify_import(content: bytes) -> dict:
    if not content or len(content) > runner.MAX_IFC:
        raise HTTPException(422, "IFC 파일 크기를 확인하세요.")
    stage = "readiness"
    try:
        _ready()
        stage = "import"
        job = runner.run_code(
            "from pathlib import Path\nPath('/work/candidate.ifc').write_bytes(Path('/job/input.ifc').read_bytes())",
            content)
        if job["status"] != "succeeded" or runner.read_artifact(job["job_id"], "candidate.ifc") != content:
            logger.warning("IFC import rejected at job %s, verification=%s",
                           job["job_id"], job["verification"]["status"])
            raise HTTPException(422, "격리된 IFC 구조·형상 검사에 실패했습니다. 파일과 VM 상태를 확인하세요.")
        stage = "scene"
        return _scene(job["job_id"])[0]
    except (OSError, ValueError, RuntimeError) as exc:
        logger.warning("IFC VM unavailable during %s (%s, errno=%s)", stage, type(exc).__name__,
                       getattr(exc, "errno", None))
        raise HTTPException(503, f"IFC 검증 VM을 사용할 수 없습니다 ({stage}).") from exc


DIRECT_SOURCE = """
import ifcopenshell
import ifcopenshell.api.geometry
import ifcopenshell.util.placement
import ifcopenshell.util.unit

def move(guid, dx, dy):
    model = ifcopenshell.open('/job/input.ifc')
    obj = model.by_guid(guid)
    loc = obj.ObjectPlacement
    if (not obj.is_a('IfcFurnishingElement') or not loc or not loc.is_a('IfcLocalPlacement')
            or loc.ReferencedByPlacements or obj.IsDecomposedBy or getattr(obj, 'IsNestedBy', ())
            or getattr(obj, 'HasOpenings', ())):
        raise ValueError('Only standalone furniture can be moved.')
    matrix = ifcopenshell.util.placement.get_local_placement(loc)
    matrix[:3, 3] *= ifcopenshell.util.unit.calculate_unit_scale(model)
    matrix[:2, 3] += (dx, dy)
    ifcopenshell.api.geometry.edit_object_placement(model, product=obj, matrix=matrix, is_si=True)
    model.write('/work/candidate.ifc')
"""


def direct_move(job, content):
    from . import semantic_checks, workflows

    command = bim.MoveCommand.model_validate_json(job["direct_move"])
    _ready()
    source = DIRECT_SOURCE + f"\nmove({command.object_id!r}, {command.dx!r}, {command.dy!r})\n"
    executed = runner.run_code(source, content)
    if job.get("id"):
        workflows.record(job["id"], "system", "user", "direct_move", "직접 편집 코드 격리 실행",
                         payload={"runner_id": executed["job_id"], "code_sha256": digest(source.encode()),
                                  "command": command.model_dump(), "status": executed["status"]})
    if executed["status"] != "succeeded":
        raise HTTPException(422, "가구의 단독 이동에 실패했습니다. 연결 객체와 IFC 배치를 확인하세요.")
    candidate = runner.read_artifact(executed["job_id"], "candidate.ifc")
    verdict = semantic_checks.validate({
        "request": job["prompt"], "selected_ids": [command.object_id], "input_ifc": content,
        "input_sha256": job["base_sha256"],
        "rubric": {"action": "transform", "delta": [command.dx, command.dy, 0.0], "rotation_deg": 0.0},
    }, candidate)
    return {"status": "passed" if verdict["passed"] else "requirements_failed", "runner": executed,
            "candidate_sha256": digest(candidate), "validation": verdict}


def move_imported(content, command, description):
    """Legacy explicit commit: use the same guest-only edit and independent comparison."""
    base = digest(content)
    try:
        result = direct_move({"direct_move": command.model_dump_json(), "prompt": description,
                              "base_sha256": base}, content)
        job_id = result["runner"]["job_id"]
        verified = result["validation"]
        if not _successful_verdict(verified, base, result["candidate_sha256"]):
            raise HTTPException(422, "이동 결과를 독립적으로 검증하지 못했습니다.")
        candidate = runner.read_artifact(job_id, "candidate.ifc")
        if (digest(candidate) != result["candidate_sha256"] or digest(candidate) == base
                or job_id == verified["checker_job_id"]
                or runner.read_artifact(verified["checker_job_id"], "candidate.ifc") != candidate):
            raise HTTPException(409, "이동 후보와 검증한 IFC가 일치하지 않습니다.")
        scene, _ = _scene(job_id)
        return scene | {"description": description}, candidate
    except (RuntimeError, OSError, ValueError) as exc:
        raise HTTPException(503, "가져온 IFC 이동에는 사용 가능한 격리 VM이 필요합니다.") from exc


def _emit(job_id, event):
    from . import workflows

    role = event["role"]
    kind = event["kind"]
    data = event["data"]
    if role not in {"design", "review", "system"} or not isinstance(data, dict) or not isinstance(kind, str):
        raise ValueError("Invalid workflow event")
    if len(json.dumps(data, ensure_ascii=False, allow_nan=False).encode()) > 1024 * 1024:
        raise ValueError("Workflow event is too large")
    labels = {"model": "모델 응답", "tool": "조회 도구", "code": "생성 코드", "execution": "격리 실행",
              "validation": "독립 검증", "review": "설계 검토", "plan": "작업 계획", "requirements": "요구사항",
              "evidence": "검토 근거", "repair_request": "수정 요청", "finish": "처리 결과", "request": "작업 요청",
              "correction": "측정값과 수정 사항", "diagnostic_reference": "관련 API 설명", "clarification": "추가 확인",
              "contract": "작업 조건과 검증 기준",
              "placement_defaults": "작업실 배치 기준", "intent":"현재 요청과 대상", "survey":"기준 IFC 실측",
              "investigate":"격리 조사 코드와 관측", "audit":"원문 대조", "replan":"재계획",
              "proportions":"설계 전 용도와 비례 제안", "assessment":"요구사항별 실제 근거"}
    workflows.record(job_id, role, event.get("recipient", "system"), kind, labels.get(kind, kind), payload=data,
                     proposal_version=event.get("attempt"), role=role if role != "system" else None,
                     model=data.get("name") if kind == "model" else None, model_call=kind == "model",
                     duration_ms=data.get("duration_ms"), tokens_per_second=data.get("tokens_per_second"))


def previous_change(db, project, revision, base):
    """Only approved, hash-matched facts at this exact head. No previous user text, code, or failed work."""
    row = db.execute("""SELECT c.changes FROM ifc_candidates c JOIN jobs j ON j.id=c.job_id
        WHERE j.project_id=? AND c.approved_revision=? AND c.sha256=? AND c.status='approved'""",
        (project, revision, base)).fetchone()
    if not row:
        return []
    delta=json.loads(row["changes"])
    return [item["guid"] for k in ("new_objects","changes") for item in delta.get(k,[])
            if item.get("op")!="delete" and isinstance(item.get("guid"),str)]


def execute(job):
    from . import workflows

    def cancelled():
        try:
            workflows.ensure_running(job["id"])
        except workflows.JobStopped:
            return True
        return False

    workflows.ensure_running(job["id"])
    current = bim.get_project(job["project_id"])
    bim._check_revision(current["revision"], job["base_revision"])
    require_bound_scene(current)  # Also applies to queued jobs recovered after a restart.
    content = bim._revision_content(job["project_id"], job["base_revision"])["ifc"]
    if digest(content) != job["base_sha256"]:
        raise HTTPException(409, "기준 IFC가 변경되었습니다.")
    if job["direct_move"]:
        try:
            result = direct_move(job, content)
        except (RuntimeError, OSError, ValueError) as exc:
            raise HTTPException(503, "격리 실행 또는 독립 검증을 사용할 수 없습니다. VM 준비 상태를 확인하세요.") from exc
    else:
        from .autonomous_agent import run_web_job

        try:
            with connect() as db:
                previous=previous_change(db,job["project_id"],job["base_revision"],job["base_sha256"])
            result = run_web_job(previous=previous,job_id=job["id"], request=job["prompt"], input_ifc=content,
                                 revision=f"{job['project_id']}@{job['base_revision']}",
                                 selected_ids=[job["selected_object_id"]] if job["selected_object_id"] else [],
                                 cancelled=cancelled, emit=lambda event: _emit(job["id"], event))
        except (OSError, RuntimeError, ValueError) as exc:
            raise HTTPException(503, "모델 및 VM 준비를 확인하세요. Ollama 설치 목록과 격리 회귀 기록이 필요합니다.") from exc
    workflows.ensure_running(job["id"])
    verdict = result.get("validation") or {}
    record = {"status": result.get("status"), "validation": verdict,
              "candidate_sha256": result.get("candidate_sha256")}
    if "contract" in result or "contract_sha256" in result:
        record.update(contract=result.get("contract"), contract_sha256=result.get("contract_sha256"))
    try:
        if result.get("status") not in ("passed","draft"):
            detail = result.get("error") or f"요구사항 검증 미통과 ({result.get('status')})"
            raise HTTPException(422, str(detail)[:2048])
        if (record.get("contract") or {}).get("version")==2:
            record.update(review=result["review"],assessment=result["assessment"])
            if record["status"]=="draft":
                from .open_agent import public_limit
                record["unverified"]=public_limit(verdict,record["assessment"])
        publish(job, result, record)
    except HTTPException as exc:
        if record["status"] == "passed":
            record["status"] = "unverified"
        workflows.record(job["id"], "system", "user", "verdict", "후보 판정",
                         payload={**record, "error": str(exc.detail)[:2048]})
        raise


def _eligible(record,base_sha,candidate_sha):
    verdict=record["validation"]
    if record["status"]=="draft":
        return (record.get("contract",{}).get("version")==2 and bool(record.get("unverified"))
                and not verdict.get("evaluation_error") and verdict.get("input_sha256")==base_sha
                and verdict.get("candidate_sha256")==candidate_sha and bool(verdict.get("checks"))
                and all(x is True for x in verdict["checks"].values()))
    return record["status"]=="passed" and _successful_verdict(verdict,base_sha,candidate_sha)


def _successful_verdict(verdict, base_sha, candidate_sha):
    checks = verdict.get("checks")
    return (verdict.get("passed") is True and isinstance(checks, dict) and bool(checks)
            and all(value is True for value in checks.values()) and verdict.get("unverified") == []
            and not verdict.get("evaluation_error") and verdict.get("input_sha256") == base_sha
            and verdict.get("candidate_sha256") == candidate_sha)


def _placement_digest():
    return digest(Path(__file__).with_name("placement_guard.py").read_bytes())


def _placement_valid(rule, selected, verdict, versions, *, contracted):
    """Check the exact selection and current placement proof for every model-generated change."""
    from . import placement_guard

    measurements = verdict.get("measurements")
    if not isinstance(measurements, dict):
        return False
    check = "free_placement_has_clear_world_bounds"
    if rule is None:  # The separate, trusted direct-move workflow has no agent placement policy.
        return ("new_objects" not in measurements and "new_element_count" not in measurements
                and check not in verdict["checks"] and "placement_sha256" not in verdict and "placement" not in versions)
    try:
        expected = _placement_digest()
    except OSError:
        return False
    if rule.get("action") == "transform":
        changes = measurements.get("changes")
        if (not isinstance(changes, list) or len(changes) != 1 or not isinstance(changes[0], dict)
                or [changes[0].get("guid")] != selected
                or "new_objects" in measurements or "new_element_count" in measurements):
            return False
    elif rule.get("action") == "add":
        added = measurements.get("new_objects")
        if (not isinstance(added, list) or len(added) != len(rule["products"])
                or measurements.get("new_element_count") != len(added)
                or not contracted and not placement_guard.storey_evidence_valid(verdict)):
            return False
    else:
        return False
    return (measurements.get("overlapping_bounds_m") == []
            and verdict["checks"].get(check) is True
            and verdict.get("placement_sha256") == versions.get("placement") == expected)


def _public_contract(contract, sha):
    """Expose the public plan to its owner without returning the entire IFC evidence in every poll."""
    from . import contract_validation, web_contract

    summary, assumptions = contract["summary"], contract["assumptions"]
    if contract.get("version")==2:
        from . import open_delta
        if not open_delta.valid_rule(contract["rule"],contract["selected_ids"]) or web_contract.digest(contract)!=sha:
            raise ValueError("Invalid change contract")
        return dict(summary=summary,assumptions=assumptions,sha256=sha,rule=contract["rule"],intent=contract["intent"])
    if (not isinstance(summary, str) or not summary.strip() or not isinstance(assumptions, list)
            or not all(isinstance(note, str) and note.strip() for note in assumptions)
            or not isinstance(sha, str) or not re.fullmatch(r"[a-f0-9]{64}", sha)
            or not contract_validation.valid_rule(contract["rule"], contract["selected_ids"])
            or web_contract.digest(contract) != sha):
        raise ValueError("Malformed public contract")
    return {"summary": summary, "assumptions": assumptions, "sha256": sha, "rule": contract["rule"]}


def _contract_evidence(rule, selected, verdict):
    from . import contract_validation

    if (verdict["rule_sha256"] != contract_validation.rule_digest(rule, selected)
            or not contract_validation.required_checks(rule).issubset(verdict["checks"])):
        return False
    measurements = verdict["measurements"]
    if rule["action"] == "transform":
        changes = measurements["changes"]
        return ([item["guid"] for item in changes] == selected
                and changes[0]["ifc_class"] == rule["ifc_class"]
                and {"translation_m", "orientation"} <= changes[0].keys())
    added, products = measurements["new_objects"], rule["products"]
    return (len(added) == len(products) == len({item["guid"] for item in added})
            and {item["product_index"] for item in added} == set(range(len(products)))
            and all(item["ifc_class"] == products[item["product_index"]]["ifc_class"]
                    and contract_validation.GUID.fullmatch(item["guid"])
                    and {"size_m", "min_m", "centroid_m", "volume_m3"} <= item.keys() for item in added))


def _confirm_open(db, job_id, job, selected, record, versions, event, code):
    from . import open_agent, open_delta, open_intent
    contract=record["contract"]
    verdict=record["validation"]
    sha=open_intent.digest(contract)
    binding=dict(request=job["prompt"],revision=f"{job['project_id']}@{job['base_revision']}",
        selected_ids=selected,input_sha256=job["base_sha256"],
        previous=previous_change(db,job["project_id"],job["base_revision"],job["base_sha256"]))
    proof={r["kind"]:json.loads(r["payload"]) for r in db.execute(
        """SELECT kind,payload FROM agent_events WHERE job_id=? AND id>? AND
           kind IN ('review','assessment','validation','execution','code') ORDER BY id""",(job_id,code-1))}
    if not (binding["input_sha256"]==verdict["input_sha256"] and open_intent.binding(contract,binding)
            and sha==event["contract_sha256"]==open_intent.digest(event["contract"])
            and sha==verdict["contract_sha256"]==record["contract_sha256"]==versions["contract"]
            and versions.get("placement")==verdict["placement_sha256"]
            and versions["requirements"]==verdict["checker_sha256"]
            and versions["agent"]==open_agent.VERSION and versions["stage"]==record["status"]
            and proof["execution"]["job_id"]==versions["producer"]
            and proof["execution"]["verification"]["status"]=="passed"
            and proof["validation"]==verdict and proof["review"]==record["review"]
            and proof["assessment"]==record["assessment"]==open_agent.requirements_review(contract,verdict,record["review"])
            and record["assessment"]["action"]==record["status"]
            and open_delta.evidence_valid(contract["rule"],selected,verdict)
            and record["status"] in ("draft","passed")):
        raise ValueError("Unbound language or geometry evidence")
    if record["status"]=="draft" and record["unverified"]!=open_agent.public_limit(verdict,record["assessment"]):
        raise ValueError("Missing draft limitations")


def _check_submission(db, job_id, record, versions, status_code):
    """Bind the original pre-code plan to the checker evidence and the stored approval version."""
    from . import semantic_checks

    job = db.execute("""SELECT j.prompt,j.project_id,j.base_revision,j.selected_object_id,a.direct_move,a.base_sha256
        FROM jobs j JOIN ifc_jobs a ON a.job_id=j.id WHERE j.id=?""", (job_id,)).fetchone()
    plans = db.execute("""SELECT id,payload FROM agent_events WHERE job_id=? AND kind='contract'
        ORDER BY id LIMIT 2""", (job_id,)).fetchall()
    selected = [job["selected_object_id"]] if job["selected_object_id"] else []
    verdict = record["validation"]
    contract = record.get("contract")
    rule = None
    try:
        if (plans or "contract" in record or "contract_sha256" in record
                or "contract_sha256" in verdict or "contract" in versions):
            from . import contract_validation, web_contract

            code = db.execute("SELECT MIN(id) FROM agent_events WHERE job_id=? AND kind='code'", (job_id,)).fetchone()[0]
            if job["direct_move"] or len(plans) != 1 or code is None or plans[0]["id"] >= code:
                raise ValueError("Missing or late contract")
            event = json.loads(plans[0]["payload"])
            sha = web_contract.digest(contract)
            _public_contract(contract, sha)
            if contract["version"]==2:
                _confirm_open(db,job_id,job,selected,record,versions,event,code)
                return
            if (contract["version"] != 1
                    or not web_contract.valid_binding(contract, job["prompt"], job["base_sha256"], selected)
                    or web_contract.digest(event["contract"]) != sha or event["contract_sha256"] != sha
                    or record["contract_sha256"] != sha or verdict["contract_sha256"] != sha
                    or versions["contract"] != sha or verdict["checker_sha256"] != contract_validation.checker_digest()):
                raise ValueError("Contract or checker mismatch")
            rule = contract["rule"]
            if not _contract_evidence(rule, selected, verdict):
                raise ValueError("Incomplete independent evidence")
        elif not job["direct_move"]:
            rule = semantic_checks.parse_request(job["prompt"], selected)
            if not rule or verdict["checker_sha256"] != semantic_checks.checker_digest():
                raise ValueError("Unverified free-form request")
    except (AttributeError, TypeError, KeyError, ValueError, OSError, RecursionError, OverflowError, IndexError) as exc:
        raise HTTPException(status_code, "요청·선택 객체·설계 조건과 독립 검사 근거가 일치하지 않습니다. "
                            "기준 도면과 조건을 확인하고 새 후보를 요청하세요.") from exc
    if not _placement_valid(rule, selected, verdict, versions, contracted=contract is not None):
        raise HTTPException(status_code, "배치 검사 결과 또는 검사기 버전을 확인할 수 없습니다. 새 후보를 요청하세요.")


def publish(job, result, record):
    from . import workflows

    verdict = result["validation"]
    if not _eligible(record,job["base_sha256"],result["candidate_sha256"]):
        raise HTTPException(422, "독립 판정의 필수 검사가 누락되었거나 기준 IFC가 다릅니다.")
    producer = result["runner"]["job_id"]
    checker = verdict["checker_job_id"]
    artifact = runner.read_artifact(producer, "candidate.ifc")
    if (producer == checker or digest(artifact) != result["candidate_sha256"]
            or result["candidate_sha256"] == job["base_sha256"]
            or runner.read_artifact(checker, "candidate.ifc") != artifact):
        raise HTTPException(422, "실행 및 독립 검증 결과의 변경 내용이나 해시가 올바르지 않습니다.")
    _, scene_hash = _scene(producer)
    versions = {"requirements": verdict["checker_sha256"],
                "verifier": digest((ROOT / "scripts/sandbox/guest/verify_ifc.py").read_bytes()),
                "converter": digest(Path(runner.__file__).read_bytes())}
    if "placement_sha256" in verdict:
        versions["placement"] = verdict["placement_sha256"]
    if "contract_sha256" in record:
        versions["contract"] = record["contract_sha256"]
    if (record.get("contract") or {}).get("version")==2:
        from .open_agent import VERSION
        versions.update(stage=record["status"],producer=producer,agent=VERSION)
    candidate_id = uuid4().hex
    expires = (datetime.now(timezone.utc) + TTL).isoformat(timespec="milliseconds")
    with connect() as db:
        db.execute("BEGIN IMMEDIATE")
        if workflows.stopping.is_set() or workflows.require_job(db, job["id"])["status"] != "running":
            raise workflows.JobStopped
        head = bim._project(db, job["project_id"])
        require_bound_scene(head)
        if head["revision"] != job["base_revision"] or head["ifc_sha256"] != job["base_sha256"]:
            raise HTTPException(409, workflows.STALE_REVISION)
        _check_submission(db, job["id"], record, versions, 422)
        workflows.add_event(db, job["id"], "system", "user", "verdict", "후보 판정", payload=record)
        db.execute("""INSERT INTO ifc_candidates
            (id,job_id,status,created_at,expires_at,sha256,scene_sha256,runner_id,checker_id,checks,changes,versions)
            VALUES (?,?,'pending',?,?,?,?,?,?,?,?,?)""",
            (candidate_id, job["id"], now(), expires, result["candidate_sha256"], scene_hash,
             producer, checker, json.dumps(verdict["checks"]), json.dumps(verdict["measurements"], allow_nan=False),
             json.dumps(versions)))
        db.execute("UPDATE jobs SET status='completed',finished_at=? WHERE id=?", (now(), job["id"]))
        workflows.add_event(db, job["id"], "system", "user", "completed", "검토용 초안 · 승인 불가" if record["status"]=="draft" else "독립 검증 통과 · 승인 대기",
                            payload={"candidate_id": candidate_id, "sha256": result["candidate_sha256"],
                                     "scene_sha256": scene_hash, "expires_at": expires,
                                     "project_id": job["project_id"], "base_revision": job["base_revision"],
                                     "runner_id": producer, "checker_id": checker, "versions": versions})


class Decision(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid")
    project_id: str = Field(min_length=1, max_length=80)
    base_revision: int = Field(ge=1)
    sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    contract_sha256: str | None = Field(default=None, pattern=r"^[0-9a-f]{64}$")


def _candidate(db, candidate_id, token, decision=None, *, approving=False):
    require_enabled()
    row = db.execute("""SELECT c.*, j.project_id,j.base_revision,j.prompt,a.base_sha256,p.revision AS head
        FROM ifc_candidates c JOIN ifc_jobs a ON c.job_id=a.job_id JOIN jobs j ON j.id=c.job_id
        JOIN projects p ON p.id=j.project_id WHERE c.id=?""", (candidate_id,)).fetchone()
    if not row:
        raise HTTPException(404, "IFC 후보를 찾을 수 없습니다.")
    check_owner(db, row["job_id"], token)
    state = candidate_state(row)
    if decision and (decision.project_id, decision.base_revision, decision.sha256) != (
            row["project_id"], row["base_revision"], row["sha256"]):
        raise HTTPException(409, "후보의 프로젝트, 기준 Revision 또는 IFC 해시가 다릅니다.")
    if state=="draft" and approving:
        raise HTTPException(409,"일부 조건이 미검증인 초안은 승인할 수 없습니다.")
    if state not in ("pending","draft") and (decision or state != "approved"):
        raise HTTPException(409, f"후보를 사용할 수 없습니다 ({state}).")
    # Compare the candidate projection to the original approval evidence. This
    # catches missing/changed rows after a partial restore or accidental edit.
    try:
        events = {e["kind"]: json.loads(e["payload"]) for e in db.execute(
            """SELECT kind,payload FROM agent_events WHERE job_id=? AND kind IN ('verdict','completed')
               ORDER BY id""", (row["job_id"],))}
        verdict = events["verdict"]["validation"]
        binding = events["completed"]
        if (events["verdict"]["status"] != ("draft" if state=="draft" else "passed")
                or binding["versions"].get("producer",row["runner_id"])!=row["runner_id"]
                or events["verdict"]["candidate_sha256"] != row["sha256"]
                or not _eligible(events["verdict"],row["base_sha256"],row["sha256"])
                or verdict["checker_job_id"] != row["checker_id"]
                or verdict["checker_sha256"] != binding["versions"]["requirements"]
                or verdict["checks"] != json.loads(row["checks"])
                or verdict["measurements"] != json.loads(row["changes"])
                or binding["candidate_id"] != candidate_id or binding["versions"] != json.loads(row["versions"])
                or any(binding[k] != row[k] for k in ("sha256", "scene_sha256", "runner_id", "checker_id",
                                                       "project_id", "base_revision", "expires_at"))):
            raise ValueError("Candidate and event data differ")
        if state in ("pending","draft") and (approving or decision is None):
            _check_submission(db, row["job_id"], events["verdict"], binding["versions"], 409)
            if approving and decision.contract_sha256 != binding["versions"].get("contract"):
                raise HTTPException(409, "미리보기에서 확인한 설계 조건의 해시가 다릅니다.")
    except (ValueError, KeyError, AttributeError, TypeError) as exc:
        raise HTTPException(409, "후보와 저장된 독립 판정 기록이 일치하지 않습니다.") from exc
    return row


def _bound(row):
    try:
        content = runner.read_artifact(row["runner_id"], "candidate.ifc")
        snapshot, scene_hash = _scene(row["runner_id"])
        if (digest(content) != row["sha256"] or scene_hash != row["scene_sha256"]
                or runner.read_artifact(row["checker_id"], "candidate.ifc") != content):
            raise ValueError("Hash mismatch")
    except (ValueError, RuntimeError, OSError) as exc:
        raise HTTPException(409, "검증된 원본 후보 또는 메시가 변경되었거나 없습니다.") from exc
    snapshot.update(description=row["prompt"][:200], ifc_sha256=row["sha256"],
                    contract_sha256=json.loads(row["versions"]).get("contract"))
    return snapshot, content


@router.get("/candidates/{candidate_id}")
def preview(candidate_id: str, http: Request, response: Response):
    response.headers["Cache-Control"] = "no-store"
    with connect() as db:
        return _bound(_candidate(db, candidate_id, http.cookies.get(COOKIE)))[0]


@router.get("/candidates/{candidate_id}/ifc")
def download(candidate_id: str, http: Request):
    with connect() as db:
        row = _candidate(db, candidate_id, http.cookies.get(COOKIE))
        if candidate_state(row)=="draft":
            raise HTTPException(409, "검토용 초안은 미리보기만 가능합니다.")
        _, content = _bound(row)
    return Response(content, media_type="application/octet-stream", headers={
        "Content-Disposition": f'attachment; filename="candidate-{row["id"]}.ifc"', "Cache-Control": "no-store"})


@router.post("/candidates/{candidate_id}/approve")
def approve(candidate_id: str, decision: Decision, http: Request):
    from . import workflows

    with connect() as db:
        db.execute("BEGIN IMMEDIATE")
        row = _candidate(db, candidate_id, http.cookies.get(COOKIE), decision, approving=True)
        head = bim._project(db, row["project_id"])
        require_bound_scene(head)
        if head["ifc_sha256"] != row["base_sha256"]:
            raise HTTPException(409, "기준 IFC 해시가 변경되었습니다.")
        snapshot, content = _bound(row)
        project = bim._append_revision(db, row["project_id"], row["base_revision"], snapshot, content, native=True)
        db.execute("UPDATE ifc_candidates SET status='approved',approved_revision=? WHERE id=?",
                   (project["revision"], candidate_id))
        workflows.add_event(db, row["job_id"], "user", "system", "approval", "후보 IFC 저장",
                            payload={"revision": project["revision"], "sha256": project["ifc_sha256"]})
        return project


@router.post("/candidates/{candidate_id}/reject")
def reject(candidate_id: str, decision: Decision, http: Request):
    from . import workflows

    token = http.cookies.get(COOKIE)
    with connect() as db:
        db.execute("BEGIN IMMEDIATE")
        row = _candidate(db, candidate_id, token, decision)
        db.execute("UPDATE ifc_candidates SET status='rejected' WHERE id=?", (candidate_id,))
        workflows.add_event(db, row["job_id"], "user", "system", "rejection", "후보 IFC 거절")
    return workflows.job_detail(row["job_id"], token)


class Revert(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid")
    base_revision: int = Field(ge=1)
    revision: int = Field(ge=1)


@router.post("/projects/{project_id}/revert")
def revert(project_id: str, data: Revert):
    require_enabled()
    with connect() as db:
        db.execute("BEGIN IMMEDIATE")
        head = bim._project(db, project_id)
        bim._check_revision(head["revision"], data.base_revision)
        if data.revision >= data.base_revision:
            raise HTTPException(422, "이전 Revision을 선택하세요.")
        snapshot = bim._project(db, project_id, data.revision)
        # The target, not the current head, supplies the new revision's scene.
        require_bound_scene(snapshot)
        content = db.execute("SELECT ifc FROM project_revisions WHERE project_id=? AND revision=?",
                             (project_id, data.revision)).fetchone()["ifc"]
        snapshot["description"] = f"Revision {data.revision} 복원"
        return bim._append_revision(db, project_id, data.base_revision, snapshot, content, native=snapshot["ifc_native"])
