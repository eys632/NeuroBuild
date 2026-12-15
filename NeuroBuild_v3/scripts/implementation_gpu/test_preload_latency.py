"""Synthetic timestamps only."""
import json
from pathlib import Path
import unittest
from unittest.mock import patch

if __package__:
    from . import preload_latency as audit
else:
    import preload_latency as audit


def sample(ms, trial=1):
    return dict(zip(audit.CLOCKS, ((ms+k)*audit.MS for k in (0, 2, 5, 9))), trial=trial)


class Latency(unittest.TestCase):
    def setUp(self):
        self.old = b"".join(json.dumps(sample(i*300)).encode()+b"\n" for i in range(17))
        fixture = patch.object(audit, "small", return_value=self.old)
        self.read = fixture.start()
        self.addCleanup(fixture.stop)
        self.path = Path("synthetic")

    def test_no_gap_across_trials(self):
        doc = audit.compare(self.path, [sample(0), sample(200), sample(5000, 2), sample(5201, 2)])
        self.assertEqual(doc["historical"]["gap_ms"]["over_200ms"], 16)
        self.assertEqual(doc["nvml"]["gap_ms"], dict(n=2, min=200, median=200.5, max=201, over_200ms=1))
        self.assertEqual(doc["nvml"]["query_ms"]["median"], 3)
        self.assertEqual(doc["nvml"]["post_ms"]["max"], 4)

    def test_corrupt_or_incomplete(self):
        for seq in ([], [sample(0)], [sample(0), sample(9), sample(20, 2)],
                    [sample(0), sample(1)], [sample(0), sample(1001)], [sample(0), {}],
                    [sample(0), dict(sample(40), trial=True)], [sample(0), dict(sample(40), device_ns=1)]):
            with self.assertRaises(ValueError):
                audit.compare(self.path, seq)
        self.read.return_value = self.old[:-1]
        with self.assertRaises(ValueError):
            audit.compare(self.path, [sample(0), sample(1000)])
