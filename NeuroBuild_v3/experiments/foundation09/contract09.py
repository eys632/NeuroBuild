"""Frozen public interface. No answer keys, CAD states or hidden task metadata."""
import json
from compat09 import interface as r0, lang, shapes, encode, Problem

SEEDS = (101, 202, 303)
MODEL = 'qwen3.5:27b'
DIGEST = '64ae5b1d651fb2709d5928ccb8dcfb4bb2cc9c2c8001ac34497e36a6cf905b59'
BASE = '43a81c40ca497053efd29204907b237ef4865c0f'
OLD = ('level', 'crossbar', 'pairgap', 'recess', 'capring', 'shear')
BUDGET = dict(A=72, B=144, C=144, D=36)
# A short controlled vocabulary makes it impossible to inject formula text or a
# second instruction via the definition channel. No operator, variable or number.
WORDS = """월드 원점 기준 기준면 기준점 평면 바닥 천장 바깥 안쪽 외곽 내부 외부 표면 경계 중심 중심선 축 중심축 끝 시작 끝점 시작점 모서리 면 끝면 옆면 윗면 밑면 왼쪽 오른쪽 위 아래 앞 뒤 상단 하단 좌측 우측 전면 후면 측면 왼쪽면 오른쪽면 앞면 뒷면 상부 하부 중간 중앙 최저점 최고점 최하점 최상점 최소 최대 첫째 둘째 첫번째 두번째 물체 부재 입체 부분 두께 길이 너비 폭 높이 깊이 거리 순거리 좌표 위치 여백 간격 이동량 변위 반경 지름 반지름 한변 변 크기 반폭 절반 돌출부 접합부 판 기둥 구멍 개구부 홈 관통부 빈공간 구간 직사각형 정사각형 원 원통 원기둥 직육면체 단면 벽 받침 지지대 블록 전체 전체구간 X Y Z X축 Y축 Z축""".split()
AXES = ('+X','-X','+Y','-Y','+Z','-Z','무방향')
R_RULES = ('공개 입력은 편집 때 바뀐다. 길이 mm, 각도 도, 오른손 좌표계, 위쪽 +Z. 보호 객체 u는 정의·참조하지 마라. '
           '식은 공개 입력 이름, 십진수, + - * /, 괄호, 도 단위 sin 또는 cos만 사용한다. 곱셈은 *로 표시한다. '
           '대입·단위·설명·다른 출력 참조 금지. 각 식은 문자열 또는 수로 200자, 16연산 이내다. JSON 객체 하나만 출력해라.')
B_R = ('편집할 때 필요한 중간 치수 한 개(d) 또는 두 개(d와 e)를 직접 고르고 각각 무엇을 어디서부터 재는지 정의하고 직접식을 작성해라. '
       'definitions와 expressions만 출력한다. 두 객체의 키는 같은 치수 이름이다. 각 정의는 from, to, axis, unit 네 필드만 사용한다. '
       'from은 측정 기준, to는 대상과 측정 항목이다. 각자 아래 허용 명사나 최종 입체 이름을 공백으로 구분하여 1~6개만 쓴다. '
       '수치·계산법·형상 명령은 금지한다. axis는 양의 방향을 나타내며 '+', '.join(AXES)+' 중 하나, unit은 mm 또는 도다.\n'
       +'허용 명사 '+' '.join(WORDS)+'\n'+R_RULES+
       '\n독립 예시. 입력 t의 세 배가 v의 윗면 Z 좌표라면 '
       '{"definitions":{"d":{"from":"월드 원점","to":"v 윗면","axis":"+Z","unit":"mm"}},"expressions":{"d":"t*3"}}이다. 예시를 복사하지 마라.')
C_R = ('제공된 중간 치수별로 직접식을 작성해라. 치수 이름을 키로 하고 식을 값으로 한다. '+R_RULES+
       '\n독립 예시. 입력 t의 세 배가 v의 윗면 Z 좌표 d라면 {"d":"t*3"}이다. 예시를 복사하지 마라.')


def need(condition, message):
    if not condition:
        raise Problem('definition', message)


def definitions(obj, outputs):
    need(type(obj) is dict and set(obj) in ({'d'}, {'d','e'}), 'definition keys')
    permitted = set(WORDS).union(outputs)
    result = {}
    for key in sorted(obj):
        item = obj[key]
        need(type(item) is dict and set(item) == {'from','to','axis','unit'}, 'definition schema')
        need(item['axis'] in AXES and item['unit'] in ('mm','도'), 'axis or unit')
        for field in ('from','to'):
            s = item[field]
            need(type(s) is str and 0 < len(s) <= 48, 'reference length')
            parts = s.split(' ')
            need(1 <= len(parts) <= 6 and all(w in permitted for w in parts), 'unsafe reference')
        result[key] = '{from} 기준 {to}, {axis}, {unit}'.format(**item)
    return result


def decode_b(text, task):
    """Report the extra schema burden separately. Never repair an invalid formula."""
    need(type(text) is str and len(text) <= 4096, 'B object length')
    try:
        obj = json.loads(text, object_pairs_hook=lang.unique,
                         parse_constant=lambda _: need(False, 'nonfinite value'))
    except (ValueError, OverflowError, RecursionError):
        raise Problem('definition', 'B object syntax or duplicate keys') from None
    need(type(obj) is dict and 'definitions' in obj and set(obj) <= {'definitions','expressions'},
         'B object schema')
    dims = definitions(obj['definitions'], task['outputs'])
    try:
        source = encode(obj.get('expressions')).decode()
        trees = r0.relation(source, task, dims)
    except (ValueError, OverflowError, RecursionError) as exc:
        return dims, None, getattr(exc, 'stage', 'syntax')
    return dims, trees, 'ok'


