"""Offline unit tests only. Archive tests require the local, private 16 release."""
from copy import deepcopy
from unittest import TestCase, skipUnless
from .repair import (Archive,OLD,KEYS,AUX,ARMS,prepare,payload,core,prior,read)
from .repair_feedback import subtract, transpose_rotate, feedback
from .repair_audit import audit
from .repair_score import evaluate, verdict, summarize, compare


class VectorTests(TestCase):
    def test_direction_translation_and_non_rigid(self):
        matrix = [[0,-1,0,80],[1,0,0,-7],[0,0,1,.3],[0,0,0,1]]
        self.assertEqual(transpose_rotate(matrix,[0,1,0]),[1,0,0])
        self.assertEqual(subtract([0,-.2],[.1,0]),[-.1,-.2])
        with self.assertRaises(ValueError):
            subtract([2],[1,2])
        matrix[0][1] = 2
        with self.assertRaises(ValueError):
            transpose_rotate(matrix,[0,1,0])

    def test_lost_conditions_and_same_geometry(self):
        old = dict(candidate='x',mesh='g',flags={'A':True,'B':False},norm_m=.5)
        new = dict(old,candidate='y',flags={'B':True},norm_m=.1)
        self.assertEqual(compare(old,new),dict(lost=['A'],gained=['B'],trend='down',
                                                sameness='same_mesh'))
        self.assertEqual(compare(old,old)['sameness'],'same_ifc')


@skipUnless((OLD/'sealed.json').exists(), 'local experiment 16 evidence required')
class ReplayTests(TestCase):
    def setUp(self):
        self.archive = Archive()

    def test_unchanged_forks(self):
        module = evaluate.previous.scorer()
        for key in (*KEYS,AUX):
            p = prepare(self.archive,key)
            original, extended = [deepcopy(payload(p,a)) for a in ARMS]
            added = extended.pop('measured_residuals')
            self.assertEqual(extended,original)
            self.assertNotIn('"goal"',core.compact(added))
            self.assertNotIn('code_tail',core.compact(added))
            if key!=AUX:
                body = list(self.archive.calls(key))[1][2]
                self.assertEqual(core.compact(original),body['messages'][1]['content'])
                self.assertEqual(p['system'],body['messages'][0]['content'])
            file = OLD/'views'/(p['origin']+'-1')/'measured.json'
            initial = summarize(p,verdict(module,p,read(file)),read(file))
            self.assertIn(initial['outcome'],('failed','partial'))
            for arm in ARMS:
                total = len(p['system'].encode())+len(core.compact(payload(p,arm)).encode())
                self.assertLessEqual(total+256+p['num_predict'],core.OPTIONS['num_ctx'])
            with self.assertRaises(ValueError):
                payload(p,'unexpected')

    def test_unbound_or_changed_identities_rejected(self):
        data = self.archive.result(KEYS[0])
        rec = data['attempts'][0]
        _,_,v = prior.verifier.assess(data['intent'],rec)
        for field in ('original','candidate','origin'):
            forged = deepcopy(v)
            forged['checks'][0]['observed'][field] = 'wrong'
            with self.assertRaises(ValueError):
                feedback(data['intent'],rec,forged,.001)
        with self.assertRaises(ValueError):
            feedback(dict(data['intent'],request='not the same'),rec,v,.001)

    def test_gap_direction_and_alignment_are_distinct(self):
        plus,minus = [prepare(self.archive,k)['increment'] for k in KEYS[2:4]]
        for pack, shift in ((plus,0),(minus,.35)):
            rows = {r['metric']:r for r in pack['constraints']}
            self.assertEqual(rows['aligned']['correction'],[2.25])
            self.assertEqual(rows['gap']['axis_shift'],[shift])
            self.assertEqual(rows['gap']['state'],'conflict')
            self.assertIsNone(rows['gap']['clear_strip'])

    def test_raw_trace(self):
        trace = audit(self.archive)
        boxes = [item for row in trace['rows'] for item in row['checks']
                 if item['metric']=='center' and row['key'] in KEYS[:2]]
        self.assertEqual(len(boxes),10)
        self.assertTrue(all(x['error']==x['half'] for x in boxes))
        self.assertTrue(all(x['origin']==x['min'] for x in boxes))
        alignment = [row for row in trace['calls'] if row['key'] in KEYS[2:4]]
        self.assertEqual(len(alignment),4)
        self.assertTrue(all(row['delta_centers_a_to_b'][0][1]==-2.25 for row in alignment))
        self.assertEqual(sum(c['excerpt_only'] for c in trace['calls']),2)
