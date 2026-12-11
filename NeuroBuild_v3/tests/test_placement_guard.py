from unittest import TestCase

from backend.placement_guard import overlaps


class PlacementTests(TestCase):
    def test_overlap_and_touch(self):
        obj = dict(id="first", x=1, y=1, z=0, width=2, depth=2, height=1)
        new = dict(obj, id="second")
        self.assertEqual(overlaps([obj,new],{"second"})[0]["occupied_max"],[2,2,1])
        for other in (dict(new,x=3),dict(new,y=3),dict(new,z=1)):
            self.assertFalse(overlaps([obj,other],{"second"}))

    def test_missing_or_duplicate_scene_ids(self):
        with self.assertRaises(ValueError):
            overlaps([],{"unknown"})
        with self.assertRaises(ValueError):
            overlaps([{"id":"a"},{"id":"a"}],{"a"})
