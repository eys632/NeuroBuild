"""Development controls. Neither a model nor an IFC reader is invoked by these tests."""
from __future__ import annotations

from copy import deepcopy
import json
from unittest import TestCase, skipUnless
from .dialogue import reviewed, OUT, OLD
from .dialogue_state import (InvalidTurn, apply_reply, obligation, normalize, bind, ticket, improved, new_event,
                             update, fingerprint_text, fingerprint)
from .dialogue_score import adjudicate, normal_delivery, counts
from .protocol import read


class Speech(TestCase):
    def test_polarity_and_history(self):
        controls=[
           ('새 이름부터 질문해 줘. 선택한 문서의 명칭만 바꿔줘.',True),
           ('선택한 문서의 명칭만 바꿔줘. 새 이름은 먼저 나한테 물어봐.',True),
           ('불필요한 질문은 하지 말고 명칭을 Ocean으로 바꿔줘.',False),
           ('새 이름은 네게 맡긴다. 질문 없이 진행해.',False),
           ('새 이름은 실제로 결정했어. 먼저 묻지 마. 이름은 Ocean으로 해줘.',False),
           ('과거에 "새 이름을 먼저 물어봐"라고 요청했어. 이번 이름은 Ocean으로 바꿔줘.',False),
           ('“어디로 옮겨?”라고 물었지만 새 목적지는 내가 정할게. 먼저 물어봐.',True),
           ('대기하지 말고 층 이름은 도면에서 확인해.',False),
           ('명칭만 변경해줘.',True),
           ('물체를 월드 X축을 따라 25 cm 옮겨줘.',True)]
        for text,wanted in controls:
            with self.subTest(text=text):
                actual=obligation(text)
                self.assertEqual(actual['pending'],wanted)
                for s in actual['signals']:
                    i,j=s['span']
                    self.assertEqual(text[i:j],s['quote'])

    def test_display_punctuation_only(self):
        for text in ('어느 방향으로 옮길까요','새 이름을 알려주세요.','어디로 옮겨야 할까요？'):
            self.assertEqual(normalize(text),text.rstrip('.？')+'?')
        for text in ('이름을 아무렇게나 정했습니다.','새 이름을 정해주세요. 다른 정보도 줄래요?',
                     '어느 위치로 옮길지는 모르겠습니다.','새 이름은 대기 중입니다?',
                     '기존 목적지를 변경합니다.','무엇으로 할지 내가 정할 거야.',
                     '어느 축으로 몇 미터 이동할까요?', '답해 주세요.', 'print("어디로 옮길까요?")',
                     '어디로요? 이름도 알려주세요?', '새 이름이 필요합니다', '무엇으로 할까요??'):
            with self.subTest(text=text), self.assertRaises(InvalidTurn):
                normalize(text)

    def test_no_go_on_pending_and_no_criteria_in_payload(self):
        spec=dict(request='따로 알려줄 새 이름을 먼저 질문해 줘. 내 응답을 기다려.',
                  selected_ids=['g'],input_sha256='hash',truth='private',answer='private')
        def callback(stage,prompt,data,tokens,shape):
            self.assertEqual(data,dict(request=spec['request'],selected=['g']))
            self.assertEqual(stage,'intent')
            self.assertEqual(shape['required'],['question'])
            return json.dumps(dict(question='새 이름은 무엇인가요'))
        trace={}
        msg=improved(callback,spec,trace)
        self.assertTrue(trace['normalized'])
        self.assertEqual(msg['question'],'새 이름은 무엇인가요?')
        with self.assertRaises(InvalidTurn):
            improved(lambda *args:'{"question":"GO"}',spec,{})

    def test_semantic_review_is_exhaustive(self):
        rows=[dict(id=n,reserved=q,entry_only=e) for n,q,e in
              [('aa',True,True),('bb',True,True),('cc',False,True),('dd',True,False)]]
        for names,excluded in [(['aa'],[]),(['aa','aa','bb'],[]),(['aa','bb','cc'],[]),
                               (['dd','aa','bb'],[]),(['aa','bb'],['bb=wrong'])]:
            with self.subTest(names=names), self.assertRaises(InvalidTurn):
                reviewed(rows,names,excluded)


