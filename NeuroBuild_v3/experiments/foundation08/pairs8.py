"""Public prompts and independent change probes prepared after the compiler freeze."""
from base8 import pairs7, trials
from tasks import SCOPE, task

PAIR = dict(pairs7.PAIR)
TASKS = dict(pairs7.TASKS)
COMMON = dict(pairs7.COMMON)
DIMS = dict(pairs7.DIMS)
SENSORS = dict(pairs7.SENSORS)
NEW = {}


def add(group, names, base, inputs, dims, common, intentions, trials0, probes, outputs='o'):
    PAIR[group] = names
    COMMON[group] = base.format(common) + SCOPE
    for key, (title, instruction) in zip(names, intentions, strict=True):
        NEW[key] = TASKS[key] = task(title, base.format(instruction), inputs, outputs)
    DIMS[group] = dict(zip('de'[:len(dims)], dims, strict=True))
    SENSORS[group] = trials0, probes


add('level', ('fixedtop', 'fixbase'),
    '중심축이 평면 좌표 (120,30)을 지나는 높이 H, 반경 r의 꽉 찬 수직 원기둥 o를 공중에 배치해. '
    '{} r은 70~190, H는 350~650이야.', dict(r=110,H=500),
    ['원기둥 윗면의 월드 Z 좌표, +Z 양수, mm'],
    '윗면 Z는 d야.',
    [('윗면 고정', '윗면 Z를 항상 730으로 유지해.'),
     ('밑면 고정', '밑면 Z를 항상 230으로 유지해.')],
    [845], [['bound','o',5]])

add('crossbar', ('elevation', 'balance'),
    'X=-100부터 X=700까지 +X 방향으로 뻗은 반경 r의 꽉 찬 수평 원기둥 o를 만들어. 중심축의 Y는 0이야. '
    '아래 기준면 Z=0과 위 기준면 Z=H는 만들지 마. {} H는 480~820, r은 65~195야. '
    'H가 r의 4배 이하이면 거부해.', dict(H=600,r=100),
    ['아래 기준면에서 원기둥 최하점까지의 +Z 순거리, mm'],
    '아래쪽 순거리는 d야.',
    [('바닥 쪽 순거리', '아래 기준면과 원기둥 사이를 항상 200만큼 비워.'),
     ('위아래 균등 배분', '원기둥과 두 기준면 사이의 위아래 빈 높이가 서로 같아야 해.')],
    [162], [['bound','o',2]])

add('pairgap', ('freegap', 'facemid'),
    'X=0~L 구간 안에 왼쪽부터 두 직육면체 o, j를 따로 놓아 줘. X폭은 o가 w, j가 100이고 '
    '두 물체 모두 Y=0~90, Z=0~350이야. {} L은 1000~1550, w는 140~275야.', dict(L=1200,w=200),
    ['왼쪽 o의 폭 중심 월드 X, +X 양수, mm', '오른쪽 j의 폭 중심 월드 X, +X 양수, mm'],
    'o의 폭 중심은 X=d, j의 폭 중심은 X=e야.',
    [('세 구간 균등 배분', '왼쪽 여백, 두 물체 사이 간격, 오른쪽 여백은 모두 같아야 해.'),
     ('서로 다른 끝 기준', 'o의 폭 중심은 전체 구간 왼쪽에서 1/3 지점, j의 폭 중심은 오른쪽 끝에서 왼쪽으로 350 떨어진 지점이야.')],
    [310,904], [['center','o',0], ['center','j',0]], 'o j')

add('recess', ('hollow', 'skin'),
    'X=0~L, Y=0~500, Z=0~H인 직육면체 윗면에서 아래로 깊이 60인 직육면체 홈을 파고 o 하나만 남겨. '
    '홈의 X폭은 200, Y 범위는 120~380이야. {} L은 850~1200, H는 80~250이야. '
    'H가 L의 1/8보다 작으면 거부하고 같으면 허용해.', dict(L=1000,H=200),
    ['홈의 폭 중심 월드 X, +X 양수, mm'],
    '홈의 폭 중심은 X=d야.',
    [('홈의 중앙 정렬', '홈의 폭 중심을 부재의 X방향 정중앙에 유지해.'),
     ('홈 왼쪽 살 두께', '왼쪽 끝 X=0부터 홈의 왼쪽 면까지 남는 재료의 폭은 항상 H의 두 배야.')],
    [464], [trials.section([[0,250,z] for z in (141,170,199)],1,0)])

add('capring', ('crown', 'rim'),
    '월드 Z축을 중심으로 아래쪽은 Z=0~100의 반경 R인 원기둥, 위쪽은 Z=100~H의 정사각기둥이야. '
    '정사각형 변은 X와 Y에 평행해. 두 부분을 이어 꽉 찬 입체 o 하나로 만들어. {} '
    'R은 290~320, H는 480~650이야.', dict(R=300,H=500),
    ['윗부분 정사각형의 한 변 전체 길이, 양의 mm'],
    '윗부분 정사각형의 한 변 길이는 d야.',
    [('한 변 고정', '정사각형의 한 변 길이를 항상 400으로 유지해.'),
     ('돌출 여유', 'Y=0에서 +X로 정사각기둥 옆면부터 원기둥 바깥까지 드러나는 폭이 H의 1/5이어야 해.')],
    [338], [['span','o',0]])

add('shear', ('plumb', 'slant'),
    '밑면은 X=0~W, Y=0~220, Z=0인 직사각형이야. 윗면은 Z=H에서 같은 방향, 같은 크기야. '
    '밑면과 윗면의 대응 꼭짓점을 직선으로 연결한 꽉 찬 입체 o를 만들어. {} '
    'W는 260~620, H는 420~890이야.', dict(W=400,H=600),
    ['밑면 대비 윗면의 월드 X 방향 이동량, +X 양수, mm', '밑면 대비 윗면의 월드 Y 방향 이동량, +Y 양수, mm'],
    '밑면에서 윗면까지 수평 이동량은 (d,e)야.',
    [('두 방향 이동량 고정', '윗면을 밑면보다 항상 +X로 100, −Y로 50만큼 옮겨.'),
     ('두 방향 이동량 비례', '윗면을 밑면보다 +X로 폭 W의 1/4, −Y로 높이 H의 1/12만큼 옮겨.')],
    [135,-93], [['shift','o',0], ['shift','o',1]])

FAMILY = {k: group for group, keys in PAIR.items() for k in keys}
