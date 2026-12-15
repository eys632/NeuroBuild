import json
import unittest

from vocabulary09b import AXES, WORDS, evaluate


def definition(name='중심'):
    return {'from': '월드 원점', 'to': name, 'axis': '+X', 'unit': 'mm'}


def decide(name='중심', text='', obj=None):
    if obj is None:
        obj = {'definitions': {'d': definition(name)}, 'expressions': {'d': 'h+1'}}
    first = obj if isinstance(obj, str) else json.dumps(obj, ensure_ascii=False)
    return evaluate(text, ('h', '크기값'), ('v',), first)


class VocabularyTests(unittest.TestCase):
    def test_legacy(self):
        self.assertEqual(len(WORDS), 115)
        for name in WORDS | {'v'}:
            self.assertEqual(decide(name)['decision'], 'retained')
        for axis in AXES:
            for unit in ('mm', '도'):
                self.assertEqual(decide(obj={'definitions': {'d': dict(definition(), axis=axis, unit=unit)}})
                                 ['decision'], 'retained')

    def test_witnesses(self):
        for name, request, kind in [
                ('보강판', '부품은 보강판이야.', 'compound'),
                ('머리턱', ' 공구와 머리턱 두 개를 그려.', 'counter'),
                ('테두리', '🙂 너머 테두리의 중심을 표시해.', 'possessive'),
                ('배관벽', '배관벽으로', 'compound')]:
            result = decide(name, request)
            self.assertEqual(result['decision'], 'new')
            hit, = result['extras'][0]['witnesses']
            self.assertIn(kind, hit['evidence'])
            self.assertEqual(request[hit['start']:hit['stop']], name)
            self.assertEqual(request[hit['start']:hit['word_stop']], hit['word'])

    def test_hold(self):
        for req in ('머리턱', '머리턱의, 중심', '머리턱의\n중심', '머리턱 두 개수'):
            self.assertEqual(decide('머리턱', req)['decision'], 'hold')
        self.assertEqual(decide('보강판', '보강판')['decision'], 'hold')

    def test_nonwords(self):
        for req in ('앞보강판의 중심', '보강판재의 면', '보강 판은', '보강판는', '보강판은요',
                    'x_보강판의 중심', '보강판은=3', '(보강판은)', '다른판은', '보강판로'):
            self.assertEqual(decide('보강판', req)['decision'], 'reject')

    def test_blocked(self):
        for name in ('', 'h', 'u', '크기값', '이', '십일', '세배', '일곱', '10', '1.5',
                     'd', 'x+1', 'h/2', '실행', '복사해라', '출력판', '지시문', '회전', '임포트',
                     '바닥\n축', '판\t끝', '지시', '코드', 'box', 'sin(h)', '압출()', '보강판;'):
            self.assertEqual(decide(name, name+'의 중심')['decision'], 'reject', name)
        self.assertEqual(decide('h=3')['extras'][0]['flags'], ['number', 'operator'])

    def test_schema(self):
        for obj in ({}, {'definitions': {}}, {'definitions': {'e': definition()}},
                    {'definitions': {'d': definition()}, 'more': None},
                    '{"definitions":{},"definitions":{}}', '{"definitions":{"d":NaN}}',
                    '{"definitions":{"d":{}}}', ' ' * 4097):
            self.assertEqual(decide(obj=obj)['decision'], 'reject')
        for change in [{'unit': 'm'}, {'axis': 'X'}, {'to': None}, {'from': 5}, {'f': 'foo'}]:
            self.assertEqual(decide(obj={'definitions': {'d': dict(definition(), **change)}})
                             ['decision'], 'reject')
        for text in ('중심 '*6+'축', '중심  축', ' 중심', '중심 ', '보'*48+'판'):
            self.assertEqual(decide(text, text+'의 중심')['decision'], 'reject')
        self.assertEqual(decide('중심 '*5+'축')['decision'], 'retained')
        name = '보'*47+'판'
        self.assertEqual(decide(name, name+'의 중심')['decision'], 'new')

    def test_mixed_do_not_repair(self):
        obj = {'definitions': {'e': definition('보강판'), 'd': definition('머리턱')},
               'expressions': {'e': 'hidden', 'd': 'do not transmit'}}
        self.assertEqual(decide(text='머리턱 보강판의 축', obj=obj)['decision'], 'hold')
        self.assertEqual(decide(text='머리턱', obj=obj)['decision'], 'reject')
        result = decide(text='머리턱의 중심, 보강판의 축', obj=obj)
        self.assertEqual(list(result['dims']), ['d', 'e'])
        self.assertEqual(result['dims']['e'], '월드 원점 기준 보강판, +X, mm')
        self.assertNotIn('hidden', str(result))


if __name__ == '__main__':
    unittest.main()
