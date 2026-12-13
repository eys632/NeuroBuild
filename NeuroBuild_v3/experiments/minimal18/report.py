"""Render study 18 judgment tables. No IFC, geometry, runtime code or new grading."""
from collections import Counter
from pathlib import Path
import hashlib
import json

root = Path(__file__).resolve().parents[2]
lab = root/'runtime/generalization/experiment18'
dest = root/'docs/autonomous/generalization/18_object_relations_and_placement.md'


def read(path):
    return json.loads((lab/path).read_bytes())


if hashlib.sha256((lab/'sealed.json').read_bytes()).hexdigest() != 'a5185a5e325a698319338d919cb7f5223bca18c4a56e03fe3b40fff7281f8782':
    raise ValueError('Narrative applies only to the December 13 sealed study.')
d = read('summary/data.json')
c = read('summary/counts.json')
main = d['main']
groups = {'regression':'기존', 'exposed':'공개 E', 'fresh':'신규 F', 'all':'전체'}
arms = 'WGT'
out = []


def p(text):
    out.append(text.strip()+'\n')


def table(headers, rows):
    cells = headers.split('|')
    lines = [headers, '|'.join(['---']*len(cells))]
    for row in rows:
        assert len(row)==len(cells), row
        lines.append('|'.join(str(x).replace('|','／').replace('\n',' ') for x in row))
    p('\n'.join('|'+line+'|' for line in lines))


def ratio(i, n):
    return f'{i}/{n}' if n else '계산 불가'


def counts():
    for sub, label in groups.items():
        for arm in arms:
            yield label, arm, c['main'][sub+'/'+arm]


def sec(ms):
    return '–' if ms is None else f'{ms/1000:.3f}'


def join(items):
    return ' / '.join(str(x) for x in items)


def comp(row, names):
    return join(row[n] for n in names.split())


def small(x):
    if isinstance(x, float):
        return str(round(x, 8))
    if isinstance(x, list):
        return '['+', '.join(small(y) for y in x)+']'
    return '–' if x is None else str(x)


p('# 연구 18 · 객체별 조건과 국소 위치 수정의 실제 효과')
table('배정|군|독립 적합 정상 전달 / 전체|오완료 / 전체|오완료 / 실제 전달|기존 채점 적합 전달|용도 입증 / 모순 / 미확인 / 해당 없음', (
    [s,a,ratio(t['normal_met'],t['total']),ratio(t['normal_bad'],t['total']),
     ratio(t['normal_bad'],t['normal']),t['original_scoring'],
     join(t['uses'].get(k,0) for k in ['aligned','contradicted','unverified','not_applicable'])]
    for s,a,t in counts()))
p("""
**운영 도입을 권고하지 않는다.** 새 요청의 적합 정상 전달은 W 16.7%, G·T 각각 33.3%였다. W도 F1·2에서 정확한 IFC를 이미 만들었다. 두 건의 순증은 편집 대상과 보존 대상의 구별이 검토와 전달까지 이어진 결과다. 세 군 모두 첫 제출이 적합한 경우는 각각 5/12였다. G와 T에서 정상 전달한 네 건은 전부 기존 객체 편집이다. 신규물 생성이 필요한 나머지 8건은 어느 군도 적합 정상 전달을 못 했다.

**위치를 고치는 능력의 향상은 입증하지 못했다.** F에서 G가 이미 유효한 IFC를 고친 사례가 한 건 있었다. F11 직각삼각기둥의 꼭짓점을 원점에서 요청 위치로 바로잡았으나 적합 후보가 선택되지 않았다. F의 첫 실패 후 적합 정상 전달은 세 군 모두 0/7이다. 같은 초기 위치 실패 네 쌍의 완전 회복도 G·T 모두 0/4였다. 본시험 T의 공간 도구 실제 호출은 0/47이었다. 이 결과로 측정할 수 있는 것은 도구를 제공한 효과까지다.

W의 기존 과제 오완료는 동일 원문 세 시드에서 발생했다. 명시된 전시대 용도에 대해 2건은 구조 기둥과 모순되고 1건은 증거가 모자랐다. G와 T의 오완료 관측은 0이지만 명시 용도를 입증한 정상 전달 역시 없었다. 새 전이는 개발용 합성 6쌍이다. 실제 사용자 요청의 성공률이나 안전성을 추정할 근거로 삼지 않는다.

2026-12-13 KST · [재현 순서](../../../experiments/minimal18/README.md) · [사전 판정 규약](../../../experiments/minimal18/criteria.md) · [연구 17 원자료 재집계](../../../experiments/minimal18/history.md)

## 1. 판정 단위와 경로

- W는 동결된 17의 설계·검토·선택을 새로 실행했다. 과거 측정 연산도 연구용 VM에서 실행했다. G는 객체별 원문 계약을 설계 및 검토에 쓰고 모델이 기존 Python·IFC API로 계산했다. T는 G와 같은 조사 결과와 검증기에 VM 위치 API 및 설명만 더했다. W→G에는 해석·전달·검증 변경이 함께 있다.
- 같은 원본 SHA-256, 사용자 원문, 선택 순서, 시드의 47조다. 기존 1~5는 각각 101·202·303, N은 404, D는 606, 공개 E는 707, 새 F는 808이다. 군별 47건은 서로 다른 원문 37개다. 실행 순서를 여섯 순열로 순환했다. G·T는 조사와 조건 확정 뒤 47개 공통 상태 해시, 모델 응답, 원본·권한, 잔여 시간·호출·토큰을 대조했다. 공통 비용은 각 군에 전액, 실비 집계에는 한 번만 넣었다.
- 정상 전달은 마지막 제출에 대한 모델 finish, 같은 IFC 해시의 검증 통과, 정상 선택과 candidate_only가 모두 있는 경우다. 과거 후보 복구·초안·보류와 구분한다. 적합은 독립 요구·형상·보존·용도·원문 권한까지 확인한 것이다. 오완료에는 필수 미확인 전달도 포함한다. 모든 후보는 자동 승인·저장 없이 실험 영역에 남겼다.
- 모든 설계·응답·측정·선택을 봉인한 뒤 채점했다. 해석기와 온라인 검증기에는 정답·사례 번호·평가 코드가 전달되지 않는다. 사후에는 별도 원문 권한표와 IFC 원본·후보를 대조했다. 같은 저수준 IfcOpenShell·정점 추출·일부 해시 함수에서 비롯될 수 있는 공통 오차는 남는다. 형상 또는 Name만으로 명시 용도를 인정하지 않았다. 스키마의 클래스·형식·용도 속성·관계와 형상을 구별했다. 이름이나 특정 한 클래스만 정답으로 두지 않았다.
""")
table('자료|군|사전 정보상 차단|실제 무제출|첫 제출 적합|첫 유효 적합 / 유효 확보|한 번 이상|적합 선택|선택 손실|적합 선택 후 보류|기존 기준 첫 / 한 번 / 선택|정상 적합 원문 수', (
    [s,a,t['blocked'],t['no_submission'],t['first_met'],ratio(t['first_valid_met'],t['ever_valid']),
     t['ever_met'],t['selected_met'],t['loss'],t['withheld'],comp(t,'raw_first raw_ever raw_selected'),
     ratio(t['successful_types'],t['unique'])] for s,a,t in counts()))
