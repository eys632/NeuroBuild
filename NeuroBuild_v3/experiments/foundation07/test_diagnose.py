"""Synthetic public F2 snippets only."""
import json
import unittest
from diagnose import diagnose


def inspect(items, stage='ok'):
    text = items if isinstance(items, str) else json.dumps(items)
    return diagnose(text, stage, {'h': 31}, ['o'], {'d': '독립 수치'})


wire = dict(id='p', op='circle', center=[0,0,0], normal=[0,0,1], radius=1)
body = dict(id='o', op='extrude', profile='@p', vector=[0,0,'@h'])


class Diagnosis(unittest.TestCase):
    def test_endpoint(self):
        s = inspect([wire, body, dict(id='z', op='translate', shape='@o', vector=['@d',0,0])])
        self.assertIn('지정 입체 o까지 연결 미발견', s)
        self.assertIn('별도 종점 d → z/translate.vector[X]', s)

    def test_guard_only(self):
        s = inspect([wire, body, dict(id='g', op='>', left='@d', right=0)])
        self.assertIn('비교 사용, 형상 참조 없음', s)

    def test_cancelled_does_not_certify_change(self):
        s = inspect([dict(id='q', op='-', left='@d', right='@d'),
                     dict(wire, center=[0,'@q',0]), body])
        self.assertIn('대표 경로 d → q/-.left → p/circle.center[Y] → o/extrude.profile', s)
        self.assertIn('보장하지 않음', s)
        self.assertIn('q/-.right', s)

    def test_type_and_unknown(self):
        s = inspect([wire, dict(body, profile='@h', vector=['@zz',0,0])])
        self.assertIn('기대 단면, 실제 @h 수치', s)
        self.assertIn('@zz 미정의', s)
        self.assertIn('선행 참조', inspect([body, wire]))

    def test_bad_names_and_missing_roles(self):
        s = inspect([wire, wire, dict(id='a',op='extrude',profile='@p',normal=2)])
        for word in ('지정 출력 o 입체 필요, 실제 누락', '중복', '모호', 'vector 누락', 'normal 미등록'):
            self.assertIn(word, s)

    def test_cutoff(self):
        s = inspect(json.dumps([wire, body])[:-3], 'truncated')
        for word in ('생성 한도 종료', '읽은 명령 1', '구문 #2', '이후 미확인'):
            self.assertIn(word, s)

    def test_limit(self):
        s = inspect([wire] * 70)
        self.assertLessEqual(len(s), 2000)
        self.assertIn('이후 생략', s)

    def test_duplicate_json_key(self):
        self.assertIn('중복 키', inspect('[{"id":"o","id":"p"}]'))


if __name__ == '__main__':
    unittest.main()
