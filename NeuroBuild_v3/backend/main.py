"""Loopback-only NeuroBuild API and built workspace."""

from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.responses import FileResponse, JSONResponse
from starlette.middleware.trustedhost import TrustedHostMiddleware
from starlette.staticfiles import StaticFiles

from backend import agent_diagnostics, autonomous_web, bim, monitoring, sandbox_diagnostics, workflows
from backend.store import ROOT


@asynccontextmanager
async def lifespan(_: FastAPI):
    with autonomous_web.service_lock():
        bim.initialize()
        workflows.initialize()
        try:
            monitoring.initialize()
            yield
        finally:
            monitoring.shutdown()
            workflows.shutdown()


app = FastAPI(title="NeuroBuild", version="0.1.0", lifespan=lifespan)
app.add_middleware(TrustedHostMiddleware, allowed_hosts=["127.0.0.1", "localhost"])


@app.middleware("http")
async def check_write_origin(request: Request, call_next):
    if request.method in {"POST", "PUT", "PATCH", "DELETE"}:
        origin = request.headers.get("origin")
        allowed_origins = {
            request.url.scheme + "://" + request.url.netloc,
            "http://127.0.0.1:5173",
        }
        if origin and origin not in allowed_origins:
            return JSONResponse({"detail": "로컬 작업공간에서만 변경을 요청할 수 있습니다."}, status_code=403)
    return await call_next(request)


app.include_router(bim.router)
app.include_router(workflows.router)
app.include_router(monitoring.router)
app.include_router(sandbox_diagnostics.router)
app.include_router(agent_diagnostics.router)
app.include_router(autonomous_web.router)

dist = ROOT / "frontend" / "dist"
if (dist / "assets").is_dir():
    app.mount("/assets", StaticFiles(directory=dist / "assets"), name="workspace-assets")


@app.get("/api/health")
def health():
    return {"status": "running", "version": app.version}


@app.get("/", include_in_schema=False)
def index():
    entry = dist / "index.html"
    if not entry.is_file():
        return JSONResponse({"detail": "프런트엔드 빌드가 필요합니다. scripts/start.cmd를 실행하세요."}, status_code=503)
    return FileResponse(entry, headers={"Cache-Control": "no-cache"})