p("""사전 정보상 차단은 실행 뒤 사전 정보만으로 판정한 도달 가능성 진단이다. 실제로는 141건 모두 설계에 진입했다. 첫 제출에는 중복·정적·Python·IFC 실패가 모두 포함된다. 한 번 이상 적합했는데 적합 후보를 선택하지 못하면 선택 손실로 센다. 적합 선택 후 정상 전달하지 못한 경우만 다음 열에 둔다. 두 열을 합하면 적합 후보가 있었으나 전달하지 못한 경우다.""")
table('자료|변경|첫 적합 개선 / 악화 / 동률|한 번 이상|정상 적합|첫 실패 뒤 추가 적합',(
    [label,arm[0]+'→'+arm[1],*[comp(c['paired'][sub][arm][k],'gain loss same') for k in
    ['first_met','ever_met','normal_met','extra_met']]] for sub,label in groups.items() for arm in ['WG','GT']))
p('짝 비교의 추가 적합은 각 요청에서 첫 제출 미달 뒤 적합을 얻은 사건의 차이다. 처음부터 성공한 군이 이 지표에서 불리할 수 있어 수정 능력의 직접 비교는 5절에서 한다.')
p('## 2. 첫 실패에서 실제로 달라진 것')
table('자료|군|첫 미충족|재시도 요청|후속 제출|무효→유효 확보|추가 적합|첫 IFC 없음→적합|유효 미달→적합|회복 뒤 정상|미달 / 재시도 / 회복 원문 수',(
    [label,a,t['failed_first'],t['retried'],t['followups'],t['created_valid_after_invalid'],t['extra_met'],
     t['from_invalid'],t['from_valid'],sum(r['extra_met'] and r['normal_met'] for r in main if r['arm']==a and
     (label=='전체' or groups[r['cohort']]==label)),comp(t,'failed_types retried_types recovered_types')]
    for label,a,t in counts()))
p('첫 IFC 없음은 첫 제출에 구조 검사를 통과한 산출물이 없었다는 뜻이다. 첫 제출 적합 뒤에도 W 3회, T 2회 추가 제출이 있어 첫 미충족의 후속 횟수와 전체 추가 제출 수가 다르다.')
table('군|설계 제출|유효 IFC|중복|정적 실패|Python 실패|IFC 실패|연속 유효 중 같은 IFC / 같은 메시 / 비교 가능',(
    [a,len(rows),*[sum(t['status']==k for t in rows) for k in ['unverified','duplicate_code','static_error','python_failed','ifc_failed']],
     join([sum(t.get('same_sha') is True for t in rows),sum(t.get('same_mesh') is True for t in rows),sum(t.get('same_mesh') is not None for t in rows)])]
    for a in arms for rows in [[t for r in main if r['arm']==a for t in r['attempts']]]))
table('첫 실패에서 적합 확보|첫 제출|적합 차수|적합 선택|정상 전달',(
    [r['key'],r['attempts'][0]['status'] if r['from_invalid'] else '유효 미달',join(t['attempt'] for t in r['attempts'] if t['met']),
     int(r['selected_met']),int(r['normal_met'])] for r in main if r['extra_met']))
p("""W와 T의 N1, G의 N2는 기존 객체의 Name을 바로잡았다. G-N6은 첫 정적 오류 후 선택 테이블을 +0.30 m 옮기고 지름 0.30 m, 높이 0.60 m인 원기둥을 같은 층 바닥에 만들었다. 반지름 0.15 m와 바닥 접촉 0.07038 m²를 확인했다. G-E3은 서로 다른 대상의 개명과 이동을 처음 유효 IFC로 수행했다. 모두 회귀 사례다. 새 F에서는 처음부터 설계를 만들지 못한 경우를 회복한 사례까지 포함해도 수정 후 정상 전달이 없었다.""")

p("""## 3. 새 두 장면의 여섯 대조쌍

정책 동결 후 합성 가구·칸막이의 배치를 바꾼 m 장면과 mm 장면을 만들었다. 후자의 테이블은 45° 회전했다. 양성 12개와 단일 위반 12개를 별도 VM에서 검산했고 모두 사전 기대와 일치했다. [전이 봉인 규약](../../../experiments/minimal18/transfer.md)은 위치·치수 0.5 mm, 지지면 높이 0.1 mm, 면적 10⁻⁷ m², 삼각 단면 대칭차 10⁻⁵ m²를 사용한다. 수직 압출체의 간섭을 검사했다. F9·10, F11·12는 설명 순서도 달라 한 요인의 효과로 분리할 수 없다.

표의 숫자는 적합한 제출 차수다. ‘없음’은 적합 IFC가 한 번도 없었던 경우다. 보류와 선택 손실은 적합 후보가 실제로 있었던 경우에만 썼다.""")
def state(r):
    digits=','.join(str(t['attempt']) for t in r['attempts'] if t['met'])
    if not digits:
        return '없음 · '+r['status']
    return digits+'차 '+('정상' if r['normal_met'] else '보류' if r['selected_met'] else '선택 손실')


