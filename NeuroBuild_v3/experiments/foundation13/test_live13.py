"""The real study adapter against in-memory service, process, NVML and clock fixtures."""
import json
from pathlib import Path
import unittest
from unittest.mock import patch

import paths13
import paths12
import ledger13 as lane
import live13
from live13 import LOAD, PILOT, Live
import test_live_gpu as fixture


def synthetic_plan():
    plan = live13.setup()
    for i, slot in enumerate(live13.schedule()):
        messages = [dict(role='system', content='mock'), dict(role='user', content=str(i))]
        plan[slot['key']] = fixture.guard.packet(messages, slot['seed'])
    return plan


class Session(unittest.TestCase):
    def setUp(self):
        host = self.host = fixture.Adapter()
        self.addCleanup(host.doCleanups)
        tmp = paths13.RUN/'tmp'
        tmp.mkdir(mode=0o700, parents=True, exist_ok=True)
        fixture.loc.safe(tmp, True, True)
        with (patch.object(fixture.loc, 'BASE', paths13.RUN),
              patch.object(fixture.ledger.st, 'plans', return_value=((), ())),
              patch.object(fixture.lg.Live, '__init__', return_value=None)):
            host.setUp()
        host.root = host.root.parent/'live'
        host.root.mkdir(mode=0o700)
        self.assertTrue(host.root.is_relative_to(tmp))
        # Exercise even the non-mock proof conditions on this disposable fake host.
        for module, name, value in ((paths13, 'RUN', host.root.parent), (lane, 'LIVE', host.root)):
            change = patch.object(module, name, value)
            change.start()
            self.addCleanup(change.stop)
        host.plan = synthetic_plan()
        host.live = Live(host.root, lambda: True, host.plan)

    def release(self):
        return json.loads((self.host.live.out/'released.json').read_bytes())

    def test_full_collection_with_busy_peer(self):
        host = self.host
        read = host.inventory

        def busy(uid):
            snapshot = read(uid)
            snapshot['peer'].update(compute={90: 321}, mib=420 + len(host.posted))
            return snapshot

        host.inventory = busy
        seal = '7'*64
        with lane.books(host.root, seal, host.plan, mock=False, create=True):
            pass
        with host.live:
            self.assertEqual(host.posted, [])
            with self.assertRaisesRegex(RuntimeError, 'unreserved'):
                host.live._http('chat', host.plan[LOAD])
            lane.send(host.root, seal, host.plan, host.live, mock=False, progress=lambda *_: None)
        records = lane.read_complete(host.root, seal, host.plan)
        self.assertEqual(list(records), list(host.plan))
        self.assertEqual(host.posted, list(host.plan.values()))
        release = self.release()
        self.assertTrue(release['returned'] and release['monitor_ok'])
        self.assertEqual((release['posts'], release['remaining'], release['listener']), (290, [], None))
        self.assertGreater(release['peer_compute_samples'], 0)
        self.assertEqual(release['peer_compute_samples'], release['samples'])

    def test_partial_write_does_not_restore_post_allowance(self):
        host = self.host
        seal = '6'*64
        with lane.books(host.root, seal, host.plan, mock=False, create=True):
            pass
        # Simulate loss while writing, before the transport can increment posts.
        original = host.client

        def broken(*args, **kwargs):
            client = original(*args, **kwargs)
            request = client.request

            def send(method, *rest):
                if method == 'POST':
                    raise ConnectionError('partial write')
                return request(method, *rest)
            client.request = send
            return client

        with self.assertRaises(live13.dispatch10.Hold):
            with host.live, patch.object(fixture.guard.http.client, 'HTTPConnection', broken):
                try:
                    lane.send(host.root, seal, host.plan, host.live, mock=False, progress=lambda *_: None)
                finally:
                    self.assertEqual(host.live.posts, 0)
                    with self.assertRaisesRegex(RuntimeError, 'repeated'):
                        host.live._http('chat', host.plan[LOAD])
        with lane.books(host.root, seal, host.plan, mock=False) as (pilot, main):
            self.assertEqual(pilot.row(0)['state'], 'uncertain')
            self.assertEqual(pilot.row(1)['state'], 'unreached')
            self.assertEqual(main.row(0)['state'], 'unreached')
        self.assertFalse(host.posted)
        self.assertTrue(self.release()['returned'])

    def test_busy_here_stops_before_load(self):
        host = self.host
        with self.assertRaisesRegex(fixture.device.Stop, 'foreign_compute'):
            with host.live:
                host.compute[90] = 12
                host.send(LOAD)
        self.assertFalse(host.posted)

    def test_cross_device_after_load(self):
        host = self.host
        with self.assertRaisesRegex(fixture.device.Stop, 'cross_device'):
            with host.live:
                host.send(LOAD)
                other = host.inventory('assigned')
                other['peer']['compute'] = {host.runner['pid']: 12}
                with patch.object(host.live.inv, 'read', return_value=other):
                    host.live.watch.sample()
        self.assertEqual(host.posted, [host.plan[LOAD]])
        self.assertFalse(self.release()['monitor_ok'])

    def test_pilot_without_compute_blocks_main(self):
        host = self.host
        host.pilot_util = 0
        with self.assertRaisesRegex(RuntimeError, 'positive utilization'):
            with host.live:
                host.send(LOAD)
                host.send(PILOT)
        self.assertEqual(host.posted, list(host.plan.values())[:2])
        self.assertEqual(self.release()['pending'], PILOT)

    def test_previous_session_rejected_without_io(self):
        host = self.host
        with patch.object(Path, 'mkdir', side_effect=AssertionError('wrote outside study')):
            with self.assertRaisesRegex(RuntimeError, 'study 13 session'):
                Live(paths12.RUN/'live', lambda: True, host.plan)
        self.assertEqual(host.posted, [])

    def test_changed_packets(self):
        plan = self.host.plan
        last = list(plan)[-1]
        for edited in (dict(plan, **{LOAD: b'{}'}), dict(reversed(plan.items())),
                       dict(plan, extra=b'{}'), dict(plan, **{last: plan[last].replace(
                           b'"stream":false', b'"stream":true')})):
            with self.assertRaises(RuntimeError):
                live13.validate(edited)
        self.assertFalse(self.host.posted)
