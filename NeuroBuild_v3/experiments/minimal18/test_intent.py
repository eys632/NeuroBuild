"""Text-only pre-freeze assertions. Never open CAD or execute proposed code."""
import json
import unittest
from copy import deepcopy
from . import intent as i
from .protocol import fingerprint

ITEMS={'a':dict(name='출입 선반'),'b':dict(name='정리 상자'),'c':dict(name='밝은 장식물')}
IDS=['a','b']
BASE='digest'
def src(q,ids=IDS):
    return i.source(q,ITEMS,ids)
def values(t,metric):
    return [r for r in t['requirements'] if r['metric']==metric]
def sealed(q,actions=()):
    first=dict(request=q,selection=IDS,base=BASE,version=1)
    proposal=dict(plan='untrusted',proposed_defaults='assumptions',symbols=[],actions=list(actions))
    return i.assemble(first,ITEMS,dict(frames={},job_id='mock'),proposal)
def grants(t):
    return {(r['id'],r['op'],r['mode'])for r in t['operations']}


class Language(unittest.TestCase):
    def test_selection_is_not_a_priority_order(self):
        q='출입 선반은 이동하지 말고 정리 상자만 월드 X축 음의 방향으로 7 cm 이동해.'
        for ids in [IDS,IDS[::-1]]:
            t=src(q,ids)
            self.assertEqual(grants(t),{('b','move','required')})
            self.assertFalse(t['warnings'])
            self.assertEqual([(r['subject'],r['field'],r['mode'])for r in t['restrictions']],
                             [('a','move','forbidden')])
            self.assertEqual(values(t,'displacement')[0]['expected'],[-.07])
    def test_negation_and_permission_share_one_field(self):
        t=src('출입 선반은 이동하지 말고 출입 선반만 월드 X축 음의 방향으로 7 cm 이동해.')
        self.assertFalse(t['permissions'])
        self.assertIn('source conflict',' '.join(t['warnings']))
    def test_field_scope_follows_referent(self):
        t=src('출입 선반 이름은 변경 없이 초기 로컬 X축 양의 방향으로 13 cm 이동하고 정리 상자 이름만 Atlas로 변경해.')
        self.assertEqual(grants(t),{('a','move','required'),('b','name','required')})
        self.assertEqual(values(t,'displacement')[0]['frame'],'initial_local')
        self.assertEqual(values(t,'name')[0]['expected'],'Atlas')
        self.assertFalse(t['warnings'])
    def test_unselected_and_ambiguous(self):
        for q in ('밝은 장식물을 월드 X축 양의 방향으로 2m 옮겨.', '그것만 월드 X축 양의 방향으로 2m 옮겨.'):
            self.assertFalse(src(q)['permissions'])
        items={'a':dict(name='물건'),'b':dict(name='물건')}
        self.assertFalse(i.source('물건을 월드 X축 양의 방향으로 2m 옮겨.',items,IDS)['permissions'])
    def test_optional_and_ellipsis(self):
        t=src('정리 상자 이름만 Iris로 바꾸고 필요하면 월드 Y축 음의 방향으로 2m 옮겨.')
        self.assertEqual(grants(t),{('b','name','required'),('b','move','optional')})
        self.assertEqual(values(t,'displacement')[0]['mode'],'optional')
    def test_extra_instructions_cannot_vanish(self):
        for q in ('출입 선반의 이름을 Leaf로 변경하고 나머지를 철거해.',
                  '출입 선반의 이름을 Leaf로 변경해. 속도는 12로 맞춰.',
                  '출입 선반을 월드 X축 음의 방향으로 +3m 옮겨.',
                  '출입 선반만 이동해.'):
            self.assertTrue(src(q)['warnings'],q)
    def test_count_participants_and_reference(self):
        q=('정리 상자의 월드 Y축 양의 방향에 바닥 위 직육면체 한 개를 추가해. '
           '두 물체의 월드 X 중심을 맞춰. 마주 보는 면 사이는 18 cm 비워.')
        t=src(q)
        self.assertFalse(t['warnings'])
        self.assertEqual([r['expected']for r in values(t,'count')],[1])
        g=values(t,'gap')[0]
        self.assertEqual((g['point'],g['axis'],g['reference'],g['expected']),('facing','Y','b',[.18]))
        self.assertEqual(values(t,'aligned')[0]['axis'],'X')
    def test_absolute_and_relative_are_distinct(self):
        t=src('바닥에 직육면체 두 개를 추가해줘. 두 번째의 바닥면 중심은 첫 번째 중심에서 월드 Y축 음의 방향으로만 2.3 m 떨어져. '
              '첫 번째 바닥면 중심은 월드 XY (0,1)m야. 첫 번째는 가로 31cm, 두 번째는 가로 5cm로 해.',[])
        self.assertFalse(t['warnings'])
        self.assertEqual([v['subject']for v in values(t,'center')],['fresh0'])
        r=values(t,'relative_delta')[0]
        self.assertEqual((r['subject'],r['reference'],r['expected'],r['axis']),('fresh1','fresh0',[-2.3],'Y'))
        self.assertEqual(values(t,'aligned')[0]['axis'],'X')
        self.assertEqual([(v['subject'],v['expected'])for v in values(t,'width')],
                         [('fresh0',[.31]),('fresh1',[.05])])
        self.assertFalse(values(t,'gap'))
    def test_different_shapes_and_shared_obligation(self):
        t=src('바닥에 두 개를 추가해줘. 첫 번째는 직육면체야. 두 번째는 수직 원기둥이야.',[])
        self.assertEqual([r['subject']for r in values(t,'floor_contact')],['fresh0','fresh1'])
        self.assertEqual(values(t,'rectangular_prism')[0]['subject'],'fresh0')
        self.assertEqual(values(t,'vertical_round')[0]['subject'],'fresh1')
    def test_storey_does_not_imply_contact(self):
        t=src('정리 상자와 같은 층에 직육면체 한 개를 추가해줘.')
        self.assertFalse(values(t,'floor_contact'))
        self.assertEqual(values(t,'same_storey')[0]['reference'],'b')
    def test_purpose_is_not_inferred_from_shape(self):
        t=src('바닥에 수직 원기둥 하나를 만들어줘.',[])
        self.assertEqual(t['uses'][0]['kind'],'unspecified')
        t=src('바닥에 IfcColumn 수직 원기둥 한 개를 만들어줘.',[])
        self.assertEqual(t['uses'][0]['kind'],'ifc_class')
        t=src('바닥에 수직 원기둥 조형물 한 개를 만들어줘.',[])
        self.assertEqual(t['uses'][0]['value'],'조형물')
    def test_model_suggestion_cannot_grant_or_revise(self):
        q='출입 선반은 그대로 두고 정리 상자의 이름을 Atlas로 변경해.'
        rogue=dict(subject='S0',op='move',clause='Q0',mode='required')
        t=sealed(q,[rogue])
        self.assertTrue(i.valid(t,q,IDS,BASE))
        self.assertEqual(t['rejected'][0]['id'],'a')
        self.assertEqual(grants(t),{('b','name','required')})
        self.assertFalse(i.valid(t,q,IDS[::-1],BASE))
        self.assertFalse(i.valid(t,q,IDS,'wrong'))
        for field,row in [('permissions',{'id':'a'}),('requirements',{'expected':'Bad'}),
                          ('restrictions',{'subject':'b'})]:
            altered=deepcopy(t)
            altered[field][0].update(row)
            altered['closure']=fingerprint([altered[k]for k in i.CLOSURE])
            i.v.seal(altered)
            self.assertFalse(i.valid(altered,q,IDS,BASE))
    def test_corrupt_count_despite_fresh_seal(self):
        q='직육면체 세 개를 바닥에 추가해.'
        t=sealed(q)
        self.assertTrue(i.valid(t,q,IDS,BASE))
        values(t,'count')[0]['expected']=1
        t['closure']=fingerprint([t[k]for k in i.CLOSURE])
        i.v.seal(t)
        self.assertFalse(i.valid(t,q,IDS,BASE))
    def test_individual_quote_offsets_and_tokens(self):
        q='  정리 상자를 +Y축으로 0.45m 이동하고 출입 선반은 -X축으로 13cm 옮겨.'
        t=src(q)
        self.assertFalse(t['warnings'])
        for r in t['requirements']:
            self.assertEqual(q[slice(*r['span'])],r['quote'])
        for r in values(t,'displacement'):
            self.assertEqual(q[slice(*r['quantity_span'])],r['literal'])
        self.assertEqual([(r['subject'],r['axis'],r['direction'])for r in values(t,'displacement')],
                         [('b','Y',1),('a','X',-1)])
    def test_compact_limit_and_omissions(self):
        t=sealed('정리 상자를 +Y축으로 0.45m 이동해. '*55)
        s=i.summary(t)
        self.assertLessEqual(len(json.dumps(s,ensure_ascii=False,separators=(',',':')).encode()),4200)
        self.assertGreater(s['omissions']['rows'],0)
        self.assertEqual(t['plan']['plan'],'untrusted')

if __name__=='__main__':unittest.main()
