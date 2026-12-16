"""Disposable recovery journals. All calls, clocks and service responses are synthetic."""
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
from paths_r import RUN
from plan_r import from_original, LOAD, PILOT, POSTS
import plan13
import ledger_r as lane
import dispatch10
from stage10 import encode, sha


class Stop(Exception):
    pass


class Fake:
    def __init__(self, root, plan):
        self.out = lane.directory(root/'service', True)
        self.open, self.packets = True, dict(plan)
        self.sent, self.proofs, self.posts = set(), {}, 0
        self.pending = self.failure = self.point = None

    def guard(self, key, phase):
        if phase == 'before':
            self.pending = key
            if self.failure == 'before' and self.posts+1 == self.point:
                raise Stop
            lane.save(self.out/(key+'-before.json'),
                      encode(dict(mock=True, posts=self.posts, sample=dict(key=key))))
        else:
            if self.failure == 'received' and self.posts == self.point:
                raise Stop
            self.proofs[key] = lane.save(self.out/(key+'-after.json'), encode(self.record))
            self.pending = None
        return True

    def transport(self, key, raw):
        if key != self.pending or key in self.sent or self.packets[key] != raw:
            raise AssertionError('invalid fake attempt')
        self.sent.add(key)
        self.posts += 1
        if self.posts == self.point:
            if self.failure == 'uncertain':
                raise ConnectionError
            if self.failure == 'no_response':
                raise dispatch10.Lost()
        response = encode(dict(model=dispatch10.MODEL, done=True, done_reason='load' if key == LOAD else 'stop',
                               message=dict(role='assistant', content='' if key == LOAD else 'mock')))
        self.record = dict(mock=True, request_sha256=sha(raw), response_sha256=sha(response),
                           posts=self.posts, proof=dict(positive=1), sample=dict(key=key))
        return response

    def proof(self, key):
        return self.proofs[key]

    def release(self, **kwargs):
        doc = dict(mock=True, returned=True, monitor_ok=True, pending=None, posts=self.posts,
                   samples=1, pilot_sha256=self.proofs[PILOT], service_exited=True, pins_exited=True,
                   port_free=True, nvml_failure=None)
        return encode({**doc, **kwargs})


