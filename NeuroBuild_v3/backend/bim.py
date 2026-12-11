import hashlib
import json
from math import pi
import sqlite3
from pathlib import PurePath
from typing import Annotated, Any, Literal
from urllib.parse import quote
from uuid import NAMESPACE_URL, uuid4, uuid5

import ifcopenshell.guid
from fastapi import APIRouter, HTTPException, Query, Request, Response
from pydantic import BaseModel, ConfigDict, Field, StringConstraints
from starlette.concurrency import run_in_threadpool

from . import ifc
from .store import connect, now


router = APIRouter(prefix="/api")
MIN_LAYOUT_SIZE = 4
MAX_LAYOUT_SIZE = 100
MAX_MOVE_METRES = 1000
MAX_IFC_BYTES = 16 * 1024 * 1024
LEGACY_CONCEPT_WARNING = "개념 배치입니다. 문·창문, 충돌, 구조 안전, 건축 법규 검증은 지원 범위에 포함되지 않습니다."
CONCEPT_WARNING = "개념 배치입니다. 문 생성, 충돌, 구조 안전, 건축 법규 검증은 지원 범위에 포함되지 않습니다."
EXTERIOR_WALL_KEYS = ("north", "south-left", "south-right", "west", "east")
WINDOW_WIDTH = 1.2
WINDOW_HEIGHT = 1.0
WINDOW_DEPTH = 0.10
WINDOW_SILL = 0.90


class NewProject(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)]


class MoveCommand(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False, strict=True)
    type: Literal["move"]
    object_id: Annotated[str, StringConstraints(min_length=1, max_length=64)]
    dx: Annotated[float, Field(ge=-MAX_MOVE_METRES, le=MAX_MOVE_METRES)]
    dy: Annotated[float, Field(ge=-MAX_MOVE_METRES, le=MAX_MOVE_METRES)]


class CreateLayoutCommand(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False, strict=True)
    type: Literal["create_layout"]
    width: Annotated[float, Field(ge=MIN_LAYOUT_SIZE, le=MAX_LAYOUT_SIZE)]
    depth: Annotated[float, Field(ge=MIN_LAYOUT_SIZE, le=MAX_LAYOUT_SIZE)]


