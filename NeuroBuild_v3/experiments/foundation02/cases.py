"""Study 2. Dimensions in millimetres, right-handed, +Z is up."""
CASES = {
    'box': dict(L=3000,T=200,H=2600),
    'cylinder': dict(R=500,H=2000),
    'elbow': dict(L=3000,T=160,W=2000,H=2500),
    'roof': dict(L=3000,W=2200,h=300,H=1300),
    'arch': dict(L=4000,T=200,H=3000,R=600,h=1700),
    'oculus': dict(L=4000,T=200,H=3000,R=600,h=1500),
    'dome': dict(R=1600),
    'curve': dict(r=1800,R=2000,H=2500),
    'stairs': dict(N=10,r=350,R=1350,W=300,h=180,T=75,alpha=24),
    'loft': dict(L=3200,W=1600,H=3000),
    'bend': dict(R=1800,r=160),
}
EDITS = dict(box=('L',3500),cylinder=('R',575),elbow=('T',190),roof=('H',1500),
             arch=('R',700),oculus=('h',1700),dome=('R',1800),curve=('r',1620),
             stairs=('h',205),loft=('W',1850),bend=('r',185))
def variant(key,edit=False):
    d=CASES[key].copy()
    if edit:
        k,val=EDITS[key]
        d[k]=val
    return d
LABELS = {
    'box': ('직육면체 벽', '얇고 긴 직육면체 한 개의 길이를 바꿉니다.'),
    'cylinder': ('원기둥','원형 단면의 반지름을 바꿉니다.'),
    'elbow': ('ㄱ자 파티션','두 부분이 한 몸으로 연결된 칸막이의 두께를 바꿉니다.'),
    'roof': ('경사 지붕','아랫면은 수평으로 두고 높은 쪽의 높이를 바꿉니다.'),
    'arch': ('아치형 출입구','바닥에 닿는 출입구의 윗부분은 반원입니다. 반지름을 바꿉니다.'),
    'oculus': ('원형 개구부','원형 구멍의 중심 높이를 바꿉니다. 벽 앞뒤가 모두 뚫려야 합니다.'),
    'dome': ('반구','구를 수평으로 절반 자른 꽉 찬 입체입니다. 반지름을 바꿉니다.'),
    'curve': ('곡선 벽','90도 원호를 따라 선 벽의 안쪽 반지름을 바꿉니다.'),
    'stairs': ('나선형 계단판','서로 분리된 직사각형 발판 10개의 높이 간격을 바꿉니다.'),
    'loft': ('사각뿔대','수평 단면이 일정한 비율로 줄어드는 입체의 윗변을 바꿉니다.'),
    'bend': ('굽은 원형 봉','원형 단면이 90도 원호를 따라갑니다. 봉 단면의 반지름을 바꿉니다.'),
}