class Ledger(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.plan = from_original(plan13.make_plan()[0])
        cls.seal = 'e'*64

    def setUp(self):
        base = lane.directory(RUN/'tmp')
        temp = tempfile.TemporaryDirectory(dir=base)
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        with self.books(create=True):
            pass
        self.fake = Fake(self.root, self.plan)

    def books(self, create=False):
        return lane.books(self.root, self.seal, self.plan, mock=True, create=create)

    def collect(self, progress=lambda *_: None):
        lane.send(self.root, self.seal, self.plan, self.fake, mock=True, progress=progress)

    def read(self):
        return lane.read_complete(self.root, self.seal, self.plan, mock=True)

    def test_replay_requires_proofs_and_release(self):
        self.collect()
        self.assertEqual(list(self.fake.proofs), list(self.plan))
        self.assertEqual(self.fake.posts, POSTS)
        self.assertEqual(list(self.plan)[2], 'f8-b-101-D')
        with self.assertRaisesRegex(ValueError, 'spent'):
            self.collect()
        with self.assertRaises(FileNotFoundError):
            self.read()
        released = self.fake.out/'released.json'
        for changes in (dict(returned=False), dict(monitor_ok=False), dict(pending=PILOT),
                        dict(posts=POSTS-1), dict(pilot_sha256='0'*64), dict(mock=False),
                        dict(service_exited=False), dict(pins_exited=False), dict(port_free=None),
                        dict(nvml_failure={'code': -1})):
            released.write_bytes(self.fake.release(**changes))
            with self.assertRaisesRegex(ValueError, 'monitoring/release'):
                self.read()
        released.write_bytes(self.fake.release())
        self.assertEqual(list(self.read()), list(self.plan))
        failure = self.fake.out/'nvml-failure.json'
        failure.write_bytes(b'{}')
        with self.assertRaisesRegex(ValueError, 'monitoring/release'):
            self.read()
        failure.unlink()
        for file in (PILOT+'-before.json', LOAD+'-after.json'):
            path = self.fake.out/file
            raw = path.read_bytes()
            path.write_bytes(raw+b' ')
            with self.assertRaisesRegex(ValueError, 'receipt'):
                self.read()
            path.write_bytes(raw)
        with (self.root/'journal/main/000.response').open('ab') as stream:
            stream.write(b' ')
        with self.assertRaisesRegex(ValueError, 'receipt'):
            self.read()
        self.assertEqual(self.fake.posts, POSTS)

    def halted(self, point, stage):
        self.fake.point, self.fake.failure = point, stage
        with self.assertRaises(dispatch10.Hold):
            self.collect()
        with self.books() as (_, main):
            pos = point-3
            self.assertEqual(main.pending, pos)
            self.assertEqual(main.row(pos)['state'], stage)
            self.assertTrue(main.row(pos)['hold'])
            self.assertEqual(main.file(pos).exists(), stage == 'received')
            self.assertTrue(all(r['state'] == 'unreached' for r in list(main.rows.values())[pos+1:]))
        with self.assertRaisesRegex(ValueError, 'incomplete collection'):
            self.read()
        with self.assertRaisesRegex(ValueError, 'unresolved'):
            self.collect()
        self.assertEqual(self.fake.posts, point)

    def test_first_trial_unknown_transmission(self):
        self.halted(3, 'uncertain')

    def test_middle_trial_response_missing(self):
        self.halted(2+97, 'no_response')

    def test_last_trial_monitor_error_after_receipt(self):
        self.halted(POSTS, 'received')

    def test_stop_before_first_reservation(self):
        self.fake.failure, self.fake.point = 'before', 1
        with self.assertRaises(Stop):
            self.collect()
        with self.books() as lanes:
            self.assertTrue(all(row['state']=='unreached' for b in lanes for row in b.rows.values()))
        self.fake.pending = None
        with self.assertRaisesRegex(ValueError, 'existing dispatch'):
            self.collect()
        self.assertEqual(self.fake.posts, 0)

    def test_stop_after_confirmed_setup_no_restart(self):
        def pause(key, n):
            if n == 2:
                raise Stop
        with self.assertRaises(Stop):
            self.collect(pause)
        with self.assertRaisesRegex(ValueError, 'spent'):
            self.collect()
        self.assertEqual(self.fake.posts, 2)

    def test_monitor_before_main_reservation(self):
        self.fake.failure, self.fake.point = 'before', 4
        with self.assertRaises(Stop):
            self.collect()
        with self.books() as (_, main):
            self.assertEqual(main.row(0)['state'], 'confirmed')
            self.assertEqual(main.row(1)['state'], 'unreached')
            self.assertIsNone(main.pending)
        self.assertEqual(self.fake.posts, 3)

    def test_conflicting_reservation_is_not_repaired(self):
        with self.books() as (pilot, _):
            key, digest = pilot.plan[0]
            pilot.append(['reserve', 0, key, digest])
            with self.assertRaisesRegex(ValueError, 'reservation'):
                pilot.append(['reserve', 0, key, digest])
        with self.assertRaisesRegex(ValueError, 'unresolved'):
            self.collect()
        self.assertEqual(self.fake.posts, 0)

    def test_mutated_gate_or_torn_anchor(self):
        def change(key, n):
            if n == 2:
                (self.root/'gate.json').write_bytes(b'{}')
        with self.assertRaisesRegex(ValueError, 'setup gate'):
            self.collect(change)
        self.assertEqual(self.fake.posts, 2)
        with (self.root/'anchor/main/heads.sha256').open('ab') as stream:
            stream.write(b'!')
        with self.assertRaisesRegex(ValueError, 'anchor mismatch'):
            self.collect()

    def test_plan_seal_and_reused_service(self):
        keys = list(self.plan)
        modified = dict(self.plan)
        modified[keys[2]] += b' '
        for plan in (modified, dict(reversed(self.plan.items())), dict(list(self.plan.items())[:-1])):
            with self.assertRaises(ValueError):
                lane.send(self.root, self.seal, plan, self.fake, mock=True, progress=lambda *_: None)
        with self.assertRaisesRegex(ValueError, 'seal changed'):
            with lane.books(self.root, 'f'*64, self.plan, mock=True):
                self.fail('different seal')
        for changes in (dict(open=False), dict(posts=1), dict(pending=PILOT),
                        dict(sent={LOAD}), dict(packets=modified)):
            with patch.multiple(self.fake, **changes), self.assertRaisesRegex(ValueError, 'session'):
                self.collect()
        self.assertEqual(self.fake.posts, 0)

    def test_private_single_collector_only(self):
        with self.books():
            with self.assertRaises(BlockingIOError):
                self.collect()
        with self.assertRaises(FileExistsError):
            with self.books(create=True):
                self.fail('recreated journal')
        with self.assertRaisesRegex(ValueError, 'recovery lane'):
            lane.read_complete(self.root, self.seal, self.plan)
        with self.assertRaisesRegex(ValueError, 'outside recovery'):
            lane.save(self.root/'..'/'unsafe', b'')
        self.assertEqual(self.fake.posts, 0)


if __name__ == '__main__':
    unittest.main()
