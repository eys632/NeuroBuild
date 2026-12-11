"""Host boundary tests with synthetic guest responses. No VM or IFC parser is invoked."""
import ast
from copy import deepcopy
import json
from pathlib import Path
from unittest import TestCase
from unittest.mock import patch

from backend import placement_guard as guard


PROBE = "895ae43b-d9fa-4c51-97ad-d0eddb6bf630"
CHECKER = "c2cd5af5-bbd6-487e-8093-aa1cd55d508a"
ORIGINAL = b"synthetic base"
SHA = guard.semantic_checks.sha(ORIGINAL)
ADD = "가로 5m, 세로 4m, 두께 20cm의 바닥을 생성해줘."
MOVE = "선택한 가구를 X축 방향으로 2m 이동해줘."
ID = "0" * 22


class StoreyGuardTests(TestCase):
    def setUp(self):
        self.case = dict(request=ADD, selected_ids=[], input_ifc=ORIGINAL, input_sha256=SHA)
        self.scene = dict(warnings=[], objects=[
            dict(id=ID, x=0, y=0, z=3.125, width=5, depth=4, height=0.2),
            dict(id="1"*22, x=4, y=0, z=3.125, width=1, depth=2, height=1),
        ])
        self.measured = dict(new_element_count=1,
                             new_objects=[dict(guid=ID, min_m=[-2.5,-2,3.125], size_m=[5,4,0.2])])
        self.verdict = dict(passed=True, input_sha256=SHA, checker_job_id=CHECKER, checks={"geometry": True},
                            measurements=self.measured, unverified=[])
        self.regular = self.enterContext(patch.object(guard.semantic_checks, "validate"))
        self.dynamic = self.enterContext(patch.object(guard.contract_validation, "validate"))
        self.runner = self.enterContext(patch.object(guard.sandbox_runner, "run_code"))
        self.runner.return_value = dict(status="succeeded", verification={"status": "passed"}, warnings=[],
                                        job_id=PROBE, stdout=json.dumps(dict(input_sha256=SHA,storey_world_z_m=3.125,
                                                                           height_basis="storey_placement")))
        self.returned = ORIGINAL
        self.artifact = self.enterContext(patch.object(guard.sandbox_runner, "read_artifact",
                                                       side_effect=self.read_artifact))

    def read_artifact(self, job, name):
        if (job, name) == (CHECKER, "scene.json"):
            return json.dumps(self.scene).encode()
        if (job, name) == (PROBE, "candidate.ifc"):
            return self.returned
        raise FileNotFoundError

    def check(self):
        self.regular.return_value = deepcopy(self.verdict)
        self.dynamic.return_value = deepcopy(self.verdict)
        return guard.validate(self.case, b"candidate")

    def select(self):
        self.case.update(request=MOVE, selected_ids=[ID])
        self.verdict["measurements"] = dict(changes=[{"guid": ID, "translation_m": [2,0,0]}])

    def test_free_add_uses_verified_origin_not_zero(self):
        ast.parse(guard.STOREY_PROBE)
        result = self.check()
        self.runner.assert_called_once_with(guard.STOREY_PROBE, ORIGINAL)
        self.assertTrue(result["passed"])
        self.assertTrue(result["checks"]["free_placement_has_clear_world_bounds"])
        self.assertTrue(guard.storey_evidence_valid(result))
        self.assertEqual(result["measurements"]["storey_probe_input_sha256"], SHA)
        self.assertEqual(result["measurements"]["storey_world_z_m"], 3.125)
        self.assertEqual(result["measurements"]["storey_offset_m"], 0)
        self.assertEqual(result["placement_sha256"], guard.semantic_checks.sha(Path(guard.__file__).read_bytes()))

    def test_clear_xy_cannot_hide_height_error(self):
        for z in (-400, 0, 3.124899, 3.125101, 300):
            self.scene["objects"][0]["z"] = self.measured["new_objects"][0]["min_m"][2] = z
            result = self.check()
            self.assertFalse(result["passed"])
            self.assertEqual(result["measurements"]["overlapping_bounds_m"], [])
            self.assertFalse(result["checks"]["free_placement_at_storey_height"])
            self.assertFalse(guard.storey_evidence_valid(result))
        self.scene["objects"][0]["z"] = self.measured["new_objects"][0]["min_m"][2] = 3.125099
        self.assertTrue(self.check()["passed"])

    def test_inferred_origin_is_bounded_and_disclosed(self):
        self.runner.return_value["stdout"] = json.dumps(dict(input_sha256=SHA,storey_world_z_m=3.125,
                                                        height_basis="model_origin_assumption"))
        self.assertFalse(self.check()["passed"])
        self.measured["new_objects"][0]["min_m"][2] = self.scene["objects"][0]["z"] = 0
        self.runner.return_value["stdout"] = json.dumps(dict(input_sha256=SHA,storey_world_z_m=0,
                                                        height_basis="model_origin_assumption"))
        result = self.check()
        self.assertTrue(result["passed"])
        self.assertEqual(result["measurements"]["height_basis"],"model_origin_assumption")

    def test_probe_identity_unknown_height_and_scene_disagreement_fail_closed(self):
        baseline = self.runner.return_value
        for changes in (dict(status="failed"), dict(verification={"status": "failed"}), dict(warnings=["skip"]),
                        dict(stdout="{}"), dict(stdout=json.dumps(dict(input_sha256="0"*64, storey_world_z_m=3.125))),
                        dict(stdout=json.dumps(dict(input_sha256=SHA, storey_world_z_m=True))),
                        dict(stdout=json.dumps(dict(input_sha256=SHA,storey_world_z_m=float("nan")))),
                        dict(stdout=json.dumps(dict(input_sha256=SHA,storey_world_z_m=3.125,name="extra")))):
            self.runner.return_value = {**baseline, **changes}
            result = self.check()
            self.assertFalse(result["passed"])
            self.assertTrue(result["unverified"])
        self.runner.return_value = baseline
        self.returned = b"changed original"
        self.assertTrue(self.check()["unverified"])
        self.returned = ORIGINAL
        self.scene["objects"][0]["z"] = 4
        self.assertTrue(self.check()["unverified"])

    def test_approval_requires_consistent_measurements(self):
        good = self.check()
        for field, value in [("storey_probe_job_id", "unknown"), ("storey_probe_job_id", CHECKER),
                             ("storey_probe_input_sha256", "0" * 64), ("storey_world_z_m", None),
                             ("storey_world_z_m", 0), ("new_objects", []), ("new_element_count", True)]:
            result = deepcopy(good)
            result["measurements"][field] = value
            self.assertFalse(guard.storey_evidence_valid(result))
        del good["checks"]["free_placement_at_storey_height"]
        self.assertFalse(guard.storey_evidence_valid(good))

    def test_plain_motion_requires_selected_identity_and_clear_space(self):
        self.select()
        result = self.check()
        self.assertTrue(result["passed"])
        self.assertEqual(result["measurements"]["overlapping_bounds_m"], [])
        self.assertIn("placement_sha256", result)
        self.scene["objects"][1]["x"] = 1
        result = self.check()
        self.assertFalse(result["passed"])
        self.assertFalse(result["checks"]["free_placement_has_clear_world_bounds"])
        self.assertEqual(result["measurements"]["overlapping_bounds_m"][0]["added"], ID)
        self.verdict["measurements"]["changes"][0]["guid"] = "1"*22
        self.assertTrue(self.check()["unverified"])
        self.runner.assert_not_called()

    def test_explicit_contract_keeps_its_own_z_rule(self):
        self.case["contract"] = {"rule": {"action": "add"}}
        self.assertTrue(self.check()["passed"])
        self.select()
        self.case["contract"]["rule"]["action"] = "transform"
        self.assertTrue(self.check()["passed"])
        self.scene["objects"][1]["x"] = 0
        self.assertFalse(self.check()["passed"])
        self.regular.assert_not_called()
        self.runner.assert_not_called()

    def test_failed_semantic_checks_stop_before_supplementary_jobs(self):
        self.verdict["passed"] = False
        self.assertFalse(self.check()["passed"])
        self.artifact.assert_not_called()
        self.runner.assert_not_called()
