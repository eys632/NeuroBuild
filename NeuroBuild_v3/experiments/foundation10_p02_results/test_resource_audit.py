import unittest

import resource_audit as ra


class Samples(unittest.TestCase):
    def test_counter_weighted_cpu(self):
        rows = [dict(mono_ns=i*10**9, wall_ns=i*10**9, total=t, idle=v, available_kib=1024**2)
                for i, (t, v) in enumerate([(0, 0), (100, 80), (400, 200)])]
        self.assertEqual(ra.usage(rows)["overall_busy_pct"], 50)
        rows[-1]["idle"] = 70
        with self.assertRaises(ValueError):
            ra.usage(rows)

    def test_after_response_utilization_not_counted(self):
        times = {"pilot": dict(phase="pilot", positive_samples=2, http_s=2, before_s=1, after_s=5),
                 "first": dict(phase="natural", positive_samples=0, http_s=.05, before_s=.2, after_s=.2),
                 "second": dict(phase="natural", positive_samples=5, http_s=.9, before_s=.1, after_s=.1)}
        stats = ra.stages(times)
        self.assertEqual(stats["natural"]["n"], 2)
        self.assertEqual(stats["natural"]["positive_calls"], 1)
        self.assertEqual(stats["natural"]["positive_samples"], 5)

    def test_reject_gap_and_unexplained_use(self):
        runner = {"parent": 12, "pid": 14}
        resident = dict(initial={"local": dict(index=0, mib=10), "peer": dict(mib=7)},
                        child=dict(pid=12), device_line="local", runner=runner,
                        backend="CUDA", layers=65, context=16384, quantization="Q4_K_M", digest="demo")

        def row(t):
            return dict(start_ns=t, device_start_ns=t+1, device_ns=t+2, at_ns=t+3, loaded=True,
                        ps=[dict(details=dict(quantization_level="Q4_K_M"), digest="demo", context_length=16384)],
                        util=20, runner=runner, owners=[runner],
                        devices={"local": dict(index=0, compute={"14": 5}, util=20, mib=15),
                                 "peer": dict(compute={}, mib=7)})

        self.assertEqual(ra.check_samples([row(0), row(100)], resident)["resident"], 2)
        with self.assertRaises(ValueError):
            ra.check_samples([row(0), row(ra.NS+1)], resident)
        changed = row(100)
        changed["devices"]["peer"]["compute"]["14"] = 1
        with self.assertRaises(ValueError):
            ra.check_samples([row(0), changed], resident)