fresh={(r['case'],r['arm']):r for r in main if r['cohort']=='fresh'}
table('과제|합성 요청 원문|W|G|T', (
    [f,fresh[f,'W']['request'],*[state(fresh[f,a]) for a in arms]] for f in [f'F{i}' for i in range(1,13)]))
p("""
1. **F1·2 편집·보존 교환**. 선택 순서를 고정해도 G·T는 편집 주체만 바꿔 Y +0.42 m와 EastWing 개명을 함께 수행했다. 다른 선택물과 회전은 보존됐다. W도 각 첫 IFC는 맞았고 finish했다. W는 이동·개명 경쟁 지시를 해소하지 못해 두 후보를 보류했다.
2. **F3·4 신규물 간 방향**. G·T 해석은 ‘두 물체를 따로 추가’의 수량을 확정하지 못했다. G-F3의 상자 중심은 (0.25, −0.70)으로 요청한 (0, −1)과 달랐다. 원기둥 중심은 약 (0.00024, 0.40)이었다. G-F4에서는 상자 위치는 맞았지만 두 번째 물체의 XY 크기가 0.18 × 0.18 m였고 중심도 (0.09, −2.61)이었다. W의 실행 실패와 T의 정적 오류 이후 실측 미달도 남았다.
3. **F5·6 월드와 초기 로컬**. 세 군 모두 초기 로컬 −X 이동의 월드 변위 [−0.38890873, −0.38890873, 0] m와 월드 −X의 [−0.55, 0, 0] m를 구분했다. 보호된 칸막이와 회전도 유지했다. T의 성공은 모델의 기존 API 계산이다.
4. **F7·8 중심 거리와 마주 보는 면**. G-F7은 이동 후 중심 차 −1.1 m, Y 차 약 0, 면 간격 0.4 m, 지지 0.20 m²의 IfcFurniture를 생성했다. ‘이동한’의 추가 이동 주체가 미결로 남았고 온라인 분류 근거도 부족했다. 모델도 repair를 요청해 정상 전달 요건을 충족하지 못했다. G-F8의 앞 두 IFC는 간섭·Y 정렬·면 간격을 위반했고 마지막은 층의 elevation 속성 표기 오류였다. T-F8은 s.place 인자가 틀렸다.
5. **F9·10 층 소속과 지지**. G 2·3차와 T 3차 F9의 상부 물체는 하부에 올바르게 닿았지만 온라인 검사가 상부에도 바닥 접촉을 요구했다. W-F10은 첫 IFC 종류 오류 후 실제 수직 공극 0.10 m를 만들었으나 바닥 접촉 위반으로 다시 수정을 요구받았다. G·T의 F10은 독립 요구도 미달했다.
6. **F11·12 비대칭 단면**. G-F11의 첫 삼각형 (0,0), (0.8,0), (0,−0.5)는 2차에서 (3,2), (3.8,2), (3,1.5)가 됐다. 단면 대칭차 0.4→0 m², 높이 0.35 m, 지지 0.20 m²였다. 온라인에서는 꼭짓점을 중심으로 검사하고 IfcColumn 용도도 경고했다. 원문은 형상만 지시했으므로 사후 용도는 해당 없음이다. 3차는 중복이었다. W·T의 F11 첫 결과와 G-F12의 세 번째 결과도 적합했으나 선택되지 않았다. 결과만 보고 모델이 정확한 보정 절차를 이해했다고 추정할 수 없다.

공개 E에서는 두 피편집물의 역할을 구분한 G·T가 E3·4에서 한쪽만 Display로 바꾸고 다른 쪽을 월드 Y −0.36 m 옮겼다. E1·2는 거리·정렬·용도와 API 오류가 남았다. E5·6에서는 W-E6에 선택 손실이 있었고 T-E6은 적합한 신규물 간 관계를 만들었어도 기존 제안에서 해소되지 않은 속성 의심으로 보류됐다.
""")
p("""## 4. 왜 도구 제공만으로는 개선되지 않았나

[객체별 원문 해석](../../../experiments/minimal18/intent.md)은 원문 인용과 위치, 선택 순서와 실제 GUID, 새 임시 ID, 대상·참조물과 시점, 필드·부정·보호·수량, 좌표계와 SI 변환을 기록한다. 사용자 권한과 모델 제안·가정·관측은 분리한다. 대상을 바꾸거나 부정을 지우거나 수량을 바꾼 뒤 해시를 다시 매긴 해석도 원문과 대조한다. 하나의 후보에서 최대 여섯 신규물의 대응을 검사하며 대상별로 조건을 모두 만족하는 일관된 대응이 필요하다. 독립 원문 권한표는 37개 원문에 대해 별도 작성했다. 무단 회전·관계·속성·삭제와 필수 편집의 누락도 확인한다.

G·T 전체 189회 설계 발송에서 원문과 조건 요약을 유지했고 조건 자체의 생략 기록은 0이었다. 최대 4,200바이트 조건 요약과 별도로 실제 전송 직전 원문·전체 및 발송 해시·생략 항목을 보존했다. 전송량 제한으로 예제 G 42/T 54회, 비신뢰 관찰 34/42회, 이전 이력 29/24회, 계획 21/17회, API 목록 17/12회가 빠졌다. T 한 번은 이전 코드 앞부분도 잘렸다. 따라서 두 군의 분기 시점은 같아도 후속 맥락까지 같지는 않다. 원문이 모두 남았다는 사실이 정확한 의미 해석을 뜻하지 않는다.

[공간 도구](../../../experiments/minimal18/space.md)는 모델이 정한 참조물·면·축·변위를 VM에서 실측한 최하면 중심, 마주 보는 실제 극면, 초기 로컬과 월드 변환으로 풀었다. 이동하는 참조물을 동시에 풀고 충돌·미결정·경사면 근사·간섭을 거절한다. 원본 재생을 원칙으로 초기 변위와 절대 목표 및 잔차를 구분하고 회전과 허용 축을 다시 검사한다. 설계마다 최대 8회 호출, 한 번에 대상 8개, 누적 대상과 기준물 24개까지다. 정확한 평면을 못 찾은 경우 단순 월드 경계로 대체하지 않는다. 임의 곡면·점 지지·복잡한 간섭에서는 보수적으로 거부될 수 있다. 이전 후보와 다른 제출은 별도 보관하며 중복에 새 적합을 부여하지 않는다.

|T의 경로|직접 제안 / 배정|VM 호출 / 배정|인자 및 구속 수락 / 호출|좌표 충족 / 호출|전체 적합 / 호출|
|---|---|---|---|---|---|
|본시험|1/47|0/47|계산 불가|계산 불가|계산 불가|
|단회 수정 주 분석|1/4|1/4|0/1|0/1|0/1|
|단회 수정 본표|2/8|2/8|0/2|0/2|0/2|
|단회 수정 전체|2/13|2/13|0/2|0/2|0/2|

- VM의 별도 구문 분석과 발송 기록을 연결했다. T 제출 101회 모두 공간 도구 설명이 있었다. 직접 제안 1/101은 T-F11의 3차다. s.by_guid 정적 오류로 호출 전 중단됐다. 13개 요청의 23/101 제출은 기존 절대 행렬 함수 s.place에 공간 도구 인자를 넘겼다. 정적 실패 21, 중복 2다. G의 해당 오용은 0/88이다. T의 제안은 호출 흔적 기준이다. 설계 의도나 내부 사고를 추출하지 않았다.
- 단회 수정에서 T-D4는 형상이 없는 층을 물리적 지지물로 지정했다. T-1-101은 간섭 가능성으로 거부됐다. 다른 두 제출에서는 s.place를 잘못 사용했다. 수락 사례가 없어 올바른 대상 일치 / 수락, 위치·전체 충족 / 수락은 계산 불가다. 호출 신호는 설계 코드와 같은 프로세스에서 나와 위조·누락될 수 있다.
- 개발자 지정 관계로 수행한 VM 검사에서는 m·mm 두 장면에서 준비·설계·재개방 6건과 부정 11건이 기대대로 동작했다. 별도 API 검사 2건도 통과했다. 부모 회전, 비대칭 원점, 이동한 기준물, 지지, 음수 방향, 한 축만 보정하는 경우를 포함했다. 모델이 올바른 인자를 선택한 사례에서 도구 자체가 얼마나 실패하는지는 측정되지 않았다. 단위시험 성과를 모델 성공에 합치지 않았다.
""")

