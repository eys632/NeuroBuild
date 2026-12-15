"""Offline geometry and evidence tests using rectangular partitions only."""
from copy import deepcopy
import math
import unittest

if __package__:
    from . import briefs10, measure10 as m, oracle10
else:
    import briefs10
    import measure10 as m
    import oracle10


class Evidence(unittest.TestCase):
    def test_every_valid_state_has_consistent_targets(self):
        count = 0
        for f in briefs10.BRIEFS:
            for side in "ab":
                for record in briefs10.states(f).values():
                    if record["role"] == "invalid":
                        continue
                    boxes = oracle10.occupancy(f, side, record["inputs"])
                    obs = m.synthetic(boxes)
                    self.assertTrue(all(item["synthetic"] for item in obs.values()))
                    self.assertEqual(m.judge(boxes, obs), [])
                    count += 1
        self.assertEqual(count, 156)

    def test_different_partition_unions_and_shared_seams(self):
        target = {"o": [[-8, 3, -1, 8, 9, 7]]}
        pieces = {"o": [[-8, 3, -1, 1, 9, 7], [0, 3, -1, 8, 4, 7], [0, 4, -1, 8, 9, 7]]}
        obs = m.synthetic(target, pieces)
        self.assertNotEqual(obs["o"]["sha256"], m.synthetic(target)["o"]["sha256"])
        self.assertEqual(m.judge(target, obs), [])
        self.assertEqual(obs["o"]["volume"], 768)
        self.assertEqual(obs["o"]["centroid"], [0, 6, 3])

    def test_layout_delta_despite_equal_material(self):
        target = {"o": [[-80, 0, 0, 10, 10, 1]]}
        actual = {"o": [[-79, 0, 0, 11, 10, 1]]}
        obs = m.synthetic(target, actual)
        self.assertEqual((obs["o"]["missing"], obs["o"]["extra"]), (10, 10))
        labels = {r["label"] for r in m.judge(target, obs)}
        self.assertIn("X 질량 중심", labels)
        self.assertIn("누락 체적", labels)
        self.assertNotIn("재료 체적", labels)

    def test_thin_blind_end_and_through_tolerance(self):
        target = {"o": [[0, 0, 0, 5, 100, 100], [5, 0, 0, 15, 45, 100],
                        [5, 55, 0, 15, 100, 100], [15, 0, 0, 20, 100, 100]]}
        def observed(skin):
            actual = {"o": target["o"] + [[5, 45, 100-skin, 15, 55, 100]]}
            return m.synthetic(target, actual)
        result = m.judge(target, observed(.02))
        self.assertTrue(any("관통부 잔류" in e["label"] and e["tolerance"] == .01 for e in result))
        self.assertFalse(any("체적" in e["label"] for e in result))
        self.assertFalse(any("관통부 잔류" in e["label"] for e in m.judge(target, observed(.01))))

    def test_disconnected_parts_and_wrong_output_contact(self):
        boxes = {"o": [[0, 0, 0, 10, 10, 10]]}
        pieces = {"o": [[0, 0, 0, 4, 10, 10], [6, 0, 0, 10, 10, 10]]}
        self.assertIn("입체 수", {e["label"] for e in m.judge(boxes, m.synthetic(boxes, pieces))})
        target = dict(boxes, j=[[11, 0, 0, 15, 10, 10]])
        actual = dict(boxes, j=[[9, 0, 0, 13, 10, 10]])
        obs = m.synthetic(target, actual)
        self.assertEqual(obs["j"]["overlap"]["o"], 100)
        self.assertTrue(any("중첩" in e["label"] for e in m.judge(target, obs)))

    def test_normal_orientation_and_angle(self):
        target = {"o": [[-1, -1, -1, 1, 1, 1]]}
        obs = m.synthetic(target)
        face = obs["o"]["faces"][0]
        for sample in face["normals"]:
            sample.update(sign=1, normal=[1, 0, 0])
        self.assertTrue(any("대응" in e["label"] for e in m.judge(target, obs)))
        theta = math.radians(.02)
        face["normals"][0].update(normal=[math.cos(theta), math.sin(theta), 0], angle=.02)
        face["angle"] = obs["o"]["angle"] = .02
        self.assertIn("직교축 이탈", {e["label"] for e in m.judge(target, obs)})

    def test_missing_or_impossible_measurement_is_not_a_design_failure(self):
        target = {"o": [[0, 0, 1, 20, 5, 40]]}
        good = m.synthetic(target)
        for change in (lambda o: o.pop("bbox"), lambda o: o.update(volume=math.nan),
                       lambda o: o.update(missing=10), lambda o: o["rays"].pop(),
                       lambda o: o["rays"][0].update(through=True),
                       lambda o: o["rays"][0].update(endpoint_error=1),
                       lambda o: o["faces"][0]["normals"].clear()):
            broken = deepcopy(good)
            change(broken["o"])
            with self.assertRaises(m.ToolError):
                m.judge(target, broken)

    def test_asymmetric_pair_or_mixed_provenance(self):
        target = {"o": [[0, 0, 0, 2, 2, 2]], "j": [[8, 0, 0, 9, 2, 2]]}
        for field in ("overlap", "separation"):
            obs = m.synthetic(target)
            obs["j"][field]["o"] += 1
            with self.assertRaises(m.ToolError):
                m.judge(target, obs)
        obs = m.synthetic(target)
        obs["j"]["synthetic"] = False
        with self.assertRaises(m.ToolError):
            m.judge(target, obs)


if __name__ == "__main__":
    unittest.main()