class AddExteriorWindowsCommand(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    type: Literal["add_exterior_windows"]


Command = Annotated[MoveCommand | CreateLayoutCommand | AddExteriorWindowsCommand, Field(discriminator="type")]


class ChangeRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    base_revision: Annotated[int, Field(ge=1, strict=True)]
    command: Command


def _layout_id(project_id: str, revision: int, key: str) -> str:
    return ifcopenshell.guid.compress(uuid5(NAMESPACE_URL, f"neurobuild/{project_id}/{revision}/{key}").hex)


def _layout(project_id: str, revision: int, width: float, depth: float) -> list[dict[str, Any]]:
    wall = 0.18
    specifications = [
        ("slab", "단층 바닥", "floor", 0, 0, -0.20, width, depth, 0.20),
        ("north", "북측 외벽", "wall", 0, (depth - wall) / 2, 0, width, wall, 2.8),
        ("south-left", "남측 외벽 A", "wall", -(width + 1.2) / 4, -(depth - wall) / 2, 0, (width - 1.2) / 2, wall, 2.8),
        ("south-right", "남측 외벽 B", "wall", (width + 1.2) / 4, -(depth - wall) / 2, 0, (width - 1.2) / 2, wall, 2.8),
        ("west", "서측 외벽", "wall", -(width - wall) / 2, 0, 0, wall, depth - wall * 2, 2.8),
        ("east", "동측 외벽", "wall", (width - wall) / 2, 0, 0, wall, depth - wall * 2, 2.8),
        ("partition", "실내 칸막이", "wall", width / 6, (depth + 0.9) / 4 - wall / 2, 0, 0.12, (depth - 0.9) / 2 - wall, 2.8),
        ("table", "작업 테이블", "furniture", -width / 5, depth / 8, 0, 1.6, 0.8, 0.76),
        ("bench", "수납 벤치", "furniture", width / 3, depth / 5, 0, 0.9, 0.45, 0.55),
    ]
    return [
        {
            "id": _layout_id(project_id, revision, key),
            "name": label, "kind": kind, "x": x, "y": y, "z": z,
            "width": w, "depth": d, "height": h, "rotation": 0,
            "color": "#ac8063" if key == "bench" else ifc.COLORS[kind], "movable": kind == "furniture",
        }
        for key, label, kind, x, y, z, w, d, h in specifications
    ]


def _add_revision(
    db: sqlite3.Connection,
    project_id: str,
    revision: int,
    snapshot: dict[str, Any],
    content: bytes,
) -> None:
    db.execute(
        """INSERT INTO project_revisions
            (project_id, revision, created_at, description, objects, warnings, ifc)
            VALUES (?, ?, ?, ?, ?, ?, ?)""",
        (
            project_id, revision, now(), snapshot["description"],
            json.dumps(snapshot["objects"], ensure_ascii=False),
            json.dumps(snapshot["warnings"], ensure_ascii=False), content,
        ),
    )


def _insert_project(
    db: sqlite3.Connection, project_id: str, name: str, snapshot: dict[str, Any], content: bytes,
) -> None:
    db.execute("INSERT INTO projects (id, name, created_at, revision) VALUES (?, ?, ?, 1)", (project_id, name, now()))
    _add_revision(db, project_id, 1, snapshot, content)


def initialize() -> None:
    with connect() as db:
        db.execute("PRAGMA journal_mode = WAL")
        db.executescript("""
            CREATE TABLE IF NOT EXISTS projects (
                id TEXT PRIMARY KEY,
                name TEXT NOT NULL,
                created_at TEXT NOT NULL,
                revision INTEGER NOT NULL
            );
            CREATE TABLE IF NOT EXISTS project_revisions (
                project_id TEXT NOT NULL REFERENCES projects(id),
                revision INTEGER NOT NULL,
                created_at TEXT NOT NULL,
                description TEXT NOT NULL,
                objects TEXT NOT NULL,
                warnings TEXT NOT NULL,
                ifc BLOB NOT NULL,
                PRIMARY KEY (project_id, revision)
            );
        """)
        db.execute("BEGIN IMMEDIATE")
        if db.execute("SELECT 1 FROM projects WHERE id = 'demo'").fetchone():
            return
        name = "한 층 스튜디오"
        objects = _layout("demo", 1, 12, 8)
        _insert_project(db, "demo", name, {
            "description": "예제 단층 도면", "objects": objects, "warnings": [CONCEPT_WARNING],
        }, ifc.generate(name, objects))


def _project(db: sqlite3.Connection, project_id: str, revision: int | None = None) -> dict[str, Any]:
    from .autonomous_web import enabled, native_revision

    row = db.execute(
        """SELECT p.id, p.name, p.created_at, r.revision, r.created_at AS updated_at, r.objects, r.warnings
            FROM projects p JOIN project_revisions r ON r.project_id = p.id AND r.revision = COALESCE(?, p.revision)
            WHERE p.id = ?""",
        (revision, project_id),
    ).fetchone()
    if row is None:
        raise HTTPException(404, "프로젝트를 찾을 수 없습니다.")
    revisions = db.execute(
        """SELECT revision, created_at, description FROM project_revisions
            WHERE project_id = ? ORDER BY revision DESC""",
        (project_id,),
    )
    result = dict(row) | {
        "objects": json.loads(row["objects"]),
        "warnings": [CONCEPT_WARNING if warning == LEGACY_CONCEPT_WARNING else warning for warning in json.loads(row["warnings"])],
        "revisions": [dict(revision) for revision in revisions],
    }
    if enabled():
        content = db.execute("SELECT ifc FROM project_revisions WHERE project_id=? AND revision=?",
                             (project_id, row["revision"])).fetchone()["ifc"]
        result["ifc_sha256"] = hashlib.sha256(content).hexdigest()
        result["ifc_native"] = native_revision(db, project_id, row["revision"], result)
    return result


@router.get("/projects/{project_id}")
def get_project(project_id: str) -> dict[str, Any]:
    with connect() as db:
        db.execute("BEGIN")
        return _project(db, project_id)


@router.get("/projects/{project_id}/revisions/{revision}")
def revision_snapshot(project_id: str, revision: int) -> dict[str, Any]:
    with connect() as db:
        db.execute("BEGIN")
        return _project(db, project_id, revision)


@router.get("/projects")
def projects() -> list[dict[str, Any]]:
    with connect() as db:
        rows = db.execute("""SELECT p.*, r.created_at AS updated_at FROM projects p
            JOIN project_revisions r ON r.project_id = p.id AND r.revision = p.revision
            ORDER BY r.created_at DESC, p.id""")
        return [dict(row) for row in rows]


@router.post("/projects", status_code=201)
def create_project(request: NewProject) -> dict[str, Any]:
    project_id = uuid4().hex
    content = ifc.generate(request.name, [])
    with connect() as db:
        _insert_project(db, project_id, request.name, {
            "description": "새 프로젝트", "objects": [], "warnings": [],
        }, content)
        return _project(db, project_id)


def _check_revision(current: int, base: int) -> None:
    if current != base:
        raise HTTPException(409, "기준 Revision이 변경되었습니다. 최신 도면을 불러와 다시 시도하세요.")


def exterior_walls(project: dict[str, Any]) -> list[dict[str, Any]]:
    # The generated floor ID identifies the layout revision even after furniture moves.
    floor_ids = {obj["id"] for obj in project["objects"] if obj["kind"] == "floor" and "mesh" not in obj}
    layout_revision = next((
        entry["revision"] for entry in project["revisions"]
        if _layout_id(project["id"], entry["revision"], "slab") in floor_ids
    ), None)
    if layout_revision is None:
        return []
    walls_by_id = {obj["id"]: obj for obj in project["objects"] if obj["kind"] == "wall"}
    ids = [_layout_id(project["id"], layout_revision, key) for key in EXTERIOR_WALL_KEYS]
    if any(wall_id not in walls_by_id for wall_id in ids):
        return []
    return [walls_by_id[wall_id] for wall_id in ids]


def _window_plan(project: dict[str, Any]) -> tuple[dict[str, Any], bytes]:
    walls = exterior_walls(project)
    if not walls:
        raise HTTPException(422, "외벽 창문 추가는 NeuroBuild에서 생성한 단층 개념 배치에서 지원합니다.")
    existing_hosts = {obj.get("host_id") for obj in project["objects"] if obj["kind"] == "window"}
    if any(wall["id"] in existing_hosts for wall in walls):
        raise HTTPException(422, "이 도면의 외벽에는 창문이 하나씩 이미 배치되어 있습니다.")
    windows = [
        {
            "id": ifcopenshell.guid.compress(uuid5(NAMESPACE_URL, "neurobuild/window/" + wall["id"]).hex),
            "host_id": wall["id"], "name": wall["name"] + " 창문", "kind": "window",
            "x": wall["x"], "y": wall["y"], "z": wall["z"] + WINDOW_SILL,
            "width": WINDOW_WIDTH, "depth": WINDOW_DEPTH, "height": WINDOW_HEIGHT,
            "rotation": pi / 2 if wall["depth"] > wall["width"] else 0,
            "color": ifc.COLORS["window"], "movable": False,
        }
        for wall in walls
    ]
    previous = _revision_content(project["id"], project["revision"])
    try:
        content, meshes = ifc.add_windows(previous["ifc"], list(zip(walls, windows, strict=True)))
    except (RuntimeError, ValueError) as error:
        raise HTTPException(422, "외벽에 창문 개구부를 만들 수 없습니다.") from error
    objects = [
        obj | {"mesh": meshes[obj["id"]]} if obj["id"] in meshes else obj
        for obj in project["objects"] + windows
    ]
    return {
        "objects": objects,
        "description": f"외벽 창문 {len(windows)}개 · 외벽당 1개 · {WINDOW_WIDTH:g} × {WINDOW_HEIGHT:g} m",
        "warnings": project["warnings"],
    }, content


def _plan(project: dict[str, Any], change: ChangeRequest) -> tuple[dict[str, Any], bytes | None]:
    from .autonomous_web import require_bound_scene

    _check_revision(project["revision"], change.base_revision)
    require_bound_scene(project)
    command = change.command
    if project.get("ifc_native") and not isinstance(command, CreateLayoutCommand):
        raise HTTPException(422, "이 IFC Revision은 격리된 직접 이동 또는 코드 생성 후보를 통해 수정하세요.")
    if isinstance(command, AddExteriorWindowsCommand):
        return _window_plan(project)
    if isinstance(command, CreateLayoutCommand):
        objects = _layout(project["id"], change.base_revision + 1, command.width, command.depth)
        return {
            "objects": objects,
            "description": f"단층 개념 배치 {command.width:g} × {command.depth:g} m",
            "warnings": [CONCEPT_WARNING],
        }, None

    target = next((obj for obj in project["objects"] if obj["id"] == command.object_id), None)
    if target is None or not target["movable"]:
        raise HTTPException(422, "현재 도면에서 이동할 수 있는 가구 객체를 선택하세요.")
    if max(abs(command.dx), abs(command.dy)) < 0.000001:
        raise HTTPException(422, "X 또는 Y 이동값을 입력하세요.")
    moved = target | {"x": target["x"] + command.dx, "y": target["y"] + command.dy}
    return {
        "objects": [moved if obj["id"] == command.object_id else obj for obj in project["objects"]],
        "description": f"{target['name']} 이동 · X {command.dx:+g} m · Y {command.dy:+g} m",
        "warnings": project["warnings"],
    }, None


@router.post("/projects/{project_id}/preview")
def preview_change(project_id: str, change: ChangeRequest) -> dict[str, Any]:
    snapshot, _ = _plan(get_project(project_id), change)
    return snapshot


def _append_revision(db, project_id, base_revision, snapshot, content, *, native: bool):
    """Append under the caller's IMMEDIATE transaction, including any approval event."""
    current = db.execute("SELECT revision FROM projects WHERE id = ?", (project_id,)).fetchone()
    if current is None:
        raise HTTPException(404, "프로젝트를 찾을 수 없습니다.")
    _check_revision(current["revision"], base_revision)
    revision = base_revision + 1
    _add_revision(db, project_id, revision, snapshot, content)
    if native:
        from .autonomous_web import mark_native
        mark_native(db, project_id, revision, content)
    db.execute("UPDATE projects SET revision = ? WHERE id = ?", (revision, project_id))
    return _project(db, project_id)


def _save_revision(
    project_id: str, base_revision: int, snapshot: dict[str, Any], content: bytes,
    *, native: bool = False,
) -> dict[str, Any]:
    with connect() as db:
        db.execute("BEGIN IMMEDIATE")
        return _append_revision(db, project_id, base_revision, snapshot, content, native=native)


def _revision_content(project_id: str, revision: int) -> sqlite3.Row:
    from .autonomous_web import enabled, check_revision_hash

    with connect() as db:
        row = db.execute(
            """SELECT p.name, r.ifc FROM project_revisions r JOIN projects p ON p.id = r.project_id
                WHERE r.project_id = ? AND r.revision = ?""",
            (project_id, revision),
        ).fetchone()
        if row is None:
            raise HTTPException(404, "해당 Revision을 찾을 수 없습니다.")
        if enabled():
            check_revision_hash(db, project_id, revision, hashlib.sha256(row["ifc"]).hexdigest())
    return row


@router.post("/projects/{project_id}/commit")
def commit_change(project_id: str, change: ChangeRequest) -> dict[str, Any]:
    project = get_project(project_id)
    snapshot, content = _plan(project, change)
    command = change.command
    if isinstance(command, MoveCommand):
        previous = _revision_content(project_id, change.base_revision)
        # Only generated layouts have our own mesh-free floor identity. All
        # imported revisions, including ones predating IFC provenance, use VM.
        if not exterior_walls(project):
            from .autonomous_web import move_imported
            snapshot, content = move_imported(previous["ifc"], command, snapshot["description"])
            return _save_revision(project_id, change.base_revision, snapshot, content)
        try:
            content = ifc.move(previous["ifc"], command.object_id, command.dx, command.dy)
        except (RuntimeError, ValueError) as error:
            raise HTTPException(422, "선택한 IFC 객체의 배치를 수정할 수 없습니다.") from error
    elif content is None:
        content = ifc.generate(project["name"], snapshot["objects"])
    return _save_revision(project_id, change.base_revision, snapshot, content)


@router.get("/projects/{project_id}/revisions/{revision}/ifc")
def download_ifc(project_id: str, revision: int) -> Response:
    row = _revision_content(project_id, revision)
    filename = quote(f"{row['name']}-R{revision:02d}.ifc", safe="")
    return Response(row["ifc"], media_type="application/octet-stream", headers={
        "Content-Disposition": f"attachment; filename=revision-{revision:02d}.ifc; filename*=UTF-8''{filename}",
    })


def _import_ifc(project_id: str, base_revision: int, filename: str, content: bytes) -> dict[str, Any]:
    from .autonomous_web import enabled, verify_import

    clean_name = PurePath(filename.replace("\\", "/")).name
    snapshot = verify_import(content)
    snapshot["description"] = f"IFC 가져오기 · {clean_name}"
    return _save_revision(project_id, base_revision, snapshot, content, native=enabled())


@router.post("/projects/{project_id}/import")
async def import_ifc(
    project_id: str,
    request: Request,
    filename: Annotated[str, Query(min_length=1, max_length=255)] = "model.ifc",
    base_revision: Annotated[int | None, Query(ge=1)] = None,
) -> dict[str, Any]:
    if not filename.lower().endswith(".ifc"):
        raise HTTPException(422, "STEP .ifc 파일을 선택하세요.")
    project = await run_in_threadpool(get_project, project_id)
    if base_revision is None:
        base_revision = project["revision"]
    _check_revision(project["revision"], base_revision)
    content = bytearray()
    async for chunk in request.stream():
        if len(content) + len(chunk) > MAX_IFC_BYTES:
            raise HTTPException(413, "IFC 파일은 16 MiB까지 불러올 수 있습니다.")
        content.extend(chunk)
    return await run_in_threadpool(_import_ifc, project_id, base_revision, filename, bytes(content))
