"""Synthetic in-memory accounting tests only. No collector or CAD process."""
import unittest

from oracle09 import boundaries
from plan09 import documents, plan
from summary09 import summary, usage


def assignments(passed=()):
    rows = []
    for b in plan():
        # Exercise the planner's real key and sharing scheme without any model text.
        records = {role: {"stage": "skipped"} for role in b["roles"]}
        for item in documents(b, records):
            del item["submitted"]
            success = item["key"] in passed
            counts = {}
            if success:
                edges = list(boundaries(item["case"]))
                invalid = sum(len(bad) for *_, bad in edges)
                counts = dict(invalid_reached=invalid, invalid_rejected=invalid, near_reached=len(edges))
            rows.append(dict(**item, success=success, stage="pass" if success else "unreached",
                             counts=counts, cad_seconds=.5 if success else 0., diagnostic_seconds=0.,
                             group=b["group"], cohort=b["cohort"], seed=b["seed"]))
    return rows


def ledger():
    return {key: dict(key=key, stage="ok", calls=1, seconds=.5, prompt=2, output=3)
            for b in plan() for role in b["roles"] for key in [b["key"] + "-" + role]}


class TestResults(unittest.TestCase):
    def test_contrasts_and_all_seeds(self):
        passes = {"slot-101-Aa", "slot-101-Ab", "slot-101-Da", "slot-101-Db",
                  "tiers-101-Aa", "tiers-101-Ab", "tiers-101-Ba", "tiers-101-Bb",
                  "slot-202-Ca", "slot-303-Ba", "slot-303-Ab"}
        passes.update(f"wings-{seed}-B{side}" for seed in (101, 202, 303) for side in "ab")
        data = summary(reversed(assignments(passes)))
        self.assertEqual(data["primary"], dict(cohort="new", paired_A=2, paired_B=4, B_minus_A=2,
                                                denominator=18))
        new = data["new"]
        b = new["arms"]["B"]
        self.assertEqual((b["individual"], b["paired"], b["types"], b["all_seeds"]), (9, 4, 2, 1))
        self.assertEqual(b["cad_seconds"], 4.5)
        ab = new["changes"]["A_to_B"]["paired"]
        self.assertEqual([ab[x] for x in ("retained", "recovered", "lost", "both_failed")], [1, 3, 1, 13])
        self.assertEqual(ab["lost_keys"], ["slot-101"])
        self.assertEqual(new["against_D"]["A"]["paired"]["retention"], 1.)
        self.assertEqual(new["against_D"]["B"]["paired"]["retention"], 0.)
        self.assertEqual(new["against_D"]["B"]["paired"]["d_failed_arm_passed"], 4)
        self.assertIsNone(data["old"]["against_D"]["A"]["paired"]["retention"])
        self.assertIn("slot-202-a", new["examples"]["assisted_only"])

    def test_unreached_remain_in_denominator(self):
        rows = assignments()
        row = next(x for x in rows if x["key"] == "slot-101-Ba")
        row.update(stage="invalid", counts=dict(invalid_assigned=4, invalid_reached=3, invalid_unreached=1,
                                                 invalid_rejected=1, invalid_accepted=1, invalid_other=1,
                                                 near_assigned=2, near_reached=2, near_guard_rejection=1))
        data = summary(rows)
        checks = data["new"]["arms"]["B"]["checks"]
        self.assertEqual((checks["invalid_assigned"], checks["invalid_unreached"]), (48, 45))
        self.assertEqual((checks["near_assigned"], checks["near_unreached"], checks["near_guard_rejection"]),
                         (24, 22, 1))
        self.assertEqual(data["old"]["arms"]["B"]["checks"]["invalid_unreached"], 48)
        row["success"] = True
        with self.assertRaises(ValueError):
            summary(rows)

    def test_incomplete_duplicate_and_misaligned_rows(self):
        rows = assignments()
        for items in (rows[:-1], rows + [rows[0]], [rows[0]] + rows[:-1]):
            with self.assertRaises(ValueError):
                summary(items)
        d = next(x for x in rows if x["arm"] == "D")
        for field, bad in (("r_key", "different-response"), ("seed", 100),
                           ("success", 1), ("cad_seconds", float("nan"))):
            before = d[field]
            d[field] = bad
            with self.assertRaises(ValueError):
                summary(rows)
            d[field] = before

    def test_attempts_shared_and_unknown_cost(self):
        results = ledger()
        results["slot-101-BGa"].update(stage="skipped", calls=0, seconds=None, prompt=0, output=0)
        results["slot-101-BRa"].update(stage="uncertain", seconds=None, prompt=0, output=0)
        results["slot-202-Aa"].update(stage="transport", phase="connect", prompt=0, output=0)
        results["slot-303-D"].update(stage="truncated")
        stats = usage(results)
        total = stats["total"]
        self.assertEqual((total["planned"], total["calls"], total["unknown_seconds"]), (396, 395, 1))
        self.assertEqual((total["unknown_tokens"], total["connect_failed"]), (2, 1))
        self.assertEqual((total["prompt"], total["output"], total["seconds"]), (393*2, 393*3, 394*.5))
        self.assertEqual(stats["new"]["total"]["calls"], 197)
        self.assertEqual(stats["old"]["total"]["calls"], 198)
        self.assertEqual(sum(s["calls"] for s in stats["arms"].values()), 395)
        self.assertEqual(stats["shared_D"]["standalone"]["calls"], 108)
        self.assertEqual(stats["shared_D"]["C_relations"]["calls"], 72)
        self.assertEqual(stats["shared_D"]["additional_G"]["calls"], 36)
        self.assertEqual(stats["shared_D"]["G_uses"], 72)
        self.assertEqual(stats["arms"]["D"]["stages"]["truncated"], 1)
        self.assertEqual(len(stats["requests"]), 396)

    def test_invalid_ledger(self):
        data = ledger()
        key = "slot-101-Aa"
        for edit in (dict(key="slot-101-Ab"), dict(calls=2), dict(seconds=-1), dict(prompt=-1),
                     dict(stage="skipped", calls=0, prompt=0, output=0, seconds=None)):
            with self.assertRaises(ValueError):
                usage({**data, key: dict(data[key], **edit)})
        del data[key]
        with self.assertRaises(ValueError):
            usage(data)


if __name__ == "__main__":
    unittest.main()
