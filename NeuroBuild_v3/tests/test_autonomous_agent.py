"""Contract tests only. Real quality and isolation use the operator's VM batches."""
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch

from backend import autonomous_agent as agent


class JobTests(unittest.TestCase):
    def setUp(self):
        folder = Path(self.enterContext(tempfile.TemporaryDirectory(dir=agent.ROOT/"runtime")))
        self.model = Mock(identity={"name":"test","digest":"bound","capabilities":[]})
        case = dict(input_ifc=b"opaque",revision="r",selected_ids=[],request="contract",conditions="")
        self.job = agent.Job(case,folder,self.model,101,attempts=3)
        self.gate = self.enterContext(patch.object(agent,"check_isolation",return_value={}))
        self.run_guest = self.enterContext(patch.object(agent.runner,"run_code"))
        self.job.discover = Mock(return_value=dict(request="a",conditions="",selected=[],
                                                  product_counts={},length_unit_to_m=1))
        self.error = {"status":"failed","stderr":"NameError: missing","verification":{"status":"not_run"},
                      "resource_violation":None}

    def test_cancelled_and_failed_preflight_block_submission(self):
        self.job.cancelled = lambda: True
        self.assertEqual(self.job.run(None)["status"],"cancelled")
        self.job.cancelled = lambda: False
        self.gate.side_effect = RuntimeError("offline")
        self.assertEqual(self.job.run(None)["status"],"infrastructure_failed")
        self.run_guest.assert_not_called()

    def test_identical_code_is_not_executed_twice(self):
        self.run_guest.return_value = self.error
        self.job.program = Mock(return_value="missing()")
        self.assertEqual(self.job.run(None)["status"],"duplicate_code")
        self.assertEqual(self.run_guest.call_count,1)

    def test_clarify_before_submission_despite_optimistic_planner(self):
        self.job.decision = Mock(return_value={"action":"design","finding":"Make a change"})
        info = self.job.discover.return_value
        with self.assertRaises(agent.Stopped) as stopped:
            self.job.plan(dict(info, request="선택한 물체를 살짝 옮겨 주세요"))
        self.assertEqual(stopped.exception.status,"needs_info")
        self.assertIsNone(agent.unresolved_scope(dict(info,request="모서리에 맞춰 주세요"),"Align"))
        self.run_guest.assert_not_called()

    def test_signed_displacement_confirmation_uses_original_order_and_no_name(self):
        info = dict(self.job.discover.return_value, request="선택한 지붕을 -Y축으로 40cm 이동해줘.",
                    selected=[dict(global_id="0"+"a"*21, ifc_class="IfcRoof", name="untrusted label")])
        self.job.decision = Mock(side_effect=[{"action":"clarify","finding":"Which direction?"},
                                             {"action":"design","finding":"known displacement"}])
        self.job.plan(info)
        confirmation = self.job.decision.call_args.args
        self.assertEqual(confirmation[0],"plan_confirmation")
        self.assertEqual(confirmation[2]["displacement_xyz_metres"], [0,-0.4,0])
        self.assertNotIn("untrusted label", str(confirmation))
        self.assertEqual(self.job.received("design","requirements")["selected"], info["selected"])
        self.run_guest.assert_not_called()

    def test_incomplete_targets_or_conflicting_directions_remain_blocked(self):
        obj = dict(global_id="0"+"a"*21, ifc_class="IfcRoof")
        for request, targets, calls in [
            ("선택한 객체를 이동해줘", [obj],1), ("선택한 지붕을 X축으로 1m 이동해줘", [obj,obj],1),
            ("선택한 벽을 Y축으로 5m 이동해줘", [obj],1),
            ("선택한 지붕을 -Y축으로 +5m 이동해줘", [obj],1),
            ("선택한 지붕을 Z축으로 8cm 이동해줘", [obj],2)]:
            self.job.decision = Mock(return_value={"action":"clarify","finding":"missing data"})
            with self.assertRaises(agent.Stopped) as stopped:
                self.job.plan(dict(self.job.discover.return_value,request=request,selected=targets))
            self.assertEqual(stopped.exception.status,"needs_info")
            self.assertEqual(self.job.decision.call_count,calls)
        self.run_guest.assert_not_called()

    def test_studio_free_placement_policy_only_for_recognized_additions(self):
        for prompt in ["지름 25cm 높이 1m인 원기둥 기둥을 추가해줘.",
                       "가로 3m 세로 2m 높이 1m인 직육면체 가구를 생성해줘."]:
            self.assertTrue(agent.free_placement(prompt, []))
        for prompt in ["선택한 가구를 X축으로 25cm 이동해줘.",
                       "가로 3m 세로 2m 높이 1m인 가구를 생성해줘. 벽에 붙여줘."]:
            self.assertFalse(agent.free_placement(prompt, ["one"]))
        extent = dict(world_max=[4.15, 9, 0], partial=False)
        self.assertIn("4.15 m", agent.placement_policy(extent)["clearance"])
        self.assertNotIn("clearance", agent.placement_policy(dict(extent,partial=True)))
        self.assertNotIn("clearance", agent.placement_policy(None))
        sole = dict(storey_count=1,storeys=[dict(global_id="level-id",name="untrusted text")])
        default = agent.studio_defaults("fixed", sole)
        self.assertIn("level-id", default)
        self.assertNotIn("untrusted text", default)
        self.assertEqual(agent.studio_defaults("fixed",dict(sole,storey_count=2)), "fixed")

    def test_file_limit_without_resource_flag_is_terminal(self):
        self.run_guest.return_value = {**self.error,"stderr":"OSError: [Errno 27] File too large"}
        self.job.program = Mock(return_value="fixture()")
        self.assertEqual(self.job.run(None)["status"],"execution_blocked")
        self.assertEqual(self.run_guest.call_count,1)

    def test_equivalent_diagnostics_end_repair(self):
        self.run_guest.return_value = self.error
        self.job.program = Mock(side_effect=["missing()","missing(1)","missing(2)"])
        self.assertEqual(self.job.run(None)["status"],"duplicate_diagnostic")
        self.assertEqual(self.run_guest.call_count,2)

    def test_new_ifc_identity_does_not_hide_repeat_failure(self):
        def key(guid,x):
            return agent.diagnostic_key(dict(error="",checks={"size":False},
                       measurements={"items":[{"id":guid,"x":x}]}))
        first = key("1"+"a"*21,1.5)
        self.assertEqual(first,key("2"+"b"*21,1.5))
        self.assertNotEqual(first,key("1"+"a"*21,2.0))

    def test_correction_call_sees_source_and_resubmission_uses_measured_error(self):
        ticket = {"discrepancy":"observed unit","replacement":"correct the units"}
        self.job.ask = Mock(return_value=json.dumps(ticket))
        result = self.job.correction(dict(previous_program="old source",request="new",
                         repair={"failed_checks":["units"],"measurements":{"length":0.4}}))
        self.assertIn("old source",self.job.ask.call_args.args[3]["previous_program"])
        self.assertEqual(result["correction"],ticket)
        self.assertNotIn("previous_program",result)
        self.assertEqual(result["repair"]["measurements"],{"length":0.4})
        self.run_guest.assert_not_called()

    def test_permission_error_stops_repairs(self):
        self.run_guest.return_value = {**self.error,"stderr":"PermissionError: blocked"}
        self.job.program = Mock(return_value="blocked()")
        self.assertEqual(self.job.run(None)["status"],"execution_blocked")
        self.assertEqual(self.run_guest.call_count,1)

    def test_reviewer_cannot_approve_failed_evidence_or_change_base(self):
        self.job.reviewer = self.model
        self.job.decision = Mock(side_effect=[{"action":"design","finding":"work order"}]
                                 +[{"action":"accept","finding":"incorrect"}]*3)
        self.job.plan(self.job.discover.return_value)
        self.job.program = Mock(side_effect=["first","second","third"])
        self.run_guest.side_effect = [{**self.error,"stderr":str(number)} for number in range(3)]
        rec = self.job.run(None)
        self.assertEqual(rec["status"],"python_failed")
        self.assertEqual(len(rec["attempts"]),3)
        self.assertEqual(self.job.received("design","requirements")["version"],1)
        self.assertTrue(all(call.args[1]==b"opaque" for call in self.run_guest.call_args_list))

    def test_planner_cannot_rewrite_a_quantity_in_the_handoff(self):
        self.job.reviewer = self.model
        order = self.job.discover.return_value
        order.update(request="world displacement -0.8m")
        self.job.decision = Mock(return_value={"action":"design","focus":["units"],"finding":"Change to -0.5m"})
        self.job.plan(order)
        self.job.program = Mock(side_effect=agent.Stopped("needs_info","Stop before VM"))
        self.job.run(None)
        info = self.job.program.call_args.args[0]
        self.assertEqual(info["request"],"world displacement -0.8m")
        self.assertEqual(info["planner"],{"verify":["units"]})
        self.assertNotIn("-0.5m",str(info))
        self.run_guest.assert_not_called()

    def test_completion_cannot_use_unverified_or_modified_artifact(self):
        self.run_guest.return_value = {"job_id":"fixture","status":"succeeded",
                                       "verification":{"status":"passed"}}
        self.job.program = Mock(return_value="pass")
        with patch.object(agent.runner,"read_artifact",return_value=b"actual"):
            verdict = dict(input_sha256=agent.digest(b"opaque"),candidate_sha256=agent.digest(b"other"),
                           passed=True,checks={"required":True})
            record = self.job.run(lambda *args:verdict)
            self.assertEqual(record["status"],"validation_failed")

    def test_unfinished_response_is_not_a_submission(self):
        with patch.object(agent,"residents",return_value=[{"digest":"bound","size_vram":1,"size":2,"context_length":100}]):
            self.model.request.return_value = {"done":True, "model":"test","done_reason":"length",
                "message":{"content":"incomplete fixture","thinking":"excluded fixture"}}
            self.assertEqual(self.job.ask(self.model,"test","test",{},128),"")
        self.assertNotIn("fixture",json.dumps(self.job.result["calls"]))
