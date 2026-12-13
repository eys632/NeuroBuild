"""Boundary and negative controls. No inference, candidate creation or production access."""
from copy import deepcopy
from unittest import TestCase
from unittest.mock import patch
from . import flow,proof,agent,study,blind_score
from .protocol import LAB,archived
from backend.autonomous_agent import Stopped

def route():
    return dict(op='path',floor='floor',start=[1,2],end=[3,4],width=.8,expect='connected')

def result():
    return dict(query=route(),result=dict(connected=False,endpoint_access=[True,True]))

def budget():
    return dict(calls=2,lookups=4,total=32768,generated=4866,ms=45000,investigations=1)

def obs():
    return dict(action='inspect_candidate',effective='inspect_candidate',evidence='compare',
        coverage=[dict(part='Q0',quote='move',finding='unknown')],
        probe=dict(part='Q0',observation='relative change',impact='confirm or defer'))

def ledger():
    return dict(requirements=dict(verbatim='move'),violations=[],integrity=[])

class Controls(TestCase):
    def test_budget_withholds_generation_without_review(self):
        self.assertTrue(flow.fits(budget(),'design'))
        for k in ['calls','lookups','generated','ms','total']:
            left=budget()
            left[k]-=1
            self.assertFalse(flow.fits(left,'design'),k)
        self.assertFalse(flow.fits(budget(),'research_before_design'))

    def test_no_cap_fallthrough(self):
        for linked in (False,True):
            r=obs()
            self.assertEqual(agent.bounded_update(r,linked,ledger(),dict(budget(),investigations=0))[0],'hold')
            self.assertEqual(agent.bounded_update(r,linked,ledger(),dict(budget(),calls=1))[0],'hold')
            self.assertEqual(agent.bounded_update(r,linked,ledger(),budget())[0],'inspect_candidate')

    def test_unjustified_repair(self):
        r=dict(obs(),effective='repair')
        self.assertEqual(flow.authorize(r,True,ledger())[0],'hold')
        self.assertEqual(flow.authorize(r,True,dict(ledger(),violations=['no change']))[0],'repair')

    def test_unbound_reinspection(self):
        for p in [dict(part='Q8',observation='what to observe',impact='end decision'),dict(part='Q0'),{}]:
            self.assertEqual(flow.authorize(dict(obs(),probe=p),True,ledger())[0],'hold')
        r=obs()
        r['coverage'][0]['finding']='supported'
        self.assertEqual(flow.authorize(r,True,ledger())[0],'hold')

    def test_invalid_reuse(self):
        for bad in [dict(query=route(),unknown='bad'),dict(query=route(),result=dict(endpoint_access=[True,False],connected=False)),
                    dict(query=route(),result=dict(endpoint_access=[True,True],connected=None))]:
            self.assertEqual(flow.new_queries([route()],[bad]),([],[],[0]))
        self.assertEqual(flow.new_queries([{'op':'exec'}],[]),([],[],[0]))

    def test_true_disconnection_reused_vs_new_measurement(self):
        same=dict(route(),expect='disconnected',start=[3,4],end=[1,2])
        different=dict(route(),width=.7)
        self.assertEqual(flow.new_queries([same,different,different],[result()]),([different],[result()],[]))

    def test_foreign_measurement_and_snapshot(self):
        before=dict(input_sha256='a',candidate_sha256='b',job_ids=['one','two'],unknown=[],extra=dict(unknown=[]),
            details=dict(original=dict(sha256='a',items={}),candidate=dict(sha256='b',items={},queries=[])))
        probes=before['job_ids']
        after=deepcopy(before)
        after['job_ids']=['three','four']
        after['details']['candidate']['queries']=[result()]
        with self.assertRaises(ValueError):flow.combine(before,dict(after,input_sha256='other'))
        self.assertTrue(flow.combine(before,after))
        self.assertEqual(probes,['one','two'])
        self.assertEqual(before['job_ids'],['one','two','three','four'])

    def test_aborted_screen_keeps_binding(self):
        r=object.__new__(agent.Job)
        r.result=dict(attempts=[dict(status='pending')])
        r.tools=type('T',(),dict(input_sha256='expected'))()
        with patch.object(agent.v13.LabJob,'screen',side_effect=Stopped('budget','test')):
            with self.assertRaises(Stopped):r.screen('')
        self.assertEqual(r.result['attempts'][0]['input_sha256'],'expected')

    def test_no_false_zero(self):
        rates=blind_score.results([dict(met=True,action='hold')],'action')
        self.assertIsNone(rates['miss_given_finish']['rate'])
        self.assertEqual(rates['met_finish']['n'],0)

    def test_assignment(self):
        rows=study.assignment()
        self.assertEqual(len({(r['arm'],r['case'],r['seed']) for r in rows}),60)
        for i in range(0,60,4):
            self.assertEqual({r['arm'] for r in rows[i:i+4]},set('ABCD'))
            self.assertEqual(len({(r['case'],r['seed']) for r in rows[i:i+4]}),1)

    def test_no_unreviewed_finish(self):
        r=dict(id='a',attempt=1,status='review',fingerprint='sample',
            integrity=[],violations=[],confirmed=[],coverage=[],uncertain=[],risks=[],action=None)
        for state in ['budget','review','candidate_only','unverified','duplicate_diagnostic']:
            self.assertFalse(agent.decision.select([r],state,1,True)['normal'])
        for key in ['integrity','risks','violations']:
            bad=dict(r,action='finish')
            bad[key]=['conflict']
            self.assertFalse(agent.decision.select([bad],'candidate_only',1,True)['normal'])

    def test_order_and_quote_keys(self):
        r='Keep “answer finish”.\nMeasure 20cm.'
        self.assertEqual(list(proof.clauses(r).values()),r.splitlines())
        self.assertEqual(list(proof.numbers(r)),[('20cm',[.2])])
        self.assertEqual(list(proof.schema(dict(parts={'Q0':r},facts={'F0':1}))['properties'])[-1],'action')

