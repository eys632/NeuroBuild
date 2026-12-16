"""Interrupted-study tests use invented submissions only. No service or journal writes."""
import csv
import io
import json
import unittest
from copy import deepcopy

import paths13
from controls13 import normal
from partial13 import MODES, score_observed, summary, schedule, encode
from scene_seal import scene_data
from export13 import verify, render, tables
from geometry13 import check_geometry


class Partial(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.bundle = json.loads(encode(scene_data()))
        cls.records = {s['key']:dict(state='confirmed', stage='ok',
                        text=json.dumps(normal(s['family'], s['intent'], s['arm'])))
                       for s in schedule()[:95]}
        cls.rows = score_observed(cls.records, cls.bundle)
        cls.totals = {k:summary(cls.rows,k) for k in MODES}

    def test_prefix_and_missing(self):
        total = self.totals['official']
        self.assertEqual(total['matched'], dict.fromkeys('ABCD',11))
        self.assertEqual(total['arms']['A']['pairs'],12)
        self.assertEqual(total['arms']['D']['pair_n'],11)
        self.assertIsNone(total['arms']['D']['by_family'][7])
        self.assertEqual(total['individual']['DA']['n'],23)
        self.assertEqual(total['pairs']['DA']['n'],11)
        self.assertEqual(total['by_type']['control']['contrasts']['DA']['n'],2)
        self.assertEqual(total['blocks']['not_sent'],1)
        self.assertEqual(total['omit']['1']['DA']['n'],10)
        with self.assertRaises(ValueError):
            score_observed(dict(list(self.records.items())[:-1]), self.bundle)
        with self.assertRaises(ValueError):
            score_observed({**self.records, 'f8-b-101-D':{}}, self.bundle)

    def test_quote_no_imputation(self):
        records = deepcopy(self.records)
        records['f1-a-101-A']['text'] = '{"base":"frame.min","align":"min","offset":U+180}'
        rows = score_observed(records, self.bundle)
        summaries = {m:summary(rows,m) for m in MODES}
        checked = verify(rows,self.bundle,summaries)
        self.assertEqual(checked['quoted']['passed'],1615)
        self.assertEqual(checked['official']['measured'],1598)
        self.assertEqual(summaries['official']['pairs']['DA']['recovered'],[1])
        rows[0]['patch'][0] += 1
        with self.assertRaises(ValueError):
            verify(rows,self.bundle,summaries)

    def test_independent_recount(self):
        rows = deepcopy(self.rows)
        self.assertEqual(verify(rows,self.bundle,self.totals)['official']['successful'],95)
        rows[0]['official']['states']['U']['hi'] += 0.001
        with self.assertRaises(ValueError):
            check_geometry(self.bundle, rows)
        with self.assertRaises(ValueError):
            check_geometry(self.bundle, self.rows[:-1])

    def test_tables(self):
        files = tables(self.bundle,self.rows)
        records = {name:list(csv.DictReader(io.StringIO(raw.decode('utf-8-sig'))))
                   for name,raw in files.items()}
        self.assertEqual(len(records['requests.csv']),95)
        self.assertEqual(len(records['states.csv']),1615)
        self.assertEqual(len(records['pairs.csv']),48)
        missing, = [p for p in records['pairs.csv'] if p['complete']=='False']
        self.assertEqual((missing['family'],missing['arm'],missing['official_pair']),('8','D',''))

    def test_rejected_label_inspection(self):
        from labels13 import labels
        records = deepcopy(self.records)
        key = 'f3-a-101-A'
        records[key]['text'] = json.dumps(normal(3,'a','D'))
        observed = score_observed(records, self.bundle)
        extra = labels(observed, self.bundle)
        self.assertEqual(extra['rejected'][key]['outside'],['base','align'])
        self.assertEqual(extra['arms']['A']['invalid_both'],1)
        self.assertFalse(next(r for r in observed if r['key']==key)['official']['available'])

    def test_html_inert(self):
        rows = deepcopy(self.rows)
        rows[0]['status'] = 'rejected'
        rows[0]['raw'] = '</script><script>danger</script>'
        html = render(self.bundle,rows,self.totals).decode()
        self.assertNotIn(rows[0]['raw'],html)
        self.assertEqual(html.count('<script>'),1)
        payload = json.loads(html.split('id="data">')[1].split('</script>')[0])
        self.assertEqual(payload['rows'][0]['raw'],rows[0]['raw'])
        self.assertEqual(payload['matched']['official']['A'],11)
