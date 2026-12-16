"""Memory-only tests. All device, disk, HTTP and service interfaces are fake."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import nullcontext
import json
import os
from pathlib import Path
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, call, mock_open, patch

from paths_r import LAB, LIVE, ORIGINAL
import device
import guard10
import jobs
import live_gpu
import live_r
import local
import monitor_r
import plan_r


class FakeNVML:
    def __init__(self):
        self.fail = {}
        self.functions = []

    def __getattr__(self, name):
        def invoke(*args):
            self.functions.append(name)
            if name == 'nvmlDeviceGetCount_v2':
                args[0]._obj.value = 2
            if name == 'nvmlDeviceGetHandleByIndex_v2':
                index = args[0].value
                args[1]._obj.value = index+1
            elif name.startswith('nvmlDeviceGet') and name != 'nvmlDeviceGetCount_v2':
                index = args[0].value-1
                if name == 'nvmlDeviceGetUUID':
                    args[1].value = [b'peer', b'own'][index]
                elif name.endswith('RunningProcesses_v3'):
                    args[1]._obj.value = 0
            else:
                index = None
            return self.fail.get((name, index), 0)
        return invoke


class Recorder(unittest.TestCase):
    def setUp(self):
        self.lib = FakeNVML()
        self.out = LAB/'tmp'
        self.save = Mock()
        for change in (patch.object(device.c, 'CDLL', return_value=self.lib),
                       patch.object(local, 'safe', side_effect=lambda p, *_: p),
                       patch.object(monitor_r, '_persist', self.save)):
            change.start()
            self.addCleanup(change.stop)

    def test_inventory_unchanged(self):
        inv = monitor_r.Inventory(self.out, 'test')
        cards = inv.read('own')
        inv.close()
        self.assertEqual(cards['own']['index'], 1)
        self.assertEqual(cards['peer']['index'], 0)
        self.assertEqual(self.lib.functions.count('nvmlDeviceGetMemoryInfo_v2'), 2)
        self.assertEqual(self.lib.functions.count('nvmlDeviceGetComputeRunningProcesses_v3'), 2)
        self.assertEqual(self.lib.functions.count('nvmlDeviceGetUtilizationRates'), 1)
        self.save.assert_not_called()

    def test_initialization_has_no_card(self):
        self.lib.fail['nvmlInit_v2', None] = 9
        with self.assertRaises(device.Stop):
            monitor_r.Inventory(self.out, 'startup')
        record = self.save.call_args.args[1]
        self.assertEqual((record['function'], record['code'], record['index'], record['uuid']),
                         ('nvmlInit_v2', 9, None, None))

    def test_error_before_identity_never_inherits_previous_card(self):
        for fn, index in [('nvmlDeviceGetCount_v2', None), ('nvmlDeviceGetHandleByIndex_v2', 1),
                          ('nvmlDeviceGetUUID', 1)]:
            with self.subTest(fn=fn):
                self.lib.fail.clear()
                inv = monitor_r.Inventory(self.out, 'discovery')
                inv.read('own')
                self.lib.fail[fn, index] = 83
                with self.assertRaises(device.Stop):
                    inv.read('own')
                self.assertIsNone(inv.failure['uuid'])
                self.assertEqual(inv.failure['index'], index)
                inv.close()

    def test_memory_first_failure_survives_later_cleanup_error(self):
        fn = 'nvmlDeviceGetMemoryInfo_v2'
        for i, role in enumerate(['peer', 'own']):
            with self.subTest(role=role):
                phase = 'trial'
                self.lib.fail = {(fn, i): 999, ('nvmlShutdown', None): 5}
                self.save.reset_mock()
                inv = monitor_r.Inventory(self.out, lambda: phase)
                with self.assertRaisesRegex(device.Stop, 'device_query_error'):
                    inv.read('own')
                self.save.assert_called_once()
                phase = 'release'
                with self.assertRaises(device.Stop):
                    inv.close()
                self.save.assert_called_once_with(self.out, inv.failure)
                record = inv.failure
                self.assertEqual((record['function'], record['code'], record['index'],
                                  record['uuid'], record['phase']), (fn, 999, i, role, 'trial'))
                self.assertGreater(record['wall_ns'], 0)
                self.assertGreater(record['mono_ns'], 0)

    def test_no_invented_code_for_binding_error(self):
        inv = monitor_r.Inventory(self.out, 'release')
        self.lib.nvmlShutdown = Mock(side_effect=OSError())
        with self.assertRaises(OSError):
            inv.close()
        self.assertIsNone(inv.failure['code'])
        self.assertEqual(inv.failure['exception'], 'OSError')

    def test_concurrent_callers_only_one_first_failure(self):
        inv = monitor_r.Inventory(self.out, 'release')
        self.lib.fail = {('nvmlDeviceGetMemoryInfo_v2', 1): 7}
        with ThreadPoolExecutor(max_workers=2) as pool:
            jobs = [pool.submit(inv.read, 'own') for _ in range(2)]
            for job in jobs:
                with self.assertRaises(device.Stop):
                    job.result()
        self.save.assert_called_once()
        self.assertEqual(inv.failure['uuid'], 'own')
        inv.close()

    def test_old_tree_is_rejected(self):
        with self.assertRaisesRegex(device.Stop, 'outside recovery'):
            monitor_r.Inventory(ORIGINAL, 'test')
        self.assertFalse(self.lib.functions)


class Persistence(unittest.TestCase):
    def test_exclusive_private_file_and_both_syncs(self):
        io = Mock(open=Mock(side_effect=[11, 12]), fdopen=mock_open(),
                  O_DIRECTORY=os.O_DIRECTORY, O_RDONLY=os.O_RDONLY, O_NOFOLLOW=os.O_NOFOLLOW,
                  O_EXCL=os.O_EXCL, O_CREAT=os.O_CREAT, O_WRONLY=os.O_WRONLY)
        with patch.object(monitor_r, 'os', io), patch.object(local, 'safe'):
            monitor_r._persist(LAB/'tmp', dict(code=7))
        name, flags, mode = io.open.call_args.args
        self.assertEqual(name, 'nvml-failure.json')
        self.assertTrue(flags & os.O_EXCL and flags & os.O_NOFOLLOW)
        self.assertEqual(mode, 0o600)
        self.assertEqual(json.loads(io.fdopen().write.call_args.args[0]), dict(code=7))
        self.assertEqual(io.fsync.call_args_list, [call(12), call(11)])
        io.close.assert_called_with(11)


class Recovery(unittest.TestCase):
    def setUp(self):
        plan = plan_r.setup()
        for i, slot in enumerate(plan_r.schedule()[plan_r.USED:]):
            plan[slot['key']] = f'mock-{i}'.encode()
        self.plan = plan
        # Even the root validation in this fixture must not look up runtime files.
        digest = plan_r.sha(plan_r.encode([[k, plan_r.sha(v)] for k, v in plan.items()]))
        with (patch.object(Path, 'resolve', autospec=True, side_effect=lambda p: p),
              patch.object(plan_r, 'FINGERPRINT', digest)):
            self.live = live_r.Live(LIVE, lambda: True, self.plan)
        self.live.open = True
        self.live.inv = SimpleNamespace(failure=None)
        guard = patch.object(guard10.http.client, 'HTTPConnection', side_effect=AssertionError('network'))
        guard.start()
        self.addCleanup(guard.stop)

    def test_closed_run_and_duplicate_requests_rejected(self):
        with self.assertRaises(device.Stop):
            live_r.Live(ORIGINAL/'live', lambda: True, self.plan)
        live = self.live
        packets = []

        def http(endpoint, raw):
            self.assertEqual(endpoint, 'chat')
            live.posts += 1
            packets.append(raw)
            return b'mock'

        with patch.object(live_gpu.Live, '_http', side_effect=http):
            for key, packet in self.plan.items():
                live.pending = key
                self.assertEqual(live.transport(key, packet), b'mock')
                with self.assertRaises(RuntimeError):
                    live._http('chat', packet)
        self.assertEqual(packets, list(self.plan.values()))
        self.assertEqual(len(packets), 195)

    def test_failed_query_disables_next_post(self):
        self.live.inv.failure = dict(code=7)
        self.live.pending = plan_r.LOAD
        with patch.object(live_gpu.Live, '_http', side_effect=AssertionError('POST')):
            with self.assertRaisesRegex(device.Stop, 'device_query_error'):
                self.live.transport(plan_r.LOAD, self.plan[plan_r.LOAD])
        self.assertEqual(self.live.posts, 0)

    def test_release_requires_own_pids_memory_free_port_and_clean_monitor(self):
        live = self.live
        live.uid = 'own'
        live.proc = Mock()
        live.proc.poll.return_value = 0
        own = dict(index=1, compute={}, mib=10)
        devices = dict(own=own, peer=dict(index=0, compute={8: 71}))
        live.watch = SimpleNamespace(index=1, initial={'own': dict(own)}, known={1, 2}, bound={1, 2},
                                     dead={1, 2}, draining={}, rows=[dict(devices=devices)], error=None)
        live.details.update(final=devices, listener=None, remaining=[])
        live.res.update(returned=True, monitor_ok=True)
        with patch.object(local, 'listener', return_value=None) as probe:
            good = live._release_record()
            self.assertTrue(good['returned'] and good['monitor_ok'])
            self.assertEqual(good['peer_compute_samples'], 1)
            for scenario in ('child', 'service', 'memory', 'listener', 'shutdown'):
                with self.subTest(scenario=scenario):
                    live.watch.dead = {1} if scenario == 'child' else {1, 2}
                    live.proc.poll.return_value = None if scenario == 'service' else 0
                    own['mib'] = 11 if scenario == 'memory' else 10
                    probe.return_value = 8 if scenario == 'listener' else None
                    live.inv.failure = dict(code=7) if scenario == 'shutdown' else None
                    result = live._release_record()
                    self.assertFalse(result['returned'] and result['monitor_ok'])

    def test_device_loss_during_shutdown_still_halts_and_records(self):
        live = self.live
        live.uid = 'own'
        live.proc = Mock()
        live.proc.poll.return_value = 0
        live.owner = dict(pid=1)
        live.inv = Mock(failure=dict(code=7), read=Mock(side_effect=device.Stop('device_query_error')))
        live.watch = SimpleNamespace(guard=nullcontext(), phase='active', stage='generation',
                                     known={1, 2}, bound={1, 2}, dead={1, 2}, draining={}, rows=[],
                                     error='device_query_error', finish=Mock(), worker=Mock(ident=1))
        with (patch.object(local, 'listener', return_value=None), patch.object(jobs, 'halt') as halt,
              patch.object(guard10, '_save') as save):
            with self.assertRaises(device.Stop):
                live.close()
        halt.assert_called_once_with(live.proc, live.owner, None, 18)
        live.inv.close.assert_called_once()
        live.watch.finish.assert_called_once()
        release = save.call_args.args[1]
        self.assertFalse(release['returned'] or release['monitor_ok'])
        self.assertTrue(release['port_free'] and release['pins_exited'] and release['service_exited'])
        self.assertEqual(release['nvml_failure']['code'], 7)
