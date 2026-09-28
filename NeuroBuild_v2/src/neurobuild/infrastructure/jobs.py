"""PostgreSQL queue, persisted human reviews, and a single owned worker session.

There is no lease or reconnect on this session. Losing it fences ALL publication.
The workflow buffer is private to one operation; authoritative state lives in DB.
"""

from contextlib import contextmanager
from dataclasses import replace
from hashlib import sha256
import json
import time
from uuid import UUID, uuid4

import psycopg
from psycopg import sql
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

from neurobuild.application.workflow import RenovationService, WorkflowStatus
from neurobuild.application.workflow_codec import data, workflow_from_data
from neurobuild.domain.contracts import ArtifactRef
from neurobuild.domain.errors import DomainError
from .persistence import PostgresStore


TIMEOUTS = {"ANALYZE": 60, "CREATE_PROPOSAL": 30, "APPLY": 120,
            "IMPORT_IFC": 120, "BUILD_VIEWER": 120}


def require(condition, code):
    if not condition:
        raise DomainError(code, "Operation rejected by the durable workflow boundary")


def fingerprint(value):
    return sha256(json.dumps(data(value), sort_keys=True, separators=(",", ":")).encode()).hexdigest()


class WorkflowBuffer:
    """Stage transitions from the existing service, not from HTTP/model snapshots."""

    def __init__(self, workflow=None, version=None):
        self.current, self.version = workflow, version

    @contextmanager
    def locked(self, workflow_id):
        require(self.current is not None and self.current.workflow_id == workflow_id, "WORKFLOW_NOT_FOUND")
        yield self.current

    def save(self, workflow):
        require(self.current is not None and self.current.workflow_id == workflow.workflow_id, "WORKFLOW_NOT_FOUND")
        self.current = workflow

    def add(self, workflow):
        require(self.current is None, "IDEMPOTENCY_CONFLICT")
        self.current = workflow


class SessionStore(PostgresStore):
    """Use exactly the caller's connection, including revision publication."""

    def __init__(self, parent, connection, publisher=None):
        super().__init__(parent.dsn, parent.artifacts, parent.schema)
        self.connection, self.publisher = connection, publisher

    @contextmanager
    def _connection(self):
        # Nested transactions are savepoints; this NEVER opens another session.
        with self.connection.transaction():
            self.connection.execute(sql.SQL("SET LOCAL search_path TO {}, pg_catalog").format(sql.Identifier(self.schema)))
            yield self.connection

    def _revision_published(self, connection, revision):
        if self.publisher is not None:
            self.publisher(connection, revision)


