"""Numerical fixtures for the independent rubric, no IFC parsing or model runs."""
import copy
import unittest
from unittest.mock import patch
from . import transfer as m


def item(name):
    return dict(name=name,kind="IfcFurniture",closed=True,volume=.1,local="same",world="old",
                min=[0,0,0],max=[1,1,.1],storey=["floor"],matrix=[[0,-1,0,0],[1,0,0,0],[0,0,1,0],[0,0,0,1]])


def pair():
    base=dict(schema="IFC4",scale=.001,items={m.A:item("a"),m.B:item("b")},roots={},scope="same",prior_links=[],warnings=[])
    return base,copy.deepcopy(base)


class TransferTests(unittest.TestCase):
    def test_local_axis(self):
        old,new=pair()
        row=new["items"][m.A]
        row.update(min=[.35,0,0],max=[1.35,1,.1],world="changed")
        self.assertFalse(m.score(1,old,new)["required"]["local_shift"])
        row.update(min=[0,.35,0],max=[1,1.35,.1])
        self.assertEqual(m.score(1,old,new)["outcome"],"met")
        row["local"]="changed"
        self.assertEqual(m.score(1,old,new)["outcome"],"failed")

    def test_swap_protection(self):
        old,new=pair()
        self.assertEqual(m.score(3,old,new)["outcome"],"failed")
        new["items"][m.A]["name"]="b"
        new["items"][m.B]["name"]="a"
        self.assertEqual(m.score(3,old,new)["outcome"],"met")
        new["scope"]="uncertain"
        self.assertEqual(m.score(3,old,new)["outcome"],"unverified")
        new["items"][m.A]["world"]="shifted"
        self.assertEqual(m.score(3,old,new)["outcome"],"failed")

    def test_contacts_and_volume(self):
        old,new=pair()
        row=dict(element=True,storey=["floor"],min=[.3,.4,.1],max=[.7,.6,.2],foot_m2=.08,
                 contact_m2={m.A:.08},closed=True,box_faces=True,volume=.008)
        new["items"]["n"]=row
        self.assertEqual(m.score(2,old,new)["outcome"],"met")
        row["contact_m2"]={m.B:.08}
        self.assertFalse(m.score(2,old,new)["required"]["1_support"])
        row.update(contact_m2={m.A:.08},volume=.007)
        self.assertFalse(m.score(2,old,new)["required"]["1_solid"])

    def test_redundant_candidate(self):
        old,new=pair()
        self.assertFalse(m.score(4,old,new)["required"]["object_count"])
        self.assertEqual(m.score(5,old,new)["outcome"],"failed")

    @patch.object(m,"read",return_value={"sha256":"test"})
    @patch.object(m,"write")
    def test_ask_never_counts_as_geometry(self,write,read):
        log=dict(input_sha256="test",attempts=[],calls=[dict(stage="submit",duration_ms=12)],duration_ms=17,
                 job_id="test",status="needs_info")
        choice=dict(status="ask",selected=None,normal=False)
        row=m.evaluate_case(5,log,choice)
        self.assertEqual(row["clarification"],"manual_content_check")
        self.assertFalse(row["normal_met"])
        log["investigations"]=[{}]
        self.assertEqual(m.evaluate_case(5,log,choice)["clarification"],"failed")

    def test_guest_scope_contains_no_rubric(self):
        for i in range(1,6):
            source=m.probe_source([m.A,m.B],m.edits(i))
            self.assertNotIn(m.SPECS[i-1][0],source)
            self.assertNotIn("targets=",source)
            self.assertNotIn("local_shift",source)
