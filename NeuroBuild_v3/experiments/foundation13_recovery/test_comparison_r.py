"""Offline policy comparisons on synthetic commands, without a journal or service."""
from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import paths_r
import comparison_r as comparison
from controls13 import normal
import partial13
from schedule13 import schedule
from truth13 import specs, table


def examples():
    data = {}
    for slot in schedule():
        f, i, arm, key = (slot[k] for k in ('family', 'intent', 'arm', 'key'))
        value = normal(f, i, arm)
        if slot['seed'] == 101:
            if (f, i) == (1, 'a') or key == 'f10-a-101-B':
                value = normal(f, i, 'D')
            elif key == 'f2-a-101-A':
                value = dict(normal(f, i, 'D'), offset=-419)
            elif key == 'f3-a-101-A':
                value = dict(normal(f, i, 'D'), offset='240+0/(1184-U)')
            elif key == 'f4-b-101-D':
                value['offset'] = -659
            elif key == 'f6-a-101-A':
                value['offset'] = 420
            elif key == 'f8-a-101-A':
                value['offset'] = 129
            elif key == 'f12-a-101-B':
                value['offset'] = -280.0
            elif key == 'f12-b-101-B':
                value['offset'] = '-620'
        text = json.dumps(value, sort_keys=key == 'f7-b-101-A')
        data[key] = dict(state='confirmed', stage='ok', text=text,
                         request_sha=sha256(key.encode()).hexdigest(),
                         response_sha=sha256(json.dumps({'content': text}).encode()).hexdigest())
    return data


