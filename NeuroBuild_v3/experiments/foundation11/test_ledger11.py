import tempfile
import unittest
from pathlib import Path

import paths11
import ledger11 as lane
import plan11
import dispatch10
from packets import LOAD, PILOT
from stage10 import encode, sha


class Mock:
    def __init__(self, root, failure=None):
        self.out = lane.directory(root/'service', True)
        self.sent, self.proofs, self.failure = [], {}, failure

    def transport(self, key, raw):
        self.sent.append(key)
        if len(self.sent) == 4 and self.failure == 'disconnect':
            raise ConnectionError()
        response = dict(model=dispatch10.MODEL, done=True, done_reason='load' if key == LOAD else 'stop',
                        message=dict(role='assistant', content='' if key == LOAD else 'mock'))
        self.record = dict(mock=True, request_sha256=sha(raw), response_sha256=sha(encode(response)),
                           proof=dict(positive=1))
        return encode(response)

    def guard(self, key, phase):
        if phase == 'after':
            if len(self.sent) == 4 and self.failure == 'after':
                raise RuntimeError('mock device failure after receipt')
            self.proofs[key] = lane.save(self.out/(key+'-after.json'), encode(self.record))
        return True

    def proof(self, key):
        return self.proofs[key]


class Ledger(unittest.TestCase):
    def exercise(self, failure=None):
        with tempfile.TemporaryDirectory(dir=paths11.RUN/'tmp') as tmp:
            root = Path(tmp)
            plan, _ = plan11.make_plan(plan11.originals())
            seal = '9'*64
            with lane.books(root, seal, plan, mock=True, create=True):
                pass
            gpu = Mock(root, failure)

            def collect():
                lane.send(root, seal, plan, gpu, mock=True, progress=lambda *args: None)

            if failure:
                with self.assertRaises(dispatch10.Hold):
                    collect()
                with lane.books(root, seal, plan, mock=True) as (_, main):
                    self.assertEqual('uncertain' if failure == 'disconnect' else 'received', main.row(1)['state'])
                    self.assertEqual(failure == 'after', main.file(1).exists())
                    self.assertTrue(main.row(1)['hold'])
                    self.assertEqual('unreached', main.row(2)['state'])
            else:
                collect()
                lane.save(gpu.out/'released.json', encode(dict(returned=True, monitor_ok=True, pending=None,
                          posts=146, samples=1, pilot_sha256=gpu.proof(PILOT), mock=True)))
                self.assertEqual(list(plan), list(lane.read_complete(root, seal, plan, mock=True)))
            with self.assertRaisesRegex(ValueError, 'already attempted'):
                collect()
            self.assertEqual(gpu.sent, list(plan)[:4 if failure else 146])
            with self.assertRaises(ValueError):
                lane.read_complete(root, seal, plan, mock=False)
            with (root/'journal/main/000.response').open('ab') as f:
                f.write(b'!')
            with self.assertRaises(ValueError):
                with lane.books(root, seal, plan, mock=True):
                    pass

    def test_full(self):
        self.exercise()

    def test_uncertain(self):
        self.exercise('disconnect')

    def test_saved_before_stop(self):
        self.exercise('after')

    def test_study_root_and_inspection(self):
        import run11
        import sys
        from unittest.mock import patch
        with patch.object(sys, 'argv', ['run11.py', 'inspect']), patch.object(run11, 'inspect', return_value={}) as check:
            run11.main()
            check.assert_called_once_with()
        with self.assertRaises(ValueError):
            lane.directory(paths11.LAB)