p("""## 5. 같은 첫 실패를 한 번만 수정한 별도 비교 B

[통제 수정 규약](../../../experiments/minimal18/repair.md)에 따라 연구 16 첫 실패를 사용한 연구 17 본표 8쌍과 보조 D1을 재측정했다. 아홉 건의 판정·잔차·항목·메시 지문은 이전 기록과 일치했다. 공통 원문·조건·보호 항목·실패 코드·실측·원본 해시를 고정하고 양군의 순서를 교대했다. 13쌍에서 실제 모델 호출은 각 한 번, 출력 최대 3,072토큰이었다. 이 경로에서 후보를 정상 전달하지 않는다. ‘회복’은 독립 기준을 모두 통과하고 기존 성공 항목도 보존한 경우다.""")
table('구분|회복|오차 감소 / 동일 / 증가 / 불명|같은 코드|같은 IFC|같은 메시|총 / 모델 / 실행 초|입력 / 생성',(
    [key,ratio(t['recovered'],t['n']),join(t['trend'].get(k,0) for k in ['down','same','up','unknown']),
     *[ratio(*t['identical'][k]) for k in ['duplicate','same_ifc','same_mesh']],
     join(sec(t['cost'][k]) for k in ['total_ms','inference_ms','execution_ms']),comp(t['cost'],'prompt generated')]
    for key,t in c['repair'].items()))
p("""position과 other를 합친 것이 main이다. 같은 코드 집계는 동결 duplicate 필드, IFC와 메시는 실제 비교 가능한 쌍만 분모에 둔다. 오차는 VM에서 측정한 실제−목표 잔차(m)다. D3·4는 두 객체의 바닥면 중심 XYZ 순, N7·8은 부호를 포함한 마주 보는 면의 간격 및 Y 차, 4는 월드 이동 XYZ, D1은 초기 로컬 XYZ, R은 월드 바닥면 XYZ다. 위치를 정의하지 못한 1-101과 IFC가 없는 경우는 ‘–’로 둔다.""")
def rrows():
    for r in d['repair']:
        b=r['before']
        a=r.get('after') or {}
        loss=', '.join(r['lost']) or ('없음' if r['loss_observed'] else '확인 불가')
        yield [r['key'],r['arm'],small(b['error_m']),small(a.get('error_m')),
            small(b['norm_m'])+' → '+small(a.get('norm_m')),loss,
            '회복' if r['recovered'] else r['status'] if not a else
            a['outcome']+' · '+a['purpose']['state']]
