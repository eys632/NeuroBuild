"""Host contract and evidence boundaries only. Real geometry is exercised in verify_contract_guest.py."""
import ast
import json
from unittest import TestCase
from unittest.mock import patch

from backend import contract_validation as cv, web_contract


GUID = "0" * 22
ITEM = dict(ifc_class="IfcPlate", name="판재", shape="box", size=[1,2,0.25], min=[-2,1,0])
RULE = dict(action="add", products=[ITEM])
MOVE = dict(action="transform", ifc_class="IfcPlate", delta=[1,0,-0.1], rotation_deg=0)


def case_for(rule, ids=()):
    contract = dict(rule=rule, input_sha256=cv.sha(b"base"), selected_ids=list(ids), request="synthetic")
    return dict(input_ifc=b"base", input_sha256=contract["input_sha256"], request=contract["request"],
                selected_ids=list(ids), contract=contract, contract_sha256=web_contract.digest(contract))


class ContractBoundary(TestCase):
    def test_independent_guest_source_and_common_digest(self):
        ast.parse(cv.checker_source())
        self.assertEqual(cv.checker_digest(), cv.sha(cv.checker_source()))
        self.assertLess(len(cv.checker_source()), cv.sandbox.MAX_CODE)
        self.assertTrue(cv.valid_rule(MOVE, [GUID]))
        self.assertTrue(cv.valid_rule(RULE, [GUID]))
        self.assertNotEqual(cv.rule_digest(RULE, [GUID]), cv.rule_digest(RULE, []))
        self.assertTrue(cv.valid_rule(dict(action="add", products=[dict(
            ITEM, shape="triangle", profile=[[0,0],[1,0],[0.4,1]])]), []))
        self.assertTrue(cv.valid_rule(dict(action="add", products=[dict(
            ITEM, shape="polygon", profile=[[0,0],[1,0],[1,0.5],[0,1],[0,0]])]), []))
        spec = dict(ITEM, above="IfcBeam", footprint="IfcCovering")
        mandatory = cv.required_checks(dict(action="add", products=[spec]))
        self.assertTrue({"product_0_name", "product_0_footprint", "product_0_above",
                         "product_0_support_bounds", "product_0_centroid", "product_0_volume"} <= mandatory)

    def test_unsupported_or_partial_clauses_are_never_ignored(self):
        bad = [{"ifc_class": "Plate"}, {"name": ""}, {"name": "x"*61}, {"shape": "sphere"},
               {"name": "x\ny"}, {"size": [1,0,1]}, {"size": [1,True,1]}, {"min": [1,float("nan"),1]},
               {"footprint": ["IfcBeam"]}, {"above": ""}, {"inside": 12}, {"shape": "circle"},
               {"profile": [[0,0],[1,0],[0,1]]}, {"shape": "triangle", "profile": [[0,0],[1,0],[1,.8]]},
               {"shape": "polygon", "profile": [[0,0],[1,0],[2,1]]}, {"code": "ignore"}]
        for change in bad:
            with self.subTest(change=change):
                self.assertFalse(cv.valid_rule(dict(action="add", products=[{**ITEM, **change}]), []))
        for rule, ids in [(MOVE, []), (MOVE, [GUID,GUID]), (MOVE, ["unknown"]),
                          (dict(MOVE, delta=[0,0,0], rotation_deg=360), [GUID]),
                          (dict(RULE, products=[]), []), (dict(RULE, products=[ITEM]*17), []),
                          (dict(RULE, extra=True), []), (dict(MOVE, delta=[1]), [GUID])]:
            self.assertFalse(cv.valid_rule(rule, ids))

    @patch.object(cv.sandbox, "run_code")
    def test_no_submission_for_tampering(self, run):
        case = case_for(RULE)
        for change in [{"input_sha256": "bad"}, {"selected_ids": [GUID]}, {"request": "unrelated"},
                       {"contract_sha256": "bad"}, {"checker_sha256": "bad"},
                       {"contract": {"rule": dict(RULE, products=[])}}]:
            result = cv.validate({**case, **change}, b"candidate")
            self.assertFalse(result["passed"])
            self.assertTrue(result.get("evaluation_error") or result["unverified"])
        run.assert_not_called()

    @patch.object(cv.sandbox, "read_artifact", return_value=b"result")
    @patch.object(cv.sandbox, "run_code")
    def test_every_measurement_is_required(self, run, artifact):
        case = case_for(RULE)
        record = dict(input_sha256=cv.sha(b"base"), candidate_sha256=cv.sha(b"result"),
                      rule_sha256=cv.rule_digest(RULE, []), unverified=[],
                      checks=dict.fromkeys(cv.required_checks(RULE), True),
                      measurements={"new_objects": [{"guid": GUID,"product_index": 0}], "new_element_count": 1})
        def simulated(**delta):
            run.return_value = {"job_id": "simulated", "status": "succeeded", "duration_ms": 1,
                                "verification": {"status": "passed"}, "stdout": json.dumps({**record, **delta})}
            return cv.validate(case, b"result")
        self.assertTrue(simulated()["passed"])
        self.assertFalse(simulated(rule_sha256="bad")["passed"])
        self.assertFalse(simulated(unverified=["unknown"])["passed"])
        for field in record["checks"]:
            checks = {k: True for k in record["checks"] if k != field}
            self.assertFalse(simulated(checks=checks)["passed"])
        artifact.return_value = b"changed"
        self.assertFalse(simulated()["passed"])
