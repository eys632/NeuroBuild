"""Handmade triangles for the external Chrome development scorer. Never used in the application."""
import math
from unittest import TestCase

from scripts.agent import assess_general as check


def body(location, size, name="obj", shape="box"):
    w, d, h = size
    points = [(-w/2, -d/2), (w/2, -d/2), (w/2, d/2), (-w/2, d/2)]
    if shape == "round":
        points = [(math.cos(i*math.tau/48)*w/2, math.sin(i*math.tau/48)*d/2) for i in range(48)]
    n = len(points)
    ends = [(x, y, 0) for x, y in points]
    indices = []
    if shape == "pyramid":
        ends.append((0, 0, h))
        indices += [0, 2, 1, 2, 0, 3]
        for i in range(n):
            indices += [i, (i+1) % n, n]
    else:
        ends += [(x, y, h) for x, y in points] + [(0, 0, 0), (0, 0, h)]
        for i in range(n):
            j = (i + 1) % n
            indices += [2*n, j, i, 2*n+1, i+n, j+n, i, j, j+n, i, j+n, i+n]
    return check.Solid(dict(name=name, kind="element", x=location[0], y=location[1], z=location[2],
                            width=w, depth=d, height=h,
                            mesh={"vertices": [v for p in ends for v in p], "indices": indices}))


class ExternalScoring(TestCase):
    def test_role_and_shape_have_separate_evidence(self):
        old = {"host": body((0, 0, 2.8), (12, 8, 0.2))}
        data = {"new_objects": [{"guid": "item", "ifc_class": "IfcChimney"}]}
        def audit(item):
            return check.physical("K2", "host", old, dict(old, item=item), data, True)[0]
        self.assertFalse(audit(body((0, 0, 3), (12, 8, 0.15)))["localized"])
        small = body((0, 0, 3), (0.3, 0.3, 1))
        self.assertTrue(all(audit(small).values()))
        data["new_objects"][0]["ifc_class"] = "IfcRoof"
        self.assertFalse(audit(small)["classification"])

    def test_equal_box_extents_are_not_shape_evidence(self):
        prism = body((0,0,0), (1,1,1.5))
        pyramid = body((0,0,0), (1,1,1.5), shape="pyramid")
        self.assertFalse(prism.pyramid())
        self.assertTrue(pyramid.pyramid())
        self.assertAlmostEqual(pyramid.volume, 0.5)
        self.assertTrue(body((2,1,0), (0.6,0.6,0.8), shape="round").cylinder(0.3, 0.8))
        self.assertFalse(body((2,1,0), (0.6,0.6,0.8)).cylinder(0.3, 0.8))

    def test_spacing_is_measured_between_faces(self):
        data = dict(new_objects=[dict(guid=g, ifc_class="IfcFurniture", storey=check.LEVELS["M2"]) for g in "ab"])
        def audit(distance):
            new = {k: body((x,0,4), (1,0.5,0.7)) for k, x in zip("ab", [0, distance])}
            return check.physical("M2", None, {}, new, data, True)[0]
        self.assertTrue(all(audit(1.4).values()))
        self.assertFalse(audit(0.4)["aligned_gap"])

    def test_replay_and_unrelated_edit_are_not_accepted(self):
        old = {g: body((x,0,0), (1,1,1)) for g, x in zip("ab", (0, 3))}
        facts = {"changes": [{"guid": "a", "ifc_class": "IfcFurniture"}]}
        def audit(new):
            return check.physical("S2", "a", old, new, facts, True)
        self.assertFalse(audit(old)[0]["scope"])
        moved = dict(old, a=body((0.4,0,0), (1,1,1)))
        self.assertTrue(all(audit(moved)[0].values()))
        moved["b"] = body((3,0,0), (1,1,1), name="oops")
        facts, detail = audit(moved)
        self.assertFalse(facts["scope"])
        self.assertEqual(["b"], detail["unexpected_existing"])

    def test_missing_chain_and_draft_are_never_added_to_successes(self):
        records = [dict(id=k, passed=False, outcome="skip_dependency") for k in (*check.ORDERS, "N1", "N2", "M3")]
        records[-1].update(lockedDraft=True, bimMatched=True, outcome="draft")
        records[0].update(saved=True, falseSuccess=True, wrongSaved=True)
        summary = check.totals(records)
        self.assertEqual(summary["passed"], dict(numerator=0, denominator=9))
        self.assertEqual(summary["saved"]["numerator"], 1)
        self.assertFalse(summary["sequenceComplete"])
        self.assertTrue(summary["openGeometryDraft"])
        self.assertEqual(summary["wrongSaved"], ["K1"])
