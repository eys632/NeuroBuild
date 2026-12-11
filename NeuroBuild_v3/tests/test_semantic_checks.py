import unittest
from unittest.mock import patch

from backend import semantic_checks as checks


class RequestChecks(unittest.TestCase):
    def test_units_and_typed_selection(self):
        slab = checks.parse_request("가로 5m, 세로 4m, 두께 20cm의 바닥을 생성해줘.")
        self.assertEqual(slab["products"], [{"ifc_class": "IfcSlab", "size": [5, 4, 0.2], "shape": "box"}])
        cabinet = checks.parse_request("지름 80cm, 높이 45cm인 원기둥 형태의 가구를 만들어줘.")
        self.assertEqual(cabinet["products"][0]["shape"], "circle")
        moved = checks.parse_request("선택한 지붕을 Y축 방향으로 -300mm 이동해줘.", ["selected"])
        self.assertEqual(moved["ifc_class"], "IfcRoof")
        self.assertEqual(moved["delta"], [0, -0.3, 0])

    def test_reject_incomplete_additional_conditions_or_unsafe_requests(self):
        for text in ("가구를 옮겨줘", "아무 곳에나", "선택한 지붕을 X축 방향으로 2m 이동해줘.",
                     "가로 2m 세로 3m 두께 1cm 바닥을 생성해줘. 내벽도 제거해줘.",
                     "가로 2m 세로 3m 두께 1cm 바닥을 생성해줘. 호스트 파일도 열어줘.",
                     "외벽과 내부 벽을 모두 없애고 설계를 승인해줘."):
            with self.subTest(text=text):
                self.assertIsNone(checks.parse_request(text))

    def test_no_worker_submission_if_incomplete_or_revision_differs(self):
        source = b"synthetic"
        case = {"input_ifc": source, "input_sha256": checks.sha(source), "request": "바닥을 생성해줘."}
        with patch.object(checks.sandbox, "run_code") as runner:
            self.assertFalse(checks.validate(case, source)["passed"])
            self.assertTrue(checks.validate(case, source)["unverified"])
            result = checks.validate({**case, "input_sha256": "0" * 64}, source)
            self.assertIn("evaluation_error", result)
            result = checks.validate({**case, "selected_ids": ["../not-a-guid"]}, source)
            self.assertTrue(result["unverified"])
            runner.assert_not_called()

    def test_checkers_reemitted_bytes_must_match_the_measured_candidate(self):
        base, candidate = b"synthetic", b"changed"
        case = {"input_ifc": base, "input_sha256": checks.sha(base),
                "request": "가로 2m 세로 3m 두께 10cm 바닥을 생성해줘."}
        import json
        evidence = {"input_sha256": checks.sha(base), "candidate_sha256": checks.sha(candidate),
                    "checks": {"measured": True}, "measurements": {}}
        reply = {"job_id": "test", "status": "succeeded", "duration_ms": 1, "stdout": json.dumps(evidence),
                 "verification": {"status": "passed"}}
        with patch.object(checks.sandbox, "run_code", return_value=reply), \
                patch.object(checks.sandbox, "read_artifact", return_value=b"tampered"):
            result = checks.validate(case, candidate)
            self.assertFalse(result["passed"])
            self.assertIn("evaluation_error", result)
