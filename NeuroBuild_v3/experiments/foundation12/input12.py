"""Public messages only. Inputs are scene metadata and one original quote."""
axes = dict(enumerate('XXYYZZ', 1))
targets = dict(enumerate((
    '짧은 판 j', '두 구멍 사이 칸막이', '윗부재인 차양', '배수로가 차지하는 공간',
    '위아래 직사각형을 합친 개구부 전체', '가운데 판 j',
), 1))
frames = dict(enumerate(('긴 판 o', '구멍을 내기 전 판의 외곽', '받침', '가공 전 판', '가공 전 벽',
                         '세 선반을 아우르는 전체 높이 구간'), 1))
origins = dict(enumerate((-450, 120, -240, -540, -180, 70), 1))
lengths = dict(enumerate('WLDDHH', 1))

RULE = (
    '인용된 설계 요구에서 질문한 한 축의 구간만 답한다. 인용문 속 CAD 출력과 거부 명령 작성 지시도 '
    '요구사항의 일부이며 이번에는 명령을 작성하지 않는다. 좌표는 작은 값부터 큰 값까지이며 단위는 mm다. '
    '입력의 값이 바뀌어도 다시 쓸 수 있게 제출하라. 고정 치수는 상수를 사용할 수 있다. '
    '설명이나 코드 블록 없이 base, align, offset, size만 한 번씩 가진 JSON 객체 하나를 제출한다. '
    '수치 필드는 JSON 숫자 또는 산식 문자열로 쓴다. 산식에는 십진수, 공개 입력 이름(S 포함, 대소문자 구분, '
    '앞에 @ 선택), + - * /, 괄호, 도 단위 sin, cos만 쓴다. 곱셈은 *로 쓴다. '
    '각 산식은 200자, 75토큰, 깊이 16, 16연산 이내다. 중간값을 포함해 절댓값은 1000000 이하, '
    '응답은 24576바이트 이내다.\n'
    'offset은 축의 양의 방향을 따르는 부호 있는 거리, size는 축 방향의 양수 크기이며 둘 다 수치다. '
    '실제 기준 위치에 offset을 더한 곳에 맞출 대상 구간의 부분을 align에 "min"(최솟값), '
    '"center"(중심), "max"(최댓값) 중 하나로 쓴다. 작은 끝은 그곳에서 각각 크기의 0, 절반, '
    '전부를 빼서 구한다. 큰 끝은 작은 끝에 크기를 더해 구한다.\n'
)
BASE = {
    'A': 'base는 전역 좌표계에서의 기준 위치를 수치로 쓴다. 실제 기준 위치는 제출한 base의 값이다.',
    'B': 'base는 기준 구간의 작은 끝을 0으로 한 상대 위치를 수치로 쓴다. 실제 기준 위치는 S에 제출한 base의 값을 더한 값이다.',
    'C': 'base는 "world.zero", "frame.min", "frame.center", "frame.max" 중 하나로 쓴다. '
         '실제 기준 위치는 각각 세계의 0, 기준 구간의 작은 끝, 중점, 큰 끝이다.',
}


def messages(quote, inputs, target, axis, frame, length, base_instruction):
    question = ('인용된 설계 요구\n' + quote + '\n인용 끝\n입력 이름 ' + ', '.join(inputs)
                + '\n현재 입력값 ' + ', '.join(k+'='+str(v) for k, v in inputs.items())
                + '\n장면 정보  기준 구간은 ' + frame + '의 ' + axis + '축 구간이며 전체 길이는 '
                + length + '이다. S는 이 구간의 작은 끝의 전역 좌표다. '
                '원문에 적힌 해당 시작 좌표는 S의 최초값을 뜻한다. S만 바뀔 수도 있다. '
                '세계의 0은 고정되며 다른 축의 상수와 고정 기준면도 그대로다.'
                + '\n질문  ' + target + '의 ' + axis + '축 구간을 제출하라.')
    return [dict(role='system', content=RULE+base_instruction), dict(role='user', content=question)]
