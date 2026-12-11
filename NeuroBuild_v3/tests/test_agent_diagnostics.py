import hashlib
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from uuid import uuid4

from fastapi import FastAPI
from fastapi.testclient import TestClient

from backend import agent_diagnostics as diagnostics


class AgentDiagnosticsTests(unittest.TestCase):
    def setUp(self):
        work = Path(self.enterContext(TemporaryDirectory())) / "runtime" / "agent-experiments"
        self.job = str(uuid4())
        self.runner = str(uuid4())
        self.directory = work / self.job
        self.directory.mkdir(parents=True)
        self.enterContext(patch.object(diagnostics, "ARCHIVE", work))
        app = FastAPI()
        app.include_router(diagnostics.router)
        self.client = self.enterContext(TestClient(app))
        self.path = f"/api/agent-experiments/{self.job}"
        self.ifc = b"verified candidate"
        self.record = {
            "job_id": self.job, "attempt_id": str(uuid4()), "status": "requirements_failed",
            "case_id": "A", "repeat": 1, "tools": [], "model": {"name": "test", "private": "secret"},
            "candidate_sha256": hashlib.sha256(self.ifc).hexdigest(),
            "runner": {"job_id": self.runner, "status": "succeeded", "artifact_available": True,
                       "verification": {"status": "passed"}},
        }
        self.save()

    def save(self):
        (self.directory / "attempt.json").write_text(json.dumps(self.record), encoding="utf-8")

    def test_read_only_list_and_detail_separate_structural_and_semantic_verdicts(self):
        runs = self.client.get("/api/agent-experiments").json()
        self.assertEqual([(r["job_id"], r["status"]) for r in runs["attempts"]], [(self.job, "requirements_failed")])
        detail = self.client.get(self.path)
        self.assertTrue(detail.json()["has_candidate"])
        self.assertNotIn("secret", detail.text)
        self.assertEqual(detail.headers["cache-control"], "no-store")
        self.assertEqual(self.client.post(self.path, json={"code": "pass"}).status_code, 405)
        self.assertEqual(self.client.get("/api/agent-experiments/bad-id").status_code, 422)
        self.assertEqual(self.client.get(self.path.replace(self.job, self.job.replace("-", ""))).status_code, 422)

    def test_scene_and_download_both_require_matching_archived_candidate(self):
        with patch.object(diagnostics.sandbox, "read_artifact", side_effect=[self.ifc, b"scene", self.ifc]) as read:
            self.assertEqual(self.client.get(self.path + "/scene").content, b"scene")
            self.assertEqual(self.client.get(self.path + "/ifc").content, self.ifc)
        self.assertEqual([call.args for call in read.call_args_list], [
            (self.runner, "candidate.ifc"), (self.runner, "scene.json"), (self.runner, "candidate.ifc"),
        ])
        with patch.object(diagnostics.sandbox, "read_artifact", return_value=b"different"):
            for name in ("scene", "ifc"):
                self.assertEqual(self.client.get(self.path + "/" + name).status_code, 409)

    def test_invalid_identity_fails_closed_and_retains_index_row(self):
        self.record["job_id"] = str(uuid4())
        self.save()
        self.assertEqual(self.client.get(self.path).status_code, 409)
        self.assertEqual(self.client.get("/api/agent-experiments").json()["attempts"][0]["status"], "archive_error")
        self.assertEqual(self.client.get(self.path + "/ifc").status_code, 409)

    def test_incomplete_or_unmatched_model_responses_are_never_published(self):
        self.record.update({
            "status": "generation_failed", "raw_response": "unpublished partial output",
            "model_calls": [{"stage": "submit_code", "done_reason": "length", "public_response": "interrupted"}],
        })
        self.save()
        failed = self.client.get(self.path)
        self.assertEqual(failed.json()["raw_response"], "")
        self.assertNotIn("unpublished", failed.text)
        self.assertNotIn("interrupted", failed.text)
        code = "pass\n"
        self.record.update({"raw_response": "extra material\n```python\npass\n```", "code": code,
                            "code_sha256": hashlib.sha256(code.encode()).hexdigest()})
        self.record["model_calls"][0]["done_reason"] = "stop"
        self.save()
        self.assertEqual(self.client.get(self.path).json()["raw_response"], "")
        self.record["raw_response"] = "```python\npass\n```"
        self.save()
        self.assertEqual(self.client.get(self.path).json()["raw_response"], self.record["raw_response"])
        self.record["raw_response"] = json.dumps({"code": code, "clarification": ""})
        self.save()
        self.assertEqual(self.client.get(self.path).json()["raw_response"], self.record["raw_response"])
        self.record["raw_response"] = '{"code":"unpublished", "code":"pass\\n", "clarification":""}'
        self.save()
        self.assertEqual(self.client.get(self.path).json()["raw_response"], "")