class JobRepository:
    def __init__(self, store, engine):
        self.store, self.engine = store, engine

    def list_projects(self):
        with self.store._connection() as conn:
            return [data(self.store._project(row)) for row in conn.execute("SELECT * FROM projects ORDER BY name, project_id")]

    @staticmethod
    def _public_job(row):
        # Payload may contain source text/storage keys; do not expose it in ops.
        return {key: (value.isoformat() if hasattr(value, "isoformat") else data(value))
                for key, value in row.items() if key not in ("payload", "request_fingerprint")}

    def jobs(self, project_id=None):
        with self.store._connection() as conn:
            rows = conn.execute("SELECT j.*,r.state->'proposal'->>'proposal_id' AS proposal_id FROM jobs j "
                                "LEFT JOIN target_reviews r ON r.workflow_id=coalesce(j.workflow_id,j.result_workflow_id) "
                                "WHERE (%s::uuid IS NULL OR j.project_id = %s) "
                                "ORDER BY j.created_at DESC LIMIT 200", (project_id, project_id))
            return [self._public_job(row) for row in rows]

    def job(self, project_id, job_id):
        with self.store._connection() as conn:
            row = conn.execute("SELECT j.*,r.state->'proposal'->>'proposal_id' AS proposal_id FROM jobs j "
                               "LEFT JOIN target_reviews r ON r.workflow_id=coalesce(j.workflow_id,j.result_workflow_id) "
                               "WHERE j.job_id = %s AND j.project_id = %s", (job_id, project_id)).fetchone()
            require(row is not None, "JOB_NOT_FOUND")
            return self._public_job(row)

    def reviews(self, project_id):
        with self.store._connection() as conn:
            return [row["state"] for row in conn.execute(
                "SELECT state FROM target_reviews WHERE project_id = %s ORDER BY created_at DESC", (project_id,))]

    @staticmethod
    def read_review(conn, project_id, workflow_id, *, lock=False):
        row = conn.execute("SELECT * FROM target_reviews WHERE workflow_id = %s AND project_id = %s" +
                           (" FOR UPDATE" if lock else ""), (workflow_id, project_id)).fetchone()
        require(row is not None, "WORKFLOW_NOT_FOUND")
        return WorkflowBuffer(workflow_from_data(row["state"]), row["version"])

    @staticmethod
    def save_review(conn, buffer):
        workflow = buffer.current
        if workflow is None:
            return
        if buffer.version is None:
            conn.execute("INSERT INTO target_reviews(workflow_id, project_id, base_revision_id, state) VALUES (%s,%s,%s,%s)",
                         (workflow.workflow_id, workflow.requirement.project_id,
                          workflow.requirement.base_revision_id, Jsonb(data(workflow))))
        else:
            changed = conn.execute("UPDATE target_reviews SET state = %s, version = version + 1 "
                                   "WHERE workflow_id = %s AND version = %s",
                                   (Jsonb(data(workflow)), workflow.workflow_id, buffer.version)).rowcount
            require(changed == 1, "REVIEW_CHANGED")

    def enqueue(self, project_id, kind, payload, request_key, *, base=None, workflow_id=None, connection=None):
        require(kind in TIMEOUTS and type(request_key) is UUID, "INVALID_JOB")
        digest = fingerprint({"kind": kind, "base": base, "workflow_id": workflow_id, "payload": payload})
        context = self.store._connection() if connection is None else connection.transaction()
        with context as opened:
            conn = opened if connection is None else connection
            previous = conn.execute("SELECT * FROM jobs WHERE project_id = %s AND request_key = %s",
                                    (project_id, request_key)).fetchone()
            if previous:
                require(previous["request_fingerprint"] == digest, "IDEMPOTENCY_CONFLICT")
                return self._public_job(previous)
            project = self.store._fetch_project(conn, project_id, lock=True)
            if kind == "IMPORT_IFC":
                require(project.head_revision_id is None, "PROJECT_ALREADY_INITIALIZED")
            elif kind != "BUILD_VIEWER":
                require(base is not None and project.head_revision_id == base, "STALE_PROPOSAL")
            job_id = uuid4()
            conn.execute("INSERT INTO jobs(job_id,project_id,base_revision_id,workflow_id,request_key,"
                         "request_fingerprint,kind,payload,execution_id,timeout_seconds) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)",
                         (job_id, project_id, base, workflow_id, request_key, digest, kind,
                          Jsonb(data(payload)), uuid4(), TIMEOUTS[kind]))
            return self._public_job(conn.execute("SELECT * FROM jobs WHERE job_id = %s", (job_id,)).fetchone())

    def respond(self, project_id, workflow_id, action, payload, request_key):
        require(action in ("TARGET", "PROPOSAL") and type(request_key) is UUID, "INVALID_RESPONSE")
        digest = fingerprint(payload)
        with self.store._connection() as conn:
            buffer = self.read_review(conn, project_id, workflow_id, lock=True)
            previous = conn.execute("SELECT * FROM review_responses WHERE workflow_id = %s AND action = %s",
                                    (workflow_id, action)).fetchone()
            if previous:
                require(previous["response_fingerprint"] == digest, "RESPONSE_ALREADY_RECORDED")
                return {"workflow": data(buffer.current), "job_id": data(previous["job_id"])}
            service = RenovationService(SessionStore(self.store, conn), self.engine, repository=buffer)
            if action == "TARGET":
                service.confirm_target(workflow_id, payload["global_id"], payload["confirmed"])
                accepted, kind = payload["confirmed"], "CREATE_PROPOSAL"
            else:
                service.approve_proposal(workflow_id, UUID(payload["proposal_id"]), payload["fingerprint"], payload["approved"])
                accepted, kind = payload["approved"], "APPLY"
            self.save_review(conn, buffer)
            job_id = None
            if accepted:
                job = self.enqueue(project_id, kind, {}, request_key, base=buffer.current.requirement.base_revision_id,
                                   workflow_id=workflow_id, connection=conn)
                job_id = UUID(job["job_id"])
            conn.execute("INSERT INTO review_responses(workflow_id,action,request_key,response_fingerprint,job_id) VALUES (%s,%s,%s,%s,%s)",
                         (workflow_id, action, request_key, digest, job_id))
            return {"workflow": data(buffer.current), "job_id": data(job_id)}

    def cancel(self, project_id, job_id):
        with self.store._connection() as conn:
            changed = conn.execute("UPDATE jobs SET status='cancelled', finished_at=clock_timestamp() "
                                   "WHERE job_id=%s AND project_id=%s AND status='queued'", (job_id, project_id)).rowcount
            if not changed:
                row = conn.execute("SELECT status FROM jobs WHERE job_id=%s AND project_id=%s", (job_id, project_id)).fetchone()
                require(row is not None and row["status"] == "cancelled", "JOB_NOT_CANCELLABLE")
        return self.job(project_id, job_id)


