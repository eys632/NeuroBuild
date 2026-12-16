import copy
import json
import unittest

from evidence11 import check_numbers
from controls11 import DIRECT, RELATION
from schedule11 import schedule
from stats11 import score, summary
from truth11 import table


class Recount(unittest.TestCase):
    def test_recovery_and_tampering(self):
        records = {}
        truth = table()
        for s in schedule():
            obj = (DIRECT if s['arm'] in 'AC' else RELATION)[s['family'], s['intent']]
            content = json.dumps(obj) if s['arm'] != 'A' else 'bad'
            records[s['key']] = dict(text=content, stage='ok', state='confirmed', request_sha='a', response_sha='b')
        rows = score(records, truth)
        result = summary(rows)
        self.assertEqual(result['pair']['BA']['delta'], 18)
        self.assertEqual(result['pair']['interaction']['delta'], -18)
        self.assertEqual(check_numbers(rows, truth), {k: v['by_family'] for k, v in result['arms'].items()})
        for field in ('size', 'lo', 'hi', 'offset', 'base'):
            damaged = copy.deepcopy(rows)
            row = next(r for r in damaged if r['arm'] == 'B')
            row['states']['home1'][field] += 1
            with self.assertRaises(ValueError):
                check_numbers(damaged, truth)
        records[rows[0]['key']]['state'] = 'uncertain'
        with self.assertRaisesRegex(ValueError, 'technical hold'):
            score(records, truth)

    def test_origin_residual_can_disappear_on_edit(self):
        from grade11 import grade
        from residuals11 import errors
        from stats11 import measurements

        truth = table()['2']
        # One synthetic expression for both requests, with the same initial residual.
        for intent in 'ab':
            states = truth[intent]
            result = grade('{"start":"L-390","size":60}', 'A', 'X', states)
            row = dict(family=2, **result, **measurements(states, result))
            before = copy.deepcopy(row)
            flags = errors(row, states)
            self.assertEqual(row, before)
            self.assertFalse(row['final'])
            self.assertTrue(flags['initial_opposite'])
            self.assertEqual(flags['opposite_origin'], intent == 'a')
