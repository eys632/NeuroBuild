"""Offline in-memory checks. No research files or model answers are needed."""
import unittest
from copy import deepcopy

import pairs09b as audit


def synthetic():
    paired, verdicts, relations, requests, slots = [], [], {}, [], []
    for cohort in audit.COHORTS:
        for number in range(6):
            group = cohort + str(number)
            for seed in audit.SEEDS:
                prefix = f"{group}-{seed}-"
                block = dict(cohort=cohort, group=group, seed=seed)
                paired.append(block)
                for role in audit.ROLES:
                    key = prefix + role
                    skip = role == "BGb" and number in (0, 1)
                    slot = dict(key=key, state="skipped" if skip else "received", utc="t")
                    if not skip:
                        slot.update(request="a" * 64, receipt="b" * 64)
                    slots.append(slot)
                    requests.append(dict(slot=str(len(slots)), group=group, seed=seed, role=role,
                                         state=slot["state"], key=key, stage="skipped" if skip else "ok",
                                         request_sha=slot.get("request", ""), receipt_sha=slot.get("receipt", ""),
                                         calls="0" if skip else "1", status="" if skip else "200",
                                         phase="" if skip else "receive", sent_utc="" if skip else "t",
                                         finished_utc="" if skip else "u"))
                for arm in "ABCD":
                    for side in "ab":
                        key = prefix + arm + side
                        skip = arm == "B" and side == "b" and number in (0, 1)
                        success = not skip and number in ((0, 2, 3) if arm == "A" else (1, 2))
                        block[arm+side] = str(success)
                        meta = dict(arm=arm, group=group, cohort=cohort, case=group+side, side=side)
                        r = "" if arm == "A" else prefix + arm + "R" + side
                        g = key if arm == "A" else prefix + arm + "G" + side
                        verdicts.append(dict(meta, seed=seed, key=key, success=str(success), R=r, G=g,
                                             stage="pass" if success else "definition" if skip else "initial"))
                        if arm in "BC":
                            relations[key] = dict(meta, seed=int(seed), r_key=r, response_stage="ok",
                                g_stage="skipped" if skip else "ok", definition_ok=not skip)
                    block[arm] = str(all(block[arm+side] == "True" for side in "ab"))
    data = dict(manifest=dict(run=audit.RUN, schema=1, plan=[r["key"] for r in slots]), slots=slots)
    return paired, verdicts, relations, requests, dict(data=data, sha256=audit.seal(data))


class PairsTests(unittest.TestCase):
    def setUp(self):
        self.records = synthetic()

    def test_decomposition_counts_and_order(self):
        rows, report = audit.analyse(*self.records)
        self.assertEqual(len(rows), 72)
        self.assertEqual(sum(x["B_result"] == "no_submission" for x in rows), 12)
        self.assertEqual(sum(x["B_result"] == "failed_after_BG" for x in rows), 42)
        self.assertEqual(report["counts"]["received"], 384)
        for cohort in audit.COHORTS:
            part = report["cohorts"][cohort]
            self.assertEqual(part["all"], dict(n=36, A=18, B=9, A_only=12, B_only=3, both=6, neither=15))
            self.assertEqual(part["paired"], dict(n=18, A=9, B=3))
            self.assertEqual(part["sent"]["n"], 30)
            self.assertEqual(part["skipped"], dict(n=6, A=3, B=0, A_only=3, B_only=0, both=0, neither=3))
        for i in (0, 1, 3):
            self.records[i].reverse()
        self.assertEqual(audit.analyse(*self.records), (rows, report))

    def test_duplicate_and_missing(self):
        for i in (0, 1, 3):
            for insert in (True, False):
                items = deepcopy(self.records)
                if insert:
                    items[i].append(items[i][0])
                else:
                    items[i].pop()
                with self.subTest(i=i, insert=insert), self.assertRaises(ValueError):
                    audit.analyse(*items)
        self.records[2].popitem()
        with self.assertRaisesRegex(ValueError, "relations missing"):
            audit.analyse(*self.records)

    def test_metadata_drift_and_inconsistent_boolean(self):
        for i, key, value in ((0, "Aa", "False"), (0, "A", "False"), (0, "B", "false"),
                              (1, "case", "other"), (1, "side", "b"), (1, "success", "False"),
                              (1, "seed", "202"), (1, "stage", "guard"), (1, "G", "missing"),
                              (3, "receipt_sha", "0"*64), (3, "slot", "70"), (3, "calls", "2")):
            items = deepcopy(self.records)
            items[i][0][key] = value
            with self.subTest(i=i, key=key), self.assertRaises(ValueError):
                audit.analyse(*items)

    def test_checkpoint_and_skip_disagreement(self):
        for field in ("state", "key", "request"):
            items = deepcopy(self.records)
            checkpoint = items[-1]
            checkpoint["data"]["slots"][0][field] = "changed"
            with self.assertRaisesRegex(ValueError, "checkpoint digest"):
                audit.analyse(*items)
            checkpoint["sha256"] = audit.seal(checkpoint["data"])
            with self.assertRaises(ValueError):
                audit.analyse(*items)
        rejected = next(r for r in self.records[2].values() if not r["definition_ok"])
        rejected["definition_ok"] = True
        with self.assertRaisesRegex(ValueError, "definition/BG mismatch"):
            audit.analyse(*self.records)

    def test_ambiguous_columns_and_keys(self):
        with self.assertRaises(ValueError):
            audit.read_table(b"a,b,a\n1,2,3\n")
        with self.assertRaises(ValueError):
            audit.read_table(b"a,b\n1\n")
        with self.assertRaises(ValueError):
            audit.unique([("key", {}), ("key", {})])


if __name__ == "__main__":
    unittest.main()