class WorkflowWorker:
    """Single synchronous worker. Native hard timeout/RUNNING cancellation absent.

    A deadline prevents publication, but cannot kill a blocking native library.
    Abrupt exit leaves RUNNING, which the next lock owner marks interrupted.
    """

    def __init__(self, repository, model, *, viewer=None):
        self.repository, self.model, self.viewer = repository, model, viewer
        self.connection = None

    def __enter__(self):
        store = self.repository.store
        conn = psycopg.connect(store.dsn, autocommit=True, row_factory=dict_row)
        try:
            conn.execute(sql.SQL("SET search_path TO {}, pg_catalog").format(sql.Identifier(store.schema)))
            conn.execute("SET statement_timeout = '15s'")
            acquired = conn.execute("SELECT pg_try_advisory_lock(hashtext('neurobuild:worker'),hashtext(%s)) AS owned", (store.schema,)).fetchone()["owned"]
            require(acquired, "WORKER_ALREADY_RUNNING")
            conn.execute("UPDATE jobs SET status='interrupted', error_code='WORKER_INTERRUPTED', "
                         "recovery_required=true, finished_at=clock_timestamp() WHERE status='running'")
        except BaseException:
            conn.close()
            raise
        self.connection = conn
        return self

    def __exit__(self, *args):
        self.connection.close()
        self.connection = None

    def _guard(self, conn, job):
        row = conn.execute("SELECT status, deadline_at > clock_timestamp() AS in_time FROM jobs "
                           "WHERE job_id=%s FOR UPDATE", (job["job_id"],)).fetchone()
        require(row is not None and row["status"] == "running", "JOB_NO_LONGER_RUNNING")
        require(row["in_time"], "JOB_DEADLINE_EXCEEDED")

    def _finish(self, conn, job, buffer=None, revision=None):
        self._guard(conn, job)
        if buffer is not None:
            self.repository.save_review(conn, buffer)
        workflow_id = buffer.current.workflow_id if buffer and buffer.current else None
        conn.execute("UPDATE jobs SET status='succeeded', finished_at=clock_timestamp(), result_revision_id=%s, "
                     "result_workflow_id=%s WHERE job_id=%s", (revision.revision_id if revision else None, workflow_id, job["job_id"]))
        if revision is not None:
            self.repository.enqueue(revision.project_id, "BUILD_VIEWER", {}, uuid4(),
                                    base=revision.revision_id, connection=conn)
        # Catch deadline expiry inside publication work, rolling back all metadata.
        require(conn.execute("SELECT deadline_at > clock_timestamp() AS in_time FROM jobs WHERE job_id=%s",
                             (job["job_id"],)).fetchone()["in_time"], "JOB_DEADLINE_EXCEEDED")

    def _claim(self):
        with self.connection.transaction():
            return self.connection.execute(
                "UPDATE jobs SET status='running', attempts=1, started_at=clock_timestamp(), "
                "deadline_at=clock_timestamp()+timeout_seconds*interval '1 second' WHERE job_id=("
                "SELECT job_id FROM jobs WHERE status='queued' ORDER BY created_at,job_id FOR UPDATE SKIP LOCKED LIMIT 1) RETURNING *"
            ).fetchone()

    def run_once(self):
        conn = self.connection
        require(conn is not None and not conn.closed, "WORKER_CONNECTION_LOST")
        job = self._claim()
        if job is None:
            return False
        repository = self.repository
        buffer = (repository.read_review(conn, job["project_id"], job["workflow_id"])
                  if job["workflow_id"] else WorkflowBuffer())

        def publish(connection, revision):
            if job["kind"] == "APPLY":
                buffer.current = replace(buffer.current, status=WorkflowStatus.APPLIED,
                                         result_revision_id=revision.revision_id, error_code=None)
            self._finish(connection, job, buffer, revision)

        store = SessionStore(repository.store, conn, publish)
        service = RenovationService(store, repository.engine, repository=buffer)
        try:
            kind = job["kind"]
            if kind == "IMPORT_IFC":
                ref = dict(job["payload"]["artifact"])
                ref["artifact_id"] = UUID(ref["artifact_id"])
                source = store.artifacts.read_bytes(ArtifactRef(**ref))
                service.import_ifc(job["project_id"], source, job["execution_id"])
            elif kind == "ANALYZE":
                # Only model unavailability receives one bounded retry, never Apply.
                for attempt in (1, 2):
                    self._guard(conn, job)
                    try:
                        requirement = self.model.extract(job["payload"]["source_text"], requirement_id=job["execution_id"],
                            project_id=job["project_id"], base_revision_id=job["base_revision_id"],
                            axis_convention=job["payload"].get("axis_convention"))
                        break
                    except DomainError as error:
                        if error.code != "LOCAL_MODEL_UNAVAILABLE" or attempt == 2:
                            raise
                        time.sleep(1)
                        conn.execute("UPDATE jobs SET attempts=2 WHERE job_id=%s", (job["job_id"],))
                service.begin(requirement)
                with conn.transaction():
                    project = store._fetch_project(conn, job["project_id"], lock=True)
                    require(project.head_revision_id == job["base_revision_id"], "STALE_PROPOSAL")
                    self._finish(conn, job, buffer)
            elif kind == "CREATE_PROPOSAL":
                service.create_proposal(job["workflow_id"])
                with conn.transaction():
                    project = store._fetch_project(conn, job["project_id"], lock=True)
                    require(project.head_revision_id == job["base_revision_id"], "STALE_PROPOSAL")
                    self._finish(conn, job, buffer)
            elif kind == "APPLY":
                service.apply(job["workflow_id"], job["execution_id"])
            elif kind == "BUILD_VIEWER":
                require(self.viewer is not None, "VIEWER_UNAVAILABLE")
                revision = store.get_revision(job["base_revision_id"])
                artifact, objects = self.viewer.build(revision, store.artifacts.read_bytes(revision.artifact))
                with conn.transaction():
                    self._guard(conn, job)
                    conn.execute("INSERT INTO viewer_artifacts(revision_id,source_sha256,artifact,objects) VALUES (%s,%s,%s,%s)",
                                 (revision.revision_id, revision.artifact.sha256, Jsonb(data(artifact)), Jsonb(objects)))
                    self._finish(conn, job)
        except psycopg.Error:
            # Commit outcome may be unknown; NEVER mark failed on a fresh session.
            conn.close()
            raise DomainError("WORKER_CONNECTION_LOST", "Worker stopped; persisted state requires inspection") from None
        except Exception as error:
            code = error.code if isinstance(error, DomainError) else "JOB_EXECUTION_FAILED"
            state = "timed_out" if code in ("JOB_DEADLINE_EXCEEDED", "LOCAL_MODEL_TIMEOUT") else "failed"
            conn.execute("UPDATE jobs SET status=%s,error_code=%s,finished_at=clock_timestamp() "
                         "WHERE job_id=%s AND status='running'", (state, code, job["job_id"]))
        return True

    def run(self, stop, idle_seconds=0.5):
        while not stop.is_set():
            if not self.run_once():
                stop.wait(idle_seconds)
