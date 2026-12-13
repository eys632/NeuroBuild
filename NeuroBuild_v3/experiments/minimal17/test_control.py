"""Developer safeguards on real observations with synthetic interpretations. Not inference results."""
import unittest
from copy import deepcopy
from . import observations as ob,intent as w,agent,verifier
from .protocol import LAB,read
from experiments.minimal16 import invariants,intent as v
from backend.autonomous_agent import Stopped

def fixture(key,good=True):
    s=next(x for x in read(LAB/'pairs/inputs.json')['jobs'] if x['key']==key)
    i=read(LAB/'pairs/truth.json')[key]['positive']
    a=ob.record(s,s['variants'][i if good else 1-i])
    items=a['measurement']['details']['original']['items']
    q=s['request'];ids=s['selected_ids'];slots={'S'+str(i):x for i,x in enumerate(ids)}
    ops=v.scan(q,v.parts(q),items,slots,{})[0]
    t=w.assemble(dict(request=q,selection=ids,base=s['sha256'],version=1),items,ob.catalog(s),
        dict(plan='',proposed_defaults='',actions=ops,symbols=[],predicates=[dict(clause='Q0',kind='orthogonal_turn')]))
    return t,a

class Guard(unittest.TestCase):
    def test_variants(self):
        for s in read(LAB/'pairs/inputs.json')['jobs']:
            for good in (False,True):
                t,a=fixture(s['key'],good)
                e,data,d=verifier.assess(t,a)
                self.assertEqual(d['passed'],good,(s['key'],d['reasons']))
                if good:self.assertFalse(w.classify(dict(intent=t))['blocked'])
    def test_unchanged_optional_and_required(self):
        t,a=fixture('J12')
        d=verifier.assess(t,a)[2]
        self.assertTrue(d['passed'] and d['rights']['unused'])
        self.assertFalse(verifier.assess(fixture('P1')[0],a)[2]['passed'])
        self.assertFalse(verifier.assess(*fixture('J12',False))[2]['passed'])
    def test_illegal_domains(self):
        for bad in (dict(edits=[dict(subject='fresh',op='move')],creations=[]),
                    dict(creations=[dict(subject='S0',clause='Q0',mode='required')],edits=[])):
            self.assertRaises(Stopped,w.normalize,bad,{'S0'},['Q0'])
    def test_substitution(self):
        t,a=fixture('J5')
        for source,candidate,ids in [(t['base'],t['base'],t['selection']),('0'*64,a['candidate_sha256'],t['selection']),
                                       (t['base'],a['candidate_sha256'],[])]:
            self.assertRaises(ValueError,invariants.validate,a['measurement'],source=source,candidate=candidate,selected=ids)
        self.assertRaises(ValueError,verifier.assess,t,fixture('P2')[1])
        a['evidence_binding']=verifier.receipt(t,a)
        self.assertRaises(ValueError,verifier.assess,fixture('J6')[0],a)
        t['requirements'].pop()
        self.assertRaises(ValueError,verifier.assess,t,a)
    def test_graph_and_protection(self):
        t,a=fixture('J8')
        a['measurement']['extra']['scoped_graph_unchanged']=False
        self.assertRaises(ValueError,invariants.validate,a['measurement'])
        self.assertRaises(ValueError,verifier.assess,t,a)
        for k in ('J2','J3','J4','P10'):
            self.assertFalse(verifier.assess(*fixture(k,False))[2]['passed'])
    def test_unproved_rejection(self):
        for ok in (True,False):
            t,a=fixture('J3',ok)
            t['rejected']=[dict(id=t['selection'][0],op='create',clause='Q1',subject='S0',mode='required')]
            t['closure']=w.fingerprint([t[k]for k in ('clauses','operations','permissions','requirements','temporary','objects','links','rejected')])
            d=verifier.assess(v.seal(t),a)[2]
            self.assertEqual(d['object_proof']['rejections'][0]['proven'],ok)
            self.assertEqual(bool(d['rights']['discharged']),ok)
    def test_contradiction(self):
        self.assertTrue(w.boundary.exclusions('위치를 유지해. 월드 X축 양의 방향으로 2m 이동해.'))
    def test_false_citations_and_cross_request(self):
        t,a=fixture('P1')
        e,data,d=verifier.assess(t,a);agent.packet(t,data,d)
        raw=dict(evidence='confirmed',action='finish',role='reference',checks=[
            dict(part=k,finding='supported',refs=[next(f for f,v in data['facts'].items()if v.get('clause')==k)])
            for k in data['parts']])
        self.assertEqual(agent.control(raw,t,data,d)['effective'],'finish')
        for evidence in ('F999','conflict','확인할 수 없음'):
            self.assertNotEqual(agent.control(dict(raw,evidence=evidence),t,data,d)['effective'],'finish')
        self.assertNotEqual(agent.control(raw,fixture('P2')[0],data,d)['effective'],'finish')
        for ref in (['F999'],raw['checks'][1]['refs']):
            altered=deepcopy(raw);altered['checks'][0]['refs']=ref
            self.assertNotEqual(agent.control(altered,t,data,d)['effective'],'finish')
        d['checks'].pop()
        self.assertNotEqual(agent.control(raw,t,data,d)['effective'],'finish')
    def test_links(self):
        for key in ('J5','J6'):
            t,a=fixture(key)
            req={r['metric']:r for r in t['requirements']}
            self.assertEqual(req['aligned']['axis'],'Y')
            self.assertEqual(len(req['gap']['links']),2)
            self.assertEqual(req['relative_side']['axis'],'X')
            self.assertIn('clear_facing',req)
        t,a=fixture('J10')
        self.assertTrue({'same_storey','top_support','centered_on'}<={r['metric']for r in t['requirements']})

if __name__=='__main__':unittest.main()
