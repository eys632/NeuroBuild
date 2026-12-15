"""Synthetic stage 2 accounting tests. No input files or external calls."""
import unittest

import compare09b as c


def fixture():
    paired, verdicts, requests, decisions, targets, rows, calls, bounds = ([] for _ in range(8))
    for cohort, n in (("new", 15), ("old", 6)):
        available = n
        for index in range(6):
            group = "pad" if cohort == "new" and not index else cohort+str(index)
            for seed in c.SEEDS:
                prefix = group+"-"+str(seed)+"-"
                meta = dict(group=group, cohort=cohort, seed=str(seed))
                pair = dict(meta)
                for arm in "ABCD":
                    pair[arm] = "False"
                paired.append(pair)
                for side in "ab":
                    sent = available <= 0
                    for arm in "ABCD":
                        pair[arm+side] = "False"
                        rk = "" if arm == "A" else prefix+("BR" if arm == "B" else "CR")+side
                        gk = prefix+(arm+side if arm == "A" else "D" if arm == "D" else arm+"G"+side)
                        stage = "definition" if arm == "B" and not sent else "initial"
                        verdicts.append(dict(meta, arm=arm, key=prefix+arm+side, case=group+side, side=side,
                            success="False", R=rk, G=gk, stage=stage, cad_seconds=0, diagnostic_seconds=0))
                    for role in ("A"+side, "BR"+side, "BG"+side, "CR"+side, "CG"+side, "D"):
                        if role == "D" and side == "b":
                            continue
                        skip = role == "BG"+side and not sent
                        key = prefix+role
                        slot = len(requests)+1
                        requests.append(dict(key=key, slot=str(slot), group=group, role=role,
                            state="skipped" if skip else "received", calls=int(not skip),
                            receipt_sha="receipt", seconds=1, prompt=2, output=3))
                        if role.startswith("BG"):
                            decisions.append(dict(key=key, decision="new" if skip else "retained", slot=slot))
                        if skip:
                            targets.append(dict(key=key, slot=slot, br_key=prefix+"BR"+side, br_receipt_sha="receipt"))
                            win = side == "a"
                            rows.append(dict(meta, key=prefix+"B"+side, case=group+side, arm="B", side=side,
                                g_key=key, r_key=prefix+"BR"+side, stage="pass" if win else "edit",
                                success=win, cad_seconds=4, diagnostic_seconds=1))
                            calls.append(dict(key=key, prompt=7, output=1, seconds=2, stage="ok"))
                            available -= 1
        for scope in (["all", "outside_pad"] if cohort == "new" else ["all"]):
            value = n - (6 if scope == "outside_pad" else 0)
            bounds.append(dict(cohort=cohort, scope=scope, new=value, A_side=0, A_both=0, A_any=0,
                A_every=0, B_side=0, B_both=0, B_any=0, B_every=0, upper_side=value, upper_both=value//2,
                upper_any=(value//2+2)//3, upper_every=value//6))
    return paired, verdicts, requests, decisions, dict(targets=targets, bg_limit=21, br_limit=0, retries=0), bounds, rows, calls


class Compare(unittest.TestCase):
    def test_only_eligible_replacements_and_five_arms(self):
        args = fixture()
        summary, tables = c.analyze(*args)
        new, outside, old = summary["scopes"]
        self.assertEqual(new["arms"]["B_prime"]["individual"], 8)
        self.assertEqual(new["arms"]["B_prime"]["paired"], 0)
        self.assertEqual(new["upper"]["paired"], 7)
        self.assertEqual(len(outside["recovered"]), 5)
        self.assertEqual(old["arms"]["B_prime"]["individual"], 3)
        self.assertEqual(len(tables["conditions"]), 15)
        self.assertEqual(len(tables["families"]), 60)
        self.assertEqual(len(tables["seeds"]), 45)
        self.assertTrue(all(not r[a] for a in "ABCD" for r in tables["sides"]))
        self.assertTrue(all(r["success"] == "False" for r in args[1]))

    def test_costs_count_shared_requests_once(self):
        money = c.analyze(*fixture())[0]["costs"]
        self.assertEqual(money["actual"]["calls"], 396)
        self.assertEqual(money["D"]["calls"], 36)
        self.assertEqual(money["D_standalone"]["calls"], 108)
        self.assertEqual(money["B_prime"]["calls"]-money["B"]["calls"], 21)
        self.assertEqual(money["added"]["input_tokens"], 147)
        self.assertEqual(money["actual"]["cad_seconds"], 84)

    def test_pair_and_overlap(self):
        args = fixture()
        args[6][1].update(success=True, stage="pass")
        result, _ = c.analyze(*args)
        new = result["scopes"][0]
        self.assertEqual(new["arms"]["B_prime"]["paired"], 1)
        self.assertEqual(new["comparison"][0]["right_only"], 9)
        self.assertEqual(len(new["recovered_pairs"]), 1)

    def test_untrusted_records(self):
        for mutate in (lambda a: a[7].reverse(), lambda a: a[6].pop(),
                       lambda a: a[7].append(a[7][0]), lambda a: a[1][0].update(success="True"),
                       lambda a: a[6][0].update(g_key="wrong"), lambda a: a[7][0].update(seconds=float("nan")),
                       lambda a: a[3][0].update(decision="retained"), lambda a: a[7][0].update(stage="truncated")):
            args = fixture()
            mutate(args)
            with self.assertRaises(ValueError):
                c.analyze(*args)

    def test_unknown_costs_explicit(self):
        bill = c.cost([dict(seconds=None, prompt=None, output=None)], [])
        self.assertEqual((bill["tokens_unknown"], bill["seconds_unknown"]), (1, 1))


if __name__ == "__main__":
    unittest.main()
