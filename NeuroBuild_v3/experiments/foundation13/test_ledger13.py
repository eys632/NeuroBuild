"""Disposable mock ledgers only, with deliberate failures at reservation boundaries."""
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import paths13
import paths12
import ledger13 as lane
import dispatch10
from packets import LOAD, PILOT
from stage10 import encode, sha
from test_live13 import synthetic_plan


class Mock:
    def __init__(self, root, plan):
        self.out = lane.directory(root/'service', True)
        self.open, self.packets = True, plan
        self.sent, self.proofs, self.posts = set(), {}, 0
        self.failure = self.pending = None

    def transport(self, key, raw):
        self.sent.add(key)
        self.posts += 1
        if self.posts == 4:
            if self.failure == 'uncertain':
                raise ConnectionError()
            if self.failure == 'no_response':
                raise dispatch10.Lost()
        response = dict(model=dispatch10.MODEL, done=True, done_reason='load' if key == LOAD else 'stop',
                        message=dict(role='assistant', content='' if key == LOAD else 'mock'))
        self.record = dict(mock=True, request_sha256=sha(raw), response_sha256=sha(encode(response)),
                           posts=self.posts, proof=dict(positive=1))
        return encode(response)

    def guard(self, key, phase):
        if phase == 'before':
            self.pending = key
        else:
            if self.posts == 4 and self.failure == 'received':
                raise RuntimeError('mock device failure after receipt')
            self.proofs[key] = lane.save(self.out/(key+'-after.json'), encode(self.record))
            self.pending = None
        return True

    def proof(self, key):
        return self.proofs[key]


class Pause(Exception):
    pass


class Ledger(unittest.TestCase):
    def setUp(self):
        temp = paths13.RUN/'tmp'
        temp.mkdir(mode=0o700, parents=True, exist_ok=True)
        lane.directory(temp)
        folder = tempfile.TemporaryDirectory(dir=temp)
        self.addCleanup(folder.cleanup)
        self.root, self.seal, self.plan = Path(folder.name), '9'*64, synthetic_plan()
        with self.books(create=True):
            pass
        self.gpu = Mock(self.root, self.plan)

    def books(self, create=False):
        return lane.books(self.root, self.seal, self.plan, mock=True, create=create)

    def collect(self, pause_at=None):
        def progress(_, count):
            if count == pause_at:
                raise Pause
        lane.send(self.root, self.seal, self.plan, self.gpu, mock=True, progress=progress)

    def test_only_unused_suffix_in_same_session(self):
        for n in (1, 2, 17):
            with self.assertRaises(Pause):
                self.collect(n)
            self.assertEqual(list(self.gpu.proofs), list(self.plan)[:n])
        with patch.object(self.gpu, 'posts', 0):
            with self.assertRaisesRegex(ValueError, 'different or unresolved session'):
                self.collect()
        self.collect()
        self.assertEqual(self.gpu.posts, 290)
        self.assertEqual(list(self.gpu.proofs), list(self.plan))
        with self.assertRaisesRegex(ValueError, 'spent'):
            self.collect()
        lane.save(self.gpu.out/'released.json', encode(dict(returned=True, monitor_ok=True, pending=None,
                  posts=290, samples=1, pilot_sha256=self.gpu.proof(PILOT), mock=True)))
        self.assertEqual(list(lane.read_complete(self.root, self.seal, self.plan, mock=True)), list(self.plan))
        with self.assertRaisesRegex(ValueError, 'lane'):
            lane.read_complete(self.root, self.seal, self.plan)
        self.assertEqual(self.gpu.posts, 290)

    def verify_stop(self, stage):
        self.gpu.failure = stage
        with self.assertRaises(dispatch10.Hold):
            self.collect()
        with self.books() as (_, main):
            self.assertEqual(main.row(1)['state'], stage)
            self.assertEqual(main.file(1).exists(), stage == 'received')
            self.assertTrue(main.row(1)['hold'])
            self.assertEqual(main.row(2)['state'], 'unreached')
        with self.assertRaisesRegex(ValueError, 'unresolved'):
            self.collect()
        self.assertEqual(self.gpu.posts, 4)

    def test_unknown_transmission(self):
        self.verify_stop('uncertain')

    def test_sent_without_reply(self):
        self.verify_stop('no_response')

    def test_monitor_failed_after_receipt(self):
        self.verify_stop('received')

    def test_interrupted_reservation_consumes_slot(self):
        with self.assertRaises(Pause):
            self.collect(3)
        with self.books() as (_, main):
            key, digest = main.plan[1]
            main.append(['reserve', 1, key, digest])
        with self.assertRaisesRegex(ValueError, 'unresolved'):
            self.collect()
        self.assertEqual(self.gpu.posts, 3)

    def test_changed_gate_stops_even_in_open_session(self):
        def break_gate(key, count):
            if count == 3:
                (self.root/'gate.json').write_bytes(b'{}')
        with self.assertRaisesRegex(ValueError, 'changed setup gate'):
            lane.send(self.root, self.seal, self.plan, self.gpu, mock=True, progress=break_gate)
        self.assertEqual(self.gpu.posts, 3)

    def test_changed_service_proof_and_wire_body(self):
        with self.assertRaises(Pause):
            self.collect(4)
        record = self.gpu.out/(PILOT+'-after.json')
        with record.open('ab') as f:
            f.write(b' ')
        with self.assertRaisesRegex(ValueError, 'GPU evidence differ'):
            self.collect()
        with (self.root/'journal/main/000.response').open('ab') as f:
            f.write(b' ')
        with self.assertRaisesRegex(ValueError, 'receipt'):
            self.collect()
        self.assertEqual(self.gpu.posts, 4)

    def test_torn_anchor(self):
        with self.assertRaises(Pause):
            self.collect(4)
        with (self.root/'anchor/main/heads.sha256').open('ab') as f:
            f.write(b'!')
        with self.assertRaisesRegex(ValueError, 'anchor mismatch'):
            self.collect()
        self.assertEqual(self.gpu.posts, 4)

    def test_no_parallel_collector_or_recreation(self):
        with self.books():
            with self.assertRaises(BlockingIOError):
                self.collect()
        with self.assertRaises(FileExistsError):
            with self.books(create=True):
                self.fail('old ledger recreated')
        self.assertEqual(self.gpu.posts, 0)

    def test_previous_study_blocked_before_open(self):
        with (patch.object(dispatch10, '_save', side_effect=AssertionError('write attempted')),
              patch.object(Path, 'mkdir', side_effect=AssertionError('mkdir attempted'))):
            for target in ('primary.json', 'live/journal/main/events.jsonl', 'live/anchor/main/heads.sha256'):
                with self.assertRaisesRegex(ValueError, 'outside study 13'):
                    lane.save(paths12.RUN/target, b'')
            with self.assertRaisesRegex(ValueError, 'lane'):
                with lane.books(paths12.RUN/'live', self.seal, self.plan, mock=False, create=True):
                    self.fail('old ledger open')
