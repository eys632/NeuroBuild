import json
import unittest

from forms10 import (A_SYSTEM, Problem, RULE, SUFFIX, compare_probe, contract09, diagnostic,
                     encode, mocks, natural, probe, sha)

Q = dict(request="[공개 요청 본문]", inputs={"p": 1, "q": 2}, outputs=["v"])
REL = dict(axis="Y", align="center", base="p", offset=-4, size="q")


class Messages(unittest.TestCase):
    def test_mock_matrix_and_secrecy(self):
        obj = mocks()
        self.assertEqual((obj["permitted_calls"], len(obj["templates"]), len(obj["slots"])), (0, 12, 96))
        self.assertEqual(obj, mocks())
        for row in obj["slots"]:
            packet = obj["templates"][row["template"]]
            self.assertEqual(sha(encode(packet)), row["mock_sha"])
            self.assertEqual(packet["options"], dict(temperature=.2, top_p=.9, seed=row["seed"],
                                                    num_ctx=16384, num_predict=2048))
            self.assertEqual(packet["model"], "qwen3.5:27b")
            self.assertFalse(packet["think"] or packet["stream"])
            messages = packet["messages"]
            self.assertEqual([m["role"] for m in messages], ["system", "user"])
            for secret in (row["key"], "family", "intent", "seed", "paired", "truth", "640", "H/2"):
                self.assertNotIn(secret, encode(messages).decode())
            self.assertEqual(RULE in messages[0]["content"], row["arm"] == "operator")
        self.assertEqual(len({r["mock_sha"] for r in obj["slots"]}), 12)

    def test_original_system_and_only_suffix(self):
        for seed in contract09.SEEDS:
            bare = natural("direct", seed, **Q)
            self.assertEqual(bare, contract09.packet("A", Q, seed))
            s = bare["messages"][0]["content"]
            self.assertEqual(sha(s.encode()), A_SYSTEM)
            bare["messages"][0]["content"] += SUFFIX
            self.assertEqual(bare, natural("operator", seed, **Q))
            self.assertEqual(sha((s+SUFFIX).encode()),
                             "d5367f8ccb4d89deb32907d31e04de5406c0c8530ce2165100fb67f992775b54")
            self.assertEqual(len(SUFFIX.encode()), 940)

    def test_identical_diagnostic_public_fields(self):
        direct, operator = [diagnostic(arm, 101, inputs=Q["inputs"], relation=REL)
                            for arm in ("direct", "operator")]
        self.assertEqual(direct["messages"][1], operator["messages"][1])
        self.assertEqual(direct["messages"][0]["content"].splitlines()[:-1],
                         operator["messages"][0]["content"].splitlines()[:-2])
        self.assertNotIn("place", direct["messages"][0]["content"])
        self.assertNotIn("start", direct["messages"][1]["content"])
        self.assertEqual(direct["options"], operator["options"])

    def test_initial_domain_of_diagnostic(self):
        for size in (0, -1, "q-q", "-p", "p/(2-q)", "q*1000000"):
            for arm in ("direct", "operator"):
                with self.subTest(size=size, arm=arm), self.assertRaises(Problem) as err:
                    diagnostic(arm, 101, inputs=Q["inputs"], relation=dict(REL, size=size))
                self.assertEqual(err.exception.stage, "range")

    def test_closed_inputs(self):
        with self.assertRaises(TypeError):
            natural("direct", 101, **Q, hidden=1)
        with self.assertRaisesRegex(ValueError, "context limit"):
            natural("direct", 101, **dict(Q, request="가"*5000))
        for data in (dict(REL, truth=2), dict(REL, base="unlisted"), dict(REL, axis="+Z")):
            with self.assertRaises(Problem):
                diagnostic("operator", 101, inputs=Q["inputs"], relation=data)
        for arm, seed in (("C", 101), ("operator", 404), ("direct", 101.0)):
            with self.assertRaises(Problem):
                natural(arm, seed, **Q)


class Diagnostic(unittest.TestCase):
    def test_hand_control_and_same_slot(self):
        # Hand tabulation for unit tests only. Delta in the opposite direction.
        for p, q, lo, hi in [(-8, 10, -17, -7), (-8, 4, -14, -10),
                              (5, 10, -4, 6), (-8, 10, -17, -7)]:
            truth = dict(REL, base=p, size=q, start=lo, end=hi)
            fixture = []
            for arm, expression in (("direct", "p-q/2-4"), ("operator", dict(REL, op="place"))):
                result = probe(json.dumps(dict(start=expression)), arm, "Y", dict(p=p, q=q))
                self.assertTrue(compare_probe(result, truth)["ok"])
                self.assertEqual(result["start"], lo)
                last = result["rows"][-1]
                last[1][1][1] = None
                fixture.append(last)
            self.assertEqual(fixture[0], fixture[1])

    def test_error_attribution_and_independent_control(self):
        truth = dict(REL, base=-8, size=10, start=-17, end=-7)
        p = dict(p=-8, q=10)
        def op(**overrides):
            expr = dict(REL, op="place", **overrides)
            return probe(json.dumps(dict(start=expr)), "operator", "Y", p)
        self.assertEqual(compare_probe(op(offset=4), truth)["diagnosis"], "relation")
        # Even an accidentally right number can fail to copy a specified relation.
        copied_wrong = compare_probe(op(align="min", offset=-9), truth)
        self.assertTrue(copied_wrong["coordinate"])
        self.assertEqual(copied_wrong["diagnosis"], "relation")
        bad = op()
        bad["start"] += 1
        self.assertEqual(compare_probe(bad, truth)["diagnosis"], "conversion")
        self.assertEqual(compare_probe(probe('{"start":"p"}', "direct", "Y", p),
                                       truth)["diagnosis"], "unresolved")
        with self.assertRaises(Problem):
            compare_probe(op(), dict(truth, end=2))

    def test_known_wrong_axis_is_transcription(self):
        for axis, kind in (("X", "relation"), ("Y-axis", "syntax")):
            with self.assertRaises(Problem) as err:
                probe(json.dumps(dict(start=dict(REL, op="place", axis=axis))), "operator", "Y",
                      dict(p=1, q=2))
            self.assertEqual(err.exception.stage, kind)

    def test_bad_format_is_not_a_coordinate_error(self):
        for data, arm in [('{"start":1,"start":2}', "direct"), ('{"start":1}', "operator"),
                          ('{"start":NaN}', "direct"), ('{"start":"p","extra":2}', "direct"),
                          ('{"start":"__import__(1)"}', "direct"), ('{"start":[]}', "direct"),
                          (json.dumps(dict(start=dict(REL, op="place"))), "direct")]:
            with self.subTest(data=data), self.assertRaises(Problem):
                probe(data, arm, "Y", dict(p=1, q=2))