def packet(role, task, seed, *, dims=None, common=None, b_text=None):
    """A, BR, BG, CR, CG, D. Accept exactly the fields available to this turn."""
    if role not in ('A','BR','BG','CR','CG','D') or seed not in SEEDS:
        raise ValueError('unknown arm or seed')
    if (dims is not None) != (role in ('CR','CG','D')) or (common is not None) != (role == 'D'):
        raise ValueError('unexpected assistance')
    if (role == 'BG') != (b_text is not None):
        raise ValueError('unexpected previous response')
    public = dict(inputs=task['inputs'], outputs=task['outputs'])
    request = common if role == 'D' else task['request']
    if role in ('BR','CR'):
        user = r0.spec.prompt('F2',dict(public,request=request))[1]
        if role == 'CR':
            user['content'] += '\n구할 중간 치수\n' + '\n'.join(k+' = '+s for k,s in dims.items())
        messages = [dict(role='system',content=B_R if role=='BR' else C_R), user]
    else:
        if role == 'BG':
            dims = decode_b(b_text, public)[0]
        messages = shapes.messages('G2', public, dims or {}, request)
        if role == 'A':
            for msg, suffix in zip(messages, ('\n'+r0.G_NOTE, '\n독립적인 추가 입력\n'), strict=True):
                if not msg['content'].endswith(suffix):
                    raise ValueError('upstream prompt drift')
                msg['content'] = msg['content'][:-len(suffix)]
    if sum(len(m['content'].encode()) for m in messages)+256+2048 >= 16384:
        raise ValueError('context limit')
    return dict(model=MODEL,messages=messages,
                options=dict(temperature=.2,top_p=.9,num_ctx=16384,num_predict=2048,seed=seed),
                stream=False,keep_alive='15m',think=False)


def blocks(new):
    """Williams orders. 9 of each order, 9 ab and 9 ba per cohort."""
    if len(new)!=6 or len(set(OLD+tuple(new)))!=12:
        raise ValueError('expected six distinct additional families')
    orders = ('ABDC','BCAD','CDBA','DACB')
    for i, seed in enumerate(SEEDS):
        for j in range(6):
            for z in range(2):
                cohort = (z+i+j)%2
                g = (new if cohort else OLD)[(j+2*i)%6]
                order = orders[(i*6+j+2*cohort)%4]
                side = 'ab' if (j+i+cohort)%2 == 0 else 'ba'
                roles = []
                for arm in order:
                    if arm == 'D':
                        roles.append(arm)
                    else:
                        for letter in side:
                            roles.extend(arm+mode+letter for mode in (('',) if arm=='A' else ('R','G')))
                yield dict(group=g, cohort=('old','new')[cohort], seed=seed, key=f'{g}-{seed}',
                           order=order, side=side, roles=roles)


def parts(records, arm, side):
    """C and D resolve the same stored R object. D's G is shared by a and b."""
    if arm not in ('A','B','C','D') or side not in ('a','b'):
        raise ValueError('invalid assignment')
    if arm == 'A':
        return None, records['A'+side]
    if arm == 'D':
        return records['CR'+side], records['D']
    return records[arm+'R'+side], records[arm+'G'+side]


def uses(rows, outputs, dims):
    deps = {name: set(shapes._refs(args)) for name, (_, *args) in rows}
    def origins(keys):
        result = set(keys)
        for name in reversed(deps):
            if name in result:
                result.update(deps[name])
        return result
    geo = origins(outputs)
    cmp = origins(name for name,(op,*_) in rows if op in lang.GUARD)
    return {k: ('solid' if k in geo else 'comparison' if k in cmp else 'unused') for k in dims}


def assemble(arm, task, rel, geom, supplied=None):
    """Produce only a checked F2 document. Keep R and G failures separate."""
    if (supplied is not None) != (arm in ('C','D')) or arm not in ('A','B','C','D'):
        raise ValueError('unexpected dimension source')
    info = dict(errors={}, trace={}, doc=None)
    dims, trees = supplied or {}, {}
    if arm != 'A':
        if rel['stage'] != 'ok':
            info['errors']['R'] = rel['stage']
        else:
            try:
                if arm == 'B':
                    dims, trees, status = decode_b(rel['text'], task)
                    if status != 'ok':
                        info['errors']['R'] = status
                else:
                    trees = r0.relation(rel['text'], task, dims)
            except Problem as exc:
                info['errors']['R'] = exc.stage
    info.update(dims=dims, trees=trees)
    if geom['stage'] != 'ok':
        info['errors']['G'] = geom['stage']
    elif arm != 'B' or dims:
        try:
            rows = shapes.compile_g('G2', geom['text'], task, dims, info['trace'])
            info.update(rows=rows, use=uses(rows, task['outputs'], dims))
        except Problem as exc:
            info['errors']['G'] = exc.stage
    if not info['errors']:
        try:
            doc, aliases = r0.compose(task, trees, rows)
            lang.bind(lang.parse('F2',doc), task['inputs'], task['outputs'])
            info.update(doc=doc, aliases=aliases)
        except Problem as exc:
            info['errors']['join'] = exc.stage
    return info
