"""Full resume chain on disposable, synthetic windows. No existing run is accepted."""
import bootstrap

from contextlib import ExitStack, nullcontext
import datetime as dt
import sys
from types import SimpleNamespace
from unittest import TestCase, main
from unittest.mock import patch

import assess10
import collection
import dispatch10
import evidence
import guard10
import release10
import resume
import session10 as session
import stage10 as stage
import test_evidence
from test_pipeline import Pause, SyntheticService


class RecordedService(SyntheticService):
    """Log simulated posts, including non-generating reloads, within the fixture."""

    def close(self):
        self.open = False
        guard10._save(self.folder / "released.json",
                      dict(returned=True, pending=self.pending, monitor_ok=self.failure is None,
                           samples=len(self.rows), pilot_sha256=self.pilot_sha256))
        with (self.folder / "serve.log").open("xb") as log:
            log.write(b'synthetic POST "/api/chat"\n' * (self.posts + self.fixture.extra_posts))


class RecoveryWindows(TestCase):
    def setUp(self):
        # The synthetic evidence fixture also blocks sockets, processes, devices
        # and the real guard. Redirect *both* production lanes before dispatch.
        records = test_evidence.InitialEvidence()
        self.addCleanup(records.doCleanups)
        records.setUp()
        self.run_dir, self.root = records.run_dir, records.phase
        lab = self.run_dir.parent
        self.assertEqual(lab.parent, stage.LAB)
        self.assertTrue(lab.name.startswith("synthetic-evidence-"))
        self.assertEqual(self.run_dir.name, "s10-00000000-p00")
        self.assertEqual(self.run_dir.resolve(strict=True), self.run_dir)
        stack = ExitStack()
        self.addCleanup(stack.close)
        for module in (session, stage, guard10):
            stack.enter_context(patch.object(module, "LAB", lab))
        stack.enter_context(patch.object(dispatch10, "ROOT", lab))
        self.host = evidence.HOST / "session_host.py"
        stack.enter_context(patch.object(bootstrap, "HOST", evidence.HOST))
        host = SimpleNamespace(__file__=str(self.host), activate=self._activate)
        stack.enter_context(patch.dict(sys.modules, session_host=host,
                                       local=SimpleNamespace(gpu_lock=nullcontext)))
        stack.enter_context(patch.object(collection, "RecoveryLive",
                                         lambda *a, **kw: RecordedService(self, *a, **kw)))
        stack.enter_context(patch.object(release10, "_sample", self._sample))
        # The frozen scorer keys its synthetic-evidence check on bridge identity.
        # Bind that identity only while the live deadline wrapper delegates to
        # the original simulated function. No synthetic marker is removed.
        score = assess10.score

        def offline_score(saved, folder, gated, progress, checkpoint):
            with patch.object(assess10, "simulated", gated):
                return score(saved, folder, gated, progress, checkpoint)

        stack.enter_context(patch("cad10.run", assess10.simulated))
        stack.enter_context(patch.object(assess10, "score", offline_score))
        stack.enter_context(patch.object(assess10, "calibration", side_effect=AssertionError("recalibration")))
        stack.enter_context(patch.object(collection, "progress", self._progress))
        stack.enter_context(patch.object(session, "progress", self._progress))
        stack.enter_context(patch.object(session, "environment", side_effect=AssertionError("host probe")))
        stack.enter_context(patch("builtins.print"))
        self.sent, self.starts, self.reloads = [], [], 0
        self.pause = self.lost = self.fail_after = None
        self.change_at_start = False
        self.extra_posts, self.fail_before = 0, False
        self.slots = {s["key"]: s for s in stage.design10.schedule()}
        self.basis = resume.prepare(self.run_dir)

    def _activate(self, pin, name, provisional):
        self.assertEqual((pin, name, provisional),
                         (stage.sha(self.host.read_bytes()), self.run_dir.name, stage.sha(b"{}")))
        def environment():
            if self.change_at_start:
                guard10._save(self.root / "gate.json", {})
            return dict(inventory=dict(sha256=pin))

        session.environment = environment
        release10._processes = None
        return session

    def _sample(self, guard):
        # Retain the original return calculation, including the historical failure.
        return dict(uid="assigned", devices={k: dict(mib=5, util=0, compute={}, graphics=[])
                                              for k in ("assigned", "other")},
                    listener=None, cad_free=[True, True], processes=dict(service=[], cad=[]))

    def _progress(self, phase, done, total):
        if self.pause == (phase, done):
            raise Pause

    def _flags(self, status):
        deadline = dt.datetime.now(session.ZONE) + dt.timedelta(minutes=5)
        return SimpleNamespace(authorized_exclusive_until=deadline, exclusive_authorized=True,
                               basis_sha256=self.basis, state_sha256=status["state"])

    def _resume(self, flags):
        symbols = session.collect, session.environment, release10._processes
        try:
            with stage.exclusive(self.run_dir):
                return resume.resume(self.run_dir, flags)
        finally:
            self.assertEqual(symbols, (session.collect, session.environment, release10._processes))

    def test_same_run_from_pilot_to_saved_replay(self):
        status = resume.inspect(self.run_dir)
        pilot, plan = stage.plans()
        for n, (self.pause, sent, natural) in enumerate(
                [(("pilot", 1), 1, 72), (("natural", 12), 13, 60), (("replay-cad", 0), 97, 0)], 1):
            flags = self._flags(status)
            with self.assertRaises(Pause):
                self._resume(flags)
            status = resume.inspect(self.run_dir)
            self.assertEqual(status["attempts"], n)
            self.assertEqual(status["remaining"], dict(pilot=0, natural=natural,
                                                       diagnostic=24 if natural else 0))
            with self.assertRaisesRegex(ValueError, "spent"):
                self._resume(flags)
            self.assertEqual(self.sent, (pilot + plan)[:sent])
        primary = self.root / "primary.json"
        before = primary.stat().st_ctime_ns
        self.assertFalse((self.root / "replay.json").exists())
        self.pause = None
        final = self._resume(self._flags(status))
        self.assertTrue(final["completed"])
        self.assertEqual(final["attempts"], 4)
        self.assertEqual(final["remaining"], dict(pilot=0, natural=0, diagnostic=0))
        self.assertEqual(primary.stat().st_ctime_ns, before)
        self.assertEqual(session.read(self.root / "reproduction.json"),
                         dict(equal=96, different=[], same_summary=True, same_scores=True))
        with self.assertRaisesRegex(ValueError, "completed"):
            self._resume(self._flags(final))
        self.assertEqual((len(self.starts), self.reloads, self.sent), (3, 2, pilot + plan))
        for path in (self.root / "windows").glob("*/end.json"):
            result = session.read(path)
            self.assertIs(result["returned"], True)
            self.assertEqual(result["monitor_status"], "failed")
        self.assertEqual(resume.inspect(self.run_dir), final)

    def test_change_between_admission_and_collection_blocks_first_send(self):
        self.change_at_start = True
        with self.assertRaisesRegex(ValueError, "changed during window startup"):
            self._resume(self._flags(resume.inspect(self.run_dir)))
        self.assertEqual((self.starts, self.sent), ([], []))

    def test_no_second_admission_if_pilot_never_confirmed(self):
        self.pause = ("pilot", 0)
        with self.assertRaises(Pause):
            self._resume(self._flags(resume.inspect(self.run_dir)))
        with self.assertRaisesRegex(ValueError, "without confirmed pilot"):
            resume.inspect(self.run_dir)
        self.assertEqual(self.sent, [])

    def test_extra_post_blocks_even_with_valid_snapshot(self):
        self.pause, self.extra_posts = ("pilot", 1), 1
        with self.assertRaises(Pause):
            self._resume(self._flags(resume.inspect(self.run_dir)))
        with self.assertRaisesRegex(ValueError, "unaccounted transmission"):
            resume.inspect(self.run_dir)
        self.assertEqual(len(self.sent), 1)


if __name__ == "__main__":
    main()
