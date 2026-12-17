"""Synthetic Windows probe policy tests. No device, service, network or ledger."""
from pathlib import Path
import sys
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import policy as p
from storage import MODEL, PIN

NS = p.NS
Stop = p.dw.Stop
# Arbitrary synthetic process identifiers, not host observations.
SHELL, OBSERVER, SERVER, RUNNER, CHILD = range(1, 6)
DESKTOP = (100, 0, 1, "explorer.exe")
SENSOR = (110, 0, 1, "python.exe")
WORKER = (130, SERVER, 1, "llama-server.exe")


def sample(t=0, used=800):
    card = dict(used_mib=used, free_mib=24564-422-used, headroom=24564-used,
                temp=41, compute={SHELL: None}, graphics=[SHELL], util=5)
    return dict(start=t, nvml_start=t+1, nvml_end=t+2, end=t+3, period=.16,
                card=card, ram_free_mib=12000, commit_free_mib=16000,
                listener=None, engine_pids=[SHELL], identities={SHELL: DESKTOP},
                pending=[], engine={SHELL: {"3D": .1, "Copy": .01}})


def idle():
    return [sample(i*NS//6) for i in range(50)]


class LimitsTests(unittest.TestCase):
    def test_idle_distinguishes_w1_and_measured_policy(self):
        rows = idle()
        result = p.limits(rows)
        self.assertFalse(result["w1_memory"])
        self.assertEqual(result["entry_mib"], 18335 + 2751 + 64)
        self.assertEqual(result["return_mib"], 864)
        rows[-1] = sample(rows[-1]["start"], 900)
        result = p.limits(rows)
        self.assertEqual((result["low"], result["high"], result["initial"]), (800, 900, 900))
        self.assertEqual(result["swing"], 100)
        self.assertEqual(result["entry_mib"], 18335 + 2751 + 200)
        self.assertEqual(result["return_mib"], 1100)

    def test_short_fast_or_unstable_samples(self):
        rows = idle()
        with self.assertRaisesRegex(Stop, "short idle"):
            p.limits(rows[:-1])
        with self.assertRaisesRegex(Stop, "short idle"):
            p.limits([sample(i*NS//10) for i in range(50)])
        for key in ("used_mib", "free_mib"):
            rows = idle()
            rows[5]["card"][key] += 257
            with self.subTest(key=key), self.assertRaisesRegex(Stop, "unstable"):
                p.limits(rows)

    def test_actual_free_and_host_capacity(self):
        rows = idle()
        floor = p.limits(rows)["entry_mib"]
        for r in rows:
            r["card"]["free_mib"] = floor
        p.limits(rows)
        for r in rows:
            r["card"]["free_mib"] -= 1
        with self.assertRaisesRegex(Stop, "low memory"):
            p.limits(rows)
        for key in ("ram_free_mib", "commit_free_mib"):
            rows = idle()
            rows[8][key] = 8191
            with self.subTest(key=key), self.assertRaisesRegex(Stop, "low memory"):
                p.limits(rows)

    def test_stop_on_slow_misaligned_or_missing_telemetry(self):
        first = sample()
        p.check_row(None, first)
        p.check_row(first, sample(NS))
        for bad in (sample(NS+1), sample(1), dict(sample(NS), end=2*NS+1),
                    dict(sample(NS), nvml_end=NS), dict(sample(NS), period=0),
                    dict(sample(NS), period=1.01)):
            with self.subTest(start=bad["start"]), self.assertRaises(Stop):
                p.check_row(first, bad)

    def test_reserve_and_temperature_boundaries(self):
        row = sample()
        for target, key, good, bad in ((row["card"], "free_mib", 2048, 2047.99),
                                       (row, "ram_free_mib", 4096, 4095),
                                       (row, "commit_free_mib", 4096, 4095),
                                       (row["card"], "temp", 84, 85)):
            target[key] = good
            p.check_row(None, row)
            target[key] = bad
            with self.subTest(key=key), self.assertRaises(Stop):
                p.check_row(None, row)
            target[key] = good


class AttributionTests(unittest.TestCase):
    def test_desktop_roster_and_non_graphics_activity(self):
        known = {SHELL: DESKTOP}
        p.audit_external(sample(), known, {}, {})
        p.audit_external(dict(sample(), engine={}), known, {}, {})
        with self.assertRaisesRegex(Stop, "unknown or reused"):
            p.audit_external(sample(), {}, {}, {})
        for change in (dict(pending=[SHELL]), dict(engine_pids=[]),
                       dict(identities={SHELL: None}),
                       dict(identities={SHELL: (101, *DESKTOP[1:])}),
                       dict(card={**sample()["card"], "graphics": []}),
                       dict(engine={SHELL: {"3D": 1, "Cuda": .001}}),
                       dict(engine={SHELL: {"Compute_0": .001}})):
            with self.subTest(change=change), self.assertRaises(Stop):
                p.audit_external(dict(sample(), **change), known, {}, {})

    def test_review_needs_same_path_and_digest(self):
        entry = dict(entry=list(DESKTOP), path="explorer.exe", sha="synthetic")
        roster = {str(SHELL): entry}
        with (patch.object(p, "processes", return_value={SHELL: DESKTOP}),
              patch.object(p, "image", return_value=entry["path"]) as path,
              patch.object(p, "file_hash", return_value=entry["sha"]) as digest):
            self.assertEqual(p.reviewed(roster), {SHELL: DESKTOP})
            digest.return_value = "changed"
            with self.assertRaisesRegex(Stop, "image drift"):
                p.reviewed(roster)
            path.return_value = "other.exe"
            with self.assertRaisesRegex(Stop, "identity drift"):
                p.reviewed(roster)

    def test_pinned_owner_and_inactive_observer(self):
        row = sample()
        row["identities"].update({OBSERVER: SENSOR, RUNNER: WORKER})
        row["engine_pids"].extend([OBSERVER, RUNNER])
        row["card"]["compute"][RUNNER] = None
        row["engine"][RUNNER] = {"Cuda": 45}
        owner = dict(creation=WORKER[0], exe=WORKER[3])
        args = ({SHELL: DESKTOP}, {RUNNER: owner}, {OBSERVER: SENSOR})
        p.audit_external(row, *args)
        for bad in (dict(owner, creation=99), dict(owner, exe="conhost.exe")):
            with self.assertRaisesRegex(Stop, "stale GPU identity"):
                p.audit_external(row, args[0], {RUNNER: bad}, args[2])
        row["engine"][OBSERVER] = {"3D": .01}
        with self.assertRaisesRegex(Stop, "observer GPU activity"):
            p.audit_external(row, *args)
        del row["engine"][OBSERVER]
        row["card"]["compute"][OBSERVER] = None
        with self.assertRaisesRegex(Stop, "observer GPU activity"):
            p.audit_external(row, *args)

    def test_birth_or_parent_change_is_not_a_continuation(self):
        known = {}
        p.stable_birth(known, RUNNER, WORKER)
        p.stable_birth(known, RUNNER, WORKER)
        for changed in ((131, *WORKER[1:]), (130, SHELL, *WORKER[2:])):
            with self.assertRaises(Stop):
                p.stable_birth(known, RUNNER, changed)
        self.assertEqual(known[RUNNER], WORKER)

    def test_discovery_exit_requires_prior_membership_dead_handle_and_repeat(self):
        job = Mock(pid=SERVER, births={SERVER: (), RUNNER: (), CHILD: ()})
        job.dead.return_value = True
        previous = {SERVER, RUNNER, CHILD}
        self.assertTrue(p.race_allowed(CHILD, previous, job, RUNNER, set()))
        job.dead.assert_called_once_with(CHILD)
        for who, seen, repeat in ((SERVER, previous, set()), (RUNNER, previous, set()),
                                  (CHILD, previous, {CHILD}), (CHILD, set(), set()),
                                  (SHELL, {SHELL}, set())):
            self.assertFalse(p.race_allowed(who, seen, job, RUNNER, repeat))
        job.dead.return_value = False
        self.assertFalse(p.race_allowed(CHILD, previous, job, RUNNER, set()))


class EvidenceTests(unittest.TestCase):
    def test_opaque_wddm_bytes_still_require_independent_residency(self):
        row = sample(used=18000)
        row.update(ps=[dict(name=MODEL, digest=PIN, context_length=16384,
                            size_vram=17000*p.MIB, details=dict(quantization_level="Q4_K_M"))],
                   owners=[RUNNER], engine_pids=[SHELL, RUNNER])
        row["card"]["compute"][RUNNER] = None
        p.residency(row, RUNNER, 800)
        for changes in (dict(owners=[]), dict(pending=[RUNNER]),
                        dict(engine_pids=[SHELL]), dict(ps=[]),
                        dict(card=dict(row["card"], compute={RUNNER: 0})),
                        dict(card=dict(row["card"], used_mib=15800)),
                        dict(ps=[dict(row["ps"][0], context_length=8192)]),
                        dict(ps=[dict(row["ps"][0], size_vram=15000*p.MIB)])):
            with self.subTest(key=next(iter(changes))), self.assertRaises(Stop):
                p.residency(dict(row, **changes), RUNNER, 800)

    def test_witness_needs_correlated_wholly_inflight_activity(self):
        clock = dict(start=4*NS, sent=5*NS, headers=7*NS, end=8*NS)
        before, after = sample(), sample(13*NS)
        good = dict(sample(6*NS), runner=RUNNER, engine={RUNNER: {"3D": 4}})
        board_only = dict(sample(6*NS + NS//3), runner=RUNNER)
        self.assertEqual(p.witnesses([before, good, board_only, after], clock, RUNNER),
                         {"positive": 2, "attributed": 1})
        for bad in (board_only, dict(good, runner=CHILD), dict(good, period=1),
                    dict(good, end=clock["headers"]), dict(good, card={"util": 0})):
            with self.assertRaisesRegex(Stop, "no correlated"):
                p.witnesses([before, bad, after], clock, RUNNER)
        for rows in ([sample(2*NS), good, after], [before, good, sample(12*NS)]):
            with self.assertRaisesRegex(Stop, "incomplete observation"):
                p.witnesses(rows, clock, RUNNER)

    def test_return_requires_listener_process_and_memory_release(self):
        row = sample()
        service = {SERVER, RUNNER}
        self.assertTrue(p.returned(row, 800, service))
        self.assertFalse(p.returned(row, 799, service))
        self.assertFalse(p.returned(dict(row, listener=SHELL), 800, service))
        self.assertFalse(p.returned(dict(row, identities={RUNNER: None}), 800, service))


if __name__ == "__main__":
    unittest.main()
