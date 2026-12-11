"""Read-only local diagnostics for the Phase 1 sandbox."""

from uuid import UUID

from fastapi import APIRouter, HTTPException, Response
from fastapi.responses import JSONResponse

from backend import autonomous_web, sandbox_runner


router = APIRouter(prefix="/api/sandbox", tags=["sandbox diagnostics"])
NO_STORE = {"Cache-Control": "no-store", "X-Content-Type-Options": "nosniff"}


@router.get("/status")
def status():
    report = sandbox_runner.sandbox_status()
    # The runner's global latest job may be an unapproved workbench candidate.
    # Only its owner can read it through the candidate API.
    if autonomous_web.enabled():
        report = {**report, "latest": None}
    return JSONResponse(report, headers=NO_STORE)


def _artifact(job_id: UUID, name: str) -> bytes:
    if autonomous_web.enabled():
        raise HTTPException(403, "작업실에서는 본인의 검증된 후보 화면에서 결과를 조회하세요.")
    try:
        return sandbox_runner.read_artifact(str(job_id), name)
    except FileNotFoundError as exc:
        raise HTTPException(404, "검증된 작업 결과를 찾을 수 없습니다.") from exc


@router.get("/jobs/{job_id}/scene")
def scene(job_id: UUID):
    return Response(_artifact(job_id, "scene.json"), media_type="application/json", headers=NO_STORE)


@router.get("/jobs/{job_id}/ifc")
def download_ifc(job_id: UUID):
    return Response(
        _artifact(job_id, "candidate.ifc"),
        media_type="application/octet-stream",
        headers={**NO_STORE, "Content-Disposition": f'attachment; filename="sandbox-{job_id}.ifc"'},
    )
