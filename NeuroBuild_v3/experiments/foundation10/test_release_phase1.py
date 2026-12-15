"""Pure release comparisons. No equipment fixture, clock, process or live adapter."""

import unittest

if __package__:
    from .release10 import _summary
else:
    from release10 import _summary


def sample():
    return dict(host=dict(cpu_busy_pct=10, cpu_ticks=5, total_kib=100, available_kib=60),
                cad_free=[True, True], processes=dict(cad=[], service=[]),
                listener=None, devices={k: dict(graphics=[], compute={}, mib=8, util=0)
                                        for k in ("first", "second")}, uid="first", kst="start")


def record(**change):
    return {**dict(returned=True, monitor_ok=True, samples=7, pending=None, remaining=[]), **change}


class ReleaseEvidence(unittest.TestCase):
    def test_no_service_after_calibration_abort(self):
        final = sample()
        final["kst"] = "end"
        final["host"].update(cpu_busy_pct=95, available_kib=1)
        result = _summary(sample(), final, [])
        self.assertTrue(result["returned"])
        self.assertIsNone(result["monitor_ok"])
        self.assertEqual(result["monitor_status"], "unused")
        self.assertEqual((result["start_kst"], result["end_kst"]), ("start", "end"))

    def test_monitor_and_return_are_distinct(self):
        healthy = _summary(sample(), sample(), [record(), record()])
        self.assertTrue(healthy["monitor_ok"] and healthy["returned"])
        incomplete = _summary(sample(), sample(), [record(monitor_ok=False)])
        self.assertTrue(incomplete["returned"])
        self.assertFalse(incomplete["monitor_ok"])
        missing = _summary(sample(), sample(), [record(returned=None, monitor_ok=None, samples=None)])
        self.assertFalse(missing["returned"])
        self.assertEqual(missing["status"], "indeterminate")

    def test_residual_activity(self):
        for kind in ("cad", "service"):
            final = sample()
            final["processes"][kind] = [3]
            self.assertFalse(_summary(sample(), final, [])["returned"])
        for edit in (dict(listener=3), dict(cad_free=[False, True])):
            self.assertFalse(_summary(sample(), {**sample(), **edit}, [])["returned"])
        for attempt in (record(remaining=[4]), record(returned=False)):
            self.assertFalse(_summary(sample(), sample(), [attempt])["returned"])

    def test_both_devices_and_identifiers_must_match(self):
        for name in ("first", "second"):
            final = sample()
            del final["devices"][name]
            self.assertEqual(_summary(sample(), final, [])["status"], "indeterminate")
            for change in ({"mib": 9}, {"graphics": [2]}, {"compute": {"4": 1}}):
                final = sample()
                final["devices"][name].update(change)
                result = _summary(sample(), final, [record()])
                self.assertFalse(result["returned"])
                self.assertFalse(result["devices_returned"])


if __name__ == "__main__":
    unittest.main()
