import io
import json
import os
from tempfile import TemporaryDirectory
from threading import Event
from time import monotonic, sleep
import unittest
from unittest.mock import patch
from urllib.error import URLError

from fastapi.testclient import TestClient

from backend import monitoring, workflows
from backend.main import app
from backend.model_gateway import gateway
from backend.store import ROOT


GPU_FIXTURE = {
    "gpu_percent": 37,
    "gpu_memory_used": 1_073_741_824,
    "gpu_memory_total": 25_769_803_776,
    "gpu_temperature": 40,
    "gpu_power": 50,
}


class OperationsTests(unittest.TestCase):
    def setUp(self):
        runtime = ROOT / "runtime"
        runtime.mkdir(exist_ok=True)
        directory = self.enterContext(TemporaryDirectory(dir=runtime))
        self.enterContext(patch.dict(os.environ, {
            "NEUROBUILD_RUNTIME_DIR": directory,
            "NEUROBUILD_DESIGN_MODEL": "fixture-design",
            "NEUROBUILD_REVIEW_MODEL": "fixture-review",
            "NEUROBUILD_OLLAMA_URL": "http://127.0.0.1:11434",
        }))
        self.enterContext(patch.object(gateway, "inventory", return_value=((set(), None), (set(), None))))
        self.enterContext(patch.object(monitoring, "gpu_metrics", return_value=GPU_FIXTURE))
        self.client = self.enterContext(TestClient(app, base_url="http://127.0.0.1"))

    def submit(self, **values):
        payload = {"project_id": "demo", "base_revision": 1}
        if values.get("mode") == "live":
            payload |= {"prompt": "테스트 요청"}
        else:
            payload |= {"mode": "demo", "demo_scenario": "create_layout"}
        response = self.client.post("/api/jobs", json=payload | values)
        self.assertEqual(response.status_code, 202, response.text)
        return response.json()

    def wait_for_completion(self, job_id):
        deadline = monotonic() + 5
        while monotonic() < deadline:
            response = self.client.get(f"/api/jobs/{job_id}")
            self.assertEqual(response.status_code, 200, response.text)
            job = response.json()
            if job["status"] in {"completed", "failed", "cancelled"}:
                return job
            sleep(0.02)
        self.fail(f"Job {job_id} did not finish")

    def test_demo_records_review_and_revised_move_without_saving(self):
        before = self.client.get("/api/projects/demo").json()
        target = next(obj for obj in before["objects"] if obj["movable"])
        job = self.wait_for_completion(self.submit(demo_scenario="move", selected_object_id=target["id"])["id"])
        self.assertEqual(job["status"], "completed", job["error"])
        self.assertEqual(job["model_calls"], {"design": 0, "review": 0})
        self.assertEqual(job["command"], {"type": "move", "object_id": target["id"], "dx": 1, "dy": 0})
        self.assertEqual([event["proposal_version"] for event in job["events"] if event["kind"] == "proposal"], [1, 2])
        self.assertTrue(any(event["kind"] == "revision_request" for event in job["events"]))
        self.assertEqual(self.client.get("/api/projects/demo").json(), before)
        self.assertEqual(self.client.get("/api/operations").json()["counts"]["completed"], 1)

    def test_pause_session_and_stale_revision(self):
        session_id = "fixture-client-1"
        response = self.client.post("/api/operations/session", json={"id": session_id})
        self.assertEqual(response.status_code, 204, response.text)
        pause = self.client.post("/api/operations/pause", json={"paused": True}).json()
        self.assertTrue(pause["paused"])
        self.assertEqual(pause["sessions"][0]["id"], session_id)
        payload = {"project_id": "demo", "base_revision": 1, "mode": "demo", "demo_scenario": "create_layout"}
        self.assertEqual(self.client.post("/api/jobs", json=payload).status_code, 503)
        resume = self.client.post("/api/operations/pause", json={"paused": False}).json()
        self.assertFalse(resume["paused"])
        self.assertEqual(self.client.post("/api/jobs", json=payload | {"base_revision": 2}).status_code, 409)
        self.assertEqual(self.client.post("/api/jobs", json=payload | {"mode": "live", "demo_scenario": None, "prompt": "테스트 요청", "selected_object_id": "missing"}).status_code, 422)
        self.assertEqual(resume["counts"]["total"], 0)

    def test_pending_and_running_jobs_can_be_cancelled(self):
        entered = Event()
        release = Event()

        def block_worker(job):
            entered.set()
            release.wait(timeout=5)
            return {"type": "create_layout", "width": 8, "depth": 6}

        with patch.object(workflows, "run_job", side_effect=block_worker):
            try:
                running = self.submit()
                self.assertTrue(entered.wait(timeout=3))
                queued = self.submit()
                self.assertEqual(queued["status"], "queued")
                for job_id in (queued["id"], running["id"]):
                    response = self.client.post(f"/api/jobs/{job_id}/cancel")
                    self.assertEqual(response.status_code, 200, response.text)
                    job = response.json()
                    self.assertEqual(job["status"], "cancelled")
                    self.assertIsNone(job["command"])
                self.assertEqual(self.client.get("/api/operations").json()["counts"]["cancelled"], 2)
            finally:
                release.set()

    def test_live_connection_failure_never_uses_demo(self):
        with patch.object(gateway, "request", side_effect=URLError("fixture offline")):
            job = self.wait_for_completion(self.submit(mode="live")["id"])
        self.assertEqual(job["status"], "failed")
        self.assertIsNone(job["command"])
        self.assertIn("Ollama", job["error"])
        self.assertEqual(job["model_calls"], {"design": 0, "review": 1})
        self.assertNotIn("proposal", [event["kind"] for event in job["events"]])

    def test_job_fails_if_project_changes_before_result_is_presented(self):
        entered = Event()
        release = Event()
        run = workflows.run_job

        def concurrent_revision(job):
            command = run(job)
            entered.set()
            release.wait(timeout=5)
            return command

        with patch.object(workflows, "run_job", side_effect=concurrent_revision):
            try:
                job_id = self.submit()["id"]
                self.assertTrue(entered.wait(timeout=3))
                changed = self.client.post("/api/projects/demo/commit", json={
                    "base_revision": 1, "command": {"type": "create_layout", "width": 10, "depth": 8},
                })
                self.assertEqual(changed.status_code, 200, changed.text)
            finally:
                release.set()
            job = self.wait_for_completion(job_id)
        self.assertEqual(job["status"], "failed")
        self.assertIn("리비전", job["error"])
        self.assertIsNone(job["command"])

    def test_live_stops_after_at_most_two_revisions(self):
        requirements = {"summary": "설계 요구 사항", "objective": "create_layout", "constraints": []}
        proposal = {"summary": "설계안", "command": {"type": "create_layout", "width": 8, "depth": 6}}
        review = {"summary": "수정이 필요합니다.", "approved": False, "revisions": ["설계안 검토"]}
        outputs = iter((requirements, proposal, review, proposal, review, proposal, review))

        def ollama_chat(path, timeout, body):
            self.assertEqual(path, "/api/chat")
            self.assertTrue(body["stream"])
            self.assertEqual(body["keep_alive"], 0)
            result = {"message": {"content": json.dumps(next(outputs))}, "done": False}
            metrics = {"done": True, "eval_count": 20, "eval_duration": 500_000_000}
            return io.BytesIO((json.dumps(result) + "\n" + json.dumps(metrics) + "\n").encode())

        with patch.object(gateway, "request", side_effect=ollama_chat):
            job = self.wait_for_completion(self.submit(mode="live")["id"])
        self.assertEqual(job["status"], "failed")
        self.assertEqual(job["model_calls"], {"design": 3, "review": 4})
        self.assertEqual([event["proposal_version"] for event in job["events"] if event["kind"] == "proposal"], [1, 2, 3])
        self.assertEqual([event["proposal_version"] for event in job["events"] if event["kind"] == "revision_request"], [1, 2])
        self.assertTrue(any(event["tokens_per_second"] == 40 for event in job["events"]))
        self.assertIsNone(job["command"])

    def test_demo_executes_only_the_requested_example(self):
        before = self.client.get("/api/projects/demo").json()
        target = next(obj for obj in before["objects"] if obj["movable"])
        payload = {"project_id": "demo", "base_revision": 1, "mode": "demo"}

        for command in (
            {"prompt": "창문을 하나씩 만들어줘"},
            {"demo_scenario": "create_layout", "prompt": "창문을 하나씩 만들어줘"},
            {"demo_scenario": "move"},
        ):
            with self.subTest(command=command):
                self.assertEqual(self.client.post("/api/jobs", json=payload | command).status_code, 422)
        self.assertEqual(self.client.get("/api/jobs").json(), [])

        job = self.wait_for_completion(self.submit(
            demo_scenario="create_layout", selected_object_id=target["id"],
        )["id"])
        self.assertEqual(job["demo_scenario"], "create_layout")
        self.assertEqual(job["command"], {"type": "create_layout", "width": 8, "depth": 6})
        self.assertIsNone(job["selected_object_id"])
        self.assertEqual(job["model_calls"], {"design": 0, "review": 0})
        self.assertEqual(self.client.get("/api/projects/demo").json(), before)

    def test_live_layout_locks_design_to_the_classified_command(self):
        def produce(role, instruction, payload, schema, checkpoint):
            if schema is workflows.Requirements:
                return schema(summary="단층 배치", objective="create_layout", constraints=[]), {}
            if role == "design":
                self.assertIs(schema, workflows.LayoutProposal)
                self.assertNotIn("movable_objects", payload)
                return schema(summary="8 × 6 m 단층 배치", command={"type": "create_layout", "width": 8, "depth": 6}), {}
            self.assertIs(schema, workflows.Review)
            self.assertEqual(payload["proposal"]["command"]["type"], "create_layout")
            self.assertNotIn("selected_object", payload)
            return schema(summary="요청한 배치와 일치", approved=True, revisions=[]), {}

        with patch.object(gateway, "generate", side_effect=produce):
            job = self.wait_for_completion(self.submit(mode="live", prompt="단층 건물 배치 예제를 실행해 줘")["id"])
        self.assertEqual(job["status"], "completed", job["error"])
        self.assertEqual(job["command"], {"type": "create_layout", "width": 8, "depth": 6})
        self.assertEqual(job["model_calls"], {"design": 1, "review": 2})

    def test_live_unsupported_door_request_has_no_proposal(self):
        requirements = workflows.Requirements(summary="문 추가", objective="unsupported", constraints=["문 생성"])
        with patch.object(gateway, "generate", return_value=(requirements, {})):
            job = self.wait_for_completion(self.submit(mode="live", prompt="벽에 문을 만들어줘.")["id"])
        self.assertEqual(job["status"], "failed")
        self.assertIn("문 생성", job["error"])
        self.assertEqual(job["model_calls"], {"design": 0, "review": 1})
        self.assertIsNone(job["command"])

    def test_live_exterior_window_request_proposes_without_saving(self):
        project_url = "/api/projects/demo"
        before = self.client.get(project_url).json()

        def produce(role, instruction, payload, schema, checkpoint):
            if schema is workflows.Requirements:
                self.assertEqual(len(payload["exterior_wall_names"]), 5)
                return schema(summary="외벽 창문 추가", objective="add_exterior_windows", constraints=[]), {}
            if role == "design":
                self.assertIs(schema, workflows.ExteriorWindowsProposal)
                self.assertEqual(payload["windows_per_wall"], 1)
                return schema(summary="외벽마다 기본 창문 하나", command={"type": "add_exterior_windows"}), {}
            self.assertIsNone(payload["validation_error"])
            self.assertEqual(payload["exterior_walls"], [obj["name"] for obj in before["objects"] if "외벽" in obj["name"]])
            return schema(summary="외벽 창문 제안 승인", approved=True, revisions=[]), {}

        with patch.object(gateway, "generate", side_effect=produce):
            job = self.wait_for_completion(self.submit(mode="live", prompt="창문을 외벽에 하나씩 만들어줘.")["id"])
        self.assertEqual(job["status"], "completed", job["error"])
        self.assertEqual(job["command"], {"type": "add_exterior_windows"})
        self.assertEqual(job["model_calls"], {"design": 1, "review": 2})
        self.assertEqual(self.client.get(project_url).json(), before)

    def test_live_planning_uses_names_and_command_uses_exact_selection_id(self):
        project_url = "/api/projects/demo"
        before = self.client.get(project_url).json()
        furniture = [obj for obj in before["objects"] if obj["movable"]]
        target, other = furniture
        move = {"type": "move", "object_id": target["id"], "dx": 0.5, "dy": -0.25}
        outputs = iter((
            workflows.Requirements(summary="가구 이동", objective="move", constraints=["X +0.5m, Y -0.25m"]),
            workflows.Proposal(summary="다른 가구로 잘못 지정됨", command=move | {"object_id": "furniture-2"}),
            workflows.Review(summary="승인", approved=True, revisions=[]),
            workflows.Proposal(summary="현재 선택된 가구를 이동", command=move | {"object_id": "furniture-1"}),
            workflows.Review(summary="승인", approved=True, revisions=[]),
        ))
        arguments = []

        def produce(role, instruction, payload, schema, checkpoint):
            arguments.append((role, payload))
            return next(outputs), {}

        with patch.object(gateway, "generate", side_effect=produce):
            job = self.wait_for_completion(self.submit(
                mode="live", prompt="선택한 가구를 X축 +0.5m, Y축 -0.25m 이동",
                selected_object_id=target["id"],
            )["id"])

        self.assertEqual(job["status"], "completed", job["error"])
        self.assertEqual(job["command"], move)
        self.assertEqual(job["model_calls"], {"design": 2, "review": 3})
        planning_input = arguments[0][1]
        self.assertEqual(planning_input["selected_object"], {"name": target["name"], "movable": True})
        self.assertNotIn(target["id"], json.dumps(planning_input))
        self.assertNotIn(other["id"], json.dumps(planning_input))
        design_input = arguments[1][1]
        self.assertEqual(design_input["selected_object_id"], "furniture-1")
        self.assertEqual(design_input["movable_objects"][0]["ifc_id"], target["id"])
        self.assertEqual(arguments[2][1]["proposal"]["target_name"], other["name"])
        self.assertIsNotNone(arguments[2][1]["validation_error"])
        self.assertEqual(arguments[4][1]["proposal"], {
            "target_name": target["name"], "command": {"type": "move", "dx": 0.5, "dy": -0.25},
        })
        self.assertIsNone(arguments[4][1]["validation_error"])
        self.assertEqual(self.client.get(project_url).json(), before)

    def test_monitoring_includes_real_system_data_and_model_scope(self):
        deadline = monotonic() + 3
        while monotonic() < deadline:
            response = self.client.get("/api/monitoring")
            self.assertEqual(response.status_code, 200, response.text)
            data = response.json()
            if data["history"]:
                break
            sleep(0.02)
        self.assertEqual(data["status"], "running")
        self.assertGreater(data["ram_total"], 0)
        self.assertEqual(data["gpu_power"], GPU_FIXTURE["gpu_power"])
        self.assertEqual(data["history"][-1]["gpu_percent"], GPU_FIXTURE["gpu_percent"])
        self.assertEqual({model["role"] for model in data["models"]}, {"design", "review"})
        self.assertFalse(any(model["inferring"] for model in data["models"]))


if __name__ == "__main__":
    unittest.main()
