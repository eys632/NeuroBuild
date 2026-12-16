"""Render the two inventories and the common scene description. No assessment data."""
NAMES = ('S','L','U','K','V')
RULE = (
    '건축 요청에 맞게 대상의 한 축 위치 관계를 정한다. JSON 객체 하나에 base, align, offset만 한 번씩 제출한다. '
    '설명과 코드 블록은 쓰지 않는다. base와 align은 각각 목록에서 그대로 선택한 문자열이다.\n'
    '기준 쪽 base의 허용값: {base}\n대상 쪽 align의 허용값: {align}\n'
    'world.zero는 고정된 세계 좌표 0이다. 기준 쪽 frame.min, frame.center, frame.max와 대상 쪽 min, center, max는 '
    '각 구간 전체의 작은 끝, 중심, 큰 끝을 뜻한다. frame.joint와 joint는 각각 기준과 대상의 내부 면을 뜻하며 '
    '해당 목록에 있을 때만 선택할 수 있다. 두 내부 면의 치수는 항상 계산에 쓸 수 있다.\n'
    '선택한 기준점에서 축의 양의 방향으로 offset만큼 간 위치에 선택한 대상점을 놓는다. '
    'offset은 부호 있는 거리로 JSON 숫자 또는 산식 문자열로 쓴다. 반대 방향은 음수이고 0도 가능하다. '
    '십진수, 공개 변수 S, L, U, K, V(대소문자 구분, 앞에 @ 선택), + - * /, 괄호, 도 단위 sin, cos만 허용한다. '
    '곱셈은 *로 쓴다. 산식은 200자, 75토큰, 깊이 16, 16연산 이내이며 중간값을 포함해 절댓값은 1000000 이하다. '
    '응답 상한은 24576바이트다. 대상의 길이와 내부 구조는 프로그램이 처리한다.'
)
DEFS = ('기준 구간의 작은 끝 전역 좌표', '기준 구간 전체 길이', '기준의 작은 끝부터 기준 내부 면까지 거리',
        '대상 구간 전체 길이', '대상의 작은 끝부터 대상 내부 면까지 거리')


def bases(arm):
    if arm not in ('A','B','C','D'):
        raise ValueError('arm')
    return ('world.zero','frame.min','frame.center','frame.max') + (('frame.joint',) if arm in 'BD' else ())


def aligns(arm):
    if arm not in ('A','B','C','D'):
        raise ValueError('arm')
    return ('min','center','max') + (('joint',) if arm in 'CD' else ())


def menus(arm):
    return ', '.join(bases(arm)), ', '.join(aligns(arm))


def messages(scene, request, arm):
    base, align = menus(arm)
    system = RULE.format(base=base, align=align)
    dims = []
    for key, desc in zip(NAMES, DEFS):
        low, high = scene['ranges'][key]
        dims.append(f"{key}  {desc}  현재 {scene['inputs'][key]}  허용 범위 {low}~{high}")
    body = '\n'.join([
        '장면  '+scene['description'],
        '기준  '+scene['frame']+'  내부 면은 '+scene['frame_face']+'이다.',
        '대상  '+scene['target']+'  내부 면은 '+scene['target_face']+'이다.',
        '축  '+scene['axis']+'  '+scene['direction']+'  단위 mm. 모든 좌표는 같은 축에 투영한다.',
        *dims,
        '세계 원점은 고정된다. 공개 변수는 각각 또는 함께 바뀔 수 있다. 편집 후에도 요청을 만족하도록 작성한다.',
        '요청  '+request])
    return [dict(role='system', content=system), dict(role='user', content=body)]
