"""Offline evidence accounting tests."""
import unittest

from tables09 import aggregate_tables,classify,collect_states,plain,probes
from telemetry09 import busy,stats
from test_summary09 import assignments,ledger,summary,usage


class TestTables(unittest.TestCase):
    def test_bad_or_missing_evidence(self):
        self.assertEqual(probes({},'d')['effect'],'unreached')
        probe = {'states':{'d_plus':dict(effect='unchanged')}}
        self.assertEqual(probes(probe,'d')['effect'],'uninterpretable')
        probe['states']['d_minus'] = dict(effect='changed')
        self.assertEqual(probes(probe,'d')['effect'],'changed')
        self.assertEqual(plain('  =BAD()'),"'  =BAD()")
        self.assertEqual(plain(-6),-6)

    def test_unreached(self):
        steps = list(collect_states({'case':'slotmid'},{}))
        self.assertEqual(len(steps),17)
        self.assertEqual(sum(row[3] for row in steps),4)
        self.assertFalse(any(row[-1] for row in steps))
        row = dict(stage='definition',success=False,errors={'R':'definition','G':'skipped'})
        self.assertNotEqual(classify(row,'unsafe reference'),classify(row,'definition keys'))
        row.update(stage='truncated')
        self.assertEqual(classify(row,'unsafe reference'),'출력 한도')

    def test_aggregate(self):
        t = aggregate_tables(summary(assignments()),usage(ledger()))
        self.assertEqual(len(t['performance']),8)
        self.assertEqual(len(t['families']),48)
        self.assertEqual(sum(a['calls'] for a in t['performance']),396)
        self.assertEqual(sum(a['n_individual'] for a in t['performance']),288)

    def test_cpu(self):
        self.assertEqual(busy(dict(total=10,idle=4),dict(total=30,idle=19)),25)
        self.assertEqual(stats(range(1,21))['p95'],19)
        with self.assertRaises(ValueError):
            busy(dict(total=10,idle=4),dict(total=10,idle=4))


if __name__=='__main__':
    unittest.main()