class AnswerControl(TestCase):
    def setUp(self):
        self.source=dict(request='선택한 물체의 이름만 바꿔줘. 위치와 관계는 유지해. 새 이름은 내가 정할게. 먼저 물어보고 대답을 기다려.',
                         selected_ids=['g'],revision='case@1',sha256=fingerprint_text('base'))
        self.answer='새 이름은 Muse로 해줘.'
        first=ticket(self.source,'abc')
        q='새 이름은 무엇인가요?'
        events=[]
        raw=json.dumps(dict(question=q))
        for kind,data in [('request',first),('entry_response',dict(raw=raw)),('question',dict(question=q)),
                          ('waiting',dict(version=1,owner='user'))]:
            new_event(events,kind,data)
        header=dict(request=self.source['request'],selection=self.source['selected_ids'],base=self.source['sha256'],
                    selection_hash=first['selection_hash'],choice='wait',question=q,version=1,parent=None)
        self.log=dict(ticket=first,conversation_id='abc',status='needs_info',waiting=True,question=q,entry=header,
                 request=header['request'],selected_ids=header['selection'],input_sha256=header['base'],
                 selection_hash=first['selection_hash'],calls=[dict(stage='intent',public_response=raw)],
                 events=events,revision='case@1')
        self.prev=fingerprint(self.log)
        self.packet=dict(first,waiting=events[-1]['stamp'],prior=self.prev,question_hash=fingerprint_text(q),text=self.answer)
        self.names={'g':'Some item'}

    def test_preserve_untouched_descriptive_clauses(self):
        parent,change=apply_reply(self.log,self.source,self.prev,self.packet,self.names)
        self.assertEqual(parent['original_request'],self.source['request'])
        self.assertEqual(change['resolved_request'],'선택한 물체의 이름만 Muse로 바꿔줘. 위치와 관계는 유지해.')
        self.assertNotIn('먼저',change['resolved_request'])

    def test_cross_job_stale_changed_source_selection_and_scope(self):
        for key in ['conversation_id','prior','revision','base','selection_hash','waiting','question_hash','request_hash','version']:
            packet=dict(self.packet)
            packet[key]=2 if key=='version' else 'another'
            with self.subTest(key=key), self.assertRaises(InvalidTurn):
                bind(self.log,self.source,self.prev,packet)
        for patch in [dict(selected_ids=['other']),dict(sha256='changed'),dict(request='another request'),dict(revision='case@2')]:
            with self.subTest(patch=patch), self.assertRaises(InvalidTurn):
                bind(self.log,dict(self.source,**patch),self.prev,self.packet)
        for key,val in [('waiting',False),('attempts',[1]),('investigations',[1]),('events',self.log['events'][::-1])]:
            with self.subTest(key=key), self.assertRaises(InvalidTurn):
                bind(dict(self.log,**{key:val}),self.source,self.prev,self.packet)
        tampered=deepcopy(self.log)
        tampered['events'][2]['payload']['question']='다른 질문?'
        with self.assertRaises(InvalidTurn):
            bind(tampered,self.source,self.prev,self.packet)

    def test_incomplete_or_overreaching_answer(self):
        for text in ['','모르겠어.','이름은 그대로','새 이름은 Muse로 해줘. 문도 옮겨줘.','혈액형은 A로 해줘.']:
            with self.subTest(text=text),self.assertRaises(InvalidTurn):
                apply_reply(self.log,self.source,self.prev,dict(self.packet,text=text),self.names)
        for request,answer in [
            ('월드 X축을 따라 3 cm 옮겨줘. 방향은 내가 정할게.','월드 Y축 양의 방향으로 옮겨줘.'),
            ('월드 X축을 따라 3 cm 옮겨줘. 방향은 내가 정할게.','월드 X축 양의 방향으로 10 cm 옮겨줘.'),
            ('다른 곳으로 옮겨줘. 새 목적지는 내가 정할게.','월드 Y축 양의 방향으로 옮겨줘.'),
            ('다른 곳으로 옮겨줘. 새 목적지는 내가 정할게.','월드 Y축 양의 방향으로 5 m 옮겨줘. 벽은 없애고 나머지는 유지해.'),
            ('다른 곳으로 옮겨줘. 새 목적지와 이름은 내가 정할게.','월드 Y축 양의 방향으로 5 m 옮겨줘.'),
            ('이름만 바꿔줘. 새 이름은 내가 정할 테니 위치와 회전은 유지해.','새 이름은 Snow로 해줘.')]:
            with self.subTest(request=request,answer=answer),self.assertRaises(InvalidTurn):
                update(request,answer,['g'],self.names)
        request='선택한 항목 중 한 항목의 이름만 Solo로 바꾸고 다른 부분은 유지해. 어느 대상을 고를지 내가 결정할게.'
        for names,answer in [({'a':'Desk','b':'Desk'},'Desk의 이름만 Solo로 바꿔줘.'),
                             ({'a':'Desk','b':'Sofa'},'Desk의 이름만 Jazz로 바꿔줘.')]:
            with self.subTest(names=names),self.assertRaises(InvalidTurn):
                update(request,answer,['a','b'],names)


