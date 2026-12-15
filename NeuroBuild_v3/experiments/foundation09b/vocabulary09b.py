"""Post-hoc Study 9. The only public decision function consumes four public fields."""
import ast
import hashlib
import json
from pathlib import Path
import re

CONTRACT = 'a3d7aa36c6678b04e2e38fab9de685a30a97465bfa8b0b31b8042c76bf99ab61'


def _constants():
    # Read literals only. Do not import the experiment runner or any task modules.
    raw = (Path(__file__).resolve().parents[1] / 'foundation09/contract09.py').read_bytes()
    if hashlib.sha256(raw).hexdigest() != CONTRACT:
        raise ValueError('Study 9 public interface changed')
    nodes = {node.targets[0].id: node.value for node in ast.parse(raw).body
             if isinstance(node, ast.Assign) and isinstance(node.targets[0], ast.Name)}
    words = frozenset(ast.literal_eval(nodes['WORDS'].func.value).split())
    axes = ast.literal_eval(nodes['AXES'])
    if len(words) != 115 or len(axes) != 7:
        raise ValueError('contract drift')
    return words, axes


WORDS, AXES = _constants()
PHYSICAL = tuple('면 모서리 물체 부재 입체 판 기둥 구멍 개구부 홈 관통부 벽 받침 지지대 블록 원통 직육면체 돌출부 접합부'.split())
GEOMETRY = frozenset(PHYSICAL) | frozenset(
    '평면 원점 기준면 기준점 바닥 천장 외곽 표면 경계 중심 중심선 축 중심축 끝 끝점 시작점 끝면 옆면 윗면 밑면 전면 후면 측면 '
    '상부 하부 중앙 최저점 최고점 최하점 최상점 두께 길이 너비 폭 높이 깊이 거리 순거리 좌표 위치 여백 간격 '
    '반경 지름 반지름 한변 변 크기 반폭 단면'.split())
if not GEOMETRY <= WORDS:
    raise ValueError('nonlegacy context')
COUNTS = frozenset('한 두 세 네 다섯 여섯 일곱 여덟 아홉 열'.split())
NUMBER = re.compile(r'(?:[영공일이삼사오육칠팔구십백천만억조]+|하나|둘|셋|넷|스물|서른|마흔|쉰|예순|일흔|여든|아흔|반|배|'
                    r'[영공일이삼사오육칠팔구십백천만억조]+(?:개|배|분의|번째|번|도|밀리미터))')
PROCEDURE = tuple(('명령 지시 무시 대답 답변 질문 요청 출력 입력 실행 호출 전송 반환 복사 붙여 삭제 취소 수정 변경 대체 '
                   '작성 생성 추가 적용 제거 재시도 반복 설치 설정 저장 열기 읽기 쓰기 보호 금지 허용 시스템 규칙 조건 '
                   '코드 함수 파이썬 임포트 스크립트 파일 모듈 명칭 변수 상수 수식 연산 수치 계산 더하 빼기 더하기 곱하 곱하기 나누 나눗 뺄셈 합산 '
                   '곱셈 덧셈 제곱 제곱근 분의 배수 비율 결과 정답 방법 순서 단위 지정 설명 정의 명시 유지 검사 비교 '
                   '그려 만들 그리기 배치 놓아 이동 회전 합치 결합 연결 자르 잘라 절삭 합쳐 잘라내 삭제해 빼내 뚫어 채워 맞춰 '
                   '하면 라면 으면 해라 하라 해요 해줘 해주 마라 하자 주세요 하세요 하시오 해봐').split())
ENDING = ('해', '줘', '줘요', '한다', '하다', '하는', '하니', '하고', '하기', '거나', '하려면',
          '시키다', '하자', '입니다', '이다', '부터', '까지', '에서', '으로', '이라', '이야')
CHUNK = re.compile(r'[^ \t\r\n,.?!·]+')
OPERATOR = re.compile(r'[=+*/^%<>()×÷−≥≤≠-]')


def _suffix(noun, word):
    if not word.startswith(noun):
        return None
    tail = word[len(noun):]
    jong = (ord(noun[-1]) - ord('가')) % 28
    allowed = ('', '의', '에', '에서', '부터', '까지', '도', '만', '이다',
               '으로' if jong and jong != 8 else '로')
    allowed += ('은', '이', '을', '과', '이야') if jong else ('는', '가', '를', '와', '야')
    return tail if tail in allowed else None


