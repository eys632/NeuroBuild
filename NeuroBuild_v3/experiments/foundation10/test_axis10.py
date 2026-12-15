"""Hand comparisons and contract checks. No geometric kernel involved."""
import json
import unittest

from axis10 import AXES, Problem, compile_axis, inspect_edit, lang, shapes


def place(axis="X", align="max", base="@b", offset="@d", size="@s"):
    return dict(op="place", axis=axis, align=align, base=base, offset=offset, size=size)


def box(origin, name="v", width=12, depth=12, height=12):
    return dict(id=name, op="extrude", vector=[0, 0, height],
                profile=dict(op="rect", origin=origin, width=width, depth=depth))


def build(doc, p, outputs=("v",)):
    trace = {}
    rows = compile_axis(json.dumps(doc), p, outputs, trace)
    return rows, trace


P = dict(b=-17, d=4, s=12)


class Numeric(unittest.TestCase):
    def test_three_axes_hand_and_inverse(self):
        # Anchor, signed offset, starts for min, center, max (size 12).
        for anchor, gap, starts in [(-17, 4, (-13, -19, -25)), (9, -16, (-7, -13, -19)),
                                    (23, 5, (28, 22, 16)), (-5, 0, (-5, -11, -17))]:
            p = dict(b=anchor, d=gap, s=12)
            for align, expected in zip(("min", "center", "max"), starts, strict=True):
                doc = [box([place(k, align) for k in AXES])]
                out = inspect_edit(*build(doc, p), p)
                for item in out["placements"]:
                    lo = item["start"]
                    hi = lo+12
                    self.assertEqual(lo, expected)
                    point = {"min": lo, "center": (lo+hi)/2, "max": hi}[align]
                    self.assertEqual(point-anchor, gap)
                    self.assertTrue(item["spans"][0]["size_match"])

    def test_edit_chain_restoration_and_translation(self):
        doc = [box([place(base="p+q", offset="-d", size="s*2"), 0, 0], width="2*s")]
        p = dict(p=17, q=2, d=8, s=3)
        rows, tr = build(doc, p)
        first = lang.emit("F2", rows)
        def start(**edits):
            return inspect_edit(rows, tr, {**p, **edits})["placements"][0]["start"]
        self.assertEqual([start(), start(s=5), start(p=12), start(p=12, s=5),
                          start(s=5, p=12), start(q=19), start()], [5, 1, 0, -4, -4, 22, 5])
        self.assertEqual(lang.emit("F2", rows), first)
        self.assertEqual(tr["placements"][0]["refs"], ["d", "p", "q", "s"])
        rows, tr = build([box([place(k, align, base=f"@p{i}") for i, (k, align) in
                                enumerate(zip(AXES, ("min", "center", "max")))])],
                         dict(d=4, s=12, p0=-2, p1=7, p2=-20))
        for delta, want in [(0, [2, 5, -28]), (-30, [-28, -25, -58]), (0, [2, 5, -28])]:
            data = dict(d=4, s=12, p0=-2+delta, p1=7+delta, p2=-20+delta)
            self.assertEqual([r["start"] for r in inspect_edit(rows, tr, data)["placements"]], want)

    def test_same_initial_different_edit(self):
        p = dict(H=640, t=80)
        a = place("Z", "max", "H/2", 0, "@t")
        z = place("Z", "min", 240, 0, "@t")
        doc = [box([0, 0, a], height="@t"), box([0, 0, z], name="j", height="@t")]
        rows, tr = build(doc, p, ("v", "j"))
        for t, want in [(80, [(240, 320)]*2), (110, [(210, 320), (240, 350)]),
                        (80, [(240, 320)]*2)]:
            result = inspect_edit(rows, tr, dict(H=640, t=t))["placements"]
            self.assertEqual([(r["start"], r["start"]+t) for r in result], want)

    def test_manual_f2_and_wrong_relation_persists(self):
        doc = [box([place(), 0, 0])]
        rows, tr = build(doc, P)
        self.assertEqual(rows, [
            ["tmpG0", ["+", "@b", "@d"]], ["tmpG1", ["-", "@tmpG0", "@s"]],
            ["tmpG2", ["rect", ["@tmpG1", 0, 0], 12, 12]], ["v", ["extrude", "@tmpG2", [0, 0, 12]]]])
        self.assertEqual(lang.parse("F2", lang.emit("F2", rows)), rows)
        wrong = [box([place(align="min"), 0, 0])]
        lo = inspect_edit(*build(wrong, P), P)["placements"][0]["start"]
        self.assertEqual(lo, -13)
        self.assertNotEqual(lo+12, -13)
        self.assertEqual([r for r in tr["map"] if r["op"] in lang.GUARD], [])

    def test_min_validates_size_without_false_geometric_link(self):
        doc = [box([place(align="min", size="s-1"), 0, 0])]
        rows, trace = build(doc, P)
        self.assertEqual(trace["map"][0]["outputs"], [])
        self.assertEqual(trace["placements"][0]["refs"], ["b", "d", "s"])
        r = inspect_edit(rows, trace, P)["placements"][0]
        self.assertFalse(r["spans"][0]["size_match"])
        self.assertEqual((r["start"], r["size"]), (-13, 11))
        with self.assertRaises(Problem):
            inspect_edit(rows, trace, dict(P, s=1))

    def test_size_cost_is_diagnostic_only(self):
        tool = box([0, 0, place("Z")], height="-h")
        tool.pop("id")
        doc = [box([0, 0, 0], "block"), dict(id="v", op="cut", base="@block", tool=tool)]
        rows, tr = build(doc, {**P, "h": 12})
        self.assertEqual(tr["placements"][0]["path"], "$[1].tool.profile.origin[2]")
        self.assertEqual(tr["placements"][0]["tools"], ["v"])
        self.assertEqual(tr["placements"][0]["uses"], ["$[4].origin[2]"])
        self.assertEqual(tr["map"][4]["uses"], ["$[6].profile"])
        for h, expect in [(12, True), (15, False)]:
            a = inspect_edit(rows, tr, dict(P, h=h))["placements"][0]
            self.assertEqual(a["start"], -25)
            self.assertEqual(a["spans"], [dict(profile="tmpG3", extrude="tmpG5", vector=[0, 0, -h],
                outputs=["v"], tools=["v"], size_match=expect, direction="-", command_size=h)])

    def test_circle_reuse_and_unknown_oblique(self):
        doc = [dict(id="p", op="circle", center=[0, place("Y"), 0], normal=[0, 1, 0], radius=4),
               dict(id="v", op="extrude", profile="@p", vector=[0, 12, 0]),
               dict(id="j", op="extrude", profile="@p", vector=[0, 17, 1])]
        rows, tr = build(doc, P, ("v", "j"))
        self.assertEqual(tr["placements"][0]["outputs"], ["j", "v"])
        spans = inspect_edit(rows, tr, P)["placements"][0]["spans"]
        self.assertEqual([s["size_match"] for s in spans], [True, None])

    def test_reachability_guards_and_unused(self):
        doc = [dict(id="a", op="+", left=place(), right=0),
               dict(id="valid", op=">", left=place(), right=-30),
               dict(id="discard", op="sin", angle=place()),
               box(["@a", 0, 0])]
        rows, tr = build(doc, P)
        self.assertTrue(inspect_edit(rows, tr, P)["comparisons"]["valid"]["ok"])
        self.assertEqual([r["connection"] for r in tr["placements"]],
                         ["output", "comparison_only", "unused"])
        self.assertEqual(tr["placements"][0]["expanded"], ["tmpG0", "tmpG1"])
        self.assertEqual(tr["map"][2]["refs"], ["tmpG1"])

    def test_collision_and_prior_named_term(self):
        doc = [dict(op="cos", angle=60, id="tmpG0"), box([place(base="tmpG0+2"), 0, 0])]
        rows, tr = build(doc, P)
        self.assertEqual(rows[1][0], "tmpG1")
        self.assertAlmostEqual(inspect_edit(rows, tr, P)["placements"][0]["start"], -5.5)

    def test_plain_g2_and_manual_equivalence(self):
        for origin in (["b+d-s", 0, 0], ["b+d-(s/2)", 0, 0], ["b+d", 0, 0]):
            doc = [box(origin)]
            original = shapes.compile_g("G2", json.dumps(doc), dict(inputs=P, outputs=["v"]), {})
            rows, tr = build(doc, P)
            self.assertEqual(original, rows)
            self.assertFalse(tr["placements"])
            self.assertEqual(lang.inspect_values(rows, P), inspect_edit(rows, tr, P)["comparisons"])
        with self.assertRaises(Problem):
            shapes.compile_g("G2", json.dumps([box([place(), 0, 0])]), dict(inputs=P, outputs=["v"]), {})


