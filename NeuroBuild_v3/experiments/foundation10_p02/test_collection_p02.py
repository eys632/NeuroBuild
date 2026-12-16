"""Adversarial storage and setup tests, always in a temporary mock-only namespace."""
from contextlib import ExitStack
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import p02_paths as paths
import collection_p02 as ledger
import dispatch10 as dispatch
import guard10
import local
import offline
from packets import LOAD, PILOT, LIMITS, load_ok, setup
import stage10 as st
from stage10 import encode, sha


class Ledger(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.plan = dict([*setup().items(), *st.plans()[1]])
        cls.seal = sha(b"offline fixture")

    def setUp(self):
        stack = ExitStack()
        self.addCleanup(stack.close)
        lab = Path(stack.enter_context(TemporaryDirectory(dir=local.BASE / "tmp")))
        run = lab / "s10-20000101-p02"
        self.root = run / "phase1/tmp/fixture"
        self.root.mkdir(mode=0o700, parents=True)
        for obj, attr, value in ((paths, "P02", run), (ledger, "P02", run),
                                 (st, "LAB", lab), (dispatch, "ROOT", lab)):
            stack.enter_context(patch.object(obj, attr, value))
        self.gpu = offline.Synthetic(self.root, self.plan)
        self.assertEqual(self.status(True)["remaining"], LIMITS)

    def status(self, create=False):
        return ledger.status(self.root, self.seal, self.plan, mock=True, create=create)

    def send(self):
        ledger.send(self.root, self.seal, self.plan, self.gpu, mock=True, progress=lambda *_: None)

    def stopped(self, key):
        before = self.status()
        self.assertEqual(before["hold"], [key])
        self.assertEqual(before["remaining"]["natural"], 72)
        self.assertEqual(before["remaining"]["diagnostic"], 24)
        calls = self.gpu.sent.copy()
        with self.assertRaisesRegex(ValueError, "spent"):
            self.send()
        self.assertEqual(calls, self.gpu.sent)
        self.assertEqual(before, self.status())

    def test_preload_token_or_unknown_reply(self):
        valid = json.loads(self.gpu.respond(LOAD))
        self.assertTrue(load_ok(encode(valid)))
        for field in (dict(eval_count=True), dict(prompt_eval_count=3), dict(done_reason="stop"),
                      dict(message=dict(thinking="unexpected")), dict(message=dict(content="a"))):
            self.assertFalse(load_ok(encode({**valid, **field})))
        with patch.object(self.gpu, "respond", return_value=encode(dict(valid, eval_count=2))):
            with self.assertRaises(dispatch.Hold):
                self.send()
        self.assertEqual(self.gpu.sent, [LOAD])
        self.stopped(LOAD)

    def test_ambiguous_load(self):
        with patch.object(self.gpu, "respond", side_effect=TimeoutError):
            with self.assertRaises(dispatch.Hold):
                self.send()
        self.assertEqual(self.status()["states"][LOAD], "uncertain")
        self.stopped(LOAD)

    def test_lost_pilot(self):
        with patch.object(self.gpu, "respond", side_effect=[self.gpu.respond(LOAD), dispatch.Lost()]):
            with self.assertRaises(dispatch.Hold):
                self.send()
        self.assertEqual(self.status()["states"], {LOAD: "confirmed", PILOT: "no_response"})
        self.assertFalse((self.root / "gate.json").exists())
        self.stopped(PILOT)

    def test_no_main_before_validated_proof(self):
        original = self.gpu.proof
        with patch.object(self.gpu, "proof", side_effect=lambda k: "0"*64 if k == PILOT else original(k)):
            with self.assertRaises(dispatch.Hold):
                self.send()
        self.assertEqual(self.gpu.sent, [LOAD, PILOT])
        self.assertFalse((self.root / "gate.json").exists())
        self.stopped(PILOT)

    def test_raw_saved_before_interrupted_receipt(self):
        original = dispatch._save

        def save(path, data, new):
            if data.startswith(b'["receipt"'):
                raise OSError("fixture storage interruption")
            original(path, data, new)

        with patch.object(dispatch, "_save", side_effect=save):
            with self.assertRaisesRegex(OSError, "interruption"):
                self.send()
        raw = self.root / "journal/mock/pilot/000.response"
        self.assertEqual(raw.read_bytes(), self.gpu.respond(LOAD))
        self.assertEqual(self.status()["states"][LOAD], "reserved")
        self.stopped(LOAD)

    def test_changed_side_chain(self):
        file = self.root / "anchor/mock/pilot/heads.sha256"
        file.write_bytes(b"a"*64+b"\n")
        with self.assertRaisesRegex(ValueError, "mismatch"):
            self.send()
        self.assertFalse(self.gpu.sent)

    def test_tampered_receipt_and_response(self):
        with patch.object(self.gpu, "respond", side_effect=[self.gpu.respond(LOAD), dispatch.Lost()]):
            with self.assertRaises(dispatch.Hold):
                self.send()
        folder = self.root / "journal/mock/pilot"
        raw = folder / "000.response"
        original = raw.read_bytes()
        raw.write_bytes(original + b" ")
        with self.assertRaisesRegex(ValueError, "receipt"):
            self.status()
        raw.write_bytes(original)
        log = folder / "events.jsonl"
        log.write_bytes(log.read_bytes().replace(b'no_response', b'uncertain'))
        with self.assertRaisesRegex(ValueError, "mismatch"):
            self.status()

    def test_wrong_plan_or_live_path(self):
        self.assertNotEqual(guard10.pilot_bytes(), self.plan[PILOT])
        with self.assertRaisesRegex(ValueError, "setup"):
            ledger.validate_plan({**self.plan, PILOT: guard10.pilot_bytes()}, self.seal)
        with self.assertRaisesRegex(ValueError, "plan"):
            ledger.validate_plan(dict(reversed(self.plan.items())), self.seal)
        with self.assertRaisesRegex(ValueError, "location"):
            ledger.status(self.root, self.seal, self.plan, mock=False)
        self.assertFalse(self.gpu.sent)
