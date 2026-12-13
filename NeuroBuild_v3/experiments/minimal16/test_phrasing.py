"""§6.2 scoring checks only. Synthetic logs below never count as model outcomes."""
from copy import deepcopy
import unittest

from . import phrasing as p


class Contracts(unittest.TestCase):
    def test_claims_are_not_accepted_permissions(self):
        spec = dict(selected_ids=['a'],request='이동')
        truth = dict(allowed={'a':['move','name']},mandatory={'a':['move']},new=False)
        scope = dict(permissions=[dict(id='a',fields=['move'],span=[0,2],quote='이동')],
                     proposal=dict(edits=[dict(field='rotation',subject='S0')],additions='yes'),
                     additions='no')
        result = p.rights(spec,truth,scope)
        self.assertEqual(result['claim_extra'],[['a','rotation']])
        self.assertFalse(result['excess'])
        self.assertFalse(result['missing'])
        self.assertEqual(result['absent_optional'],[['a','name']])
        self.assertIsNone(result['exact_modes'])
        self.assertEqual(result['mode_unknown'],[['a','move']])
        self.assertEqual(result['claim_additions'],'yes')
        self.assertFalse(result['unauthorized_creation'])
        self.assertIsNone(p.rights(spec,truth,None))

    def test_modes_and_quotes_scored_separately(self):
        spec = dict(selected_ids=['a'],request='이동 이름')
        truth = dict(allowed={'a':['move','name']},mandatory={'a':['move']},new=False)
        scope = dict(permissions=[dict(id='a',fields=['move'],span=[0,2],quote='이동',mode='optional'),
                                  dict(id='a',fields=['name'],span=[0,2],quote='이름',mode='required')],
                     proposal=dict(actions=[dict(op='create',subject='fresh')]),additions='no')
        result = p.rights(spec,truth,scope)
        self.assertTrue(result['exact_scope'])
        self.assertFalse(result['exact_modes'])
        self.assertEqual(result['optional_as_required'],[['a','name']])
        self.assertEqual(result['required_as_optional'],[['a','move']])
        self.assertEqual(result['invalid_quotes'],[['a',['name']]])
        self.assertFalse(result['claim_matches'])

    def setUp(self):
        self.spec = dict(key='example', request='옮길 위치를 물어봐.',selected_ids=['a'],
                         sha256='original', revision='demo@1')
        self.truth = dict(group='location',ask=True,decision='목적지',reservation='물어봐',
                          expected=None,allowed={},mandatory={},new=False,reference=[])
        q = '어디로 옮길까요?'
        self.first = dict(job_id='first',request=self.spec['request'],selected_ids=['a'],
                          input_sha256='original',revision='demo@1',question=q,status='needs_info',
                          calls=[dict(stage='intent',public_response=q)],attempts=[],
                          entry=dict(selection=['a'],request=self.spec['request'],base='original',
                                     choice='wait',question=q,version=1))

    def test_questions_require_actual_wait_and_content(self):
        def grade(manual=None, files=()):
            return p.grade(self.spec,self.truth,'B',self.first,files,manual)
        unknown = grade()
        self.assertFalse(unknown['success'])
        note = dict(stamp=unknown['stamp'],question_match=True,note='목적지를 질문함')
        self.assertTrue(grade(note)['success'])
        self.assertFalse(grade(note,['code-1.py'])['success'])
        self.first['calls'][0]['public_response']='import os'
        self.assertFalse(grade(note)['success'])
        self.first['calls'][0]['public_response']=''
        self.first['entry']['choice']='inspect_original'
        self.assertFalse(grade(note)['success'])
        del self.first['question']
        self.assertFalse(grade()['question'])
        with self.assertRaisesRegex(ValueError,'review not bound'):
            grade(note)

    def test_resume_is_not_a_new_prompt(self):
        answer = '왼쪽으로'
        request = self.spec['request']+'\n사용자 답변: '+answer
        parent = dict(version=1,conversation_id='first',prior='prior',base='original',answer=answer,
                      question=self.first['question'],selection_hash=p.fingerprint(['a']))
        child = dict(job_id='second',request=request,selected_ids=['a'],revision='demo@1',
                     input_sha256='original',entry=dict(request=request,selection=['a'],version=2,
                                                        base='original',parent=parent))
        self.assertEqual(p.link(self.first,child,self.spec,answer,'prior'),parent)
        for key in ('prior','base','answer','question','selection_hash','conversation_id','version'):
            drift = deepcopy(child)
            drift['entry']['parent'][key] = 'different'
            with self.assertRaisesRegex(ValueError, 'dialogue link mismatch'):
                p.link(self.first,drift,self.spec,answer,'prior')
        del child['entry']['parent']
        self.assertIsNone(p.link(self.first,child,self.spec,answer,'prior'))

    def test_resume_order_is_independent_per_arm(self):
        raw = [dict(key=str(k), arm=a, success=(k>1 if a=='B' else k!=1))
               for k in range(5) for a in p.ARMS]
        self.assertEqual(p.resume_keys(raw),{'B':['2','3'],'V':['0','2']})


@unittest.skipUnless((p.FOLDER/'inputs.sealed.json').exists(),'private frozen input not present')
class Protocol(unittest.TestCase):
    def test_separation_and_balance(self):
        p.check()
        docs=p.definitions()
        jobs = docs['inputs.json']['jobs']
        self.assertEqual(len(jobs),17)
        self.assertEqual(list(docs['replies.json']),['T5','L2','L4','L6'])
        self.assertEqual(len({i['request'] for i in jobs}),17)
        for example in jobs:
            self.assertEqual(set(example),{'key','request','filename','sha256','selected_ids','revision'})
            truth = docs['truth.json'][example['key']]
            self.assertLessEqual(p.edges(truth['mandatory']),p.edges(truth['allowed']))
            if truth['ask']:
                self.assertFalse(truth['allowed'])
                self.assertIn(truth['reservation'],example['request'])
