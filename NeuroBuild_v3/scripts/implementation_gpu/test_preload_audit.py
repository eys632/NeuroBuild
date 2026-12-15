"""Offline lineage reconciliation. All process identities and times are synthetic."""

import unittest

import device
from preload_audit import processes


class Reconciliation(unittest.TestCase):
    def setUp(self):
        root = dict(pid=21, parent=10, ticks=1, exe="service")
        child = dict(pid=22, parent=21, ticks=2, exe="runner")
        self.detail = dict(child=root, runner=child)
        self.events = [dict(event="clock", hz=100, supervisor=dict(pid=10))]
        for info, t in [(root, 10), (child, 20)]:
            self.events.append(dict(event="pin", identity=info, pidfd=t, confirmed_ns=t,
                                    wall_ns=100+t, mono_ns=t+1, boot_ns=t, stage="preload"))
        for pid, t in [(22, 50), (21, 55)]:
            self.events.append(dict(event="exit_confirmed", pid=pid, mono_ns=t))
        self.events.append(dict(event="closed", pinned=2, exited=2))
        self.rows = [dict(phase="release", retiring=[child],
                          missing=[dict(pid=22, previously_owned=True, exit_confirmed_ns=45)]), {}]
        self.samples = [dict(device_start_ns=30, device_ns=35, compute={"22": 12}),
                        dict(device_start_ns=60, device_ns=65, compute={})]

    def read(self):
        return processes(self.events, self.rows, self.samples, self.detail)

    def test_bound_exit_and_next_clear(self):
        service, runner = self.read()
        self.assertNotIn("clear_ns", service)
        self.assertEqual(runner["first_gpu_ns"], 35)
        self.assertEqual(runner["exit_seen_ns"], 45)
        self.assertEqual(runner["clear_ns"], 65)

    def test_late_pin_and_missing_exit(self):
        self.samples[0]["device_start_ns"] = 19
        with self.assertRaisesRegex(device.Stop, "early binding"):
            self.read()
        self.events.pop(-2)
        with self.assertRaisesRegex(device.Stop, "incomplete lineage"):
            self.read()

    def test_no_retirement_during_generation_or_for_unknown_owner(self):
        self.rows[0]["phase"] = "active"
        with self.assertRaisesRegex(device.Stop, "unverified retirement"):
            self.read()
        self.rows[0]["phase"] = "loading"
        self.rows[0]["missing"][0]["previously_owned"] = False
        with self.assertRaisesRegex(device.Stop, "unverified retirement"):
            self.read()

    def test_return_requires_new_inventory_after_exit(self):
        self.samples[1]["device_start_ns"] = 44
        with self.assertRaisesRegex(device.Stop, "retirement gap"):
            self.read()
        self.samples[1]["compute"]["22"] = 12
        with self.assertRaisesRegex(device.Stop, "uncleared"):
            self.read()
