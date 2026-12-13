"""Independent controls. No model calls. Recorded guest tests require a local archive."""
import unittest
import json
from . import archive, physics
from experiments.minimal13.evidence import normalize_query


class UnsafeQuery(unittest.TestCase):
    def test_arguments(self):
        for bad in (["not_an_id"], [";raise SystemExit"], [None], True):
            with self.assertRaises(ValueError):
                physics.measure(b"", b"", bad, [])
        for bad in ({"width":float("inf")}, {"extra":True}, {"start":["a",4]}, {"width":0}):
            q=dict(op="path",start=[-1,0],end=[0,2],width=.5,floor="floor")
            self.assertTrue(physics.base._query(q))
            self.assertFalse(physics.base._query(dict(q,**bad)))

    def test_no_masked_disconnect(self):
        row=dict(query=dict(op="path",expect="connected"),result=dict(
            endpoint_access=[False,True],connected=None,limitation="invalid endpoints"))
        evidence=normalize_query(row)
        self.assertEqual(evidence["scope"],"invalid_endpoints")
        self.assertIsNone(evidence["facts"]["route_connected"])
        base=dict(items={},roots={},voids=[],graph="g",warnings=[],scale=1.,schema="IFC4")
        changed=dict(base,queries=[row],observations={},roots={"new":"test"})
        decision=physics._compare(base,changed,[])
        self.assertEqual(decision["contradictions"],[])
        self.assertIn("invalid endpoints",decision["unknown"][0])

    def test_disconnected_valid_points_remain_separate(self):
        q=dict(query=dict(op="path",expect="connected"),result=dict(
            endpoint_access=[True,True],connected=False))
        evidence=normalize_query(q)
        self.assertEqual(evidence["scope"],"single_route_plan_approximation")
        self.assertIs(evidence["facts"]["route_connected"],False)


@unittest.skipUnless((archive.LAB/"measurement-summary.json").is_file(),"Needs local paired observations")
class ArchivedGeometry(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.meta=archive.read(archive.LAB/"measurement-summary.json")
        cls.sealed=archive.read(archive.LAB/"measurement-sources.json")
        cls.base=archive.digest((archive.OLD/"base.ifc").read_bytes())

    def row(self,view):
        key=archive.digest((archive.OLD/"views"/view/"candidate.ifc").read_bytes())
        path=archive.OUT/(key+".json")
        self.assertEqual(self.meta["files"][path.name],archive.digest(path.read_bytes()))
        return archive.read(path)

    def test_all_geometry_artifacts_are_bound(self):
        self.assertEqual(self.sealed["sources"],archive.sources())
        jobs=set()
        for item in self.sealed["inputs"]:
            path=archive.OUT/(item["candidate"]+".json")
            self.assertEqual(self.meta["files"][path.name],archive.digest(path.read_bytes()))
            d=archive.read(path)
            self.assertEqual(d["details"]["original"]["sha256"],self.base)
            self.assertEqual(d["details"]["candidate"]["sha256"],item["candidate"])
            self.assertEqual(d["details"]["candidate"]["queries"],[])
            self.assertFalse(jobs.intersection(d["job_ids"]))
            jobs.update(d["job_ids"])
            json.dumps(d,allow_nan=False)
        self.assertEqual(len(jobs),2*self.meta["count"])

    def test_blind_recess_and_full_cut_are_distinct(self):
        recess=self.row("E-3-101-2")["extra"]["cuts"][0]
        full=self.row("E-3-303-2")["extra"]["cuts"][0]
        self.assertGreater(recess["volume_delta_m3"],0)
        self.assertEqual(recess["through_m2"],0)
        self.assertFalse(recess["full_depth"])
        self.assertTrue(full["full_depth"])
        self.assertGreater(full["through_m2"],0)
        self.assertAlmostEqual(full["through_m2"]*full["depth_m"],full["volume_delta_m3"],places=5)
        tops=full["profile_tops_m"]
        self.assertGreater(max(tops),max(tops[0],tops[-1]))

    def test_degenerate_projection(self):
        entry=self.row("B-3-101-1")
        self.assertTrue(any("empty XY projection" in x for x in entry["extra"]["unknown"]))

    @unittest.skipUnless((archive.LAB/"measurement-tests/prototype/B-3-101-1.json").exists(),
                         "Needs independent raw-query reproduction")
    def test_invalid_path_and_distance_in_guest(self):
        prototype=archive.read(archive.LAB/"measurement-tests/prototype/B-3-101-1.json")
        self.assertEqual(prototype["candidate_sha256"],self.row("B-3-101-1")["candidate_sha256"])
        qs=prototype["details"]["candidate"]["queries"]
        self.assertIn("empty projection",qs[0]["unknown"])
        self.assertNotIn("result",qs[0])
        self.assertEqual(qs[3]["result"]["endpoint_access"],[False,False])
        self.assertIsNone(qs[3]["result"]["connected"])
        self.assertFalse(any("Measured path" in x for x in prototype["contradictions"]))
        json.dumps(prototype,allow_nan=False)

    def test_plan_connected_vs_apart(self):
        a=self.row("D-1-101-1")["extra"]["assembly"]
        b=self.row("E-1-101-1")["extra"]["assembly"]
        self.assertEqual(a["xy_regions"],1)
        self.assertEqual(a["xy_reflex"],1)
        self.assertGreater(a["joined_m"],0)
        self.assertEqual(len(a["slices"]),2)
        self.assertTrue(all(t["xy_corners"]==a["xy_corners"] for t in a["slices"]))
        self.assertEqual(b["xy_regions"],2)
        self.assertEqual(b["joined_m"],0)

    def test_air_gap_vs_surface_contact(self):
        def contact(view):
            row=self.row(view)["extra"]
            return row["objects"][row["assembly"]["ids"][0]]
        self.assertGreater(contact("E-2-303-1")["base_gap_m"],0)
        self.assertEqual(contact("E-2-303-1")["support_m2"],0)
        self.assertGreater(contact("D-2-303-2")["support_m2"],0)

    def test_placement_and_radial_profile(self):
        d=self.row("D-5-101-1")["extra"]
        self.assertEqual(d["assembly"]["xy_regions"],2)
        for k in d["assembly"]["ids"]:
            row=d["objects"][k]
            self.assertGreater(row["compactness"],.99)
            self.assertTrue(row["vertical_prism"])
            self.assertAlmostEqual(*row["radial_range_m"],places=5)
        moved=self.row("A-4-101-2")["extra"]
        self.assertTrue(moved["scoped_graph_unchanged"])
        self.assertTrue(next(iter(moved["objects"].values()))["rigid_translation"])


if __name__=="__main__":
    unittest.main(verbosity=2)