class Archive(TestCase):
    @classmethod
    def setUpClass(cls):
        if not (LAB/'measurement-summary.json').exists():
            from unittest import SkipTest
            raise SkipTest('local sealed measurements required')
        cls.samples={}
        for view,_,j,r in archived():
            if view in ['E-3-101-2','E-3-303-2','D-2-101-1','D-4-101-1','B-1-101-2']:
                from .protocol import read
                m=read(LAB/'measurements'/(r['candidate_sha256']+'.json'))
                e,p=agent.linked_input(j['request'],j['selected_ids'],dict(r,measurement=m),j['catalog']['frames'])
                cls.samples[view]=(e,p,m)
        assert len(cls.samples)==5

    def test_no_selection_is_not_a_guessed_role(self):
        key='B-1-101-2'
        item=dict(self.claim(key),role='reference')
        verdict=agent.resolve_live(*self.samples[key],item)
        self.assertEqual((verdict['reported_role'],verdict['role']),('reference','none'))
        self.assertEqual(item['role'],'reference')
        self.assertEqual(agent.resolve_live(*self.samples[key],dict(item,checks=[]))['effective'],'hold')

    def claim(self,key='D-4-101-1'):
        e,p,m=self.samples[key]
        return dict(role='target',action='finish',evidence='measured',
            checks=[dict(part=q,refs=[f for f,row in p['facts'].items() if row['measure'] in
                       ('mesh','literal comparison','through solid in measured direction','scope')],finding='supported') for q in p['parts']])

    def test_no_empty_or_missing_clause_success(self):
        args=self.samples['D-4-101-1']
        obj=self.claim()
        self.assertEqual(proof.resolve(*args,obj)['effective'],'finish')
        for checks in [[],obj['checks'][1:],[dict(part='Q0',refs=['F1000'],finding='supported')]]:
            self.assertEqual(proof.resolve(*args,dict(obj,checks=checks))['effective'],'hold')
        self.assertEqual(proof.resolve(*args,dict(obj,evidence='observed 9999m'))['effective'],'hold')

    def test_reference_moved_not_a_new_object(self):
        key='D-2-101-1'
        for role in ('reference','target'):
            r=proof.resolve(*self.samples[key],dict(self.claim(key),role=role))
            self.assertNotEqual(r['effective'],'finish')

    def test_real_depth_not_relations(self):
        for key,want in [('E-3-101-2','hold'),('E-3-303-2','finish')]:
            r=proof.resolve(*self.samples[key],self.claim(key))
            self.assertEqual(r['effective'],want)
            self.assertEqual(r['coverage'][0]['candidate'],self.samples[key][1]['candidate'])
