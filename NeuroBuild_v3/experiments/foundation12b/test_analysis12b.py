"""Offline, synthetic end-to-end cases. No stored responses."""
import json
import unittest

import paths12b
import stats12
import truth12
from controls12 import normal
from analysis12b import analyze, derive, schedule, diagnose, verify_rows


class Analysis(unittest.TestCase):
    def setUp(self):
        self.truth = truth12.table()
        self.public = {f+i: dict(inputs={k:v for k,v in states['start']['inputs'].items() if k!='S'})
                       for f, pair in self.truth.items() for i, states in pair.items()}
        self.records = {}
        for s in schedule():
            key = str(s['family'])+s['intent']
            self.records[s['key']] = dict(text=json.dumps(normal(key, s['arm'])), state='confirmed',
                                          stage='ok', response_sha='mock', request_sha='mock')

    def test_multiple_omissions_and_split(self):
        self.records['f1-b-202-A']['text'] = '{"align":"min","offset":-195-K,"base":S+W,"size":K}'
        self.records['f1-a-202-C']['text'] = '{"align":"min","offset":45,"base":"frame.center","size":K}'
        self.records['f2-b-303-C']['text'] = json.dumps(dict(normal('2b','C'), offset=-360))
        self.records['f1-b-101-B']['text'] = json.dumps(dict(normal('1b','B'), size='1/0'))
        original = stats12.score(self.records, self.truth)
        verify_rows(original, self.truth)
        manifest = derive(self.records, self.public)
        self.assertEqual(len(manifest['f1-b-202-A']['insertions']), 6)
        data, totals = analyze(self.records, self.truth, original, manifest)
        self.assertEqual(totals['quoted']['arms']['A']['pairs17'], 18)
        self.assertEqual(totals['quoted']['arms']['B']['pair_classes']['numeric'], 1)
        self.assertEqual(totals['official']['arms']['C']['pair_classes']['format'], 1)
        self.assertEqual(totals['quoted']['arms']['C']['pair_classes']['position'], 2)
        self.assertEqual(totals['alternatives']['original']['C']['all17']['by_kind']['sign'], 1)
        self.assertEqual(totals['alternatives']['new']['C']['all17']['by_kind']['align'], 1)
        self.assertEqual(len(data['alternatives']), 2)
        self.assertEqual(len(data['pairs']), 54)
        manifest['f2-b-303-C']['body'] += ' '
        with self.assertRaises(ValueError):
            analyze(self.records, self.truth, original, manifest)

    def test_multiple_solutions_not_double_counted(self):
        option = dict(initial=True, final=True, moved=True, all17=True,
                      available17=True, unchanged=False, point_check=dict(agrees=True))
        counts = diagnose({'x':[dict(option,kind='align'), dict(option,kind='base')]})['all17']
        self.assertEqual((counts['union'],counts['overlap'],counts['remaining']), (1,1,[]))

    def test_bad_envelope_rejected(self):
        self.records[next(iter(self.records))]['stage'] = 'truncated'
        with self.assertRaises(ValueError):
            derive(self.records, self.public)
