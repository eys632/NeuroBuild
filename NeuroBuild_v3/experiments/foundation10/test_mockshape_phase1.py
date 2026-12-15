"""Hand-specified rectangular fixtures. No task or grading dependencies."""
from itertools import combinations, product
import unittest

from mockshape10 import cells


def cube(name, low, high):
    x, y, z = low
    a, b, c = high
    return [(name+"p", ("rect", [x, y, z], a-x, b-y)),
            (name, ("extrude", "@"+name+"p", [0, 0, c-z]))]


def volume(box):
    x, y, z, a, b, c = box
    return (a-x)*(b-y)*(c-z)


class SyntheticBoxes(unittest.TestCase):
    def verify(self, boxes, expected):
        for b in boxes:
            self.assertTrue(all(b[i] < b[i+3] for i in range(3)))
        for a, b in combinations(boxes, 2):
            self.assertTrue(any(a[i+3] <= b[i] or b[i+3] <= a[i] for i in range(3)))
        self.assertEqual(sum(map(volume, boxes)), expected)

    def test_arithmetic_negative_extrusion_and_translation(self):
        rows = [["g", ["<", 2, 1]], ["a", ["+", "@x", 1]], ["b", ["-", "@y", 4]],
                ["width", ["/", "@x", 2]], ["depth", ["*", 2, "@y"]],
                ["p", ["rect", ["@a", "@b", -1], "@width", "@depth"]],
                ["u1", ["extrude", "@p", [0, 0, -4]]],
                ["u2", ["translate", "@u1", [-7, "@x", 9]]]]
        self.assertEqual(cells(rows, {"x": 6, "y": 3}, ["u1", "u2"]),
                         {"u1": [[7, -1, -5, 10, 5, -1]], "u2": [[0, 5, 4, 3, 11, 8]]})

    def test_inner_hole_and_overrun(self):
        outer = cube("a", [0, 0, 0], [10, 12, 8])
        for z, end, removed in ((2, 5, 3), (-2, 11, 8), (6, 12, 2)):
            rows = outer + cube("b", [-3, 4, z], [3, 8, end]) + [("s", ("cut", "@a", "@b"))]
            self.verify(cells(rows, {}, ["s"])["s"], 960-3*4*removed)
        rows = outer + cube("b", [2, 4, 1], [7, 9, 7]) + [("s", ("cut", "@a", "@b"))]
        self.verify(cells(rows, {}, ["s"])["s"], 960-5*5*6)

    def test_shared_face_duplicate_and_covered(self):
        rows = cube("a", [0, 0, 0], [2, 4, 6]) + cube("b", [2, 0, 0], [5, 4, 6])
        rows += [("ab", ("union", "@a", "@b")), ("dup", ("union", "@ab", "@a")),
                 ("same", ("cut", "@a", "@b")), ("none", ("cut", "@a", "@ab"))]
        shapes = cells(rows, {}, ["dup", "same", "none"])
        self.verify(shapes["dup"], 5*4*6)
        self.assertEqual(shapes["same"], [[0, 0, 0, 2, 4, 6]])
        self.assertEqual(shapes["none"], [])

    def test_nested_overlap_and_multiple_tools(self):
        rows = cube("a", [-2, -1, -2], [3, 4, 3]) + cube("b", [0, -3, 0], [4, 2, 4])
        rows += cube("c", [1, -4, 1], [2, 6, 3]) + cube("d", [-1, 1, -3], [0, 3, 0])
        rows += [("base", ("union", "@a", "@b")), ("tools", ("union", "@c", "@d")),
                 ("shape", ("cut", "@base", "@tools"))]
        boxes = cells(rows, {}, ["shape"])["shape"]
        # Independent unit lattice membership over and beyond the occupied region.
        occupied = 0
        for x, y, z in product(range(-4, 6), repeat=3):
            base = (-2 <= x < 3 and -1 <= y < 4 and -2 <= z < 3) or (0 <= x < 4 and -3 <= y < 2 and 0 <= z < 4)
            tool = (x == 1 and 1 <= z < 3) or (x == -1 and 1 <= y < 3 and -3 <= z < 0)
            expected = base and not tool
            self.assertEqual(sum(a <= x < d and b <= y < e and c <= z < f for a,b,c,d,e,f in boxes), expected)
            occupied += expected
        self.verify(boxes, occupied)

    def test_unsupported_and_invalid_inputs_fail_closed(self):
        prefix = [("p", ("rect", [0, 0, 0], 1, 1))]
        for bad in [("extrude", "@p", [1, 0, 3]), ("extrude", "@p", [0, 0, 0]),
                    ("extrude", "@other", [0, 0, 2]), ("rect", [0, 0, 0], -1, 5),
                    ("rotate", "@p", [0, 0, 1]), ("+", 1, float("nan"))]:
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                cells(prefix+[("o", bad)], {}, ["o"])


if __name__ == "__main__":
    unittest.main()
