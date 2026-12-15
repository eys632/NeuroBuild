"""Exercise the recovery collector with an isolated mock ledger and simulated geometry."""
import bootstrap

from contextlib import ExitStack
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase, main
from unittest.mock import patch

import assess10
import collection
import dispatch10 as dispatch
import guard10 as guard
import session10 as session
import stage10 as stage
from stage10 import encode, sha
import test_guard_phase1 as clock


class Pause(Exception):
    """Orderly interruption immediately after a durable confirmation."""


class SyntheticService(guard.Live):
    """Keep the original guard, transport, receipt proof and non-generating reload."""

    def __init__(self, fixture, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fixture = fixture
        self.pilot_sha256 = None

    def __enter__(self):
        self._authorized()
        self.fixture.starts.append(self.folder)
        self.folder.mkdir(mode=0o700)
        guard._save(self.folder/"before.json", {"synthetic": True})
        if self.fixture.fail_before:
            self.failure = RuntimeError("new monitor failure")
            self.close()
            raise self.failure
        self.open, self.uid, self.rows = True, "synthetic", clock.clocks()
        self.pilot_sha256 = self._prior() if self.prior else None
        if self.prior:
            self._reload()
        return self

    def _health(self):
        if self.failure:
            raise self.failure

    def _wait(self, deadline_ns):
        self.fixture.assertLessEqual(deadline_ns, self.rows[-1]["start_ns"])

    def _check(self, loaded):
        sample = dict(loaded=loaded, runner=clock.RUNNER if loaded else None)
        return dict(posts=self.posts, sample=sample)

    def _http(self, endpoint, body):
        case = self.fixture
        case.assertEqual(endpoint, "chat")
        self.posts += 1
        self.window = dict(start=clock.START, sent=clock.SENT, headers=clock.HEADERS, end=clock.END)
        if self.pending is None:
            case.assertIsNotNone(self.prior)
            case.assertEqual(json.loads(body)["messages"], [])
            case.reloads += 1
            return encode(dict(model=guard.MODEL, done=True, done_reason="load"))
        key = self.pending
        case.sent.append((key, body))
        if key == case.lost:
            raise ConnectionError("synthetic uncertainty")
        if key == case.fail_after:
            self.failure = RuntimeError("new post-response failure")
        answer = dict(model=guard.MODEL, done=True, done_reason="stop")
        if key == "pilot":
            text = "synthetic"
            answer["eval_count"] = 1
        else:
            text = stage.synthetic_response(case.slots[key])
        return encode(dict(**answer, message=dict(role="assistant", content=text)))

    def close(self):
        self.open = False
        guard._save(self.folder/"released.json", dict(returned=True, pending=self.pending,
                    monitor_ok=self.failure is None, pilot_sha256=self.pilot_sha256))


class RecoveryPipeline(TestCase):
    def setUp(self):
        stack = ExitStack()
        self.addCleanup(stack.close)
        for target in ("socket.socket", "subprocess.Popen", "cad10.run", "guard10._devices",
                       "guard10._equipment", "guard10.Live.__enter__"):
            stack.enter_context(patch(target, side_effect=AssertionError("offline only")))
        scratch = stack.enter_context(TemporaryDirectory(dir=stage.private_folder(stage.LAB),
                                                       prefix="synthetic-recovery-"))
        lab = Path(scratch)
        run = lab/"s10-00000000-p00"
        self.root = stage.private_folder(run/"phase2")
        tmp = stage.private_folder(run/"phase1/tmp")
        self.paths = tmp/"journal", tmp/"anchor"
        self.seal = sha(b"synthetic recovery test only")
        self.origin = stage.private_folder(self.root/"service"/("0"*32))
        guard._save(self.origin/"before.json", {"synthetic": True})
        guard._save(self.origin/"released.json", dict(returned=True, pending=None,
                    monitor_ok=False, pilot_sha256=None))
        self.pilot, self.plan = stage.plans()
        self.slots = {s["key"]: s for s in stage.design10.schedule()}
        self.sent, self.starts, self.reloads = [], [], 0
        self.pause = self.fail_after = self.lost = None
        self.fail_before = False
        self.send = dispatch.run
        stack.enter_context(patch.object(dispatch, "ROOT", lab))
        stack.enter_context(patch.object(guard, "LAB", lab))
        stack.enter_context(patch.object(dispatch, "run", self._mock_run))
        stack.enter_context(patch.object(session, "lane", self._lane))
        stack.enter_context(patch.object(collection, "RecoveryLive",
                          lambda *a, **kw: SyntheticService(self, *a, **kw)))

    def _mock_run(self, journal, anchor, plan, seal, transport, progress, *, mock, pilot, guard):
        self.assertEqual((journal, anchor), (self.root/"journal", self.root/"anchor"))
        self.assertIs(mock, False)
        self.assertEqual(seal, self.seal)
        self.assertEqual(plan, self.pilot if pilot else self.plan)
        return self.send(*self.paths, plan, seal, transport, self._progress,
                         mock=True, pilot=pilot, guard=guard)

    def _progress(self, phase, done, total):
        if self.pause == (phase, done):
            raise Pause

    def _lane(self, root, plan, seal, pilot):
        self.assertEqual((root, seal), (self.root, self.seal))
        name = "pilot" if pilot else "main"
        if not any((p/"mock"/name).exists() for p in self.paths):
            return {}
        return dispatch.read(*self.paths, plan, seal, pilot=pilot, mock=True)

    def collect(self):
        return collection.collect(self.root, self.seal, lambda: True, origin=self.origin)

    def test_new_monitor_failure_is_not_a_second_exemption(self):
        self.fail_before = True
        with self.assertRaisesRegex(RuntimeError, "new monitor failure"):
            self.collect()
        self.fail_before = False
        with self.assertRaises((ValueError, RuntimeError)):
            self.collect()
        self.assertEqual((len(self.starts), self.sent), (1, []))
        self.assertFalse(any(p.exists() for p in self.paths))

    def _check_hold(self, pilot, count, state):
        for _ in range(2):
            with self.assertRaises(dispatch.Hold):
                self.collect()
        self.assertEqual((len(self.starts), self.sent), (1, (self.pilot+self.plan)[:count]))
        group = self.pilot if pilot else self.plan
        key = self.sent[-1][0]
        row = self._lane(self.root, group, self.seal, pilot)[key]
        self.assertTrue(row["hold"])
        self.assertEqual(row["state"], state)

    def test_pilot_response_without_monitor_confirmation(self):
        self.fail_after = "pilot"
        self._check_hold(True, 1, "received")

    def test_main_interruption_after_receipt(self):
        self.fail_after = self.plan[4][0]
        self._check_hold(False, 6, "received")

    def test_main_uncertainty_is_never_resent(self):
        self.lost = self.plan[4][0]
        self._check_hold(False, 6, "uncertain")

    def test_recovery_through_replay(self):
        with self.assertRaisesRegex(ValueError, "investigate device interruption"):
            session.collect(self.root, self.seal, lambda: True)
        for self.pause, n in ((("pilot", 1), 1), (("natural", 37), 38), (("diagnostic", 3), 76)):
            with self.assertRaises(Pause):
                self.collect()
            self.assertEqual(self.sent, (self.pilot+self.plan)[:n])
        self.pause = None
        rows = self.collect()
        self.assertEqual((len(rows), len(self.sent)), (96, 97))
        self.assertEqual(self.sent, self.pilot+self.plan)
        self.assertEqual(sum(k.startswith("diagnostic-") for k, _ in self.sent), 24)
        self.assertFalse(session.read(self.origin/"released.json")["monitor_ok"])
        self.assertTrue(all(row["state"] == "confirmed" for row in rows.values()))
        self.assertEqual(self.collect(), rows)
        reports = []
        for name in ("primary", "replay"):
            saved = self._lane(self.root, self.plan, self.seal, False)
            self.assertEqual(saved, rows)
            doc = assess10.score(saved, self.root/name, assess10.simulated, self._progress,
                                 stage.checkpoint)
            stage.preserve(self.root/(name+".json"), encode(doc))
            reports.append(session.saved_report(self.root, name))
        diff = stage.compare(*reports)
        self.assertEqual(diff, dict(different=[], equal=96, same_scores=True, same_summary=True))
        self.assertTrue(all(row["stage"] == "pass" for row in reports[0]["scores"]))
        self.assertEqual((len(self.starts), self.reloads, self.sent), (4, 3, self.pilot+self.plan))
        self.assertFalse(any((self.root/k).exists() for k in ("journal", "anchor")))
        if "NB_RECOVERY_FIXTURE" in os.environ:
            self._check_fixture(reports[0])

    def _check_fixture(self, report):
        """Read the sealed request files and synthetic baseline, never the live lanes."""
        run = Path(os.environ["NB_RECOVERY_FIXTURE"])
        stage.validate_run(run)
        requirements = run/"phase1/requirements"
        manifest = stage.source(requirements/"requirements.json")
        self.assertEqual(sha(manifest), stage.REQUIREMENTS)
        order = json.loads(manifest)["order"]
        for item, (key, raw) in zip(order, self.sent[1:], strict=True):
            self.assertEqual(item["key"], key)
            self.assertEqual(stage.source(requirements/item["file"]), raw)
        original = session.read(run/"phase1/synthetic.json")
        self.assertEqual(original["proof_sha256"], sha(encode(report["proofs"])))
        self.assertEqual(original["operation_checks"], report["operations"])


if __name__ == "__main__":
    main()
