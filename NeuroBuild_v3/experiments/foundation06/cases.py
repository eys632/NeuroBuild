"""Korean public requests. Pairs entered after the interface freeze."""
from interface import F5
from designs import TASKS as prior,LEAN
from tasks import WALL,CAP,SCOPE,task

PAIR={'incline':('lean','ratio'),'support':('flush','center'),'wall':('edge','mid'),
      'stack':('total','clear'),'bore':('radial','axial'),'ray':('orbit','plane')}
FAMILY={k:g for g,pair in PAIR.items() for k in pair}
STACK=('바닥에 놓인 직육면체 o와 그 위 떨어진 직육면체 j를 만들어 줘. 둘 다 X=0~520, Y=0~360이야. '
       'o는 Z=0부터 높이 h이고 j의 두께는 t야. {} 따로 남겨. h는 400~700, t는 150~325에서 바뀌어.')
BORE=('월드 Z축을 중심으로 Z=0부터 높이 h, 바깥 반경 R인 중공 원기둥 하나를 o로 남겨 줘. '
      '가운데 구멍은 위아래로 관통하고 안쪽 반경은 높이 전체에서 동일해. {} '
      'R은 300~550, h는 280~950이야. h가 R보다 작으면 편집을 거부하고 같으면 허용해 줘.')
RAY=('반경 80인 수직 원기둥 o 하나만 세워 줘. 바닥 Z=0, 윗면 Z=500이야. {} '
     'L은 400~900, a는 −45~55도까지 각각 바뀌어.')
NEW={
 'total':task('전체 높이 고정',STACK.format('바닥부터 j 윗면까지의 전체 높이를 항상 1200으로 유지해.'),dict(h=600,t=300),'o j'),
 'clear':task('수직 간격 비례',STACK.format('두 부재의 마주보는 면 사이 빈 높이는 항상 하부 부재 높이의 절반으로 유지해.'),dict(h=600,t=300),'o j'),
 'radial':task('반경에 비례한 살 두께',BORE.format('한쪽 살 두께를 바깥 반경의 4분의 1로 유지해.'),dict(R=400,h=600)),
 'axial':task('높이에 비례한 살 두께',BORE.format('한쪽 살 두께를 원기둥 높이의 6분의 1로 유지해.'),dict(R=400,h=600)),
 'orbit':task('방향선과 원의 교점',RAY.format('평면 원점에서 +X축을 +Z 기준으로 a도 돌린 반직선 위에 중심축을 둬. '
        '원점과 중심축 사이 수평 거리는 L을 유지해.'),dict(L=600,a=0)),
 'plane':task('방향선과 기준면의 교점',RAY.format('평면 원점에서 +X축을 +Z 기준으로 a도 돌린 반직선 위에 중심축을 둬. '
        '중심축은 항상 수직면 X=L 위에도 있어야 해.'),dict(L=600,a=0))}
TASKS={k:(NEW[k] if k in NEW else prior[k]) for k in FAMILY}
DIMS={
 'incline':{'d':'윗면의 밑면 대비 월드 X 변위, +X가 양수, mm'},
 'support':{'d':'판 j의 가장 왼쪽 면 월드 X 좌표, +X가 양수, mm'},
 'wall':{'d':'왼쪽 출입구 폭 중심의 월드 X 좌표, +X가 양수, mm',
         'e':'오른쪽 출입구 폭 중심의 월드 X 좌표, +X가 양수, mm'},
 'stack':{'d':'하부 윗면부터 상부 밑면까지의 수직 순거리, 위쪽 +Z가 양수, mm'},
 'bore':{'d':'원기둥의 Z축에서 안쪽 벽면까지의 수평 반경, 바깥쪽 양수, mm'},
 'ray':{'d':'기둥 중심축의 월드 X 좌표, +X가 양수, mm',
        'e':'기둥 중심축의 월드 Y 좌표, +Y가 양수, mm'}}
COMMON={k:msg+SCOPE for k,msg in {
 'incline':LEAN.format('윗면의 바닥 대비 X 변위는 d야.'),
 'support':CAP.format('판의 왼쪽 X는 d야.'),
 'wall':WALL.format('두 출입구의 중심 X는 왼쪽 d, 오른쪽 e야.'),
 'stack':STACK.format('두 부재 사이 수직으로 비어 있는 간격은 d야.'),
 'bore':BORE.format('안쪽 반경은 d야.'),
 'ray':RAY.format('평면 중심은 독립적으로 주는 좌표 (d,e)야.')}.items()}
