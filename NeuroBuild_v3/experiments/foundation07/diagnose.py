"""Read-only structural diagnostics on the received G alone. No execution or grade imports."""
import json
import math
import re
from collections import defaultdict, deque

# Frozen F2 surface. Only the names and roles in the writing contract are needed here.
SPEC = {
    **{k: ('n', 'left right', 'nn') for k in '+-*/'},
    **{k: ('b', 'left right', 'nn') for k in ('>', '<', '>=', '<=')},
    'sin': ('n', 'angle', 'n'), 'cos': ('n', 'angle', 'n'),
    'rect': ('w', 'origin width depth', 'vnn'),
    'circle': ('w', 'center normal radius', 'vvn'),
    'extrude': ('s', 'profile vector', 'wv'),
    'revolve': ('s', 'profile center axis angle', 'wvvn'),
    'loft': ('s', 'bottom top', 'ww'),
    'cut': ('s', 'base tool', 'ss'),
    'union': ('s', 'left right', 'ss'),
    'intersect': ('s', 'left right', 'ss'),
    'translate': ('s', 'shape vector', 'sv'),
    'rotate': ('s', 'shape center axis angle', 'svvn'),
}
TYPE = dict(n='수치', v='3성분 벡터', w='단면', s='입체', b='비교')
IDENT = re.compile('[A-Za-z][A-Za-z0-9_]{0,31}')


def _visible(value):
    if isinstance(value, str):
        return re.sub('[^a-zA-Z0-9@_+*<>=/.-]', '?', value[:42]) or '(빈 문자열)'
    return type(value).__name__


def _unique(items):
    row = {}
    for key, value in items:
        if key in row:
            raise ValueError('중복 키 ' + _visible(key))
        row[key] = value
    return row


def _rows(text, notes):
    """Only completely decoded array entries. Never append a missing character."""
    s = text.strip()
    fence = re.fullmatch(r'```[a-zA-Z0-9_-]*[ \t]*\r?\n([\s\S]*?)\r?\n```', s)
    if fence:
        s = fence[1].strip()
    decoder = json.JSONDecoder(object_pairs_hook=_unique)
    items = []
    pos = 0
    try:
        if not s.startswith('['):
            raise ValueError('배열 시작 기호 없음')
        pos = 1
        while True:
            pos = re.compile(r'\s*').match(s, pos).end()
            if s[pos:pos+1] == ']':
                if s[pos+1:].strip():
                    pos += 1
                    raise ValueError('배열 뒤 추가 문자')
                if not items:
                    notes.append('빈 명령 배열')
                return items, True
            if items:
                if s[pos:pos+1] != ',':
                    raise ValueError('쉼표 또는 배열 끝 없음')
                pos = re.compile(r'\s*').match(s, pos+1).end()
            if len(items) == 64:
                raise ValueError('64명령 초과')
            row, pos = decoder.raw_decode(s, pos)
            items.append(row)
    except (ValueError, OverflowError, RecursionError) as exc:
        pos = getattr(exc, 'pos', pos)
        detail = exc.msg if isinstance(exc, json.JSONDecodeError) else str(exc)[:60]
        notes.append(f'구문 #{len(items)+1} 본문 {pos+1}자 부근 {detail}. 이후 미확인')
        return items, False


