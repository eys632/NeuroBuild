"""API contracts with real PostgreSQL and immutable IFC artifacts."""

from decimal import Decimal
import unittest
from unittest.mock import Mock
from uuid import UUID, uuid4

from fastapi.testclient import TestClient

import test_persistence as persistence_tests
from ifc_fixtures import build_fixture
from neurobuild.application.projects import ProjectApplication
from neurobuild.domain.contracts import Length, LengthUnit, MoveFurniture, RequirementStatus, SemanticRequirement
from neurobuild.infrastructure.ifc_engine import IfcEngine
from neurobuild.infrastructure.jobs import JobRepository, WorkflowWorker
from neurobuild.web.api import create_app
from neurobuild.web.auth import OperatorAuth, COOKIE


@unittest.skipUnless(persistence_tests.TEST_DSN, "Private PostgreSQL required")
class ApiIntegrationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        persistence_tests.PersistenceIntegrationTests.setUpClass.__func__(cls)
        cls.auth = OperatorAuth.from_password("synthetic-fixture-password")

    new_store = persistence_tests.PersistenceIntegrationTests.new_store
    drop_owned_schema = persistence_tests.PersistenceIntegrationTests.drop_owned_schema
    statement = persistence_tests.PersistenceIntegrationTests.statement

    def setUp(self):
        persistence_tests.PersistenceIntegrationTests.setUp(self)
        self.engine = IfcEngine()
        self.queue = JobRepository(self.store, self.engine)
        self.application = ProjectApplication(self.queue)
        self.api = create_app(self.application, self.auth)
        self.client = TestClient(self.api, base_url="http://127.0.0.1:8000", raise_server_exceptions=False)
        self.addCleanup(self.client.close)
        self.headers = {"origin": "http://127.0.0.1:8000", "x-neurobuild-client": "web"}

    def login(self):
        result = self.client.post("/api/login", json={"password": "synthetic-fixture-password"}, headers=self.headers)
        self.assertEqual(result.status_code, 200, result.text)
        self.headers["x-csrf-token"] = result.json()["csrf_token"]

    def post(self, path, payload):
        result = self.client.post(path, json=payload, headers=self.headers)
        self.assertLess(result.status_code, 300, result.text)
        return result.json()

    def project(self):
        self.login()
        project = self.post("/api/projects", {"name": "Browser fixture", "request_key": str(uuid4())})
        return project["project_id"]

    def imported(self):
        project_id = self.project()
        self.fixture = build_fixture(storey_angle_degrees=45)
        self.upload_key = str(uuid4())
        result = self.client.post(f"/api/projects/{project_id}/uploads", content=self.fixture.source(),
            headers={**self.headers, "content-type": "application/octet-stream", "idempotency-key": self.upload_key})
        self.assertEqual(result.status_code, 202, result.text)
        self.model = Mock()
        with WorkflowWorker(self.queue, self.model) as worker:
            worker.run_once()
        snapshot = self.client.get(f"/api/projects/{project_id}").json()
        self.assertEqual(len(snapshot["revisions"]), 1)
        return project_id, snapshot["revisions"][0]["revision_id"]

    def test_auth_host_origin_csrf_and_artifact_access(self):
        self.assertEqual(self.client.get("/api/projects").status_code, 401)
        self.assertEqual(self.client.get("/api/projects", headers={"host": "evil.invalid"}).status_code, 401)
        result = self.client.post("/api/login", json={"password": "synthetic-fixture-password"},
                                  headers={**self.headers, "origin": "https://evil.invalid"})
        self.assertEqual(result.status_code, 403)
        self.login()
        self.assertEqual(self.client.get("/api/projects", headers={"host": "evil.invalid"}).status_code, 400)
        result = self.client.post("/api/projects", json={"name": "blocked", "request_key": str(uuid4())},
                                  headers={"origin": self.headers["origin"], "x-neurobuild-client": "web"})
        self.assertEqual(result.status_code, 403)
        self.assertNotIn("access-control-allow-origin", result.headers)
        self.assertIn("HttpOnly", self.client.post("/api/login", json={"password": "synthetic-fixture-password"},
                                                   headers=self.headers).headers["set-cookie"])

    def test_upload_download_repeat_and_cross_project_scope(self):
        project_id, revision_id = self.imported()
        repeat = self.client.post(f"/api/projects/{project_id}/uploads", content=self.fixture.source(),
            headers={**self.headers, "content-type": "application/octet-stream", "idempotency-key": self.upload_key})
        self.assertEqual(repeat.status_code, 202)
        self.assertEqual(repeat.json()["status"], "succeeded")
        path = f"/api/projects/{project_id}/revisions/{revision_id}/ifc"
        download = self.client.get(path)
        self.assertEqual(download.content, self.fixture.source())
        self.assertIn("attachment", download.headers["content-disposition"])
        other = self.post("/api/projects", {"name": "Other", "request_key": str(uuid4())})
        self.assertEqual(self.client.get(path.replace(project_id, other["project_id"])).status_code, 409)
        self.client.cookies.clear()
        self.assertEqual(self.client.get(path).status_code, 401)

    def test_requirement_target_and_separate_approval_through_api(self):
        project_id, revision_id = self.imported()
        # The pending viewer job is separate; this test does not claim GLB PASS.
        for row in self.queue.jobs(UUID(project_id)):
            if row["kind"] == "BUILD_VIEWER":
                self.queue.cancel(UUID(project_id), UUID(row["job_id"]))
        source = "창가 파란 책상을 프로젝트 +X축으로 1m 이동"
        self.model.extract.return_value = SemanticRequirement(uuid4(), UUID(project_id), UUID(revision_id), source,
            "창가 파란 책상", RequirementStatus.READY,
            MoveFurniture(Length(Decimal("1"), LengthUnit.M), Length(Decimal("0"), LengthUnit.M)))
        self.post(f"/api/projects/{project_id}/requirements", {"source_text": source,
            "base_revision_id": revision_id, "axis_convention": "project_xy", "request_key": str(uuid4())})
        with WorkflowWorker(self.queue, self.model) as worker:
            worker.run_once()
            snapshot = self.client.get(f"/api/projects/{project_id}").json()
            review = snapshot["reviews"][0]
            self.assertEqual(len(review["inventory"]), 2)
            path = f"/api/projects/{project_id}/reviews/{review['workflow_id']}"
            self.post(path + "/target", {"global_id": self.fixture.target_id, "confirmed": True, "request_key": str(uuid4())})
            worker.run_once()
            snapshot = self.client.get(f"/api/projects/{project_id}").json()
            self.assertEqual(len(snapshot["revisions"]), 1)
            review = snapshot["reviews"][0]
            self.assertEqual(review["status"], "WAIT_APPROVAL")
            self.assertEqual(review["movement_metres"], {"dx": "1", "dy": "0"})
            self.assertFalse(worker.run_once())
            response = self.post(path + "/approval", {"proposal_id": review["proposal"]["proposal_id"],
                "fingerprint": review["proposal_fingerprint"], "approved": True, "request_key": str(uuid4())})
            worker.run_once()
        snapshot = self.client.get(f"/api/projects/{project_id}").json()
        self.assertEqual(len(snapshot["revisions"]), 2)
        self.assertEqual(snapshot["reviews"][0]["status"], "APPLIED")

    def test_malformed_oversize_and_extra_authority_are_rejected_safely(self):
        project_id = self.project()
        result = self.client.post(f"/api/projects/{project_id}/uploads", content=b"x", headers={
            **self.headers, "content-type": "application/octet-stream", "content-length": str(21*1024*1024),
            "idempotency-key": str(uuid4())})
        self.assertEqual(result.status_code, 413)
        result = self.client.post(f"/api/projects/{project_id}/requirements", json={
            "source_text": "test", "base_revision_id": str(uuid4()), "request_key": str(uuid4()),
            "approved": True, "operation": "EXECUTE"}, headers=self.headers)
        self.assertEqual(result.status_code, 422)
        self.assertEqual(result.json(), {"error": {"code": "INVALID_REQUEST"}})
        result = self.client.get("/api/projects/not-a-uuid")
        self.assertEqual(result.status_code, 422)
        self.assertNotIn("Traceback", result.text)
        self.assertNotIn("/home/", result.text)
