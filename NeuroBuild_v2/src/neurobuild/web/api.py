"""Same-origin internal API with exact Host/Origin and session/CSRF boundaries."""

import hmac
from pathlib import Path
from typing import Literal
from urllib.parse import urlsplit
from uuid import UUID

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, ConfigDict, Field, StrictBool
from starlette.exceptions import HTTPException
from starlette.middleware.base import BaseHTTPMiddleware

from neurobuild.application.projects import MAX_UPLOAD_BYTES
from neurobuild.application.workflow_codec import data
from neurobuild.domain.errors import DomainError
from .auth import COOKIE, SESSION_SECONDS


class Input(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Login(Input):
    password: str = Field(min_length=1, max_length=256)


class ProjectInput(Input):
    name: str = Field(min_length=1, max_length=120)
    request_key: UUID


class RequirementInput(Input):
    base_revision_id: UUID
    source_text: str = Field(min_length=1, max_length=16000)
    axis_convention: Literal["project_xy"] | None = None
    request_key: UUID


class TargetInput(Input):
    global_id: str = Field(pattern=r"^[0-3][0-9A-Za-z_$]{21}$")
    confirmed: StrictBool
    request_key: UUID


class ApprovalInput(Input):
    proposal_id: UUID
    fingerprint: str = Field(pattern=r"^[0-9a-f]{64}$")
    approved: StrictBool
    request_key: UUID


def failure(code, status=400):
    return JSONResponse({"error": {"code": code}}, status_code=status)


class SecurityBoundary:
    """Pure ASGI: cap body before JSON parsing and reject cross-site requests."""

    def __init__(self, app, auth, origins):
        self.app, self.auth, self.origins = app, auth, set(origins)
        self.hosts = {urlsplit(origin).netloc for origin in origins}

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return
        headers = {key.decode("latin1").lower(): value.decode("latin1") for key, value in scope["headers"]}
        reject = None
        if headers.get("host") not in self.hosts:
            reject = failure("INVALID_HOST", 400)
        origin = headers.get("origin")
        if origin is not None and origin not in self.origins:
            reject = failure("INVALID_ORIGIN", 403)
        if headers.get("sec-fetch-site") == "cross-site":
            reject = failure("CROSS_SITE_REQUEST", 403)
        unsafe = scope["method"] not in ("GET", "HEAD", "OPTIONS")
        if unsafe and (origin not in self.origins or headers.get("x-neurobuild-client") != "web"):
            reject = failure("ORIGIN_REQUIRED", 403)
        path = scope["path"]
        request = Request(scope)
        token = request.cookies.get(COOKIE)
        protected = path.startswith("/api/") and path != "/api/login"
        if protected and not self.auth.valid(token):
            reject = failure("AUTH_REQUIRED", 401)
        if protected and unsafe and self.auth.valid(token):
            if not hmac.compare_digest(headers.get("x-csrf-token", ""), self.auth.csrf(token)):
                reject = failure("CSRF_REQUIRED", 403)
        upload = path.endswith("/uploads")
        limit = MAX_UPLOAD_BYTES if upload else 65536
        try:
            length = int(headers.get("content-length", "0"))
            if length < 0 or length > limit:
                reject = failure("BODY_TOO_LARGE", 413)
        except ValueError:
            reject = failure("INVALID_CONTENT_LENGTH")
        if reject is not None:
            await reject(scope, receive, send)
            return
        # Buffer a bounded body so oversized chunked input also cannot be parsed.
        body = bytearray()
        if unsafe:
            while True:
                message = await receive()
                if message["type"] == "http.disconnect":
                    return
                body.extend(message.get("body", b""))
                if len(body) > limit:
                    await failure("BODY_TOO_LARGE", 413)(scope, receive, send)
                    return
                if not message.get("more_body"):
                    break
        delivered = False
        async def bounded_receive():
            nonlocal delivered
            if not delivered:
                delivered = True
                return {"type": "http.request", "body": bytes(body), "more_body": False}
            return await receive()
        async def secure_send(message):
            if message["type"] == "http.response.start":
                message["headers"] = list(message.get("headers", [])) + [
                    (b"cache-control", b"no-store"), (b"x-content-type-options", b"nosniff"),
                    (b"referrer-policy", b"no-referrer"), (b"x-frame-options", b"DENY"),
                    (b"content-security-policy", b"default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; connect-src 'self'; worker-src 'self' blob:; frame-ancestors 'none'; base-uri 'none'; form-action 'self'"),
                ]
            await send(message)
        await self.app(scope, bounded_receive if unsafe else receive, secure_send)


def create_app(application, auth, *, origins=("http://127.0.0.1:8000", "http://localhost:8000"),
               web_directory=None, viewer_store=None, operations=None):
    app = FastAPI(title="NeuroBuild Internal", docs_url=None, redoc_url=None, openapi_url=None)
    app.add_middleware(SecurityBoundary, auth=auth, origins=origins)
    repository, store = application.repository, application.store

    @app.exception_handler(DomainError)
    async def domain_error(request, error):
        status = 404 if error.code.endswith("NOT_FOUND") else 409
        return failure(error.code, status)

    @app.exception_handler(RequestValidationError)
    async def validation_error(request, error):
        return failure("INVALID_REQUEST", 422)

    @app.exception_handler(Exception)
    async def unexpected_error(request, error):
        return failure("INTERNAL_ERROR", 500)

    @app.post("/api/login")
    def login(body: Login):
        if not auth.password_valid(body.password):
            return failure("LOGIN_FAILED", 401)
        token = auth.issue()
        response = JSONResponse({"authenticated": True, "csrf_token": auth.csrf(token)})
        response.set_cookie(COOKIE, token, httponly=True, samesite="strict", max_age=SESSION_SECONDS, path="/")
        return response

    @app.get("/api/session")
    def session(request: Request):
        return {"authenticated": True, "csrf_token": auth.csrf(request.cookies[COOKIE])}

    @app.post("/api/logout")
    def logout():
        response = JSONResponse({"authenticated": False})
        response.delete_cookie(COOKIE, path="/", httponly=True, samesite="strict")
        return response

    @app.get("/api/projects")
    def projects():
        return repository.list_projects()

    @app.post("/api/projects")
    def create_project(body: ProjectInput):
        # Client request UUID doubles as stable project identity, scoped to the
        # sole local operator. Exact repeat returns the existing project.
        try:
            project = store.get_project(body.request_key)
        except DomainError as error:
            if error.code != "PROJECT_NOT_FOUND":
                raise
            project = store.create_project(body.name, body.request_key)
        if project.name != body.name:
            raise DomainError("IDEMPOTENCY_CONFLICT", "Project key already has different content")
        return data(project)

    @app.get("/api/projects/{project_id}")
    def project_snapshot(project_id: UUID):
        return application.snapshot(project_id)

    @app.post("/api/projects/{project_id}/uploads", status_code=202)
    async def upload(project_id: UUID, request: Request):
        if request.headers.get("content-type") != "application/octet-stream":
            return failure("INVALID_UPLOAD_TYPE", 415)
        try:
            request_key = UUID(request.headers.get("idempotency-key", ""))
        except ValueError:
            return failure("INVALID_REQUEST_KEY", 422)
        # Bounded I/O only; native IFC parsing and revision publication are jobs.
        from starlette.concurrency import run_in_threadpool
        return await run_in_threadpool(application.upload, project_id, request_key, await request.body())

    @app.post("/api/projects/{project_id}/requirements", status_code=202)
    def requirement(project_id: UUID, body: RequirementInput):
        return application.analyze(project_id, body.base_revision_id, body.source_text,
                                   body.axis_convention, body.request_key)

    @app.post("/api/projects/{project_id}/reviews/{workflow_id}/target")
    def target(project_id: UUID, workflow_id: UUID, body: TargetInput):
        return repository.respond(project_id, workflow_id, "TARGET", body.model_dump(exclude={"request_key"}), body.request_key)

    @app.post("/api/projects/{project_id}/reviews/{workflow_id}/approval")
    def approval(project_id: UUID, workflow_id: UUID, body: ApprovalInput):
        return repository.respond(project_id, workflow_id, "PROPOSAL", body.model_dump(mode="json", exclude={"request_key"}), body.request_key)

    @app.get("/api/projects/{project_id}/jobs/{job_id}")
    def job(project_id: UUID, job_id: UUID):
        return repository.job(project_id, job_id)

    @app.post("/api/projects/{project_id}/jobs/{job_id}/cancel")
    def cancel(project_id: UUID, job_id: UUID):
        return repository.cancel(project_id, job_id)

    @app.get("/api/projects/{project_id}/revisions/{revision_id}/ifc")
    def download(project_id: UUID, revision_id: UUID):
        content = application.download(project_id, revision_id)
        return Response(content, media_type="application/x-step", headers={
            "Content-Disposition": f'attachment; filename="neurobuild-{revision_id}.ifc"'})

    @app.get("/api/projects/{project_id}/revisions/{revision_id}/viewer")
    def viewer_metadata(project_id: UUID, revision_id: UUID):
        row = application.viewer(project_id, revision_id)
        return {"revision_id": str(revision_id), "source_sha256": row["source_sha256"], "objects": row["objects"]}

    @app.get("/api/projects/{project_id}/revisions/{revision_id}/viewer.glb")
    def viewer_glb(project_id: UUID, revision_id: UUID):
        row = application.viewer(project_id, revision_id)
        if viewer_store is None:
            return failure("VIEWER_UNAVAILABLE", 503)
        return Response(viewer_store.read(row["artifact"]), media_type="model/gltf-binary")

    @app.get("/api/operations")
    def operations_snapshot():
        return operations.snapshot() if operations else {"api": "ready", "jobs": repository.jobs()}

    if web_directory:
        directory = Path(web_directory)
        app.mount("/assets", StaticFiles(directory=directory / "assets"), name="assets")
        @app.get("/")
        def index():
            return FileResponse(directory / "index.html")
    return app
