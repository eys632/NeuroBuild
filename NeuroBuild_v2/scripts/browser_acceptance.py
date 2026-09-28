#!/usr/bin/env python3
"""Actual browser/API/polling-worker/DB/local-model/IFC acceptance, isolated data.

AUTO-GENERATED / NOT HUMAN VERIFIED. This is integration evidence, not a model
quality benchmark. No fake completion endpoint or service result is installed.
"""

from datetime import datetime, timezone
import argparse
from hashlib import sha256
import json
import os
from pathlib import Path
import socket
import signal
import subprocess
import sys
import time
from uuid import uuid4

import ifcopenshell
import ifcopenshell.util.placement
import numpy as np
from playwright.sync_api import sync_playwright, expect

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tests"))
from ifc_fixtures import build_fixture


class Acceptance:
    def __init__(self):
        self.run_id = uuid4().hex
        self.state = ROOT / "var/browser-acceptance" / self.run_id
        self.state.mkdir(parents=True)
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            self.port = sock.getsockname()[1]
        self.base = f"http://127.0.0.1:{self.port}"
        self.env = dict(os.environ, CUDA_VISIBLE_DEVICES="", NEUROBUILD_PROFILE="rtx5090",
            NEUROBUILD_STATE_DIR=str(self.state), NEUROBUILD_SCHEMA="nb_browser_" + self.run_id,
            NEUROBUILD_API_PORT=str(self.port), PLAYWRIGHT_BROWSERS_PATH=str(ROOT / "var/browsers"))
        os.environ["PLAYWRIGHT_BROWSERS_PATH"] = self.env["PLAYWRIGHT_BROWSERS_PATH"]
        self.stage = "initialize"
        self.report = {"schema_version": 1, "run_id": self.run_id, "human_verified": False,
            "started_at": datetime.now(timezone.utc).isoformat(), "status": "RUNNING", "cases": [],
            "uses": ["Chromium headless", "FastAPI socket", "polling WorkflowWorker", "PostgreSQL",
                     "Qwen3-4B-Instruct-2507 GPU1", "IfcOpenShell", "server GLB", "browser WebGL software"]}
        self.page_errors = []

    def command(self, *args):
        result = subprocess.run([str(ROOT / ".conda/bin/python"), "-B", str(ROOT / "scripts/internal.py"), *args],
            cwd=ROOT, env=self.env, capture_output=True, text=True, timeout=45)
        if result.returncode:
            raise RuntimeError("SERVICE_COMMAND_FAILED:" + args[0])

    def ready(self):
        from urllib.request import urlopen
        deadline = time.monotonic() + 20
        while time.monotonic() < deadline:
            try:
                with urlopen(self.base, timeout=1) as response:
                    if response.status == 200:
                        return
            except OSError:
                pass
            time.sleep(0.2)
        raise RuntimeError("API_NOT_READY")

    def snapshot(self, project):
        response = self.page.request.get(self.base + "/api/projects/" + project)
        assert response.status == 200, "SNAPSHOT_FAILED"
        return response.json()

    def wait_snapshot(self, project, predicate, timeout=90, allow_fail=False):
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            result = self.snapshot(project)
            if predicate(result):
                return result
            failed = [job for job in result["jobs"] if job["status"] in ("failed", "timed_out", "interrupted")]
            if failed and not allow_fail:
                raise RuntimeError("JOB_FAILED:" + str(failed[0]["error_code"]))
            self.page.wait_for_timeout(250)
        raise RuntimeError("BROWSER_FLOW_TIMEOUT")

    def login(self):
        self.page.goto(self.base)
        self.page.get_by_label("운영자 비밀번호").fill((self.state / "private/operator-login.txt").read_text().strip())
        self.page.get_by_role("button", name="로그인", exact=True).click()
        expect(self.page.get_by_role("button", name="+ 프로젝트 만들기")).to_be_visible()

    def new_project(self, title, fixture):
        self.stage = title + ":upload"
        self.page.get_by_label("새 프로젝트 이름").fill(title)
        self.page.get_by_role("button", name="+ 프로젝트 만들기").click()
        expect(self.page.get_by_role("heading", name=title, exact=True)).to_be_visible()
        project = self.page.get_by_label("프로젝트 선택").input_value()
        file = self.state / (title + ".ifc")
        file.write_bytes(fixture.source())
        self.page.get_by_label("IFC 파일 업로드").set_input_files(file)
        result = self.wait_snapshot(project, lambda state: len(state["revisions"]) == 1 and state["revisions"][0]["viewer"]["ready"])
        expect(self.page.get_by_test_id("viewer-current")).to_have_attribute("data-rendered-objects", "2", timeout=20000)
        return project, result["revisions"][0]

    def request(self, project, source):
        count = len(self.snapshot(project)["reviews"])
        self.page.get_by_label("자연어 수정 요청").fill(source)
        self.page.get_by_label("프로젝트 XY 좌표 기준임을 확인합니다").check()
        self.page.get_by_role("button", name="요청 해석", exact=True).click()
        result = self.wait_snapshot(project, lambda state: len(state["reviews"]) > count)
        return result["reviews"][0]

    def confirm(self, project, review):
        self.stage = "target_confirmation"
        assert review["status"] == "WAIT_TARGET", "EXPECTED_TARGET_REVIEW"
        assert len(review["inventory"]) == 2, "ACTUAL_INVENTORY_REQUIRED"
        self.page.locator(".candidate").filter(has_text="창가 파란 책상").get_by_role("radio").check()
        self.page.get_by_role("button", name="대상 확인 · 변경안 생성", exact=True).click()
        state = self.wait_snapshot(project, lambda state: state["reviews"][0]["status"] == "WAIT_APPROVAL")
        assert state["reviews"][0]["approval"] is None, "TARGET_MUST_NOT_APPROVE"
        return state["reviews"][0]

    def mutation(self, path, payload):
        session = self.page.request.get(self.base + "/api/session").json()
        return self.page.request.post(self.base + "/api" + path, data=payload, headers={
            "Origin": self.base, "X-NeuroBuild-Client": "web", "X-CSRF-Token": session["csrf_token"]})

    def approve(self, project, review):
        self.stage = "proposal_approval"
        before = len(self.snapshot(project)["revisions"])
        self.page.get_by_role("button", name="변경안 승인 및 실행", exact=True).click()
        state = self.wait_snapshot(project, lambda state: len(state["revisions"]) == before+1 and
            state["revisions"][-1]["viewer"]["ready"])
        expected_revision = state["revisions"][-1]["revision_id"]
        expect(self.page.get_by_test_id("viewer-current")).to_have_attribute("data-revision", expected_revision, timeout=20000)
        expect(self.page.get_by_test_id("viewer-current")).to_have_attribute("data-rendered-objects", "2", timeout=20000)
        return state

    def download(self, number):
        with self.page.expect_download() as event:
            self.page.get_by_role("link", name=f"V{number} IFC 다운로드 ↓", exact=True).first.click()
        download = event.value
        return Path(download.path()).read_bytes()

    def check_ifc(self, fixture, original, modified, before, after):
        assert original == fixture.source(), "ORIGINAL_CHANGED"
        assert sha256(original).hexdigest() == before["artifact"]["sha256"]
        assert sha256(modified).hexdigest() == after["artifact"]["sha256"]
        left = ifcopenshell.file.from_string(original.decode())
        right = ifcopenshell.file.from_string(modified.decode())
        for global_id, expected in ((fixture.target_id, [1,0,0]), (fixture.other_id, [0,0,0])):
            l = ifcopenshell.util.placement.get_local_placement(left.by_guid(global_id).ObjectPlacement)
            r = ifcopenshell.util.placement.get_local_placement(right.by_guid(global_id).ObjectPlacement)
            np.testing.assert_allclose((r[:3,3]-l[:3,3])*fixture.metres_per_unit, expected, atol=1e-7)
            np.testing.assert_allclose(r[:3,:3], l[:3,:3], atol=1e-9)
        assert after["parent_revision_id"] == before["revision_id"]
        assert {item["global_id"] for item in after["viewer"]["objects"]} == {fixture.target_id, fixture.other_id}
        assert all(item["revision_id"] == after["revision_id"] for item in after["viewer"]["objects"])

    def full_case(self, title, angle=0, restart=False, ambiguous=False):
        fixture = build_fixture(unit="mm" if angle else "m", storey_angle_degrees=angle)
        project, original = self.new_project(title, fixture)
        source = ("책상을" if ambiguous else "창가 파란 책상을") + " 프로젝트 +X축 방향으로 1m 이동해 줘."
        self.stage = title + ":actual_model"
        review = self.request(project, source)
        assert len(self.snapshot(project)["revisions"]) == 1
        if restart:
            self.stage = title + ":restart_while_reviewing"
            workflow_id = review["workflow_id"]
            self.command("stop", "worker", "api")
            self.command("start", "worker", "api")
            self.ready()
            self.page.reload()
            expect(self.page.get_by_label("자연어 수정 요청")).to_be_visible()
            review = self.snapshot(project)["reviews"][0]
            assert review["workflow_id"] == workflow_id and review["status"] == "WAIT_TARGET"
        review = self.confirm(project, review)
        assert len(self.snapshot(project)["revisions"]) == 1
        self.page.wait_for_timeout(1800)
        assert len(self.snapshot(project)["revisions"]) == 1, "MISSING_SEPARATE_APPROVAL_BOUNDARY"
        state = self.approve(project, review)
        before_bytes, after_bytes = self.download(0), self.download(1)
        self.check_ifc(fixture, before_bytes, after_bytes, original, state["revisions"][1])
        self.page.screenshot(path=str(self.state / (title + ".png")), full_page=True)
        duplicate = self.mutation(f"/projects/{project}/reviews/{review['workflow_id']}/approval", {
            "proposal_id": review["proposal"]["proposal_id"], "fingerprint": review["proposal_fingerprint"],
            "approved": True, "request_key": str(uuid4())})
        assert duplicate.status == 200, "DUPLICATE_APPROVAL_RESPONSE"
        assert len(self.snapshot(project)["revisions"]) == 2
        assert len([job for job in self.snapshot(project)["jobs"] if job["kind"] == "APPLY"]) == 1
        self.report["cases"].append({"name": title, "result": "PASS", "project_id": project,
            "v0": original["revision_id"], "v1": state["revisions"][1]["revision_id"],
            "v0_sha256": sha256(before_bytes).hexdigest(), "v1_sha256": sha256(after_bytes).hexdigest(),
            "world_delta_m": [1,0,0], "non_target_preserved": True, "separate_approval": True,
            "duplicate_apply_count": 1, "restart_during_review": restart, "ambiguous_target_requires_selection": ambiguous,
            "screenshot": str((self.state / (title + ".png")).relative_to(ROOT))})
        print(json.dumps({"browser_case": title, "result": "PASS"}), flush=True)
        return project

    def unsupported_case(self, project):
        self.stage = "unsupported_actual_model"
        before = self.snapshot(project)
        review = self.request(project, "창가 파란 책상을 Z축 방향으로 1m 올리고 90도 회전해 줘.")
        assert review["status"] in ("UNSUPPORTED", "WAIT_CLARIFICATION"), "UNSUPPORTED_REQUEST_ACCEPTED"
        self.page.wait_for_timeout(1600)
        after = self.snapshot(project)
        assert len(before["revisions"]) == len(after["revisions"])
        assert review["proposal"] is None
        self.report["cases"].append({"name": "unsupported_no_execution", "result": "PASS", "status": review["status"]})

    def failure_cases(self):
        fixture = build_fixture()
        project, original = self.new_project("Failure-Boundaries", fixture)
        source = "창가 파란 책상을 프로젝트 +X축 방향으로 1m 이동해 줘."
        first = self.confirm(project, self.request(project, source))
        second = self.confirm(project, self.request(project, source))
        state = self.approve(project, second)
        self.stage = "stale_approval"
        self.page.get_by_label("검토 기록 선택").select_option(first["workflow_id"])
        expect(self.page.get_by_role("button", name="변경안 승인 및 실행")).to_be_disabled()
        response = self.mutation(f"/projects/{project}/reviews/{first['workflow_id']}/approval", {
            "proposal_id": first["proposal"]["proposal_id"], "fingerprint": first["proposal_fingerprint"],
            "approved": True, "request_key": str(uuid4())})
        assert response.status == 409 and response.json()["error"]["code"] == "STALE_PROPOSAL"
        assert len(self.snapshot(project)["revisions"]) == 2
        self.report["cases"].append({"name": "stale_proposal_ui_and_api", "result": "PASS"})

        self.stage = "queue_duplicate_and_cancel"
        self.command("stop", "worker")
        request_key = str(uuid4())
        payload = {"source_text": source, "base_revision_id": state["project"]["head_revision_id"],
                   "axis_convention": "project_xy", "request_key": request_key}
        first_job = self.mutation(f"/projects/{project}/requirements", payload)
        second_job = self.mutation(f"/projects/{project}/requirements", payload)
        assert first_job.status == second_job.status == 202
        job_id = first_job.json()["job_id"]
        assert job_id == second_job.json()["job_id"]
        wrong = self.mutation(f"/projects/{project}/requirements", {**payload, "source_text": source + " 다른 요청"})
        assert wrong.status == 409
        self.page.locator(f'tr[data-job-id="{job_id}"]').get_by_role("button", name="취소", exact=True).click()
        state = self.wait_snapshot(project, lambda value: next(job for job in value["jobs"] if job["job_id"] == job_id)["status"] == "cancelled")
        assert next(job for job in state["jobs"] if job["job_id"] == job_id)["attempts"] == 0
        self.report["cases"].append({"name": "duplicate_request_and_queued_cancel", "result": "PASS"})

        self.stage = "model_unavailable"
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            closed_port = sock.getsockname()[1]
        self.env["MODEL_SERVER_URL"] = f"http://127.0.0.1:{closed_port}"
        self.command("start", "worker")
        del self.env["MODEL_SERVER_URL"]
        self.page.get_by_label("자연어 수정 요청").fill(source)
        self.page.get_by_role("button", name="요청 해석", exact=True).click()
        state = self.wait_snapshot(project, lambda value: any(job["error_code"] == "LOCAL_MODEL_UNAVAILABLE" for job in value["jobs"]), allow_fail=True)
        unavailable = next(job for job in state["jobs"] if job["error_code"] == "LOCAL_MODEL_UNAVAILABLE")
        assert unavailable["attempts"] == 2 and unavailable["status"] == "failed"
        expect(self.page.locator(f'tr[data-job-id="{unavailable["job_id"]}"]')).to_contain_text("LOCAL_MODEL_UNAVAILABLE")
        self.report["cases"].append({"name": "actual_transport_unavailable_bounded_retry", "result": "PASS",
                                     "fault": "isolated worker points to closed loopback port", "attempts": 2})
        self.command("stop", "worker")
        self.command("start", "worker")

        self.stage = "actual_worker_interruption"
        before = self.snapshot(project)
        payload["request_key"] = str(uuid4())
        request = self.mutation(f"/projects/{project}/requirements", payload)
        assert request.status == 202
        interrupted_id = request.json()["job_id"]
        self.wait_snapshot(project, lambda value: next(job for job in value["jobs"] if job["job_id"] == interrupted_id)["status"] == "running",
                           timeout=15, allow_fail=True)
        # Kill only the fixture-owned worker, pinned by PID/start ticks + pidfd.
        from internal import signal_owned, identity
        owned = json.loads((self.state / "run/internal-services.json").read_text())["worker"]
        signal_owned(owned, signal.SIGKILL)
        deadline = time.monotonic() + 5
        while identity(owned["pid"]) == owned["start_ticks"] and time.monotonic() < deadline:
            time.sleep(0.1)
        self.command("start", "worker")
        state = self.wait_snapshot(project, lambda value: next(job for job in value["jobs"] if job["job_id"] == interrupted_id)["status"] == "interrupted", allow_fail=True)
        row = next(job for job in state["jobs"] if job["job_id"] == interrupted_id)
        assert row["recovery_required"] and state["project"]["head_revision_id"] == before["project"]["head_revision_id"]
        expect(self.page.locator(f'tr[data-job-id="{interrupted_id}"]')).to_contain_text("상태 점검 필요")
        self.page.wait_for_timeout(1500)
        assert next(job for job in self.snapshot(project)["jobs"] if job["job_id"] == interrupted_id)["attempts"] == 1
        self.report["cases"].append({"name": "actual_worker_crash_interrupted_no_replay", "result": "PASS", "job_kind": "ANALYZE"})

        self.stage = "singleton_worker_process"
        duplicate = subprocess.run([str(ROOT / ".conda/bin/python"), "-B", str(ROOT / "scripts/internal.py"), "run", "worker"],
            env=self.env, cwd=ROOT, capture_output=True, text=True, timeout=10)
        assert duplicate.returncode != 0, "SECOND_WORKER_STARTED"
        registry = json.loads((self.state / "run/internal-services.json").read_text())["worker"]
        assert identity(registry["pid"]) == registry["start_ticks"]
        self.report["cases"].append({"name": "duplicate_worker_process_refused", "result": "PASS"})

        self.stage = "socket_auth_csrf_scope"
        revision_id = state["project"]["head_revision_id"]
        artifact = f"/api/projects/{project}/revisions/{revision_id}/ifc"
        from playwright.sync_api import sync_playwright
        # A second real browser context has no authentication cookies.
        anonymous = self.page.context.browser.new_context()
        assert anonymous.request.get(self.base + artifact).status == 401
        anonymous.close()
        assert self.page.request.post(self.base + "/api/projects", data={"name": "blocked", "request_key": str(uuid4())},
            headers={"Origin": self.base, "X-NeuroBuild-Client": "web"}).status == 403
        session = self.page.request.get(self.base + "/api/session").json()
        assert self.page.request.post(self.base + "/api/projects", data={"name": "blocked", "request_key": str(uuid4())},
            headers={"Origin": "http://evil.invalid", "X-NeuroBuild-Client": "web", "X-CSRF-Token": session["csrf_token"]}).status == 403
        self.report["cases"].append({"name": "real_socket_artifact_auth_csrf_origin", "result": "PASS"})
        self.page.screenshot(path=str(self.state / "failure-boundaries.png"), full_page=True)

        self.stage = "invalid_ifc_job"
        self.page.get_by_label("새 프로젝트 이름").fill("Invalid-IFC")
        self.page.get_by_role("button", name="+ 프로젝트 만들기").click()
        expect(self.page.get_by_role("heading", name="Invalid-IFC", exact=True)).to_be_visible()
        invalid_project = self.page.get_by_label("프로젝트 선택").input_value()
        invalid = self.state / "invalid-fixture.ifc"
        invalid.write_bytes(b"ISO-10303-21;\nINVALID-FIXTURE\nEND-ISO-10303-21;\n")
        self.page.get_by_label("IFC 파일 업로드").set_input_files(invalid)
        result = self.wait_snapshot(invalid_project, lambda value: any(job["status"] == "failed" for job in value["jobs"]), allow_fail=True)
        assert result["project"]["head_revision_id"] is None and not result["revisions"]
        self.report["cases"].append({"name": "invalid_ifc_job_preserves_empty_head", "result": "PASS"})
        print(json.dumps({"browser_case": "failure_boundaries", "result": "PASS"}), flush=True)

    def viewer_selection_case(self):
        self.stage = "viewer_raycast_and_rejection"
        fixture = build_fixture()
        project, original = self.new_project("Viewer-Selection", fixture)
        source = "창가 파란 책상을 프로젝트 +X축 방향으로 1m 이동해 줘."
        review = self.request(project, source)
        assert review["status"] == "WAIT_TARGET"
        self.stage = "viewer_raycast"
        # Server publication can precede the next UI poll; selection is active
        # only after the browser actually displays the target-review controls.
        expect(self.page.locator(".candidate").filter(has_text="창가 파란 책상")).to_be_visible()
        objects = original["viewer"]["objects"]
        # Project the actual IFC target bounding-box center using the documented
        # viewer camera. This clicks rendered geometry, not a DOM candidate row.
        boxes = np.asarray([item["world_bounds_m"] for item in objects])
        minimum, maximum = boxes[:, 0].min(axis=0), boxes[:, 1].max(axis=0)
        world_center = (minimum + maximum) / 2
        convert = lambda point: np.array([point[0], point[2], -point[1]])
        center = convert(world_center)
        extent = max(*(maximum-minimum), 1)
        camera = center + extent*np.array([1.3, 1.15, 1.5])
        forward = center-camera; forward /= np.linalg.norm(forward)
        right = np.cross(forward, [0,1,0]); right /= np.linalg.norm(right)
        up = np.cross(right, forward)
        target = next(item for item in objects if item["global_id"] == fixture.target_id)
        point = convert(np.asarray(target["world_bounds_m"]).mean(axis=0)) - camera
        canvas = self.page.get_by_test_id("viewer-current").locator("canvas")
        bounds = canvas.bounding_box()
        aspect, tangent = bounds["width"]/bounds["height"], np.tan(np.deg2rad(20))
        x = np.dot(point,right)/(np.dot(point,forward)*tangent*aspect)
        y = np.dot(point,up)/(np.dot(point,forward)*tangent)
        canvas.click(position={"x": float((x+1)*bounds["width"]/2), "y": float((1-y)*bounds["height"]/2)})
        expect(self.page.locator(".candidate").filter(has_text="창가 파란 책상").get_by_role("radio")).to_be_checked()
        expect(self.page.get_by_test_id("viewer-current")).to_have_attribute("data-selected-global-id", fixture.target_id)
        self.page.screenshot(path=str(self.state / "viewer-selection.png"), full_page=True)
        self.page.get_by_role("button", name="선택 대상 거절", exact=True).click()
        state = self.wait_snapshot(project, lambda value: value["reviews"][0]["status"] == "TARGET_REJECTED")
        assert len(state["revisions"]) == 1 and not any(job["kind"] == "APPLY" for job in state["jobs"])
        self.page.get_by_role("button", name="수정 요청 다시 작성", exact=True).click()
        expect(self.page.get_by_label("자연어 수정 요청")).to_have_value(source)
        proposal = self.confirm(project, self.request(project, source))
        self.page.get_by_role("button", name="변경안 거절", exact=True).click()
        state = self.wait_snapshot(project, lambda value: value["reviews"][0]["status"] == "PROPOSAL_REJECTED")
        assert len(state["revisions"]) == 1 and not any(job["kind"] == "APPLY" for job in state["jobs"])
        self.report["cases"].append({"name": "actual_viewer_raycast_highlight_target_reject_modify_proposal_reject", "result": "PASS"})
        print(json.dumps({"browser_case": "viewer_selection_reject_modify", "result": "PASS"}), flush=True)

    def run(self, suite="all"):
        try:
            self.command("init")
            self.command("start", "worker", "api")
            self.ready()
            with sync_playwright() as playwright:
                browser = playwright.chromium.launch(headless=True,
                    args=["--use-angle=swiftshader", "--enable-unsafe-swiftshader", "--disable-gpu"])
                context = browser.new_context(viewport={"width": 1680, "height": 1100}, accept_downloads=True)
                self.page = context.new_page()
                self.page.set_default_timeout(20000)
                self.page.on("pageerror", lambda error: self.page_errors.append(str(error)))
                self.login()
                if suite in ("all", "basic"):
                    self.full_case("Basic-Renovation")
                    self.full_case("Rotated-Restart", angle=90, restart=True)
                    project = self.full_case("Ambiguous-Target", ambiguous=True)
                    self.unsupported_case(project)
                if suite in ("all", "failures"):
                    self.failure_cases()
                if suite in ("all", "selection"):
                    self.viewer_selection_case()
                assert not self.page_errors, "BROWSER_SCRIPT_ERROR"
                self.page.get_by_role("button", name="운영 상태", exact=True).click()
                expect(self.page.get_by_test_id("operations")).to_contain_text('"worker": "running"')
                self.page.screenshot(path=str(self.state / "operations.png"), full_page=True)
                browser.close()
            self.report["status"] = "PASS"
        except Exception as error:
            self.report.update(status="FAIL", failed_stage=self.stage, failure_type=type(error).__name__)
            # Assertions/domain codes here contain fixture-only diagnostic text;
            # Playwright errors may embed input arguments, so never serialize them.
            if isinstance(error, (AssertionError, RuntimeError)):
                self.report["failure_code"] = str(error)[:160]
            print(json.dumps({"result": "FAIL", "stage": self.stage, "type": type(error).__name__}), flush=True)
        finally:
            try:
                self.command("stop", "worker", "api")
                self.report["fixture_services_stopped"] = True
            except Exception:
                self.report.update(status="FAIL", fixture_services_stopped=False, cleanup_error="SERVICE_STOP_FAILED")
            self.report["finished_at"] = datetime.now(timezone.utc).isoformat()
            (self.state / "report.json").write_text(json.dumps(self.report, indent=2) + "\n")
            print(json.dumps({"report": str((self.state / "report.json").relative_to(ROOT)), "status": self.report["status"]}), flush=True)
        return 0 if self.report["status"] == "PASS" else 1


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--suite", choices=("all", "basic", "failures", "selection"), default="all")
    raise SystemExit(Acceptance().run(parser.parse_args().suite))
