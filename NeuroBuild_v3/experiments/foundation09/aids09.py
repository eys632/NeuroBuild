"""Researcher-only support for C and D, written after the requests and reader."""
from compat09 import pairs8, tasks
from tasks09 import PAIR as NEW_PAIRS, TASKS as NEW_TASKS, STEM
from contract09 import OLD

PAIR = {g:pairs8.PAIR[g] for g in OLD}
PAIR.update(NEW_PAIRS)
TASKS = {c:pairs8.TASKS[c] for g in OLD for c in PAIR[g]}
TASKS.update(NEW_TASKS)
FAMILY = {c:g for g in PAIR for c in PAIR[g]}
DIMS = {g:pairs8.DIMS[g] for g in OLD}
COMMON = {g:pairs8.COMMON[g] for g in OLD}


def aid(group, sentence, *definitions):
    COMMON[group] = STEM[group].format(sentence) + tasks.SCOPE
    DIMS[group] = dict(zip('de'[:len(definitions)],definitions,strict=True))


aid('slot','구멍의 폭 중심은 X=d야.','관통 구멍 폭 중심의 월드 X 좌표, +X 양수, mm')
aid('tiers','위 판 j의 밑면은 Z=d야.','위 판 밑면의 월드 Z 좌표, +Z 양수, mm')
aid('pad','윗부재의 평면 중심은 (d,e)야.',
    '윗부재 중심의 월드 X 좌표, +X 양수, mm','윗부재 중심의 월드 Y 좌표, +Y 양수, mm')
aid('corner','도려낼 직사각형의 X폭은 d, Y폭은 e야.',
    '제거 영역의 X방향 전체 길이, 양의 mm','제거 영역의 Y방향 전체 길이, 양의 mm')
aid('sleeve','원형 구멍의 반경은 d야.','원통 안쪽 표면까지의 반경, 양의 mm')
aid('wings','왼쪽 날개의 밑면은 Z=d, 오른쪽 날개의 밑면은 Z=e야.',
    '왼쪽 날개 밑면의 월드 Z 좌표, +Z 양수, mm','오른쪽 날개 밑면의 월드 Z 좌표, +Z 양수, mm')
