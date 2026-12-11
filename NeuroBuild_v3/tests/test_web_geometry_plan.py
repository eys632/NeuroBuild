"""Contract boundary and change detection. No real-world success is inferred here."""
import copy
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from backend import code_agent, web_contract as wc


class WebGeometryPlan(unittest.TestCase):
    def setUp(self):
        self.id = "0" + "f"*21
        self.catalogue = {
            "aggregate_bounds_m": {"partial": False},
            "objects": [
                dict(type="IfcPlate", id=self.id, world_min=[-5, 12, 1], world_max=[2, 18, 1.2]),
                dict(type="IfcColumn", id="1"+"a"*21, world_min=[-5, 12, 1.2], world_max=[-4, 13, 4.25]),
                dict(type="IfcColumn", id="2"+"a"*21, world_min=[1, 17, 1.2], world_max=[2, 18, 4.25]),
            ],
        }
        self.facts = wc.survey(self.catalogue, [], 1)
        self.group = dict(ifc_class="IfcPlate", name="받침판", shape="box", min=[0, 0, 0], size=[7, 6, 0.15],
                          profile=[], xy_mode="match", xy_reference="IfcPlate", support="IfcColumn",
                          count=1, repeat_axis="X", gap=0)
        self.plan = dict(action="add", summary="기둥에 얹는 판", assumptions=["수평면으로 가정"], groups=[self.group],
                         delta=[0, 0, 0], rotation_deg=0)
        self.audit = dict(action="add", targets=[dict(ifc_class="IfcPlate", count=1)],
                          relation="match", support="IfcColumn", covered=[True, True], finding="일치")
        self.case = dict(request="받침판 한 개를 올려 줘. 두께는 15cm.", selected_ids=[], input_sha256="a"*64)

    def compile(self):
        return wc.plan(self.case, self.facts, lambda *_: self.audit, planner=lambda *_:self.plan)

    def test_reference_geometry_wins_over_invented_model_coordinates(self):
        contract = self.compile()
        spec, = contract["rule"]["products"]
        self.assertEqual(spec["min"], [-5, 12, 4.25])
        self.assertEqual(spec["size"], [7, 6, 0.15])
        self.assertTrue(wc.valid_binding(contract, **self.case))
        for key, value in (("summary", "대체"), ("input_sha256", "b"*64), ("request", "다른 요청"),
                           ("assumptions", []), ("selected_ids", [self.id]), ("version", True)):
            self.assertFalse(wc.valid_binding({**contract, key:value}, **self.case))
        mutated = copy.deepcopy(contract)
        mutated["rule"]["products"][0]["min"][0] = 0
        self.assertFalse(wc.valid_binding(mutated, **self.case))
        self.assertNotEqual(wc.digest(contract), wc.digest(mutated))

    def test_incomplete_survey_or_ambiguous_reference_blocks_design(self):
        for n, ids in [(0, []), (2, []), (1, ["invalid"])]:
            with self.assertRaises(wc.Unverified):
                wc.survey(self.catalogue, ids, n)
        self.catalogue["aggregate_bounds_m"]["partial"] = True
        with self.assertRaises(wc.Unverified):
            wc.survey(self.catalogue, [], 1)
        self.group["xy_reference"] = "IfcColumn"
        with self.assertRaises(wc.Unverified):
            self.compile()

    def test_auditor_cannot_waive_clause_or_change_scope(self):
        for update in [dict(action="clarify"), dict(covered=[True]), dict(covered=[True, False]),
                       dict(targets=[dict(ifc_class="IfcWall", count=1)]), dict(relation="free"),
                       dict(finding="형상 또는 치수 불일치"), dict(support="")]:
            with self.subTest(update=update), self.assertRaises(wc.Unverified):
                self.audit.update(update)
                self.compile()
            self.setUp()

    def test_schema_and_units_block_weak_plans(self):
        for update in [dict(count=True), dict(size=[7, 6, 0.3]), dict(size=[7, 6, float("inf")]),
                       dict(count=2), dict(tolerance=100), dict(ifc_class="IfcWall()"), dict(profile=[[0,0]])]:
            with self.subTest(update=update), self.assertRaises(wc.Unverified):
                self.group.update(update)
                self.compile()
            self.setUp()

    def test_repetition_binds_real_edge_gap(self):
        self.group.update(ifc_class="IfcBeam", xy_mode="inside", name="부재", min=[-4, 13, 0],
                          size=[0.2, 0.4, 0.7], count=4, repeat_axis="Y", gap=0.25, support="IfcPlate")
        self.case["request"] = "부재 4개를 Y축 방향으로 간격 25cm로 배치."
        self.audit.update(targets=[dict(ifc_class="IfcBeam", count=4)], covered=[True], relation="inside", support="IfcPlate")
        items = self.compile()["rule"]["products"]
        self.assertEqual([p["min"] for p in items], [[-4, y, 1.2] for y in (13, 13.65, 14.3, 14.95)])
        self.group["gap"] = 0.4
        with self.assertRaises(wc.Unverified):
            self.compile()

    def test_non_rectangular_profile_and_no_interpreted_syntax(self):
        self.group.update(shape="polygon", profile=[[0,0],[1,0],[0.3,1],[0,0.8]], xy_mode="inside",
                          size=[0.2,0.4,0.15], min=[-4,13,1.2], support="IfcPlate")
        self.audit.update(relation="inside", support="IfcPlate")
        rule = self.compile()["rule"]
        order = wc.world_order(rule)
        self.assertEqual(rule["products"][0]["profile"], self.group["profile"])
        self.assertNotIn("profile",order["products"][0])
        self.assertEqual(order["products"][0]["world_xy_m"],
                         [[-4,13],[-3.8,13],[-3.94,13.4],[-4,13.32]])
        self.group["profile"][2][0] = "eval(1)"
        with self.assertRaises(wc.Unverified):
            self.compile()

    def test_signed_transform_and_rotation_are_bound(self):
        self.case.update(request="선택 객체를 북쪽으로 50cm 옮기고 반시계 방향으로 30도 돌려 줘.", selected_ids=[self.id])
        self.facts = wc.survey(self.catalogue, [self.id], 1)
        self.audit.update(action="transform", covered=[True], relation="selected", support="")
        self.plan.update(action="transform", groups=[], delta=[0,0.5,0], rotation_deg=30)
        self.assertEqual(self.compile()["rule"]["rotation_deg"],30)
        self.plan["delta"] = [0,-0.5,0]
        with self.assertRaises(wc.Unverified):
            self.compile()

    def test_a_match_on_the_wrong_axis_is_insufficient(self):
        self.case["request"] = "가로 6m 세로 7m 두께 15cm인 판을 놓아 줘."
        self.audit["covered"] = [True]
        with self.assertRaises(wc.Unverified):
            self.compile()
        self.case["request"] = "가로 7m 세로 6m 두께 15cm인 판을 놓아 줘."
        self.assertTrue(self.compile())

    def test_unrequested_extra_transform_and_unsigned_angles(self):
        for text,delta,angle in [
            ("X축 방향으로 2m 이동해줘. 회전하지 마.",[2,5,0],90),
            ("X축 방향으로 2m 이동해줘.",[2,2,0],0),
            ("서쪽으로 1m 이동해줘.",[0,1,0],0),
            ("선택한 물체를 이동해줘.",[0,0,1],0),
            ("반시계 방향으로 45도 돌려 줘.",[0,0,0],-45),
        ]:
            with self.subTest(text=text), self.assertRaises(wc.Unverified):
                wc.numeric_anchors(text, dict(action="transform",delta=delta,rotation_deg=angle), {})

    def test_surface_lookup_uses_scene_not_fixed_building_types(self):
        options = wc.reference_options(self.facts)
        option = options["span_IfcPlate_on_IfcColumn"]
        self.assertEqual(option["z"],4.25)
        self.assertEqual(option["xy_min"],[-5,12])
        self.facts["class_extents_m"]["IfcColumn"]["max"][0] = 2.3
        self.assertNotIn("span_IfcPlate_on_IfcColumn",wc.reference_options(self.facts))

    def test_transient_windows_reader_does_not_break_atomic_save(self):
        with TemporaryDirectory(dir=code_agent.ROOT/"runtime") as d:
            path = Path(d)/"state.json"
            code_agent.save(path, {"n":1})
            locked = PermissionError("busy")
            locked.winerror = 5
            replace = os.replace
            attempts = []
            def publish(tmp, destination):
                attempts.append(json.loads(path.read_bytes())["n"])
                if len(attempts) == 1:
                    raise locked
                replace(tmp,destination)
            with patch.object(code_agent.os,"replace",side_effect=publish):
                code_agent.save(path, {"n":2})
            self.assertEqual(attempts,[1,1])
            self.assertEqual(json.loads(path.read_bytes()),{"n":2})
            with patch.object(code_agent.os,"replace",side_effect=locked), patch.object(code_agent,"sleep"):
                with self.assertRaises(PermissionError):
                    code_agent.save(path, {"n":3})
            self.assertEqual(list(Path(d).iterdir()),[path])
            self.assertEqual(json.loads(path.read_bytes()),{"n":2})
