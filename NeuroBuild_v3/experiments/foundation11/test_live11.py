"""Offline only: ordinary GPU occupancy rules on the synthetic p02 host."""
import json
import unittest
from unittest.mock import patch

import paths11
import live11
import test_live_gpu as fixture
from live11 import LOAD, PILOT, Live
from guard10 import packet


class Session(unittest.TestCase):
    def setUp(self):
        # Reuse just the fake host. Its in-memory HTTP, NVML, PID, signal, clock
        # and subprocess replacements are active before the adapter is entered.
        host = self.host = fixture.Adapter()
        self.addCleanup(host.doCleanups)
        tmp = paths11.RUN / 'tmp'
        tmp.mkdir(mode=0o700, parents=True, exist_ok=True)
        fixture.loc.safe(tmp, True, True)
        with (patch.object(fixture.loc, 'BASE', paths11.RUN),
              patch.object(fixture.ledger.st, 'plans', return_value=((), ())),
              patch.object(fixture.lg.Live, '__init__', return_value=None)):
            host.setUp()
        run = patch.object(paths11, 'RUN', host.root.parent)
        run.start()
        self.addCleanup(run.stop)
        host.root = paths11.RUN / 'live'
        host.root.mkdir(mode=0o700)
        host.plan = live11.setup()
        for i, slot in enumerate(live11.schedule()):
            messages = [dict(role='system', content='mock'), dict(role='user', content=str(i))]
            host.plan[slot['key']] = packet(messages, slot['seed'])
        host.live = Live(host.root, lambda: True, host.plan)

    def release(self):
        return json.loads((self.host.live.out / 'released.json').read_bytes())

    def test_busy_peer_and_all_confirmations(self):
        host = self.host
        read = host.inventory

        def busy(uid):
            snapshot = read(uid)
            snapshot['peer'].update(compute={90: 321}, mib=420 + len(host.posted))
            return snapshot

        host.inventory = busy
        with host.live:
            self.assertEqual(host.posted, [])
            with self.assertRaisesRegex(RuntimeError, 'unreserved'):
                host.live._http('chat', host.plan[LOAD])
            host.send(LOAD)
            with self.assertRaisesRegex(RuntimeError, 'repeated'):
                host.live.guard(LOAD, 'before')
            self.assertGreater(host.send(PILOT)['proof']['positive'], 0)
            for key in list(host.plan)[2:]:
                host.send(key)
        self.assertEqual(host.posted, list(host.plan.values()))
        release = self.release()
        self.assertTrue(release['returned'] and release['monitor_ok'])
        self.assertEqual((release['posts'], release['remaining'], release['listener']), (146, [], None))
        self.assertGreater(release['peer_compute_samples'], 0)
        self.assertEqual(release['peer_compute_samples'], release['samples'])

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

    def test_foreign_pid_before_load(self):
        host = self.host
        with self.assertRaisesRegex(fixture.device.Stop, 'foreign_compute'):
            with host.live:
                host.compute[90] = 12
                host.send(LOAD)
        self.assertFalse(host.posted)

    def test_missing_pilot_compute_blocks_main(self):
        host = self.host
        host.pilot_util = 0
        with self.assertRaisesRegex(RuntimeError, 'positive utilization'):
            with host.live:
                host.send(LOAD)
                host.send(PILOT)
        self.assertEqual(host.posted, list(host.plan.values())[:2])
        self.assertEqual(self.release()['pending'], PILOT)

    def test_changed_setup_order_and_options(self):
        plan = self.host.plan
        changed = dict(plan)
        changed[LOAD] = b'{}'
        with self.assertRaisesRegex(RuntimeError, 'changed setup'):
            live11.validate(changed)
        with self.assertRaisesRegex(RuntimeError, 'order'):
            live11.validate(dict(reversed(plan.items())))
        last = list(plan)[-1]
        changed = dict(plan)
        changed[last] = plan[last].replace(b'"stream":false', b'"stream":true')
        with self.assertRaisesRegex(RuntimeError, 'options'):
            live11.validate(changed)
        self.assertFalse(self.host.posted)
