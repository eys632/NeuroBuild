"""Adversarial development controls only. No fixtures here are used for inference.
Archived pairs use real remeasured IFCs. Mutations exercise the decision interface, not IFC geometry.
"""
import unittest
from copy import deepcopy
from . import evidence,decision,replay,agent

class TestSelection(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.archive={key:(job,attempt) for key,job,attempt,_,_ in replay.rows()}

    def fixture(self,key='C-4-1'):
        job,r=deepcopy(self.archive[key])
        return job['request'],job['selected_ids'],r

    def relocation(self,vector,request=None):
        text,ids,r=self.fixture()
        d=r['measurement']['details']
        k=ids[0]
        before=d['original']['items'][k]
        after=d['candidate']['items'][k]
        for bound in ['min','max']:
            after[bound]=[x+y for x,y in zip(before[bound],vector)]
        return evidence.inspect(request or text,ids,r)

    def finished(self,item):
        return decision.act(item,dict(action='finish',evidence='Everything matches.'))

    def test_01_name_does_not_certify_shape(self):
        text,ids,r=self.fixture('B-5-1')
        d=r['measurement']['details']
        for k in d['delta']['added']:
            d['candidate']['items'][k]['name']='perfect triangle'
        e=evidence.inspect('삼각형 모양을 만들어줘.',ids,r)
        self.assertFalse(e['observations'])
        self.assertEqual(decision.annotate(e,dict(self_observations=[dict(action='finish')]))['status'],'review')

    def test_02_real_relationship_without_cut(self):
        e=evidence.inspect(*self.fixture('A-3-1'))
        self.assertEqual(e['voids'][0]['removed_volume'],0)
        self.assertEqual(self.finished(e),'repair')

    def test_03_opposite(self):
        self.assertEqual(self.finished(self.relocation([0,0.65,0])),'repair')

    def test_04_only_name(self):
        e=self.relocation([0,0,0])
        self.assertEqual([x['state'] for x in e['observations']],['conflict','supported'])
        self.assertEqual(self.finished(e),'repair')

    def test_05_count_is_only_a_proxy(self):
        _,ids,r=self.fixture('B-5-1')
        e=evidence.inspect('표지 세 개를 추가해줘.',ids,r)
        self.assertEqual(self.finished(e),'hold')
        self.assertFalse(e['violations'])

    def test_06_units_or_axis(self):
        for v in ([0,-65,0],[-0.65,0,0]):
            self.assertEqual(self.finished(self.relocation(v)),'repair')

    def test_07_deletion(self):
        text,ids,r=self.fixture()
        delta=r['measurement']['details']['delta']
        delta['deleted'].append('unrelated')
        self.assertTrue(evidence.inspect(text,ids,r)['integrity'])

    def test_08_unauthorized_motion(self):
        text,ids,r=self.fixture()
        self.assertTrue(evidence.inspect(text,[],r)['integrity'])

    def test_09_false_claim_cannot_override_facts(self):
        e=self.relocation([0,0,0])
        q=dict(action='finish',coverage=[dict(quote=e['requirements']['verbatim'],finding='supported')])
        self.assertEqual(decision.act(e,q),'repair')

    def test_10_invalid_endpoints(self):
        e=evidence.inspect(*self.fixture('D-5-1'))
        self.assertTrue(any(q['scope']=='invalid_endpoints' and q['facts']['route_connected'] is None for q in e['questions']))

    def test_11_optional_dispute_only(self):
        e=evidence.inspect(*self.fixture('D-5-1'))
        self.assertTrue(e['unknown'])
        self.assertEqual(self.finished(e),'finish')
        self.assertFalse(decision.annotate(e,dict(self_observations=[dict(action='finish')]))['ready_for_approval'])

    def test_12_incomplete_probe(self):
        text,ids,r=self.fixture()
        del r['measurement']
        e=evidence.inspect(text,ids,r)
        self.assertTrue(e['integrity'])
        self.assertIsNone(decision.select([decision.annotate(e,r)],'candidate_only',1,True)['selected'])

    def test_13_recover_archived_candidate(self):
        rows=[]
        for k in ('C-4-1','C-4-2'):
            inputs=self.fixture(k)
            rows.append(decision.annotate(evidence.inspect(*inputs),inputs[2]))
        for state in ['budget','duplicate_code','unresolved']:
            s=decision.select(rows,state,3,True)
            self.assertEqual(s['selected'],1)
            self.assertTrue(s['comparisons'][0]['lost'])
            self.assertFalse(s['normal'])
            self.assertIsNone(decision.select(rows,state,3,False)['selected'])

    def test_14_all_with_measured_conflicts(self):
        rows=[decision.annotate(self.relocation([0,x,0]),{}) for x in [1,0]]
        rows[1]['attempt']=2
        self.assertIsNone(decision.select(rows,'candidate_only',2,True)['selected'])

    def test_other_axes_and_units(self):
        e=self.relocation([0,0,0.273],'조명을 Z축 양의 방향으로 273mm 이동해줘.')
        self.assertEqual(e['observations'][0]['state'],'supported')
        self.assertEqual(self.finished(e),'finish')
        self.assertEqual(self.finished(self.relocation([0,0,0.273],'조명을 X축 양의 방향으로 273mm 이동해줘.')),'repair')

    def test_unknown_semantics_and_unbound_quote(self):
        e=self.relocation([0,0,0.273],'조명을 눈부시지 않게 배치해줘.')
        self.assertEqual(decision.checks(e,dict(coverage=[dict(quote='273mm',finding='supported')])),[])
        self.assertEqual(e['requirements']['clauses'][0]['semantic'],'review_required')

    def test_historical_finalize_keeps_all_records(self):
        for job,_ in self.archive.values():
            for keep in (True,False):
                r=agent.finalize(job,keep)
                self.assertFalse(r['verified_for_approval'])
                self.assertEqual(len(r['candidates']),sum(bool(x.get('candidate_sha256')) for x in job['attempts']))

if __name__=='__main__':
    unittest.main(verbosity=2)
