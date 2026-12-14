"""New user requests only. No common geometry rewrites, reference programs or probes."""
from compat09 import tasks

PAIR, TASKS, STEM = {}, {}, {}


def add(group, keys, inputs, outputs, stem, a, b):
    PAIR[group] = keys
    STEM[group] = stem
    for key, clause in zip(keys, (a,b), strict=True):
        TASKS[key] = tasks.task(key, stem.format(clause), inputs, outputs)


add('slot', ('slotmid','slotland'), dict(W=700,w=300), 'o',
    'X=0~W, Y=0~320, Z=0~70인 판에 X폭 w, Y=80~240인 직사각형 구멍을 위아래로 완전히 뚫고 판 o만 남겨. '
    '{} W는 600~850, w는 180~550이야. W에서 w를 뺀 값이 300보다 작으면 거부하고 300은 허용해.',
    '구멍의 좌우에 남는 재료 폭이 서로 같아야 해.',
    '구멍 오른쪽에 남는 재료 폭을 항상 200으로 유지해.')

add('tiers', ('tiergap','tierair'), dict(H=600,t=120), 'o j',
    'X=0~440, Y=0~290인 수평 직육면체 판 두 장을 서로 분리해. 둘 다 두께 t야. 아래 판 o는 Z=0에서 시작하고 위 판 j는 그 위에 떠 있어. '
    '천장 기준면 Z=H는 만들지 마. {} H는 570~810, t는 80~260이야. H가 t의 3배 이하면 거부해.',
    '두 판 사이의 수직 빈 거리는 항상 180이야.',
    '두 판 사이의 빈 높이와 위 판 윗면부터 천장까지 빈 높이를 같게 해.')

add('pad', ('padaxis','padcross'), dict(W=800,D=500), 'o',
    'X=0~W, Y=0~D, Z=0~60인 직육면체 받침 위에 X폭 120, Y폭 80, 높이 140인 직육면체 하나를 세워 붙이고 단일 입체 o로 만들어. '
    '{} W는 700~960, D는 420~580이야.',
    '윗부재의 평면 중심을 받침 왼쪽부터 폭의 1/4, 앞쪽부터 깊이의 절반 지점에 둬.',
    '윗부재의 평면 중심은 X가 받침 깊이의 2/5, Y가 받침 폭의 5/16이야.')

add('corner', ('cornersquare','cornerlegs'), dict(L=720,B=480), 'o',
    'X=0~L, Y=0~B, Z=0~95인 직육면체의 +X와 +Y가 만나는 모서리에서 직사각형을 두께 전체에 걸쳐 도려내 ㄴ자 판 o를 만들어. '
    '절단면은 좌표축에 수직이야. {} L은 640~910, B는 400~610이야.',
    '도려낸 평면은 한 변이 B의 절반인 정사각형이야.',
    '뒤쪽 끝에 남는 재료의 X폭은 전체 길이의 2/3이고 오른쪽 끝에 남는 재료의 Y폭은 항상 240이야.')

add('sleeve', ('sleevewall','sleevebore'), dict(R=120,L=400), 'o',
    '평면 X=-80, Z=160을 지나는 Y방향 축을 따라 Y=-100부터 길이 L인 원통형 부재 o를 만들어. '
    '바깥 반경 R이고 동심 원형 구멍이 양 끝까지 뚫려 있어. {} R은 105~165, L은 300~460이야.',
    '원통 벽의 두께를 항상 40으로 유지해.',
    '구멍의 지름을 길이 L의 2/5로 유지해.')

add('wings', ('wingtop','wingfloor'), dict(H=640,t=80), 'o',
    'X=-60~60, Y=0~180, Z=0~H인 직육면체 기둥의 양 옆에 직육면체 날개 두 개를 붙여 입체 o 하나로 만들어. '
    '양쪽 모두 Y=0~180, 두께는 Z방향으로 t야. 왼쪽 날개는 기둥에서 -X로 200, 오른쪽은 +X로 320 튀어나와. '
    '{} H는 550~850, t는 55~130이야.',
    '왼쪽 날개 윗면은 기둥 높이의 절반, 오른쪽 날개 윗면은 기둥 높이의 3/4 지점이야.',
    '바닥부터 왼쪽 날개 밑면까지 240, 오른쪽 날개 밑면까지 400을 항상 유지해.')
