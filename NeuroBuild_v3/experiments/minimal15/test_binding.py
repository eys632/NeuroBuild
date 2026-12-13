"""Paired controls with archived real meshes. Only the asserted variable is perturbed."""
import unittest
import json
from copy import deepcopy
from .protocol import LAB,OLD,read
from . import units as u,intent as i,binding as b,agent
from experiments.minimal14.agent import linked_input
from backend.autonomous_agent import Stopped

def pair(key,operations,text=None):
    m=read(LAB/'controls'/(key+'.json'))
    path=OLD/'transfer' if key[0].isdigit() else OLD
    for folder in (path/'jobs').iterdir():
        if not folder.is_dir():continue
        j=read(folder/'result.json')
        t=next((r for r in j['attempts'] if r.get('candidate_sha256')==m['candidate_sha256']),None)
        if t:break
    assert t and t['runner']['verification']['status']=='passed'
    t['measurement']=m
    ids=j['selected_ids']
    q=text or j['request']
    parts=i.spans(q)
    initial=dict(request=q,selection=ids,base=m['input_sha256'],version=1)
    edits=[dict(subject='S'+str(n),field=v,clause='Q0') for n,v in operations]
    proposal=dict(edits=edits,additions='yes' if m['extra']['assembly']['ids'] else 'no',
                  addition_basis='Q0',quantities=[],plan='',proposed_defaults='',symbols=[],uncertainty='')
    scope=i.assemble(initial,parts,{'S'+str(n):k for n,k in enumerate(ids)},u.quantities(q),proposal,
                       m['details']['original']['items'],j['catalog'])
    e,p=linked_input(q,ids,t,j['catalog']['frames'])
    raw=dict(role='target',action='finish',checks=[dict(part=v,refs=list(p['facts']),finding='supported')
               for v in p['parts']],evidence='wrong 987.321m')
    return e,p,m,raw,scope

def verdict(inputs):
    return b.evaluate(*inputs,True,True)