class Comparison(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.bundle = dict(truth=table(), specs=specs())
        cls.full = examples()
        cls.prefix = dict(list(cls.full.items())[:95])
        cls.old = partial13.score_observed(cls.prefix, cls.bundle)
        cls.rows = comparison.rescore(cls.bundle, cls.prefix, cls.old)
        cls.by_key = {r['key']: r for r in cls.rows}
        cls.summary = comparison.describe(cls.rows, cls.bundle)

    def test_same_response_two_menus(self):
        for row in self.rows:
            self.assertEqual(row['text'], self.prefix[row['key']]['text'])
            self.assertEqual(row['text_sha'], sha256(row['text'].encode()).hexdigest())
            if row['arm'] == 'D' or row['original']['format_ok']:
                self.assertEqual(row['original'], row['expanded'])
        self.assertEqual(self.summary['violations'],
                         dict(recovered=3, coordinates=1, format_or_calculation=1))
        self.assertTrue(self.by_key['f1-a-101-A']['expanded']['final'])
        self.assertEqual(self.by_key['f10-a-101-B']['outcome'], 'recovered')
        coordinate = self.by_key['f2-a-101-A']
        self.assertEqual(coordinate['outcome'], 'coordinates')
        self.assertFalse(coordinate['original']['format_ok'])
        self.assertTrue(coordinate['expanded']['available'])
        self.assertFalse(coordinate['expanded']['initial'])
        unavailable = self.by_key['f3-a-101-A']['expanded']
        self.assertTrue(unavailable['initial'])
        self.assertFalse(unavailable['available'])
        self.assertEqual(unavailable['first'], 'U')
        self.assertIsNone(self.by_key['f6-a-101-A']['outcome'])

    def test_equivalence_has_separate_denominators(self):
        blocks = self.summary['blocks']
        self.assertEqual(len(blocks), 23)
        self.assertNotIn('8b-101', blocks)
        self.assertEqual(self.summary['difference'], ['1a-101'])
        self.assertEqual(set(self.summary['identical'])-set(self.summary['all_valid_identical']),
                         {'1a-101'})
        self.assertFalse(blocks['7b-101']['raw'])  # same object in different key order
        self.assertTrue(blocks['7b-101']['typed_object'])
        self.assertTrue(blocks['12a-101']['object'])  # -280 and -280.0
        self.assertFalse(blocks['12a-101']['typed_object'])
        self.assertFalse(blocks['12a-101']['offset_type'])
        self.assertFalse(blocks['12b-101']['object'])  # numeric string
        self.assertTrue(blocks['12b-101']['location'])
        self.assertFalse(blocks['2a-101']['comparisons']['A']['location'])
        self.assertIsNone(blocks['3a-101']['comparisons']['A']['location'])
        failed = self.by_key['f3-a-101-A']
        self.assertIsNone(comparison.equivalence(failed, failed)['location'])
        malformed = dict(text='{', expanded=dict(format_ok=False, available=False, expression=None))
        check = comparison.equivalence(malformed, malformed)
        self.assertTrue(check['raw'])
        self.assertIsNone(check['object'])
        self.assertIsNone(check['location'])

    def test_json_equality_independent_of_menu_and_scalar_evaluation(self):
        def unavailable(body):
            return dict(text=body, expanded=dict(format_ok=False, available=False, expression=None))

        left = unavailable('{"base":"unknown", "align":"min", "offset":"bad/0"}')
        right = unavailable('{"offset":"bad/0","align":"min","base":"unknown"}')
        result = comparison.equivalence(left, right)
        self.assertFalse(result['raw'])
        self.assertTrue(result['object'] and result['typed_object'])
        self.assertIsNone(result['location'])
        for invalid in ('1,"offset":1', 'NaN', '1e999', 'true', '[]'):
            body = unavailable('{"base":"world.zero","align":"min","offset":'+invalid+'}')
            self.assertIsNone(comparison.equivalence(body, body)['object'])

    def test_support_and_decomposition(self):
        for mode in comparison.MODES:
            singles, pairs = comparison.tables(self.rows, mode)
            for a in 'ABCD':
                self.assertEqual(len(singles[a]), 23)
                self.assertNotIn((8, 'b', 101), singles[a])
                self.assertIn((8, 'a', 101), singles[a])
                self.assertEqual(set(pairs[a]), {(f, 101) for f in range(1, 13) if f != 8})
        steps = self.summary['decomposition']
        self.assertEqual(steps['menu']['recovered'], [(1, 101)])
        self.assertEqual(steps['residual']['recovered'], [(2, 101), (3, 101), (6, 101)])
        self.assertEqual(steps['residual']['lost'], [(4, 101)])
        self.assertEqual([steps[k]['delta'] for k in ('total', 'menu', 'residual')], [3, 1, 2])
        joined = comparison.rescore(self.bundle, self.full, self.old)
        self.assertEqual(joined[:95], self.rows)
        self.assertEqual((joined[95]['key'], joined[95]['source']), ('f8-b-101-D', 'r01'))
        summary = comparison.describe(joined, self.bundle)
        self.assertEqual(len(summary['blocks']), 72)
        self.assertEqual(summary['decomposition']['total']['n'], 36)
        self.assertIn((8, 101), summary['decomposition']['total']['recovered'])
        self.assertEqual(summary['audit']['expanded']['individual']['DA']['n'], 72)

    def test_tampered_or_unconfirmed_prefix_is_rejected(self):
        key = next(iter(self.prefix))
        for field, value in [('text', self.prefix[key]['text']+' '), ('response_sha', 'f'*64),
                             ('request_sha', '0'*64), ('stage', 'truncated'), ('state', 'uncertain')]:
            changed = deepcopy(self.prefix)
            changed[key][field] = value
            with self.assertRaises(ValueError):
                comparison.rescore(self.bundle, changed, self.old)
        changed = deepcopy(self.old)
        changed[0]['before'] = '0'*64
        with self.assertRaises(ValueError):
            comparison.rescore(self.bundle, self.prefix, changed)
        with self.assertRaises(ValueError):
            comparison.rescore(self.bundle, dict(reversed(list(self.prefix.items()))), self.old)


if __name__ == '__main__':
    unittest.main()
