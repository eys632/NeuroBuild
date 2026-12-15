"""Synthetic slot and aggregation checks only. No prompts, tasks or measurements."""

from collections import Counter, defaultdict
import unittest

if __package__:
    from . import design10 as d
else:
    import design10 as d


class ScheduleTests(unittest.TestCase):
    def test_complete_content_free_product(self):
        slots = d.schedule()
        self.assertTrue(d.validate_schedule(slots))
        self.assertEqual([s["study"] for s in slots], ["natural"]*72 + ["diagnostic"]*24)
        self.assertEqual(len({s["key"] for s in slots}), 96)
        self.assertTrue(all(set(s) == {"study", "family", "seed", "intent", "arm", "key"}
                            for s in slots))
        for study, families, intents in (("natural", 6, "ab"), ("diagnostic", 4, ["single"])):
            subset = [s for s in slots if s["study"] == study]
            self.assertEqual({(s["family"], s["seed"], s["intent"], s["arm"]) for s in subset},
                             {(f, seed, intent, arm) for f in range(1, families+1)
                              for seed in (101, 202, 303) for intent in intents
                              for arm in ("direct", "operator")})

    def test_natural_order_per_seed_family_and_intent(self):
        starts = defaultdict(list)
        slots = d.schedule()[:72]
        for i in range(0, 72, 4):
            first, second, third, fourth = slots[i:i+4]
            block = slots[i:i+4]
            self.assertEqual(len({(r["family"], r["seed"]) for r in block}), 1)
            self.assertEqual([r["intent"] for r in block], [first["intent"]]*2 + [third["intent"]]*2)
            self.assertNotEqual(first["intent"], third["intent"])
            self.assertNotEqual(first["arm"], second["arm"])
            self.assertEqual((first["arm"], second["arm"]), (fourth["arm"], third["arm"]))
            starts["a_first"].append((first, first["intent"] == "a"))
            for r in (first, third):
                starts[r["intent"]].append((r, r["arm"] == "direct"))
        for values in starts.values():
            self.assertEqual(sum(flag for _, flag in values), 9)
            for seed in (101, 202, 303):
                self.assertEqual(sum(flag for r, flag in values if r["seed"] == seed), 3)
            for family in range(1, 7):
                self.assertIn(sum(flag for r, flag in values if r["family"] == family), (1, 2))
        self.assertEqual(Counter(s["arm"] for s in slots[::4]), {"direct": 8, "operator": 10})

    def test_diagnostic_order(self):
        slots = d.schedule()[72:]
        for x, y in zip(slots[::2], slots[1::2], strict=True):
            self.assertEqual((x["family"], x["seed"]), (y["family"], y["seed"]))
            self.assertNotEqual(x["arm"], y["arm"])
        first = slots[::2]
        for seed in (101, 202, 303):
            self.assertEqual(sum(r["arm"] == "operator" for r in first if r["seed"] == seed), 2)
        for family in range(1, 5):
            self.assertEqual({r["arm"] for r in first if r["family"] == family}, set(d.ARMS))

    def test_detect_drift_and_fresh_results(self):
        for change in (dict(family=True), dict(seed=101.0), dict(body=""), dict(key="duplicate")):
            rows = d.schedule()
            rows[0].update(change)
            with self.assertRaises(ValueError):
                d.validate_schedule(rows)
        rows = d.schedule()
        rows[0], rows[1] = rows[1], rows[0]
        with self.assertRaises(ValueError):
            d.validate_schedule(rows)
        self.assertTrue(d.validate_schedule(d.schedule()))


def blank():
    return [dict(s, stage="unreached") for s in d.schedule()]


