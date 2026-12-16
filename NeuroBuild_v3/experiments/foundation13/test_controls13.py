"""Offline coverage and negative checks on the control evidence."""
from collections import Counter
import json
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import controls13
from hand13 import HAND
from truth13 import ORDER


class Controls(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.evidence = controls13.check()
        cls.cases = {(r['family'], r['intent'], r['arm'], r['kind']): r
                     for r in cls.evidence['cases']}

    def test_coverage_schema_and_counts(self):
        counts = dict(normal=96, alternative=96, double_half=96, double_full=96,
                      wrong_span=96, reverse_distance=96, omit_origin=88, follow_frame=8,
                      double_U=24, double_V=24, U_as_V=24, V_as_U=24, fixed_low=96, swapped=96)
        self.assertEqual(self.evidence['counts'], counts)
        self.assertEqual(len(self.cases), len(self.evidence['cases']))
        self.assertEqual(len(self.cases), sum(counts.values()))
        self.assertEqual(self.evidence, json.loads(json.dumps(self.evidence, allow_nan=False)))
        passed = Counter()
        for (f, i, arm, kind), row in self.cases.items():
            self.assertEqual(tuple(row['states']), ORDER)
            self.assertEqual(set(row['expression']), {'base', 'align', 'offset'})
            for name, cell in row['states'].items():
                self.assertEqual(cell['expected'], cell['actual'])
                self.assertEqual(cell['ok'], cell['actual'] == cell['target'])
                if name in HAND[f][i]:
                    self.assertEqual(tuple(cell['target']), HAND[f][i][name])
                passed[kind] += cell['ok']
            self.assertEqual(row['first'] is None, kind in ('normal', 'alternative'))
        for kind, n in counts.items():
            self.assertEqual(self.evidence['state_counts'][kind],
                             {'pass': passed[kind], 'fail': n*17-passed[kind]})

    def test_each_arm_has_distinct_equivalent_solution_and_paired_contrast(self):
        for f in range(1, 13):
            for i in 'ab':
                for arm in 'ABCD':
                    cases = {k: v for (n, j, a, k), v in self.cases.items()
                             if (n, j, a) == (f, i, arm)}
                    normal = controls13.normal(f, i, arm)
                    self.assertEqual(cases['normal']['expression'], normal)
                    self.assertNotEqual(cases['alternative']['expression'], normal)
                    self.assertEqual(normal['base'] == 'frame.joint',
                                     i == 'a' and f % 4 in (1, 3) and arm in 'BD')
                    self.assertEqual(normal['align'] == 'joint',
                                     i == 'a' and f % 4 in (2, 3) and arm in 'CD')
                    swap = cases['swapped']
                    self.assertEqual(swap['expression'],
                                     controls13.normal(f, 'b' if i == 'a' else 'a', arm))
                    for kind in ('fixed_low', 'swapped'):
                        self.assertTrue(cases[kind]['states']['start']['ok'])
                        self.assertTrue(cases[kind]['states']['home']['ok'])
                        self.assertIsNotNone(cases[kind]['first'])
                    self.assertFalse(swap['states'][swap['edit']]['ok'])
                    self.assertIn('follow_frame' if f == 10 else 'omit_origin', cases)
                    self.assertEqual('double_U' in cases, i == 'a' and f % 4 in (1, 3))
                    self.assertEqual('double_V' in cases, i == 'a' and f % 4 in (2, 3))

    def test_double_joint_and_floor_motion(self):
        for arm in 'ABCD':
            def error(f, kind, state):
                row = self.cases[f, 'a', arm, kind]['states'][state]
                return row['actual'][0]-row['target'][0]

            self.assertEqual(error(3, 'double_U', 'U')-error(3, 'double_U', 'start'), 34)
            self.assertEqual(error(3, 'double_V', 'V')-error(3, 'double_V', 'start'), 26)
            self.assertEqual(error(3, 'U_as_V', 'start'), -960)
            self.assertEqual(error(3, 'V_as_U', 'start'), -960)
            self.assertEqual(error(10, 'follow_frame', 'S')-error(10, 'follow_frame', 'start'), 53)
            self.assertEqual(error(10, 'normal', 'S'), 0)

    def test_detect_wrong_boundary_even_if_failure_verdict_agrees(self):
        original = controls13.grade

        def faulty(*args):
            result = original(*args)
            if not result['final']:
                result['states']['all']['hi'] += 1
            return result

        with patch.object(controls13, 'grade', faulty):
            with self.assertRaisesRegex(ValueError, 'control boundary'):
                controls13.check()


if __name__ == '__main__':
    unittest.main()