def diagnose(text, stage, inputs, outputs, dims):
    """Report syntax, typed edges and reachability. Directed edges do not imply motion."""
    header = {'ok': '통상 종료', 'truncated': '생성 한도 종료'}.get(stage, '종료 상태 미확인')
    if not isinstance(text, str) or len(text.encode('utf8', errors='replace')) > 24576:
        return header + '\n본문 없음 또는 바이트 제한 초과. 전체 미확인'
    notes = []
    items, complete = _rows(text, notes)
    types = {k: 'n' for k in (*inputs, *dims)}
    indices = {k: 0 for k in types}
    commands = {}
    ambiguous = set()
    for i, row in enumerate(items, 1):
        if not isinstance(row, dict):
            notes.append(f'#{i} 명령 객체 필요, 실제 {type(row).__name__}')
            continue
        name, op = row.get('id'), row.get('op')
        name_op = f'#{i} {_visible(name)}/{_visible(op)}'
        if not isinstance(name, str) or not IDENT.fullmatch(name):
            notes.append(f'{name_op} id 형식 또는 누락')
            continue
        if name == 'u' or name in indices:
            notes.append(f'{name_op} 중복 또는 예약 이름. 참조 모호')
            ambiguous.add(name)
            continue
        indices[name] = i
        if not isinstance(op, str) or op not in SPEC:
            notes.append(f'{name_op} 연산 미정의 또는 누락')
            continue
        types[name] = SPEC[op][0]
        commands[name] = (row, op, name_op)
    for name in outputs:
        if types.get(name) != 's':
            what = TYPE.get(types.get(name), '누락' if complete else '미확인')
            notes.append(f'지정 출력 {name} 입체 필요, 실제 {what}')

    uses = defaultdict(list)
    for name, (row, op, label) in commands.items():
        _, fields, args = SPEC[op]
        roles = fields.split()
        for field in row:
            if field not in ('id', 'op') and field not in roles:
                notes.append(f'{label}.{_visible(field)} 미등록 인수. 명세 {fields}')

        def check(x, role, want):
            prefix = f'{label}.{role} 기대 {TYPE[want]}'
            if want == 'v' and isinstance(x, list):
                if len(x) != 3:
                    notes.append(f'{prefix}, 실제 {len(x)}성분')
                for i, comp in enumerate(x[:3]):
                    check(comp, role+'['+'XYZ'[i]+']', 'n')
                return
            if type(x) in (int, float):
                if abs(x) > 1_000_000 or not math.isfinite(x):
                    notes.append(f'{prefix}, 수치 범위 초과')
                elif want != 'n':
                    notes.append(f'{prefix}, 실제 수치')
                return
            if isinstance(x, str) and x.startswith('@'):
                ref = x[1:]
                if ref in ambiguous or ref not in types:
                    why = '모호' if ref in ambiguous else '미정의' if complete else '정의 미확인'
                    notes.append(f'{prefix}, {_visible(x)} {why}')
                    return
                if types[ref] != want:
                    notes.append(f'{prefix}, 실제 {x} {TYPE[types[ref]]}')
                if indices[ref] >= indices[name]:
                    notes.append(f'{label}.{role} {x} 선행 참조(정의 #{indices[ref]})')
                uses[ref].append((name, f'{name}/{op}.{role}'))
                return
            actual = '문자열 ' + _visible(x) if isinstance(x, str) else type(x).__name__
            notes.append(f'{prefix}, 실제 {actual}')

        for field, arg in zip(roles, args):
            if field not in row:
                notes.append(f'{label}.{field} 누락, 기대 {TYPE[arg]}')
            else:
                check(row[field], field, arg)

    def reach(start):
        # Shortest named path per destination. Keep every direct use separately.
        paths = {start: []}
        q = deque([start])
        while q:
            here = q.popleft()
            for target, call in uses[here]:
                if target not in paths:
                    paths[target] = paths[here] + [call]
                    q.append(target)
        return paths

    lines = [f'{header}. 읽은 명령 {len(items)}. 이름 연결은 수치 변화나 적합을 보장하지 않음.']
    if notes:
        lines.append('검출 항목. 경로는 읽힌 범위의 명목 참조만 표시.')
        lines.extend(notes)
    else:
        lines.append('구문·이름·인수 자료형에서 발견된 항목 없음. 수치·실행 미검사.')
    out = [k for k in outputs if types.get(k) == 's']
    abandoned = [k+'/'+op for k, (_, op, _) in commands.items()
                 if types[k] in ('w','s') and not any(o in reach(k) for o in out)]
    for dim in dims:
        paths = reach(dim)
        missing = [o for o in outputs if o not in paths or o not in out]
        tests = [k for k in paths if types[k] == 'b']
        line = f'{dim} 직접 사용 ' + (', '.join(edge for _,edge in uses[dim]) or '발견 안 됨')
        if tests:
            only = not any(types[k] in ('w','s') for k in paths)
            line += ('. 비교 사용, 형상 참조 없음 ' if only else '. 비교 사용 ') + ', '.join(tests)
        lines.append(line)
        if missing:
            lines.append(f'{dim}에서 지정 입체 {", ".join(missing)}까지 연결 미발견')
        for name in out:
            if name in paths:
                lines.append('대표 경로 ' + ' → '.join([dim, *paths[name]]))
        tails = [k for k in paths if types[k] in ('s', 'w') and k not in out and not uses[k]]
        for name in tails:
            lines.append('별도 종점 ' + ' → '.join([dim, *paths[name]]))
    if abandoned:
        lines.append('지정 출력에 닿지 않은 별도 형상 ' + ', '.join(abandoned))
    result = '\n'.join(lines)
    return result if len(result) <= 2000 else result[:1960] + '\n… 진단 길이 제한으로 이후 생략'