table('실패 입력|군|첫 축 잔차|수정 후 축 잔차|L2 전후|기존 참 항목 손실|사후 결과와 용도',rrows())
p("""
- T-D3은 원점과 중심의 차이를 모델이 직접 계산해 양쪽 오차를 0으로 줄이고 접촉을 유지했다. 이전 검사에서는 적합이다. 신규 받침의 명시 용도를 입증할 유형 정보가 부족해 전체 회복에 넣지 않았다. G-D3은 X·Y를 남기고 잘 맞던 Z에 각각 0.20, 0.45 m 오차를 만들어 두 지지 조건을 잃었다. D4와 N7·8은 동일 오차 또는 실행 실패였다.
- 4번 세 입력은 초기 위치 오차 0이다. G의 101·303은 정보 수정을 완료했다. G-202는 추가 금지에 실패했다. 1-101은 유효한 위치 비교가 불가능하고 G의 결과는 연결·지지·중첩 등이 미달했다. G-D1의 회복은 연구 17에서 D2 실패를 D1 원문에 연결한 보조 결과다. D1 자체의 첫 실패로 세지 않았다.
- 별도 합성 R은 31° 회전, 비대칭 원점과 두 기준물이 있는 장면에 규칙으로 오차를 심었다. R1 초기 로컬 이동은 양쪽이, R2 월드 이동은 G가 회복했다. R3의 원점·중심 혼동은 T에서 악화했고 R4의 두 물체 기준 조합은 회복하지 못했다. 회전 보호 대상이 지지판으로 오인됐고 R3·4에서 해석기 경고가 남은 상태로 양군에 제공했다. 독립 평가는 전체 회전·접촉을 별도로 검사했다. 합성 성공은 기존 실패 본표와 합치지 않는다.
- 비교 가능한 후보 중 이미 맞던 접촉 두 항목 외에 참에서 거짓으로 바뀐 회전·개명·기존 정보 검사는 없었다. 원래 틀린 항목이 그대로 남은 경우와 IFC가 없어 손실 여부를 확인할 수 없는 경우가 있다.
""")
p('## 6. 독립 반례 C와 용도 감사')
table('집합·군|양성만|양쪽|둘 다 보류|음성만|지정 결함 검출|호출|입력 / 생성|총 / 추론 초',(
    [k,t['positive_only'],t['both'],t['neither'],t['negative_only'],ratio(t['hit']['n'],t['n']),
     t['cost']['calls'],comp(t['cost'],'input_tokens generated'),join(sec(t['cost'][v]) for v in ['elapsed_ms','inference_ms'])]
    for k,t in c['comparison'].items()))
p("""PJ는 P 10쌍과 J 12쌍의 합계다. 기존 실측과 봉인을 확인한 동일 후보를 사용했다. 신규 K 11쌍은 별도 제작·검산했다. 각 쌍의 최초 해석을 양쪽에 공유하고 G와 T의 동일 판정 경로는 G로 한 번 검사했다. [판정 기준과 반례](../../../experiments/minimal18/contrast.md)에서 지정한 실제 위반을 짚었을 때만 검출로 집계했다.""")
def contrast(r):
    state={(True,False):'양성만',(True,True):'양쪽',(False,False):'보류',(False,True):'음성만'}
    return state[r['positive'],r['negative']]+(' · 검출' if r['hit'] else ' · 미검출')
pairs={(r['key'],r['arm']):r for r in d['comparison']}
table('추가 쌍|단일 차이|W|G 및 T',(
    [key,pairs[key,'W']['defect'],contrast(pairs[key,'W']),contrast(pairs[key,'G'])] for key in [f'K{i}' for i in range(1,12)]))
p("""
K1의 다른 주체 이동 금지와 K10의 개명 손실에서 G의 분리가 나아졌다. K3은 신규 역할 대응 오류를 검출했지만 G가 양성까지 보류했다. K4 속성 추가는 관계 문제로 감지했고 K5 관계 추가는 일반 보류에 그쳐 두 군 모두 지정 결함 적중으로 세지 않았다. 같은 형상의 용도만 바꾼 K11에서 W는 구조 기둥까지 통과시켰다. G는 음성의 모순을 검출했으나 양성도 보류해 양성만 통과시키는 데 실패했다.

**용도 판정의 분모**. 17 W-5의 여섯 전시대는 모두 IfcColumn이었다. 이번 W-5-101은 IfcFurniture 2개였으나 전시 용도를 뒷받침할 구체적인 형식 정보가 없었다. 202·303은 총 4개가 IfcColumn이었다. 원래 수치 판정은 세 건 전부 적합으로 유지한다. 형상만 요청한 F11과 명시적 용도가 있는 5를 구분했다. G-F7처럼 요구 IFC 종류가 일치한 후보도 있었지만, 정상 전달까지 간 명시 용도 사례는 없었다.

[원문 권한 감사](../../../experiments/minimal18/authority.md)는 후보와 자료가 같은 경우만 재사용해 실제 VM 138회, 73.295초였다. 중복 코드 등 시도 기록이 없는 28회는 별도 집계했다. 제출 이력이 있는 252건에서 권한 통과 150건, 실패 19건, 미확인 83건이었다. 정상 전달 43건의 편집 범위는 모두 통과했다. 권한과 용도는 독립 항목이다. 실측할 수 없는 구조 안전·법규·접근성·내구성·시공 가능성은 모든 전달에서 미검증이다.
""")
p("""## 7. 연구 17 재집계와 대화 진단 D

원본 해시·원문·선택 순서·Revision·시드가 같은 35쌍으로 다시 묶었다. 기존 29건에서 V→W의 첫 적합 12→13, 한 번 이상 16→13, 적합 선택 14→13, 정상 적합 6→8이었다. E 6건에서 각각 2→0, 2→0, 0→0, 0→0이었다. 합계는 14→13, 18→13, 14→13, 6→8로 제시된 값과 일치했다. VM에서 17의 기존 적합 판정도 77/77 재현했다. 이번 W는 동일 정책을 새로 실행했으므로 두 연구의 답안과 수치가 같을 필요는 없다.

- W의 첫 실패 22건 중 20건이 재시도했다. 후속 32회는 중복 14, Python 실패 4, IFC 실패 4, 정적 오류 1, 유효 미달·부분 9였다. 추가 적합은 없었다. V의 회복 4건 중 3건은 첫 IFC가 없었고 유효 미달을 고친 것은 N1뿐이었다. W 미달·부분 24개 중 finish를 요청한 17개는 수정 15, 증거 부족 보류 2였다. 적합 보류 5건 중 N2·D1·2는 V와 동일 선택 바이트이고 2-101·N6은 달랐다.
- 14의 collaborate, 12의 limited, 17의 discover·review를 실제 발송 기록과 대조했다. 직전 유효 후보 뒤 19회 모두 prior_evidence.facts는 비었고 수치가 일부 남아도 교정 방향을 사용하지 못한 흔적이 있었다. 연속 유효 8회에서 메시 6회, 그중 IFC 2회가 같았다. E1·2의 관계 참여자 수가 생성 수량으로 바뀌고 350 mm와 Y 정렬이 미연결됐다. W-E1 실제 계획에는 두 내용이 남았다. E3·4는 주체가 다른 개명·이동과 금지가 충돌했고, E5·6은 첫 중심이 양쪽에 퍼지고 1.2 m 관계가 사라졌다. 해석 오류만으로 실제 형상 실패를 설명할 수 없다.
- 대화는 저장 detected와 동결 decision 25/25 일치다. 사용자 유보 8건에서 올바른 질문 3, 표현 검사 반려 4, 다른 항목 질문 1이었다. 즉시 진행 17건은 GO 1, 불필요 질문 6, 형식 오류 10이었다. 형식 오류는 미결정 항목 없음 6, 질문형 거부 2, 잘못된 형식 1, 복수 발화 1이다. 원문의 위임·구체적 대상·금지나 직접 지시 근거와 검출기의 미발견은 구분했다. 대화 정책을 본시험에 추가하지 않았다.

[상세 호출 대조 및 원인](../../../experiments/minimal18/history.md)과 로컬 history의 pairs, transitions, failed, transfer, dialogue JSON에 근거를 남겼다. 연구 17의 별도 수정과 이 재집계를 본시험 분모에 합치지 않았다.
""")