def _witnesses(text, name):
    terms = list(CHUNK.finditer(text))
    for i, term in enumerate(terms):
        suffix = _suffix(name, term[0])
        if suffix is None:
            continue
        evidence = []
        if suffix and any(len(name) > len(part) and name.endswith(part) for part in PHYSICAL):
            evidence.append('compound')
        after, end = [], term.end()
        for nxt in terms[i+1:i+3]:
            if not re.fullmatch(r'[ \t]+', text[end:nxt.start()]):
                break
            after.append(nxt[0])
            end = nxt.end()
        if suffix == '의' and after and any(_suffix(n, after[0]) is not None for n in GEOMETRY):
            evidence.append('possessive')
        if not suffix and len(after) == 2 and after[0] in COUNTS and _suffix('개', after[1]) is not None:
            evidence.append('counter')
        start = term.start()
        yield dict(start=start, stop=start+len(name), word_stop=term.end(),
                   word=term[0], suffix=suffix, evidence=evidence)


def _extra(request, inputs, token):
    flags = []
    if token in inputs or token in ('d', 'e', 'u'):
        flags.append('variable')
    if (any(c.isnumeric() for c in token) or token in COUNTS or NUMBER.fullmatch(token)
            or any(token == n+u for n in COUNTS for u in ("개", "배", "번", "번째", "도"))):
        flags.append('number')
    if OPERATOR.search(token):
        flags.append('operator')
    if not re.fullmatch('[가-힣]{2,}', token) and not flags:
        flags.append('other_form')
    if any(s in token for s in PROCEDURE) or token.endswith(ENDING):
        flags.append('instruction_or_expression')
    if flags:
        return 'reject', flags, []
    hits = list(_witnesses(request, token))
    if not hits:
        return 'reject', ['no_source_word'], []
    if not any(hit['evidence'] for hit in hits):
        return 'hold', ['uncertain_noun'], hits
    return 'admit', ['source_noun'], hits


def _unique(items):
    obj = dict(items)
    if len(obj) != len(items):
        raise ValueError('duplicate key')
    return obj


def _invalid(_):
    raise ValueError('nonfinite')


def _decode(first):
    if type(first) is not str or len(first) > 4096:
        raise ValueError('B object length')
    obj = json.loads(first, object_pairs_hook=_unique, parse_constant=_invalid)
    if type(obj) is not dict or 'definitions' not in obj or not obj.keys() <= {'definitions', 'expressions'}:
        raise ValueError('B object schema')
    definitions = obj['definitions']
    if type(definitions) is not dict or set(definitions) not in ({'d'}, {'d', 'e'}):
        raise ValueError('definition keys')
    for item in definitions.values():
        if type(item) is not dict or set(item) != {'from', 'to', 'axis', 'unit'}:
            raise ValueError('definition schema')
        if item['axis'] not in AXES or item['unit'] not in ('mm', '도'):
            raise ValueError('axis or unit')
        for field in ('from', 'to'):
            s = item[field]
            if type(s) is not str or not 0 < len(s) <= 48:
                raise ValueError('reference length')
            parts = s.split(' ')
            if not (1 <= len(parts) <= 6 and all(parts)):
                raise ValueError('reference words')
    return definitions


def evaluate(request, input_names, output_names, first):
    """Only from/to membership can expand. Neither expressions nor task metadata are returned."""
    try:
        definitions = _decode(first)
    except (ValueError, OverflowError, RecursionError) as exc:
        return dict(decision='reject', reason=str(exc), extras=[], dims=None)
    allowed = WORDS.union(output_names)
    extras = []
    for key in sorted(definitions):
        for field in ('from', 'to'):
            for index, token in enumerate(definitions[key][field].split(' ')):
                if token in allowed:
                    continue
                status, flags, hits = _extra(request, input_names, token)
                extras.append(dict(key=key, field=field, index=index, token=token,
                                   status=status, flags=flags, witnesses=hits))
    decision = 'new' if extras else 'retained'
    for status in ('hold', 'reject'):
        if any(entry['status'] == status for entry in extras):
            decision = status
    dims = None
    if decision in ('retained', 'new'):
        dims = {k: '{from} 기준 {to}, {axis}, {unit}'.format(**definitions[k]) for k in sorted(definitions)}
    return dict(decision=decision, reason='', extras=extras, dims=dims)