class SummaryTests(unittest.TestCase):
    def test_fixed_denominators_and_study_separation(self):
        rows = blank()
        for r in rows[72:]:
            r.update(stage="pass")
        result = d.summarize(reversed(rows))
        n, diag = result["natural"], result["diagnostic"]
        for name, count in (("pairs", 18), ("individual", 36), ("families_any", 6), ("families_all", 6)):
            self.assertEqual(n[name]["n"], count)
            self.assertEqual(n[name]["neither"], count)
        self.assertEqual(n["arms"]["direct"]["initial_unreached"], 36)
        self.assertEqual(n["arms"]["operator"]["usage"]["latency_ms"]["total"], None)
        self.assertEqual(diag["individual"]["both"], 12)
        self.assertNotIn("pairs", diag)
        self.assertEqual(d.summarize_study("natural", rows[:72]), n)
        self.assertEqual(d.summarize_study("diagnostic", rows[72:]), diag)

    def test_same_seed_pair_not_individual_or_mixed_seed(self):
        rows = blank()
        for r in rows[:72]:
            f, seed, intent, arm = (r[k] for k in ("family", "seed", "intent", "arm"))
            if f == 1 and arm == "operator":
                r.update(stage="pass", selected=False, connected=False)
            elif f == 2 and seed == 101 and arm == "direct":
                r.update(stage="pass")
            elif f == 3 and seed == 202:
                r.update(stage="pass")
            elif f == 4 and (seed, intent) in ((101, "a"), (303, "b")):
                r.update(stage="pass")
        n = d.summarize(rows)["natural"]
        self.assertEqual(n["pairs"], dict(n=18, direct=2, operator=4, delta=2, recovered=3,
                                          lost=1, both=1, neither=13))
        self.assertEqual(n["by_family"]["4"]["pairs"]["neither"], 3)
        self.assertEqual(n["by_family"]["4"]["individual"]["both"], 2)
        self.assertEqual(n["families_any"]["both"], 1)
        self.assertEqual(n["families_any"]["recovered"], 1)
        self.assertEqual(n["families_all"]["operator"], 1)
        self.assertEqual(n["families_all"]["direct"], 0)
        self.assertEqual(n["leave_one_out"]["1"]["pairs"]["delta"], -1)
        for block in n["leave_one_out"].values():
            self.assertEqual([block[k]["n"] for k in ("individual", "pairs", "families_all")],
                             [30, 15, 5])

    def test_stage_usage_and_boundary_units(self):
        rows = blank()
        selected = [r for r in rows[:72] if r["arm"] == "operator"]
        for r, stage in zip(selected, ("uncertain", "no_response", "submission", "cad",
                                       "readback", "initial", "edit", "invalid", "pass")):
            r.update(stage=stage)
        selected[2].update(selected=True, connected=False)
        selected[6].update(adjacent=["rejected", "other", "unreached"])
        selected[7].update(selected=True, connected=True, invalid=["accepted", "accepted", "other"],
                           adjacent=["accepted"], tokens_in=5, tokens_out=1, latency_ms=3)
        selected[8].update(selected=False, invalid=["rejected"], tokens_out=7, latency_ms=5)
        n = d.summarize(rows)["natural"]
        a = n["arms"]["operator"]
        self.assertEqual([a[k] for k in ("first_saved", "initial_measured", "initial_passed",
                                         "edits_passed", "final")], [5, 4, 3, 2, 1])
        self.assertEqual(a["sent_confirmed"], 8)
        self.assertEqual(a["sent_uncertain"], 1)
        self.assertEqual(a["invalid"]["errors"], 2)
        self.assertEqual(a["invalid"]["affected_designs"], 1)
        self.assertEqual(a["invalid"]["rejected"], 1)
        self.assertEqual(a["adjacent"]["errors"], 1)
        self.assertEqual(a["adjacent"]["reached"], 3)
        self.assertEqual(a["operation"], dict(n=36, selection_known=3, selected=2,
                                              connection_known=2, connected=1))
        self.assertEqual(a["usage"]["tokens_out"], dict(known=2, total=8, median=4))
        self.assertEqual(a["usage"]["latency_ms"]["median"], 4)
        self.assertEqual(n["individual"]["operator"], 1)

    def test_diagnostic_failure_attribution(self):
        rows = blank()
        cases = [r for r in rows[72:] if r["arm"] == "operator"]
        cases[0].update(stage="submission", diagnosis="expression")
        cases[1].update(stage="edit", diagnosis="relation")
        cases[2].update(stage="initial", diagnosis="conversion")
        cases[3].update(stage="initial")
        diag = d.summarize(rows)["diagnostic"]
        self.assertEqual(diag["arms"]["operator"]["diagnoses"],
                         dict(expression=1, relation=1, conversion=1, unresolved=1))
        self.assertEqual(diag["initial"]["operator"], 1)

    def test_reject_invalid_or_missing_judgments(self):
        rows = blank()
        for invalid in (rows[:-1], rows + rows[:1], rows[:-1] + rows[:1]):
            with self.assertRaises(ValueError):
                d.summarize(invalid)
        for arm, change in (("direct", dict(stage="pass", selected=True)),
                            ("operator", dict(stage="pass", connected=True)),
                            ("operator", dict(stage="pass", invalid=["other"])),
                            ("operator", dict(stage="pass", adjacent=["rejected"])),
                            ("operator", dict(stage="unknown")),
                            ("operator", dict(stage="initial", latency_ms=float("nan"))),
                            ("operator", dict(stage="pass", diagnosis="relation")),
                            ("operator", dict(stage="submission", seed=404))):
            bad = blank()
            next(r for r in bad if r["arm"] == arm).update(change)
            with self.assertRaises(ValueError):
                d.summarize(bad)


if __name__ == "__main__":
    unittest.main()
