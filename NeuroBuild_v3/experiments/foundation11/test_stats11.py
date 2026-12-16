import unittest

import paths11
from grade11 import grade
from schedule11 import schedule
from stats11 import measurements, summary
from truth11 import table


class Tallies(unittest.TestCase):
    def test_fixed_and_legitimate_constant(self):
        response = '{"start":450,"size":60}'
        for intent in 'ab':
            states = table()['2'][intent]
            verdict = grade(response, 'A', 'X', states)
            obs = measurements(states, verdict)
            self.assertEqual(obs['fixed_all'], intent == 'a')
            self.assertEqual(obs['fixed_any'], intent == 'a')
            self.assertEqual(obs['component'], 'pass' if intent == 'b' else 'size_only')
            self.assertNotIn('yx', obs['fixed_states'])

    def test_counterfactual(self):
        rows = []
        for s in schedule():
            win = (s['family'], s['arm']) in {(1, 'A'), (2, 'B'), (3, 'A'), (3, 'B'), (4, 'D')}
            rows.append(dict(**s, format_ok=win, initial=win, final=win, lost=False, evaluable=win,
                             fixed_any=False, fixed_all=False, change_required=True, component='test',
                             choices=None, tokens_in=None, tokens_out=None, latency_ms=None))
        result = summary(rows)
        self.assertIsNone(result['arms']['C']['retention'])
        self.assertEqual(3, result['pair']['BA']['both'])
        self.assertEqual(3, len(result['pair']['BA']['lost']))
        self.assertEqual(3, len(result['pair']['BA']['recovered']))
        self.assertEqual(9, result['pair']['BA']['neither'])
        self.assertEqual(3, result['pair']['interaction']['delta'])
        self.assertEqual(6, result['individual']['interaction']['delta'])
        self.assertEqual([3, 6, 3, 6, 6, 6], result['arms']['A']['omit'])
        with self.assertRaises(ValueError):
            summary(rows[1:])
