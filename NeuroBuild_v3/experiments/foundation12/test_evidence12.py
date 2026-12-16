import json
import unittest

from evidence12 import check_numbers
from stats12 import score, summary
from test_stats12 import mock
from truth12 import table


class SavedNumbers(unittest.TestCase):
    def test_recount_and_invalid_rows(self):
        records = mock()
        records['f1-a-101-A']['text'] = '[]'
        records['f2-b-202-B']['text'] = json.dumps(dict(base=0, align='center', offset=360, size=0))
        truth = table()
        rows = score(records, truth)
        totals, counts = check_numbers(rows, truth)
        self.assertEqual(totals['primary']['A'], [468, 455])
        self.assertEqual(totals['moved']['B'], [144, 140])
        self.assertEqual(totals['primary']['C'], [468, 468])
        self.assertEqual(counts['B']['by_family17'], [3,2,3,3,3,3])
        sums = summary(rows)['arms']
        for a, metrics in counts.items():
            for field, count in metrics.items():
                self.assertEqual(count, sums[a][field])

    def test_shift_anchor_and_matching(self):
        truth = table()
        rows = score(mock(), truth)
        record = next(r for r in rows if r['key'] == 'f5-b-101-C')
        record['states']['x_p29']['base'] += 29
        with self.assertRaisesRegex(ValueError, 'anchor'):
            check_numbers(rows, truth)
        record['states']['x_p29']['base'] -= 29
        record['states']['start']['ok'] = False
        with self.assertRaisesRegex(ValueError, 'endpoint'):
            check_numbers(rows, truth)
