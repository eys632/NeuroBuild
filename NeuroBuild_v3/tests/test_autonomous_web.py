"""Queue and transaction contracts using byte fixtures. No model or guest success is inferred."""

from concurrent.futures import ThreadPoolExecutor
import json
import os
from tempfile import TemporaryDirectory
from threading import Event
import time
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient

from backend import autonomous_web as web, workflows
from backend.main import app
from backend.store import ROOT, connect


class WorkbenchContracts(unittest.TestCase):
    def setUp(self):
        parent = ROOT / "runtime" / "autonomous"
        parent.mkdir(parents=True, exist_ok=True)
        temporary = self.enterContext(TemporaryDirectory(dir=parent))
        self.enterContext(patch.dict(os.environ, {
            "NEUROBUILD_AUTONOMOUS": "1", "NEUROBUILD_RUNTIME_DIR": temporary}))
        self.enterContext(patch("backend.monitoring.gpu_metrics", return_value={"gpu_percent": None}))
        self.enterContext(patch("backend.monitoring.gateway.inventory", return_value=((set(), None), (set(), None))))
        self.client = self.enterContext(TestClient(app, base_url="http://127.0.0.1", raise_server_exceptions=False))
        self.assertTrue(self.client.get("/api/agent/status").json()["enabled"])
        self.project = self.client.get("/api/projects/demo").json()
        selected = next(obj for obj in self.project["objects"] if obj["movable"])
        self.request = {"base_revision": 1, "command": {
            "type": "move", "object_id": selected["id"], "dx": 1.5, "dy": 0.0}}
        self.source = b"contract fixture bytes"
        self.artifacts = {
            ("producer", "candidate.ifc"): self.source, ("checker", "candidate.ifc"): self.source,
            ("producer", "scene.json"): json.dumps({"objects": [selected], "warnings": []}).encode(),
        }
        self.verdict = {
            "passed": True, "input_sha256": self.project["ifc_sha256"], "candidate_sha256": web.digest(self.source),
            "checks": {"fixture": True}, "measurements": {}, "checker_job_id": "checker",
            "checker_sha256": "a" * 64, "unverified": [],
        }
        self.enterContext(patch.object(web.runner, "read_artifact", side_effect=lambda *key: self.artifacts[key]))
        self.execute = self.enterContext(patch.object(web, "direct_move", return_value={
            "status": "passed", "runner": {"job_id": "producer"}, "candidate_sha256": web.digest(self.source),
            "validation": self.verdict}))

    def submit(self):
        response = self.client.post("/api/agent/projects/demo/move", json=self.request)
        self.assertEqual(response.status_code, 202, response.text)
        return "/api/jobs/" + response.json()["id"]

    def finish(self, url):
        for _ in range(100):
            job = self.client.get(url).json()
            if job["status"] not in {"queued", "running"}:
                return job
            time.sleep(0.02)
        self.fail("Worker timed out")

    def prepared(self):
        url = self.submit()
        job = self.finish(url)
        self.assertEqual(job["status"], "completed", job["error"])
        candidate = job["candidate"]
        return url, "/api/agent/candidates/" + candidate["id"], {
            "project_id": "demo", "base_revision": 1, "sha256": candidate["sha256"]}

    def test_disabled_or_production_database_is_rejected_before_initialization(self):
        with self.assertRaisesRegex(RuntimeError, "already active"):
            with web.service_lock():
                self.fail("A second application took over the same database")
        with patch.dict(os.environ, {"NEUROBUILD_RUNTIME_DIR": "runtime"}):
            with self.assertRaises(RuntimeError):
                web.check_runtime()
        with patch.dict(os.environ, {"NEUROBUILD_AUTONOMOUS": "0"}):
            self.assertFalse(self.client.get("/api/agent/status").json()["enabled"])
            self.assertEqual(self.client.get("/api/agent/candidates/missing").status_code, 409)

    def test_saved_scene_corruption_blocks_revision_and_export(self):
        _, path, data = self.prepared()
        self.assertEqual(self.client.post(path + "/approve", json=data).status_code, 200)
        with connect() as db:
            db.execute("UPDATE project_revisions SET objects='[]' WHERE project_id='demo' AND revision=2")
        for url in ("/api/projects/demo", "/api/projects/demo/revisions/2/ifc"):
            self.assertEqual(self.client.get(url).status_code,409)

    def imported_fixture(self):
        # Simulate a guest import without touching a guest or an inference service.
        selected = next(obj for obj in self.project["objects"] if obj["movable"])
        mesh = {"vertices": [0, 0, 0, 1, 0, 0, 0, 1, 0], "indices": [0, 1, 2]}
        scene = {"objects": [selected | {"mesh": mesh}], "warnings": []}
        original = b"import fixture"
        with patch.object(web, "verify_import", return_value=scene):
            response = self.client.post("/api/projects/demo/import?base_revision=1", content=original)
        self.assertEqual(response.status_code, 200, response.text)
        self.request["base_revision"] = 2
        self.verdict["input_sha256"] = web.digest(original)
        return original, scene

    def test_unbound_native_scene_is_read_only_until_reimport(self):
        original, verified = self.imported_fixture()
        _, pending, data = self.prepared()
        data["base_revision"] = 2
        altered = [verified["objects"][0] | {"x": 123.45}]
        self.enterContext(patch("backend.autonomous_agent.run_web_job", side_effect=AssertionError))
        with connect() as db:
            db.execute("UPDATE project_revisions SET objects=? WHERE project_id='demo' AND revision=2",
                       (json.dumps(altered),))
            db.execute("UPDATE ifc_revisions SET objects_sha256=NULL")
        for missing_row in (False, True):
            with self.subTest(missing_row=missing_row):
                if missing_row:
                    with connect() as db:
                        db.execute("DELETE FROM ifc_revisions WHERE project_id='demo' AND revision=2")
                history = self.client.get("/api/projects/demo/revisions/2").json()
                self.assertTrue(history["ifc_native"])
                self.assertFalse(history["ifc_scene_bound"])
                self.assertFalse(history["objects"][0]["movable"])
                self.assertIn(web.UNBOUND_SCENE, history["warnings"])
                self.assertEqual(self.client.get("/api/projects/demo/revisions/2/ifc").content, original)
                for url in ("/api/agent/projects/demo/move", "/api/projects/demo/preview", "/api/projects/demo/commit"):
                    self.assertEqual(self.client.post(url, json=self.request).status_code, 409)
                for body in ({"mode": "agent", "prompt": "fixture"},
                             {"mode": "demo", "demo_scenario": "create_layout"}):
                    job = self.client.post("/api/jobs", json=body | {"project_id": "demo", "base_revision": 2})
                    self.assertEqual(job.status_code, 409)
                self.assertEqual(self.client.post(pending + "/approve", json=data).status_code, 409)
                self.assertEqual(self.client.get("/api/projects/demo").json()["revision"], 2)
        self.assertEqual(self.client.post(pending + "/reject", json=data).status_code, 200)
        with patch.object(web, "verify_import", return_value=verified) as verify:
            imported = self.client.post("/api/projects/demo/import?base_revision=2", content=original)
        verify.assert_called_once_with(original)
        self.assertEqual(imported.status_code, 200, imported.text)
        self.assertTrue(imported.json()["ifc_scene_bound"])
        self.assertEqual(imported.json()["objects"], verified["objects"])
        self.assertEqual(imported.json()["ifc_sha256"], web.digest(original))
        route = "/api/agent/projects/demo/revert"
        for old_table in ("missing", "null_hash"):
            with self.subTest(old_table=old_table):
                if old_table == "null_hash":
                    with connect() as db:
                        db.execute("""INSERT INTO ifc_revisions(project_id,revision,ifc_sha256,objects_sha256)
                                      VALUES ('demo',2,?,NULL)""", (web.digest(original),))
                blocked = self.client.post(route, json={"base_revision": 3, "revision": 2})
                self.assertEqual(blocked.status_code, 409)
                self.assertEqual(self.client.get("/api/projects/demo").json()["revision"], 3)
        restored = self.client.post(route, json={"base_revision": 3, "revision": 1})
        self.assertEqual(restored.json()["ifc_sha256"], self.project["ifc_sha256"])
        bound = self.client.post(route, json={"base_revision": 4, "revision": 3})
        self.assertEqual(bound.json()["revision"], 5)
        self.assertEqual(bound.json()["objects"], verified["objects"])

    def test_scene_binding_lost_during_execution_blocks_publish_and_queue_restart(self):
        self.imported_fixture()

        def lose_binding(*_):
            with connect() as db:
                db.execute("UPDATE ifc_revisions SET objects_sha256=NULL")
            return self.execute.return_value

        self.execute.side_effect = lose_binding
        url = self.submit()
        result = self.finish(url)
        self.assertEqual(result["status"], "failed")
        self.assertEqual(result["error"], web.UNBOUND_SCENE)
        self.assertNotIn("candidate", result)
        workflows.shutdown()
        with connect() as db:
            db.execute("UPDATE jobs SET status='queued',started_at=NULL,finished_at=NULL,error=NULL WHERE id=?",
                       (result["id"],))
        workflows.initialize()
        restarted = self.finish(url)
        self.assertEqual(restarted["status"], "failed")
        self.assertEqual(restarted["error"], web.UNBOUND_SCENE)
        self.assertEqual(self.execute.call_count, 1)
        self.assertEqual(self.client.get("/api/projects/demo").json()["revision"], 2)

    def test_owner_project_revision_and_sha_are_enforced(self):
        job, path, data = self.prepared()
        with self.subTest("other browser"):
            cookies = self.client.cookies
            self.client.cookies = {}
            self.assertFalse(self.client.get("/api/jobs").json()[0]["authorized"])
            for url in (job, path, path + "/ifc"):
                self.assertEqual(self.client.get(url).status_code, 403)
            for url in (job + "/cancel", path + "/approve", path + "/reject"):
                self.assertEqual(self.client.post(url, json=data).status_code, 403)
            self.client.cookies = cookies
        for bad in ({"project_id": "wrong"}, {"base_revision": 2}, {"sha256": "0" * 64}):
            self.assertEqual(self.client.post(path + "/approve", json=data | bad).status_code, 409)
        self.assertEqual(self.client.post(path + "/reject", json=data).status_code, 200)
        self.assertEqual(self.client.post(path + "/approve", json=data).status_code, 409)
        self.assertEqual(self.client.get(path).status_code, 409)

    def test_expiration_and_byte_tampering_never_save(self):
        _, path, data = self.prepared()
        for key, original in self.artifacts.items():
            self.artifacts[key] = original + b" "
            for endpoint in ("", "/ifc"):
                self.assertEqual(self.client.get(path + endpoint).status_code, 409)
            self.assertEqual(self.client.post(path + "/approve", json=data).status_code, 409)
            self.artifacts[key] = original
        with connect() as db:
            db.execute("UPDATE ifc_candidates SET expires_at='2000-01-01T00:00:00.000+00:00'")
        self.assertEqual(self.client.post(path + "/approve", json=data).status_code, 409)
        self.assertEqual(self.client.get("/api/projects/demo").json()["revision"], 1)

    def test_global_diagnostics_cannot_expose_owner_artifacts(self):
        uid = "dc0a531b-5800-473c-a9c5-885d103bf528"
        result = {"status": "ready", "latest": {"job_id": uid, "stdout": "private-fixture"}}
        with patch.object(web.runner, "sandbox_status", return_value=result):
            status = self.client.get("/api/sandbox/status").json()
            self.assertEqual(status, {"status": "ready", "latest": None})
            for artifact in ("ifc", "scene"):
                self.assertEqual(self.client.get(f"/api/sandbox/jobs/{uid}/{artifact}").status_code, 403)

    def test_existing_queue_detail_and_payload_are_private_to_submitting_browser(self):
        body = {"project_id":"demo", "base_revision":1, "mode":"demo", "demo_scenario":"create_layout"}
        response = self.client.post("/api/jobs", json=body)
        self.assertEqual(response.status_code, 202)
        job = self.finish("/api/jobs/" + response.json()["id"])
        self.assertTrue(job["authorized"])
        self.assertIsNotNone(job["command"])
        self.client.cookies.clear()
        with self.subTest("fresh browser"):
            other = self.client.get("/api/jobs").json()[0]
            self.assertFalse(other["authorized"])
            self.assertIsNone(other["command"])
            self.assertNotEqual(other["prompt"], job["prompt"])
            self.assertEqual(self.client.get("/api/jobs/" + job["id"]).status_code, 403)

    def test_unverified_requirements_and_stale_head(self):
        self.verdict["unverified"] = ["unknown"]
        job = self.finish(self.submit())
        self.assertEqual(job["status"], "failed")
        self.assertNotIn("candidate", job)
        self.verdict["unverified"] = []
        _, path, data = self.prepared()
        self.assertEqual(self.client.post("/api/projects/demo/commit", json=self.request).status_code, 200)
        self.assertEqual(self.client.post(path + "/approve", json=data).status_code, 409)
        self.assertEqual(self.client.get("/api/projects/demo").json()["revision"], 2)

    def test_clarification_status_is_owner_only(self):
        self.execute.return_value = {"status": "needs_info", "error": "clarification request"}
        result = self.finish(self.submit())
        self.assertEqual(result["status"], "failed")
        self.assertEqual(result["agent_result_status"], "needs_info")
        self.assertEqual(self.client.get("/api/jobs").json()[0]["agent_result_status"], "needs_info")
        self.client.cookies.clear()
        self.assertNotIn("agent_result_status", self.client.get("/api/jobs").json()[0])

    def test_unavailable_vm_rejects_upload_on_both_servers_without_host_parsing(self):
        with patch("backend.ifc.extract") as host, patch.object(web.runner, "run_code") as guest:
            with patch.object(web, "_ready", side_effect=RuntimeError("VM unavailable")):
                for setting in ("1", "0"):
                    with patch.dict(os.environ, {"NEUROBUILD_AUTONOMOUS": setting}):
                        result = self.client.post("/api/projects/demo/import?base_revision=1", content=b"fixture")
                        self.assertEqual(result.status_code, 503, result.text)
            guest.assert_not_called()
            host.assert_not_called()
        self.assertEqual(self.client.get("/api/projects/demo").json()["revision"], 1)

    def test_missing_mesh_and_changed_import_bytes_block_save(self):
        with patch.object(web, "_ready"), patch.object(web.runner, "run_code", return_value={
                "job_id": "producer", "status": "succeeded", "verification": {"status": "passed"}}):
            def upload(content):
                response = self.client.post("/api/projects/demo/import?base_revision=1", content=content)
                self.assertEqual(response.status_code, 422, response.text)
            upload(b"different bytes")
            for scene in ({"objects": [], "warnings": []}, {"objects": [{}], "warnings": ["skipped"]}):
                self.artifacts["producer", "scene.json"] = json.dumps(scene).encode()
                upload(self.source)
        self.assertEqual(self.client.get("/api/projects/demo").json()["revision"], 1)

    def test_unavailable_model_resource_exhaustion_or_interruption_never_approve(self):
        body = {"mode": "agent", "project_id": "demo", "base_revision": 1, "prompt": "fixture"}
        with patch("backend.autonomous_agent.run_web_job") as agent:
            for error in (TimeoutError("model timeout"), ConnectionError("guest disconnected"),
                          RuntimeError("Ollama unavailable"), ValueError("malformed response")):
                agent.side_effect = error
                result = self.client.post("/api/jobs", json=body)
                self.assertEqual(result.status_code, 202)
                job = self.finish("/api/jobs/" + result.json()["id"])
                self.assertEqual(job["status"], "failed")
                self.assertNotIn("candidate", job)
            agent.side_effect = None
            agent.return_value = {"status": "python_failed", "error": "memory limit exceeded"}
            result = self.client.post("/api/jobs", json=body)
            job = self.finish("/api/jobs/" + result.json()["id"])
            self.assertEqual(job["agent_result_status"], "python_failed")
            self.assertIn("memory limit", job["error"])
            self.assertNotIn("candidate", job)
        self.assertEqual(self.client.get("/api/projects/demo").json()["ifc_sha256"], self.project["ifc_sha256"])

    def test_candidate_requires_unchanged_verdict_and_binding(self):
        _, path, data = self.prepared()
        with connect() as db:
            db.execute("UPDATE ifc_candidates SET checks=?", (json.dumps({"different": True}),))
        self.assertEqual(self.client.post(path + "/approve", json=data).status_code, 409)
        with connect() as db:
            db.execute("UPDATE ifc_candidates SET checks=?", (json.dumps(self.verdict["checks"]),))
            db.execute("DELETE FROM agent_events WHERE kind='verdict'")
        self.assertEqual(self.client.get(path).status_code, 409)
        self.assertEqual(self.client.post(path + "/approve", json=data).status_code, 409)
        self.assertEqual(self.client.get("/api/projects/demo").json()["revision"], 1)

    def addition_result(self, verdict):
        body = {"mode": "agent", "project_id": "demo", "base_revision": 1,
                "prompt": "가로 5m, 세로 4m, 두께 20cm의 바닥을 생성해줘."}
        result = self.execute.return_value | {"validation": verdict}
        with patch("backend.autonomous_agent.run_web_job", return_value=result):
            response = self.client.post("/api/jobs", json=body)
            self.assertEqual(response.status_code, 202, response.text)
            return self.finish("/api/jobs/" + response.json()["id"])

    def addition_verdict(self):
        return self.verdict | {
            "checks": {"fixture": True, "free_placement_has_clear_world_bounds": True},
            "placement_sha256": web.digest((ROOT / "backend/placement_guard.py").read_bytes()),
            "measurements": {"new_element_count": 1, "new_objects": [{"guid": "fixture"}],
                             "overlapping_bounds_m": []},
        }

    def test_addition_without_current_guard_evidence_never_publishes(self):
        verdict = self.addition_verdict()
        for invalid in (
            self.verdict,
            verdict | {"checks": {"fixture": True}},
            verdict | {"placement_sha256": "0" * 64},
            {key: value for key, value in verdict.items() if key != "placement_sha256"},
            verdict | {"measurements": verdict["measurements"] | {"overlapping_bounds_m": [{"fixture": True}]}},
        ):
            job = self.addition_result(invalid)
            self.assertEqual(job["status"], "failed")
            self.assertNotIn("candidate", job)
        self.assertEqual(self.client.get("/api/projects/demo").json()["revision"], 1)

    def test_addition_approval_rechecks_version_and_original_evidence(self):
        verdict = self.addition_verdict()
        job = self.addition_result(verdict)
        candidate = job["candidate"]
        self.assertEqual(candidate["versions"]["placement"], verdict["placement_sha256"])
        path = "/api/agent/candidates/" + candidate["id"]
        data = {"project_id": "demo", "base_revision": 1, "sha256": candidate["sha256"]}
        with patch.object(web, "_placement_digest", return_value="0" * 64):
            self.assertEqual(self.client.post(path + "/approve", json=data).status_code, 409)
        with connect() as db:
            evidence = db.execute("SELECT payload FROM agent_events WHERE kind='verdict'").fetchone()["payload"]
            altered = json.loads(evidence)
            altered["validation"]["placement_sha256"] = "0" * 64
            db.execute("UPDATE agent_events SET payload=? WHERE kind='verdict'", (json.dumps(altered),))
        self.assertEqual(self.client.post(path + "/approve", json=data).status_code, 409)
        self.assertEqual(self.client.get("/api/projects/demo").json()["revision"], 1)
        with connect() as db:
            db.execute("UPDATE agent_events SET payload=? WHERE kind='verdict'", (evidence,))
        self.assertEqual(self.client.post(path + "/approve", json=data).status_code, 200)
        self.assertEqual(self.client.get("/api/projects/demo/revisions/2/ifc").content, self.source)

    def test_pre_guard_addition_can_be_rejected_but_not_approved(self):
        # Reconstruct a consistent pre-guard record, including both audit events.
        job = self.addition_result(self.addition_verdict())
        candidate = job["candidate"]
        path = "/api/agent/candidates/" + candidate["id"]
        data = {"project_id": "demo", "base_revision": 1, "sha256": candidate["sha256"]}
        payloads = {event["kind"]: event["payload"] for event in job["events"]}
        verdict = payloads["verdict"]["validation"]
        del verdict["placement_sha256"]
        del verdict["checks"]["free_placement_has_clear_world_bounds"]
        del verdict["measurements"]["overlapping_bounds_m"]
        versions = payloads["completed"]["versions"]
        del versions["placement"]
        with connect() as db:
            db.execute("UPDATE ifc_candidates SET checks=?,changes=?,versions=? WHERE id=?",
                       (json.dumps(verdict["checks"]), json.dumps(verdict["measurements"]),
                        json.dumps(versions), candidate["id"]))
            for kind in ("verdict", "completed"):
                db.execute("UPDATE agent_events SET payload=? WHERE job_id=? AND kind=?",
                           (json.dumps(payloads[kind]), job["id"], kind))
        self.assertEqual(self.client.post(path + "/approve", json=data).status_code, 409)
        self.assertEqual(self.client.post(path + "/reject", json=data).status_code, 200)
        self.assertEqual(self.client.get("/api/projects/demo").json()["revision"], 1)

    def test_storage_failure_rolls_back_then_only_one_concurrent_approval(self):
        job, path, data = self.prepared()
        with connect() as db:
            db.execute("""CREATE TRIGGER simulate_full BEFORE UPDATE ON ifc_candidates
                BEGIN SELECT RAISE(ABORT, 'fixture storage error'); END""")
        self.assertEqual(self.client.post(path + "/approve", json=data).status_code, 500)
        self.assertEqual(self.client.get("/api/projects/demo").json()["revision"], 1)
        self.assertEqual(self.client.get(job).json()["candidate"]["status"], "pending")
        with connect() as db:
            db.execute("DROP TRIGGER simulate_full")
        with ThreadPoolExecutor(max_workers=2) as pool:
            responses = list(pool.map(lambda _: self.client.post(path + "/approve", json=data), (0, 1)))
        self.assertEqual(sorted(r.status_code for r in responses), [200, 409])
        self.assertEqual(self.client.get("/api/projects/demo/revisions/2/ifc").content, self.source)
        self.assertEqual(self.client.post("/api/projects/demo/commit", json=self.request | {
            "base_revision": 2}).status_code, 422)
        restored = self.client.post("/api/agent/projects/demo/revert", json={"base_revision": 2, "revision": 1})
        self.assertEqual(restored.json()["revision"], 3)
        self.assertEqual(restored.json()["ifc_sha256"], self.project["ifc_sha256"])
        self.assertEqual(self.client.get("/api/projects/demo/revisions/2").json()["ifc_sha256"], data["sha256"])

    def test_duplicate_running_jobs_and_cancellation(self):
        entered, release = Event(), Event()

        def waiting(*_):
            entered.set()
            release.wait(3)
            return self.execute.return_value

        self.execute.side_effect = waiting
        try:
            job = self.submit()
            self.assertTrue(entered.wait(timeout=2))
            self.assertEqual(self.submit(), job)
            self.request["command"]["dx"] = 3.0
            queued = self.submit()
            for url in (job, queued):
                self.assertEqual(self.client.post(url + "/cancel").json()["status"], "cancelled")
        finally:
            release.set()
        self.assertEqual(self.execute.call_count, 1)
        self.assertEqual(self.client.get("/api/projects/demo").json()["revision"], 1)

    def test_restart_closes_interrupted_request(self):
        interrupted = Event()
        original = workflows.add_event

        def interrupt_commit(db, job_id, sender, recipient, kind, *args, **kwargs):
            original(db, job_id, sender, recipient, kind, *args, **kwargs)
            if kind == "completed":
                interrupted.set()
                raise workflows.JobStopped

        # Abort after writing the candidate, status and audit event in their
        # common transaction. A restart must not expose a half-written proposal.
        with patch.object(workflows, "add_event", side_effect=interrupt_commit):
            job = self.submit()
            self.assertTrue(interrupted.wait(timeout=2))
            workflows.shutdown()
        with connect() as db:
            self.assertIsNone(db.execute("SELECT id FROM ifc_candidates").fetchone())
            self.assertEqual(db.execute("SELECT status FROM jobs").fetchone()["status"], "running")
            self.assertIsNone(db.execute("SELECT * FROM agent_events WHERE kind='completed'").fetchone())
        workflows.initialize()
        restored = self.client.get(job).json()
        self.assertEqual(restored["status"], "failed")
        self.assertEqual(restored["events"][-1]["kind"], "failed")
        self.assertNotIn("candidate", restored)