class Logic(unittest.TestCase):
    def test_matching_and_reversing_sign(self):
        ops=[(0,'name'),(0,'move')]
        good=pair('D-4-202-2',ops)
        v=verdict(good)
        self.assertEqual(v['effective'],'finish',v['warnings'])
        self.assertNotIn('987.321',v['explanation'])
        self.assertIn('-0.65',v['explanation'])
        bad=pair('D-4-202-2',ops,good[1]['request'].replace('음의','양의'))
        self.assertNotEqual(verdict(bad)['effective'],'finish')

    def test_equivalence(self):
        for length in ('650 mm','65cm','0.65m'):
            for text in (f'이름을 South01로 바꾸고 월드 Y축 음의 방향으로 {length} 이동해줘.',
                         f'월드 Y축 음의 방향으로 {length} 이동하고 이름을 South01로 바꿔줘.'):
                v=verdict(pair('D-4-202-2',[(0,'name'),(0,'move')],text))
                self.assertEqual(v['effective'],'finish',v['warnings'])

    def test_preserve_and_name_only(self):
        for condition in ('위치와 형상은 유지해.', '위치는 옮기지 마.'):
            p=pair('D-4-202-2',[(0,'name'),(0,'move')],'이름을 South01로 바꿔줘. '+condition)
            self.assertNotEqual(verdict(p)['effective'],'finish')
        self.assertFalse(i.source_authorizes('좌표는 이동하지 마','move','a',{},{}))

    def test_changes_mixed(self):
        sample=pair('3-1',[(0,'name'),(1,'name')])
        v=verdict(sample)
        self.assertEqual(v['effective'],'finish',v)
        ids=sample[-1]['selection']
        name=sample[2]['details']['original']['items'][ids[0]]['name']
        q=f'{name} 이름만 Archive로 바꿔줘.'
        mixed=pair('3-1',[(0,'name'),(1,'name')],q)
        self.assertEqual(i.authority(mixed[-1]),{ids[0]:{'name'},ids[1]:set()})
        self.assertNotEqual(verdict(mixed)['effective'],'finish')
        self.assertEqual(b.compare(sample[-1]['requirements'][0],ids[1],sample[2],sample[-1])['state'],'unknown')

    def test_transform(self):
        sample=pair('1-1',[(0,'move')])
        v=verdict(sample)
        self.assertEqual(v['effective'],'finish',v['warnings'])
        world=pair('1-1',[(0,'move')],sample[1]['request'].replace('로컬','월드'))
        self.assertNotEqual(verdict(world)['effective'],'finish')
        next(iter(sample[2]['details']['candidate']['supplement']['frames'].values()))['T'][0][0]+=0.2
        self.assertNotEqual(verdict(sample)['effective'],'finish')

    def test_dimension_controls(self):
        sample=pair('A-5-101-1',[])
        self.assertEqual(verdict(sample)['effective'],'finish')
        q=sample[1]['request']
        for changed in (q.replace('반지름','지름'),q.replace('20cm','20cm²'),q.replace('20cm','20cm³'),
                        q.replace('4.4','2.8'),q.replace('4.4, -1.6','4.4, -1.6, 0')):
            self.assertNotEqual(verdict(pair('A-5-101-1',[],changed))['effective'],'finish')
        self.assertEqual(verdict(pair('A-5-101-1',[],q.replace('반지름 20','지름 40')))['effective'],'finish')

    def test_rank_and_origin(self):
        for kind,unit in [('area','m2'),('volume','m3'),('radius','m')]:
            req=u.mk('quote',[0,5],'a',kind,[1.],unit)
            obs=dict(req,value=[1.],origin='independent',valid=True)
            self.assertTrue(u.eq(obs,req))
            for change in (dict(subject='b'),dict(axis='Y'),dict(metric='center'),dict(value=[1.,0]),
                           dict(origin='expectation'),dict(valid=False),dict(unit='cm')):
                self.assertIsNone(u.eq(dict(obs,**change),req))

    def test_witness_and_hash(self):
        base=pair('D-4-202-2',[(0,'move'),(0,'name')])
        for n,k in ((0,'id'),(1,'candidate'),(1,'source'),(2,'candidate_sha256'),(4,'base')):
            sample=deepcopy(base)
            sample[n][k]='a'*64
            self.assertNotEqual(verdict(sample)['effective'],'finish')
        base[2]['job_ids'][0]='another probe'
        self.assertNotEqual(verdict(base)['effective'],'finish')

    def test_clauses(self):
        q='월드 Y축 음의 방향으로 65cm 이동하고 이름을 South01로 바꿔줘.'+' 나머지는 유지해.'*10
        p=pair('D-4-202-2',[(0,'move'),(0,'name')],q)
        self.assertGreater(len(p[3]['checks']),8)
        self.assertEqual(verdict(p)['effective'],'finish')
        p[3]['checks'][0]['refs']=['F0']
        self.assertNotEqual(verdict(p)['effective'],'finish')
        p[3]['checks'].pop(0)
        self.assertNotEqual(verdict(p)['effective'],'finish')

    def test_no_subtraction(self):
        p=pair('1-1',[(0,'move')])
        p[0]['voids']=[{'host':p[1]['selection'][0]}]
        self.assertNotEqual(verdict(p)['effective'],'finish')
        self.assertTrue(any('through' in s for s in verdict(p)['warnings']))

    def test_invalid_route(self):
        p=pair('2-2',[(0,'reference')])
        p[0]['questions'].append(dict(scope='invalid_endpoints'))
        v=verdict(p)
        self.assertIn('invalid route endpoints cannot support user access',v['warnings'])
        self.assertFalse(any('endpoint' in x for x in v['violations']))

    def test_support(self):
        e,p,m,raw,s=pair('2-2',[(0,'reference')])
        self.assertNotIn('no verified support',b.physical(e,m)[1])
        m['extra']['contacts']={}
        self.assertIn('no verified support',b.physical(e,m)[1])

    def test_entry(self):
        subject=dict(selected_ids=[],request='먼저 한 가지 질문',input_sha256='hash')
        def enter(q):
            return i.entry(lambda *args:json.dumps(dict(choice='wait',question=q,source='user_decision',scope='')),subject)
        self.assertEqual(enter('어디로 갈까요?')['choice'],'wait')
        for q in ('','두 질문? 혹시?', 'print("여기?")'):
            with self.assertRaises(Stopped):enter(q)
