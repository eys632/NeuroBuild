"""New pair definitions added after the review interface was frozen."""
from trials import cases, MAP, section
from tasks import SCOPE,task
PAIR=dict(cases.PAIR)
TASKS=dict(cases.TASKS)
COMMON=dict(cases.COMMON)
DIMS=dict(cases.DIMS)
SENSORS=dict(MAP)
NEW={}

def add(group,keys,base,defs,forms,p,out,trial,sensors):
    PAIR[group]=keys
    COMMON[group]=base.format(forms[0])+SCOPE
    for key,(title,clause) in zip(keys,forms[1:],strict=True):
        NEW[key]=TASKS[key]=task(title,base.format(clause),p,out)
    DIMS[group]=dict(zip('de'[:len(defs)],defs,strict=True))
    SENSORS[group]=(trial,sensors)

add('aisle',('margin','fraction'),
    '높이 480, Y=0~300인 직육면체 세 개를 바닥에 따로 세워. 양끝 o,k의 X범위는 0~100, L−100~L이야. '
    '사이에 폭 w인 j를 둬. {} L은 900~1800, w는 220~750야. L−w가 500보다 작으면 거부, 같으면 허용해.',
    ['o 오른쪽에서 j 왼쪽까지 빈 거리, 월드 +X, mm'],
    ['o와 j 사이 빈 거리는 d야.',('고정 빈 거리','왼쪽 끝 부재와 가운데 부재 사이를 항상 200만큼 비워.'),
     ('빈 폭 배분','가운데 부재 양쪽 빈 거리의 비를 왼쪽 대 오른쪽 1대 2로 유지해.')],
    dict(L=1200,w=400),'o j k',[264],[['gap','j','o',0]])

add('perforation',('quarter','tangent'),
    'X=0~L, Y=0~600, Z=0~80인 직육면체 판을 만들어. Y=300에 반경 r인 원형 구멍 하나를 수직으로 관통시켜 o만 남겨. '
    '{} L은 800~1400, r은 45~240이야. L이 반경의 5배 이하면 거부해.',
    ['구멍 축의 월드 X 좌표, +X 양수, mm'],
    ['축 X는 d야.',('축의 상대 위치','구멍 축은 왼쪽에서 판 전체 길이의 1/4 지점이야.'),
     ('구멍 끝 여백','판의 왼쪽 끝과 구멍의 왼쪽 끝 사이 거리를 항상 150으로 유지해.')],
    dict(L=1000,r=100),'o',[338],[section([[0,300,z] for z in (1,40,79)],1,0)])

add('rib',('overlap','flank'),
    '받침은 X=0~W, Y=0~500, Z=0~90인 직육면체야. 그 위 Z=90~H에 X=0에서 시작해 Y=0~500인 직육면체 턱을 '
    '붙여 한 입체 o로 만들어. {} W는 610~1000, H는 220~480이야.',
    ['턱 윗면 전체 X폭, 양의 mm (시작면 X=0)'],
    ['턱 윗면의 X폭은 d야.',('같은 폭 분할','상단 턱과 노출된 받침의 X폭은 항상 같아.'),
     ('비례 선반','턱 옆으로 드러난 받침의 X폭을 전체 높이의 1.25배로 유지해.')],
    dict(W=800,H=320),'o',[335],[['span','o',0]])

add('basis',('local','world'),
    '평면 기준점 (500,400)에서 월드 X,Y를 +Z 기준 a도 돌린 로컬 축을 사용해. '
    '길이 L, 폭 100, 높이 160인 직육면체 o를 바닥에 두고 긴 쪽을 로컬 X에 맞춰. {} '
    'L은 380~820이고 a는 −55~65도야.',
    ['기준점에서 부재 중심까지 로컬 X 성분, 로컬 +X 양수, mm',
     '기준점에서 부재 중심까지 로컬 Y 성분, 로컬 +Y 양수, mm'],
    ['중심의 로컬 좌표는 (d,e)야.',('모서리 따라 회전','로컬 평면에서 부재 왼쪽 끝면은 X=0, 중심선은 Y=100이야.'),
     ('중심 고정 방향 전환','회전과 길이에 관계없이 월드 중심 X=800, Y=500을 유지해.')],
    dict(L=600,a=0),'o',[243,162],[['project','o',500,400,'a',i] for i in (0,1)])

add('taper',('inset','scale'),
    'Z=0에 중심이 원점이고 X폭 W, Y폭 600인 직사각형 밑면, Z=H에 중심축이 같고 축에 평행한 직사각형 윗면을 두고 '
    '대응 모서리를 직선으로 연결한 꽉 찬 입체 o를 만들어. {} W는 560~930, H는 300~600이야.',
    ['윗면 X 방향 전체 폭, 양의 mm','윗면 Y 방향 전체 폭, 양의 mm'],
    ['윗면 X폭 d, Y폭 e야.',('높이 따른 후퇴','네 변 각각에서 높이의 1/4만큼 안으로 후퇴해.'),
     ('방향별 축척','윗면은 밑면의 X폭 75%, Y폭 2/3를 유지해.')],
    dict(W=800,H=400),'o',[535,329],[['span','o',0],['span','o',1]])

add('coupling',('clearance','pitch'),
    '반경이 각각 R과 r인 두 수직 원기둥 o와 j를 바닥에 따로 세워. 높이는 각각 520과 370, '
    'o의 축은 (125,−240)이고 j의 축은 같은 X에서 +Y 방향으로 떨어져 있어. {} R은 120~320, r은 70~180이야.',
    ['o의 +Y 끝과 j의 −Y 끝 사이 순거리, 월드 +Y 양수, mm'],
    ['두 원기둥 표면 사이 순거리는 d야.',('맞은편 순거리','두 표면 사이 순거리를 j의 지름과 같게 유지해.'),
     ('축 간격 유지','두 중심축의 간격을 600으로 유지해.')],
    dict(R=240,r=120),'o j',[173],[['gap','j','o',1]])
FAMILY={k:g for g,ks in PAIR.items() for k in ks}
