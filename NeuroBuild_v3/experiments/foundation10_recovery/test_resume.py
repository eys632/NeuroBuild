"""Offline authorization, write-once evidence, locks and receipt integrity."""
import bootstrap

import datetime as dt
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import patch

import dispatch10
import evidence
import resume
import stage10 as st
import test_evidence


class Admission(TestCase):
    def setUp(self):
        self.fixture = test_evidence.InitialEvidence()
        self.addCleanup(self.fixture.doCleanups)
        self.fixture.setUp()
        self.run_dir = self.fixture.run_dir
        self.folder = self.run_dir / resume.RECOVERY
        self.initial = resume.prepare(self.run_dir)
        self.status = resume.inspect(self.run_dir)
        self.now = dt.datetime(2000, 1, 1, tzinfo=resume.session.ZONE)
        self.args = SimpleNamespace(exclusive_authorized=True, basis_sha256=self.initial,
                                    state_sha256=self.status["state"],
                                    authorized_exclusive_until=self.now + dt.timedelta(minutes=60))

    def test_no_automatic_launch_or_duplicate_preparation(self):
        self.assertFalse(self.status["authorized"])
        self.assertEqual(self.status["attempts"], 0)
        self.assertEqual(self.status["remaining"], dict(pilot=1, natural=72, diagnostic=24))
        self.assertEqual(resume.inspect(self.run_dir), self.status)
        with self.assertRaisesRegex(ValueError, "already prepared"):
            resume.prepare(self.run_dir)
        self.assertEqual(evidence.names(self.folder), {resume.BASIS})
        self.assertFalse((self.fixture.phase / "journal").exists())

    def test_expired_or_missing_approval_never_opens_live_scope(self):
        resume.authorize(self.status, self.args, self.now)
        for field, value in (("exclusive_authorized", False), ("basis_sha256", "0" * 64),
                             ("state_sha256", "1" * 64), ("authorized_exclusive_until", self.now),
                             ("authorized_exclusive_until", None),
                             ("authorized_exclusive_until", self.now.replace(tzinfo=None)),
                             ("authorized_exclusive_until", self.now.astimezone(dt.timezone.utc))):
            with self.subTest(field=field), patch.object(self.args, field, value), self.assertRaises(ValueError):
                resume.authorize(self.status, self.args, self.now)
        with self.assertRaisesRegex(ValueError, "completed"):
            resume.authorize(dict(self.status, completed=True), self.args, self.now)
        with patch.object(resume, "_adapter", side_effect=AssertionError), self.assertRaises(ValueError):
            resume.resume(self.run_dir, self.args)
        self.assertEqual(evidence.names(self.folder), {resume.BASIS})

    def test_conflicting_collector_lock(self):
        with st.exclusive(self.run_dir), self.assertRaises(BlockingIOError), st.exclusive(self.run_dir):
            self.fail("second collector")
        with st.exclusive(self.run_dir):
            self.assertEqual(resume.inspect(self.run_dir), self.status)

    def test_recovery_interrupted_immediately(self):
        record = self.folder / "0001.start.json"
        st.preserve(record, st.encode(dict(attempt=1, state=self.status["state"],
                                           basis=self.initial, exclusive=True)))
        with self.assertRaisesRegex(ValueError, "unfinished"):
            resume.inspect(self.run_dir)
        snap = resume._snapshot(self.fixture.phase, self.status["original"])
        st.preserve(self.folder / "0001.end.json", st.encode(dict(start_sha256=st.sha(record.read_bytes()),
                                                               session_sha256=snap)))
        with self.assertRaisesRegex(ValueError, "empty attempt"):
            resume.inspect(self.run_dir)
        with self.assertRaisesRegex(ValueError, "already prepared"):
            resume.prepare(self.run_dir)

    def test_recovery_layer_or_basis_tampering(self):
        with patch.object(evidence, "layer", return_value={"files": {}}), self.assertRaises(ValueError):
            resume.inspect(self.run_dir)
        (self.folder / resume.BASIS).write_bytes(b"{}")
        with self.assertRaises(ValueError):
            resume.inspect(self.run_dir)

    def test_original_still_readable_if_unknown_later_attempt_appears(self):
        folder = self.fixture.service.with_name("c" * 32)
        folder.mkdir()
        with self.assertRaises(ValueError):
            resume.inspect(self.run_dir)
        self.assertEqual(self.status["original"], evidence.original(self.run_dir, pristine=False))

    def test_ledger_receipt_mismatch_blocks_reentry(self):
        tmp = st.private_folder(self.run_dir / "phase1/tmp")
        files = (tmp / "mock-journal", tmp / "mock-anchor")
        plan, seal = st.plans()[0], st.sha(b"synthetic seat")
        reply = st.encode(dict(model=dispatch10.MODEL, done=True, done_reason="stop",
                               message=dict(role="assistant", content="synthetic")))
        calls = []

        def send(key, packet):
            calls.append(key)
            return reply

        with patch.object(dispatch10, "ROOT", self.run_dir.parent):
            def attempt():
                dispatch10.run(*files, plan, seal, send, lambda *args: None, mock=True, pilot=True)

            attempt()
            body = files[0] / "mock/pilot/000.response"
            body.write_bytes(reply + b" ")
            with self.assertRaisesRegex(ValueError, "receipt"):
                attempt()
            body.write_bytes(reply)
            chain = files[1] / "mock/pilot/heads.sha256"
            chain.write_bytes(chain.read_bytes()[:-65])
            with self.assertRaisesRegex(ValueError, "anchor"):
                attempt()
            self.assertEqual(calls, ["pilot"])

    def test_service_log_link_is_not_evidence(self):
        root = self.fixture.phase
        changed = self.fixture.service.with_name("c" * 32)
        changed.mkdir()
        (changed / "serve.log").symlink_to(self.fixture.service / "serve.log")
        with self.assertRaises(RuntimeError):
            resume._snapshot(root, self.status["original"])

    def test_service_evidence_cannot_be_rolled_back_after_close(self):
        root = self.fixture.phase
        original = self.status["original"]
        changed = self.fixture.service.with_name("c" * 32)
        changed.mkdir()
        path = changed / "serve.log"
        path.write_bytes(b"synthetic")
        last = dict(session_sha256=resume._snapshot(root, original))
        path.write_bytes(b"")
        with self.assertRaisesRegex(ValueError, "session changed"):
            resume._subsequent(root, original, 1, last)