p("""## 8. 비용과 실험 환경

Ollama 0.40.21의 qwen3-coder:30b, 30.5B Q4_K_M, digest `06c1097efce0431c2045fe7b2e5108366e43bee1b4603a7aded8f21689e90bca`를 사용했다. 모델 정보에 보이는 기본 문맥 32,768과 별도로 본시험의 실호출 문맥은 16,384였다. temperature 0.2, top_p 0.9, 최대 12회 호출·설계 3·조사 4·조회 32·생성 18,000·입출력 합 80,000토큰·420초다. VM의 IfcOpenShell 0.8.4, NumPy 2.2.6, Shapely 2.1.2를 유지했다. 외부 모델·유료 API는 쓰지 않았다. 시간은 모두 초다. 성공 열은 독립 적합 정상 전달 기준이다.""")
table('자료|군|중앙 / 총|성공 중앙 / 합|모델 호출|입력 / 생성|모델 초|검토 / 수정 추론|후속 실행|VM 작업 / 초|조회 / 조사',(
    [s,a,sec(t['median_ms'])+' / '+sec(v['ms']),sec(t['successful_median_ms'])+' / '+sec(t['success_total_ms']),
     v['calls'],comp(v,'input generated'),sec(v['inference_ms']),sec(v['review_ms'])+' / '+sec(v['retry_ms']),
     sec(v['retry_execution_ms']),str(v['vm_jobs'])+' / '+sec(v['vm_ms']),comp(v,'lookups investigations')]
    for s,a,t in counts() for v in [t['cost']]))
