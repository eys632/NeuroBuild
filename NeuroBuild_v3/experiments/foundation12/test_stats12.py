import json
import unittest

import paths12
from controls12 import normal
from schedule12 import schedule
from stats12 import score, summary
from truth12 import table


def mock():
    return {s['key']: dict(state='confirmed', stage='ok', request_sha='0', response_sha='1',
            text=json.dumps(normal(str(s['family'])+s['intent'], s['arm']))) for s in schedule()}


class Metrics(unittest.TestCase):
    def test_matched_discordance_and_movement(self):
        data = mock()
        for key in ('f1-a-101-A', 'f2-b-101-C'):
            data[key]['text'] = 'not-json'
        data['f1-a-101-C']['text'] = json.dumps(dict(base='world.zero', align='min',
                                                  offset='W/2-405-K', size='K'))
        rows = score(data, table())
        d = summary(rows)
        contrast = d['comparisons']['final']['pair']['CA']
        self.assertEqual((contrast['recovered'], contrast['lost']), ([(1, 101)], [(2, 101)]))
        self.assertEqual(d['arms']['C']['pairs17'], 16)
        self.assertEqual(d['arms']['C']['pairs'], 17)
        self.assertEqual(d['arms']['C']['omit'], [14, 15, 14, 14, 14, 14])
        self.assertEqual(d['arms']['C']['zero_min'], 1)
        self.assertEqual(d['arms']['C']['move_loss'], 1)
        self.assertEqual(d['arms']['B']['all17'], 36)
        with self.assertRaises(ValueError):
            summary(rows[:-1])

    def test_cancellation_and_wrong_origin(self):
        data = mock()
        for key in data:
            if key.endswith('-A'):
                data[key]['text'] = '{}'
        data['f5-b-101-C']['text'] = json.dumps(dict(base='frame.min', align='max', offset='420-S', size='T+40'))
        data['f1-a-101-B']['text'] = json.dumps(dict(base='W/2', align='max', offset=46, size='K'))
        rows = score(data, table())
        self.assertIsNone(summary(rows)['arms']['A']['retention'])
        c = next(r for r in rows if r['key']=='f5-b-101-C')
        self.assertTrue(c['all17'] and c['cancel_s'] and c['uses_s'] == ['offset'])
        b = next(r for r in rows if r['key']=='f1-a-101-B')
        self.assertTrue(b['constant'] and b['size_only'] and b['delta_after_miss'])
        self.assertFalse(b['initial'])
        data['f1-a-101-B']['state'] = 'uncertain'
        with self.assertRaisesRegex(ValueError, 'technical hold'):
            score(data, table())