class Invalid(unittest.TestCase):
    def test_schema(self):
        for item in [place("Y"), place("-X"), place("x"), place(align="left"),
                     dict(place(), op="solve"), dict(place(), delta=1), {"op": "place"},
                     place(size=0), place(size=-1), place(offset=place()), place(base=True),
                     place(base=None), place(size=[]), place(size="__import__('os')"),
                     place(align="min", size="@missing"), place(base="@tmpG0"),
                     place(offset="@u"), place(size=1_000_001), place(base="1e999"),
                     place(offset="b+"*15+"d"), place(offset="1"*201),
                     place(base="("*18+"b"+")"*18), place(size=float("nan"))]:
            with self.subTest(item=item), self.assertRaises(Problem):
                build([box([item, 0, 0])], P)
        for doc in ([dict(id="u", op="+", left=2, right=3), box([place(), 0, 0])],
                    [box([place(size="@late", align="min"), 0, 0]),
                     dict(id="late", op="+", left=2, right=3)],
                    [box([0, 0, 0], "k"), box([place(size="@k"), 0, 0])],
                    [box([0, 0, 0]), box([place(), 0, 0])]):
            with self.assertRaises(Problem):
                build(doc, P)
        raw = json.dumps([box([place(), 0, 0])])
        with self.assertRaises(Problem):
            compile_axis(raw.replace('"size":', '"size":1,"size":'), P, ["v"], {})

    def test_edit_domain(self):
        for alignment in ("min", "max", "center"):
            doc = [box([place(align=alignment, size="s-1"), 0, 0])]
            rows, tr = build(doc, P)
            for edited in (dict(P, s=1), dict(P, s=-1), dict(P, s=False), dict(P, s=1e7),
                           dict(P, s=float("inf")), dict(b=1, d=1), dict(P, d=50040)):
                with self.assertRaises(Problem):
                    inspect_edit(rows, tr, edited)
        for relation in ("b/d", "b*1000000"):
            with self.assertRaises(Problem):
                inspect_edit(*build([box([place(base=relation), 0, 0])], P), dict(P, d=0))

    def test_limits(self):
        filler = [dict(id=f"n{i}", op="+", left=0, right=0) for i in range(65)]
        end = [box([place(), 0, 0])]
        self.assertEqual(len(build(filler[:60]+end, P)[0]), 64)
        for n, reason in [(61, "expanded_commands"), (64, "source_commands")]:
            tr = {}
            with self.assertRaises(Problem):
                compile_axis(json.dumps(filler[:n]+end), P, ["v"], tr)
            self.assertEqual(tr["limit"], reason)
        text = json.dumps(end)
        compile_axis(text.ljust(24576), P, ["v"], {})
        with self.assertRaises(Problem):
            compile_axis(text.ljust(24575)+"　", P, ["v"], {})
        obj = box([place(), 0, 0])
        for _ in range(9):
            obj.pop("id")
            obj = dict(id="v", op="translate", shape=obj, vector=[0, 0, 1])
        with self.assertRaises(Problem):
            build([obj], P)