class Measuring(TestCase):
    def setUp(self):
        def shape(name):
            return dict(name=name,kind='object',element=True,storey=['ground'],local='a',closed=True,
                        triangle_hash='b',volume=4,min=[0,1,2],max=[1,2,3],
                        matrix=[[1,0,0,0],[0,1,0,0],[0,0,1,0],[0,0,0,1]])
        self.base=dict(roots={'a':'object','b':'object'},items={'a':shape('a'),'b':shape('b')},schema='IFC4',
                       scope='sealed',corrected_prior_links=[],warnings=[],sha256='A',scale=1)
        self.moved=deepcopy(self.base)
        self.moved['sha256']='B'
        m=self.moved['items']['a']
        m['min'][1]+=0.17
        m['max'][1]+=0.17
        m['matrix'][1][3]=0.17
        m['triangle_hash']='moved'
        self.goal=dict(target='a',delta_m=[0,.17,0],name=None)

    def test_scope_coordinates_and_shape(self):
        self.assertTrue(adjudicate(self.base,self.moved,self.goal)['fit'])
        self.assertFalse(adjudicate(self.base,self.base,self.goal)['fit'])
        bad=[]
        for path,value in [(('items','a','min',1),1.2),(('items','a','matrix',1,3),.16),
                     (('items','a','matrix',0,0),-1),(('items','a','local'),'t'),
                     (('items','b','name'),'x'),(('items','b','triangle_hash'),'X'),(('roots','c'),'uninvited'),
                     (('scope',),'else'),(('scale',),0.001),(('corrected_prior_links',),['w'])]:
            changed=deepcopy(self.moved)
            sub=changed
            for part in path[:-1]:
                sub=sub[part]
            sub[path[-1]]=value
            with self.subTest(path=path):
                self.assertFalse(adjudicate(self.base,changed,self.goal)['fit'])
        renamed=deepcopy(self.base)
        renamed['items']['a']['name']='Summer'
        goal=dict(target='a',delta_m=None,name='Summer')
        self.assertTrue(adjudicate(self.base,renamed,goal)['fit'])
        renamed['items']['b']['name']='Winter'
        self.assertFalse(adjudicate(self.base,renamed,goal)['fit'])

    def test_hold_is_not_delivery(self):
        selected=[dict(selected=True,candidate='B',fit=True)]
        self.assertFalse(normal_delivery({},dict(normal=False),selected)['delivered'])
        with self.assertRaises(InvalidTurn):
            normal_delivery(dict(status='review',candidate_sha256='B'),
                           dict(normal=True,candidate_id='B',termination='review'),selected)
        self.assertIsNone(counts([])['resumed']['delivered']['ratio'])


@skipUnless((OLD/'evidence-sha256.json').exists(),'requires private study 16 archive')
class Archived(TestCase):
    def test_actual_prompt_and_routes(self):
        from .dialogue_cases import audit
        history=audit()
        self.assertEqual(history['totals'],dict(initial=0,diagnostic=2))
        self.assertEqual([json.loads(r['initial']['raw'])['next'] for r in history['rows']],['GO','GO','ONE','GO'])

    def test_fixed_speech_examples_and_answer_projection(self):
        from .dialogue_cases import registered_inputs
        all_cases,replies,truth=registered_inputs()
        names={k:v['name'] for k,v in read(OLD/'views/base/measured.json')['items'].items()}
        for j in all_cases:
            k=j['key']
            with self.subTest(key=k):
                o=obligation(j['request'])
                self.assertEqual((o['decision'],o['owner']),(truth[k]['decision'],truth[k]['owner']))
                if k in replies:
                    edit=update(j['request'],replies[k],j['selected_ids'],names)
                    self.assertEqual(edit['decision'],o['decision'])
                    self.assertFalse(obligation(edit['resolved_request'])['pending'])
                    self.assertTrue(all(p['text'] in edit['resolved_request'] for p in edit['retained']
                                        if p['protected'] and edit['edit']['before'] not in p['text']))