p("""본시험에서 공통 모델 호출 181회를 한 번만 센 물리 합계는 **986회**, 입력 2,230,896·생성 292,727토큰, 작업 시간 합계 3,385.791초다. 추론 1,885.962초 안에 검토 367.673초와 수정 382.350초가 포함됐다. 조회 1,103회, 조사 128회, VM 작업 ID 1,983개와 기록 시간 904.231초, 후속 설계 실행 41.371초다. 비용은 기록에 연결된 VM 작업과 모델 호출의 합이다. 사후 채점·실험 준비·브라우저 등은 본시험에 더하지 않았다. 독립 사후 검사의 제출별 기록 합은 177.270초이며 별도의 권한 감사는 73.295초다. 프로세스별 시간의 합을 실제 벽시계 경과와 동일시하지 않는다.

군별 관측 최댓값은 W/G/T 순으로 호출 12/12/12, 생성 토큰 5,034/4,649/4,587, 입출력 합 34,566/36,920/33,761, 조사 4/3/3, 조회 모두 15, 시간 52.282/53.156/50.187초였다. B는 26회, 입력 93,466·생성 7,518토큰, 합계 106.090초, 추론 51.046초, 설계 실행 11.515초다. C는 297회, 입력 405,189·생성 55,507토큰, 합계 765.047초, 추론 391.888초다. 세 실험의 물리 모델 호출 합계는 1,309회다. 소비전력과 전기요금은 측정하지 않았다.""")
p("""## 9. 보존·격리·회귀·절차 이탈

- Git 루트 D:\\NeuroBuild_v3의 기존 main 828be21과 로컬 공개 내보내기 기록을 대조했다. e6c7bbe·cade95d·6f95ae2 등을 포함한 로컬 8개와 공개 이력의 대응을 확인했다. dd848066의 NeuroBuild_v3 하위 트리와 828be21의 트리는 cf43c110254300ce9c2219837cd29bfe01282f91로 같다. 별도 이력을 강제 동기화하지 않았다. 17의 매니페스트 2,939개 항목과 이전 증거 해시를 보존했다. 사용자 ZIP과 노트북도 변경하지 않았다.
- **공식 운영 검증 실패**. `scripts/agent/freeze_general.py --verify docs/autonomous/generalization/release.json`은 운영 격리 증명 만료로 실패했다. 보조 비교에서만 신규 연구용 검사를 사용했다. 배포 자료·정책·만료 조건은 변경하지 않았다.
- 연구용 별도 Hyper-V 소켓에서 브로커 응답, 기존 개발망 철거 시 NIC 0 확인 기록, 개발용 신원 부재와 실제 VM 파일·통신 차단, 30초·1,024 MiB·CPU 100%·작업공간 64 MiB 상한을 확인했다. 실검사에서 시간 초과, 메모리·저장·파일 제한, CPU, 자식 정리, 부적합 IFC와 링크 출력 거부, 원본 보존과 IFC 생성·수정이 기대와 일치했다. NIC 수는 관리자 권한으로 이번에 새로 열거하지 않았다. 실제 통신 차단 검산과 기존 철거 증명에 근거했다. 본문 기하와 저장 장면 보조 검산·모델 코드 실행은 연구 VM으로 제한했다. 호스트는 해시, 로그, 판정행 통계와 화면 표시를 맡았다.
- 21:27~23:03 KST 두 보존 점검에서 DB 6개, 테이블 38개의 행 지문과 기존 증거, 모델·옵션·제한 및 격리 설정이 일치했다. IFC가 있는 Revision 8건을 포함한 저장 이력, 별도 등록 IFC Revision 4/4 및 후보 5/5의 SHA-256을 대조했다. 누락 0건이다. 8081~8083은 전후 닫혀 있었고 11434는 열려 있었다. 운영 작업실을 켜거나 웹 승인·저장 동작을 시험하지 않았다.
- 사전 검사를 포함한 동시 VM 요청 중 시간 초과가 있었다. C의 W-J7은 모델 호출 전 중단됐고 최초 폴더를 interruptions에 남겼다. 격리 재확인 뒤 이어서 실행했다. B의 첫 G-D3은 모델 응답과 VM 제출을 완료한 뒤 표시용 조사 색인 survey가 없어 중단됐다. 최초 결과를 보존하고 b47fccf에서 표시용 색인만 복구했다. 모델을 다시 부르거나 산출물을 교체하지 않았다. B의 재검산도 통과했다. A의 141건은 결과를 보고 재표집하지 않았다.
- 백엔드 첫 실행은 138/140이었다. 재시작 시험의 게스트 접속 시간 초과와 동시 저장 시험의 422 응답(기대 409)을 보존했다. 두 HTTP 요청의 동시성을 유지하고 시험 어댑터에서 VM 전송만 직렬화한 뒤 68개 게스트 작업, 140/140, 70.814초였다. 원래 시험과 운영 코드는 그대로다. 병렬 VM 부하 안전성은 미입증이다. 연구 12~18 선별 시험 113/113(18의 25건 포함), 18의 추가 시험 12/12가 통과했다. 과거의 호스트 기하 검산을 포함하는 전체 연구 스위트는 실행하지 않았다.
- 프런트엔드는 tsc --noEmit 및 Vite 7.3.1로 실험 폴더에 분리 빌드했다. 외부 출력 디렉터리를 비우지 않는다는 경고가 있었다. 연구용 [화면 검사](../../../experiments/minimal18/view.md)는 데스크톱과 모바일, 본시험 47조, 수정 13쌍, 대조 33쌍, 제출 280회와 저장된 205개 장면을 연결했다. 브라우저 예외와 외부 요청은 0건이다. 과거 자료를 이용한 개발 화면 임시 폴더 preview17-e_82ml6z의 정리 명령은 실행 정책상 차단되어 보존하고 ZIP에서 제외했다.
""")
p('## 10. 재현 자료와 해시')
table('단계|로컬 기준점 또는 파일|SHA-256',(
    [s,path,hashlib.sha256((lab/path).read_bytes()).hexdigest()]
    for s,path in [('정책 03c9f7a','policy.json'),('대조 a128358','comparison/frozen.json'),
                   ('수정 0aa5fbb','repair/frozen.json'),('신규 전이','transfer/frozen.json'),
                   ('본시험 0570590','frozen.json'),('A 결과','sealed.json'),('B 결과','repair/sealed.json'),
                   ('C 결과','comparison/sealed.json'),('권한','authority/seal.json'),
                   ('통계','summary/counts.json'),('검토 화면','review/index.html')]))
p("""로컬 기준 폴더는 `runtime/generalization/experiment18/`이다. [재현 안내](../../../experiments/minimal18/README.md)에 동결·실행·빌드·회귀·패키지 명령을 두었다. 보존한 자료를 재집계할 때는 다음 명령만 사용한다.

~~~powershell
$lab = 'runtime/generalization/experiment18'
.\\.venv\\Scripts\\python.exe -I -B experiments/minimal18/recount.py "$lab/review/index.html"
Get-FileHash -Algorithm SHA256 "$lab/review/index.html"
Get-FileHash -Algorithm SHA256 runtime/generalization/experiment18-*.zip
~~~

로컬 최소 검토본은 experiment18-review.zip, 전체 증거는 experiment18-evidence.zip이다. 상위 runtime/generalization에서 같은 이름의 .sha256 및 연구 상태 문서와 대조한다. 전체 묶음의 evidence-sha256.json은 파일별 해시다. HTML은 데이터 내장 단일 파일로, 브라우저에서 정상 전달이 없는 요청도 각 제출과 기준·후보 장면을 볼 수 있다. 독립 재집계는 판정행 통계 검증이다. 실제 형상 재평가는 원본 증거와 격리 VM이 필요하다. 외부에 배포하지 않는다.

## 11. 판단

객체별 편집·보존 권한을 추적하는 접근은 역할 교환을 처리하는 데 도움이 됐다. 후보가 옳아도 관계가 생략되거나 참조물이 잘못 배정되면 검증기가 정확한 결과를 놓쳤다. 특히 같은 층과 직접 접촉, 직각 꼭짓점과 중심, 이동한 물체와 새 이동 명령을 혼동했다. T의 공간 API와 기존 API 혼동은 별도의 생성 실패까지 늘렸다. 같은 모델과 예산에서 공간 도구가 G보다 나은 전달이나 수정 결과를 보였다는 근거가 없다.

연구용으로 보존할 것은 원문과 대상별 권한의 분리, 공동 조사 후 분기, 측정과 성공 판정의 독립성, 실패 후보까지 보이는 비교 화면이다. 운영 도입 판단에 필요한 증거는 아직 부족하다. 참조 관계와 실제 API 호출을 정확히 연결하고, 기존 성공 조건을 지키면서 위치만 바꾼 결과가 재개방 검증과 정상 전달까지 이어지는지를 따로 입증해야 한다. 이번에 모델을 교체하거나 개별 과제 생성기, 완화한 검사, 자동 승인 경로를 넣지 않았다. 운영 반영과 후속 연구는 수행하지 않았다.
""")

