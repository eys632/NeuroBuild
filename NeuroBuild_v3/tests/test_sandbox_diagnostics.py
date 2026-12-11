import unittest
from unittest.mock import patch
from uuid import uuid4

from fastapi import FastAPI
from fastapi.testclient import TestClient

from backend import sandbox_diagnostics


class SandboxDiagnosticsTests(unittest.TestCase):
    def setUp(self):
        app = FastAPI()
        app.include_router(sandbox_diagnostics.router)
        self.client = self.enterContext(TestClient(app))
        self.job_id = str(uuid4())

    def test_status_reflects_vm_handshake_and_exposes_no_submission(self):
        offline = {"status": "unavailable", "detail": "No VM handshake", "latest": None}
        with patch.object(sandbox_diagnostics.sandbox_runner, "sandbox_status", return_value=offline) as status:
            response = self.client.get("/api/sandbox/status")
        status.assert_called_once_with()
        self.assertEqual(response.json(), offline)
        self.assertEqual(response.headers["cache-control"], "no-store")
        self.assertEqual(self.client.post("/api/sandbox/status", json={"code": "ignored"}).status_code, 405)

    def test_verified_artifacts_return_the_validated_bytes(self):
        scene = b'{"objects":[],"warnings":[]}'
        ifc = b"verified IFC bytes"
        with patch.object(sandbox_diagnostics.sandbox_runner, "read_artifact", side_effect=[scene, ifc]) as read:
            geometry = self.client.get(f"/api/sandbox/jobs/{self.job_id}/scene")
            download = self.client.get(f"/api/sandbox/jobs/{self.job_id}/ifc")
        self.assertEqual(read.call_args_list[0].args, (self.job_id, "scene.json"))
        self.assertEqual(read.call_args_list[1].args, (self.job_id, "candidate.ifc"))
        self.assertEqual(geometry.content, scene)
        self.assertEqual(geometry.headers["content-type"], "application/json")
        self.assertEqual(download.content, ifc)
        self.assertIn("attachment", download.headers["content-disposition"])
        self.assertEqual(download.headers["x-content-type-options"], "nosniff")

    def test_unavailable_results_do_not_disclose_local_paths(self):
        with patch.object(sandbox_diagnostics.sandbox_runner, "read_artifact", side_effect=FileNotFoundError("local-private-path")) as read:
            malformed = self.client.get("/api/sandbox/jobs/not-a-uuid/ifc")
            self.assertEqual(malformed.status_code, 422)
            read.assert_not_called()
            unavailable = self.client.get(f"/api/sandbox/jobs/{self.job_id}/ifc")
        self.assertEqual(unavailable.status_code, 404)
        self.assertNotIn("local-private-path", unavailable.text)
