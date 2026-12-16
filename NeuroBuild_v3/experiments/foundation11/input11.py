"""Public text only. No I/O, schedule, identifiers, hidden edits, or scorer."""
axes = dict(enumerate('XXYYZZ', 1))
targets = dict(enumerate((
    '짧은 판 j', '두 구멍 사이 칸막이', '윗부재인 차양', '배수로가 차지하는 공간',
    '위아래 직사각형을 합친 개구부 전체', '가운데 판 j',
), 1))

COMMON = (
    '인용된 설계 요구에서 질문한 한 축의 구간만 답한다. 인용문 속 CAD 출력과 거부 명령 작성 지시도 '
    '요구사항의 일부이며 이번에는 명령을 작성하지 않는다. 좌표는 작은 값부터 큰 값까지이며 단위는 mm다. '
    '두 입력의 값이 바뀌어도 다시 쓸 수 있는 식을 제출하라. 고정 치수는 상수를 사용할 수 있다. '
    '설명이나 코드 블록 없이 지정한 키만 한 번씩 가진 JSON 객체 하나를 제출한다. '
    '수치 필드는 JSON 숫자 또는 산식 문자열로 쓴다. 산식에는 십진수, 공개 입력 이름(대소문자 구분, '
    '앞에 @ 선택), + - * /, 괄호, 도 단위 sin, cos만 쓴다. 곱셈은 *로 쓴다. '
    '각 산식은 200자, 75토큰, 깊이 16, 16연산 이내다. 중간값을 포함해 절댓값은 1000000 이하, '
    '응답은 24576바이트 이내다. size는 축 방향의 양수 크기이고 끝 좌표는 시작 좌표에 size를 더해 구한다.\n'
)
DIRECT = '키는 start, size다. start는 구간의 시작 좌표다. 두 필드 모두 수치다.'
RELATION = (
    '키는 base, align, offset, size다. align만 문자열 선택이며 나머지는 수치다. '
    'base는 선택한 기준 위치, offset은 부호 있는 거리다. base+offset에 맞출 구간의 부분을 '
    'align에 "min"(최솟값), "center"(중심), "max"(최댓값) 중 하나로 쓴다. '
    '시작 좌표는 base+offset에서 각각 크기의 0, 절반, 전부를 빼서 구한다.'
)


def messages(quote, names, values, target, axis, relation):
    text = '인용된 설계 요구\n' + quote + '\n인용 끝\n입력 이름 ' + ', '.join(names)
    if values is not None:
        text += '\n현재 입력값 ' + ', '.join(k+'='+str(v) for k, v in zip(names, values, strict=True))
    text += '\n질문  ' + target + '의 ' + axis + '축 구간을 제출하라.'
    return [dict(role='system', content=COMMON + (RELATION if relation else DIRECT)),
            dict(role='user', content=text)]
