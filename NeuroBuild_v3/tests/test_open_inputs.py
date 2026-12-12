"""Test guest parameter serialization and physical constraints. Never execute submissions here."""
import json
from types import SimpleNamespace
from unittest import TestCase

from backend import open_agent as agent, open_intent as spec


class Inputs(TestCase):
    def test_parameter_transport_quotes_without_mutating_contract(self):
        label = """A ' " } \\ \n# model.write() 한글"""
        items = [dict(op="add", min=[-2,5,1],size=[4,2,6],name=label),dict(op="delete",guid="foo")]
        snap = json.dumps(items)
        values = agent.design_inputs(items)
        self.assertEqual(values[0]["base_center"], [0,6,1])
        self.assertEqual(values[0]["bounds_center"], [0,6,4])
        self.assertEqual(values[1],items[1])
        dummy=SimpleNamespace(case={"contract":{"rule":{"items":items}}})
        body="# harmless placeholder\n"
        program=agent.OpenJob.linked_program(dummy,body)
        self.assertIn("items=json.loads("+repr(json.dumps(values,ensure_ascii=True))+")",program)
        self.assertNotIn(label,program)
        self.assertEqual(program.count(body),1)
        self.assertTrue(program.endswith("model.write('/work/candidate.ifc')\n"))
        self.assertEqual(json.dumps(items),snap)

    def test_ambiguous_or_unsigned_rotation_does_not_guess(self):
        self.assertEqual(spec.directed_angle("시계 방향으로 17.5도"), -17.5)
        self.assertEqual(spec.directed_angle("반시계 방향 22도"), 22)
        for text in ("시계 방향", "회전 30도", "시계 방향 40도 반시계 방향 70도"):
            self.assertIsNone(spec.directed_angle(text))

    def test_spatial_feedback_is_one_axis_at_a_time(self):
        scene = dict(ground=dict(min=[-10,-12,-1],max=[8,7,0]),
                     body=dict(min=[1,2,0],max=[3,6,8]),other_storey=dict(min=[-10,-12,9],max=[8,7,10]))
        item=dict(min=[1,1,0],size=[2,2,1])
        self.assertEqual(spec.available_intervals(item,scene),dict(X=[[-10,-1],[3,6]],Y=[[-12,0]]))
        self.assertEqual(spec.available_intervals(item,{}),{})
        proposal=dict(target_0=[item])
        t=dict(op="add",count=1,reference="",footprint="independent")
        self.assertEqual(spec.placement_options(proposal,scene,dict(targets=[t])),
                         {"X0":[-5.5,1,0],"X1":[4.5,1,0],"Y0":[1,-6.,0]})
        for constrained in [dict(t,count=2),dict(t,reference="E0"),dict(t,footprint="whole")]:
            self.assertFalse(spec.placement_options(proposal,scene,dict(targets=[constrained])))
        self.assertEqual(item["min"],[1,1,0])
        feedback=spec.collision_feedback(dict(target_0=[item],target_1=[dict(delta=[2,0,0])]),scene)
        self.assertEqual(feedback,[dict(target="target_0",index=0,obstacles=["body"],old_min=[1,1,0],
                                        intervals=dict(X=[[-10,-1],[3,6]],Y=[[-12,0]]))])

    def test_role_comparison_independent_of_class_and_name(self):
        intent = dict(targets=[dict(op="edit",count=1),dict(op="add",count=2)])
        brief = dict(target_1=dict(function="세로 방향 지지", relation="taller"))
        spec.check_proportions(intent,"선택한 물체와 새 구조물",brief,[None,[2,1,6],[1,1,4]])
        for wrong in ([2,2,2],[2,3,1],[4,2,3]):
            with self.assertRaises(spec.Unverified):
                spec.check_proportions(intent,"선택한 물체와 새 구조물",brief,[None,[1,1,4],wrong])
        with self.assertRaises(spec.Unverified):
            spec.check_proportions(intent,"물체",{},[None,[2,1,4],[1,1,4]])
        self.assertIsNone(spec.form_schema(intent,"가로 2m를 명시한 물체"))