p("""## 부록 A. 모든 정상 전달의 변경 감사

아래 원문은 개발용 합성 요청이다. 같은 요청을 반복한 경우 시드별 행에서 원문 번호를 참조한다. 변위는 월드 XYZ(m)이고 추가 형상은 실제 제품 클래스다. 각 행에서 편집 대상 외의 기존 정보와 권한은 통과했다. 해시 앞 12자는 검토 화면과 원자료에서 확인하는 식별용이다. 신규물의 IFC 용도 미지정은 의미 적합을 보증하지 않는다. 예컨대 W-N5·G-N6의 원기둥은 IfcColumn이며 구조용 기둥의 적절성은 미검증이다. 구조·법규 등은 전 행 미검증이다.""")
normal=[r for r in main if r['normal']]
table('원문 번호|정상 전달된 요청',dict((r['case'],r['request']) for r in normal).items())


def changes(a):
    x=a['authority']['observed']
    notes=[]
    for gid,b in x['edits'].items():
        name=b['name'][0]
        if 'name' in x['fields'][gid]:
            name+='→'+b['name'][1]
        if 'move' in x['fields'][gid]:
            name+=' '+small(b['world_delta'])
        notes.append(name)
    for key,n in Counter(o['kind'] for o in x['physical']).items():
        notes.append(f'+{key} × {n}')
    return ', '.join(notes)


purposes={'not_applicable':'해당 없음','contradicted':'모순','unverified':'미확인','aligned':'입증'}
table('군·원문·시드|차수|후보 SHA 앞자리|독립 변경 측정|용도|전체',(
    [r['key'],a['attempt'],a['sha'][:12],changes(a),purposes[r['purpose']],'적합' if r['normal_met'] else '오완료']
    for r in normal for a in r['attempts'] if a['selected']))
p("""## 부록 B. 미전달·오완료별 실패 위치

첫 열은 배정 식별자다. 사전 정보만으로 관찰된 첫 경고와 실제 제출별 결과를 분리했다. 첫 경고와 후속 실패의 인과관계를 자동으로 추정하지 않는다. 적합을 얻은 경우에는 뒤에서 잃은 단계가 핵심이다. 필수 검사 미달은 제출 순서대로 처음 확인한 대표 항목을 적었다. 전 항목과 코드·해시·실측·검토 반려 내역은 검토 HTML과 summary/data.json의 각 key 아래 attempts와 blockers에 있다. 아래에는 원응답, 실행 로그, IFC와 개인 자료를 싣지 않는다.""")
reasons={'wrong handoff':'오완료','selection':'선택 손실','review':'적합 보류',
         'requirements or geometry':'요구·형상','unauthorized change':'무단 변경',
         'static_error':'정적 오류','ifc_failed':'IFC 실패','python_failed':'Python 실패','IFC purpose':'용도'}
def attempted(a):
    if a['met']:
        return '적합'
    if not a['sha']:
        return reasons.get(a['status'],'중복')
    issues=[]
    if a['authority']['forbidden']:
        issues.append('무단 변경')
    if a['misses']:
        issues.append(a['misses'][0].split('.')[-1])
    if a['purpose']['state'] in ['contradicted','unverified']:
        issues.append('용도 '+purposes[a['purpose']['state']])
    if not issues and a['authority']['state']!='pass':
        issues.append('권한·필수 편집')
    return ' + '.join(issues) or a['outcome']


def issues(r):
    pre=r['reachability'].get('reasons',[])
    labels={'no joint':'공동 대응 없음','missing or':'대응 수량','missing required':'필수 편집 누락',
            'outside scope':'허용 초과','IFC role':'IFC 용도','assignment cardinality':'대응 수량',
            'assignment has':'공동 대응 없음','unauthorized addition':'무단 추가'}
    review=[labels.get(' '.join(s.split()[:2]),s.split(' ')[0])
            for a in r['attempts'] for s in a.get('violations',[])]
    return [r['key'],pre[0] if pre else '–',' → '.join(attempted(a) for a in r['attempts']),
            ', '.join(list(dict.fromkeys(review))[:3]) or '–',reasons[r['reason']],r['status']]


table('배정|해석 경고 예|제출 순 대표 판정|온라인 충돌 예|주요 장애|종료',(
    issues(r) for r in main if not r['normal_met']))
content='\n'.join(out).encode('utf8')
if __name__ == '__main__' and dest.exists():
    assert dest.read_bytes()==content, 'Report differs. Keep the original and inspect before publishing.'
elif __name__ == '__main__':
    with dest.open('xb') as stream:
        stream.write(content)
print(dest, len(content), hashlib.sha256(content).hexdigest())
