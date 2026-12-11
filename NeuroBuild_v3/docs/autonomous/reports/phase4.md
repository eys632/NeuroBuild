# Phase 4 · 두 역할 협업 · pass

30B 설계와 4B 기획·검토를 실제로 연결했다. 101 시드 5건에서 최초 4건, 수정 후 5건이 통과했다. [협업 판정](../../../runtime/autonomous/metrics/6ad41e0b-99a3-4386-b3e7-1a460a0e5c9f.md) · [웹 시험](phase5.md)

로컬 모델은 기획·검토와 설계·코딩 두 역할만 담당한다. [오케스트레이터](../../../backend/autonomous_agent.py)가 요청·모델 식별자·도구·코드·실행·독립 판정·검토 결과를 SQLite에 순서대로 기록한다. job_id, revision, input_hash, recipient, kind를 일치시켜 실제로 다시 읽은 요구서와 검토 결과를 다음 호출에 전달한다. 검토가 수정 요청을 해도 3회 제출 한도를 공유한다. 모델이 동의해도 필수 독립 검사를 통과해야 한다. [작업실 연동](../../../backend/autonomous_web.py)에서는 이 이벤트를 기존 jobs와 agent_events에도 연결한다.

기존 4B를 두 역할에서 사용한 첫 실제 웹 작업은 상대 이동과 미터 단위가 명시된 지붕에 좌표계 확인을 요청했다. [기록 1](../../../runtime/autonomous/web-jobs/588b1c3b540e46f2897b675a1bc6a441/result.json)에서 확인했다. 세계 좌표 기본값을 명시한 뒤 [기록 2](../../../runtime/autonomous/web-jobs/b1112c11ae82489c9011774f39d99737/result.json)에서 독립 판정 10개가 통과했지만 검토의 설명과 반려가 모순됐다. 같은 코드 재제출로 끝났고 승인 가능한 결과를 제공하지 않았다. 검토 호출에 독립 통과 여부를 명시해 전달하고 소견 뒤에 결론을 출력하도록 순서를 바꿨다.


## 계획을 행동과 연결하는 시험

동일 4B 두 역할, 구조화 제출, 101 시드, 기본 연산 사용, 최초+수정 2회 이내. [초기 배치](../../../runtime/autonomous/0f716ece-c1ae-4937-84f4-5864fcaa9137/batch.json)에서는 요청을 모두 요약하고도 5/5를 추가 질문으로 돌렸다. 누락 시에만 질문하는 선택지 정의와 결론 우선 계획으로 바꿨다. [수정 뒤](../../../runtime/autonomous/7d57e929-8d92-45a6-a500-0982d44b4e7d/batch.json) 최초 1/5, 최종 2/5, 회복 1/4. 검토가 A의 pose 인수 SyntaxError를 반려해 설계가 수정했고 독립 검사와 재검토를 통과했다. 첫 실행에는 IFC가 없었고 [두 번째 후보](../../../runtime/sandbox/runs/03b9d640-3790-4f7d-acd2-12998ff1c226/candidate.ifc)에 치수가 맞는 바닥이 생겼다. [요청과 두 차례 검토](../../../runtime/autonomous/7d57e929-8d92-45a6-a500-0982d44b4e7d/5b1cd0c5-154e-486b-b74f-ec3ac2783491/result.json)

B는 첫 통과, C·D는 반복 코드 중단, E는 생성 한도 도달이다. 같은 설계 모델 단독+수정과 2/5로 동률이다. 검토 전달과 실제 개선은 확인했지만 검토만의 순효과가 입증되지는 않았다. 명령은 `.venv\Scripts\python.exe -B scripts/agent/autonomous.py --model qwen3:4b --reviewer qwen3:4b --library --structured --attempts 3 --seeds 101`이다.

## 서로 다른 모델의 실제 반려와 수정 통과 · 05:36 KST

설계·코딩은 qwen3-coder:30b, 기획·검토는 qwen3:4b 순차 호출이다. [두 digest와 양자화](../../../runtime/autonomous/installed.json)를 확인했다. [웹 바닥 요청](../../../runtime/autonomous/web-jobs/072b5d35e4ed489da8ec2090c2e9d5f4/result.json)은 첫 코드에서 IFC4에 없는 IfcFloor를 사용했다. 첫 번째 검토가 반려했고 IfcSlab을 제안했다. 다만 같은 소견에서 IfcFloor도 유효하다는 모순을 덧붙였다. 검토 소견은 참고자료로만 취급했다. 생성 모델이 실행 진단과 검토를 읽고 유효 엔티티로 다시 작성했다. 9개 독립 검사가 모두 참이고 두 번째 검토가 수락했다. 기존 객체를 유지하고 IfcSlab 한 개를 기존 층에 추가했다. 길이 5m, 너비 4m, 높이 0.2m, 체적 4㎥, 작업 시간 25.953초다.

[제출 1](../../../runtime/autonomous/web-jobs/072b5d35e4ed489da8ec2090c2e9d5f4/code-1.py) · [제출 2](../../../runtime/autonomous/web-jobs/072b5d35e4ed489da8ec2090c2e9d5f4/code-2.py) · [검증 IFC](../../../runtime/sandbox/runs/d014bf05-ae41-42f1-bbd3-7e0be5135e2f/candidate.ifc) · [저장 일치](../../../runtime/autonomous/web-DmecM6/result.json) · [지붕 첫 성공](../../../runtime/autonomous/web-MYTLqi/result.json)

지붕 이동 요청은 1회에 통과했다. 실브라우저 2건 중 첫 1건, 최종 2건 모두 승인 후 새로고침·다운로드·재가져오기에서 후보 SHA-256과 일치했다. 브라우저 시험의 승인은 개발용 자동 조작이며 운영 프로젝트에 대한 사용자 승인이 아니다. 별도 CLI 실험과 분모를 합치지 않는다.

## A~E 혼합 모델 선별 결과 · 05:38 KST

[30B 설계·4B 기획 및 검토](../../../runtime/autonomous/metrics/6ad41e0b-99a3-4386-b3e7-1a460a0e5c9f.md)는 101 시드 최초 4/5, 최종 5/5, 회복 1/1이다. 총 94.859초, 평균 18.972초, 설계 적재 27.989초, 검토 적재 16.817초였다. C에서 문자열을 함수로 부른 오류를 검토자가 지적했다. [수정 원문](../../../runtime/autonomous/6ad41e0b-99a3-4386-b3e7-1a460a0e5c9f/9ce68317-84cd-478f-8471-fd56d3fef611/code-2.py)은 창문과 개구부 각 4개를 추가했다. [검토·독립 판정](../../../runtime/autonomous/6ad41e0b-99a3-4386-b3e7-1a460a0e5c9f/9ce68317-84cd-478f-8471-fd56d3fef611/result.json) · [IFC](../../../runtime/sandbox/runs/38fe4517-f81e-4fea-a955-0736f09c5405/candidate.ifc). 이전 단독 101의 C는 관통 실패로 종료했다. 한 시드이며 첫 실패 원인이 달라 검토만의 인과 효과는 추정할 수 없다.

실행은 `.venv\Scripts\python.exe -B scripts/agent/autonomous.py --model qwen3-coder:30b --reviewer qwen3:4b --library --seeds 101 --attempts 3 --label 4-dual`이다. 이 시험은 새 물체와 기존 객체 간 빈 공간 확인을 추가하기 전의 설명을 사용했다. 새 배치에는 독립된 버전 번호와 해시를 남긴다.

**기술 통과**. 기획과 설계의 실제 메시지 전달, 독립 검증 아래에서 오류 반려, 수정과 성공을 관찰했다. 협업의 일반 성능과 모델 적재 비용은 [신규 동결 시험](phase6.md)에서 계속 비교한다.

## 기획 내용의 수치 보존 · 06:21 KST

2차 신규 평가에서는 선택한 보의 Y 이동량이 기획 소견에서 -0.8m에서 -0.5m로 바뀌었다. 요청 원문·선택·조건은 유지돼 검증기가 오답을 막았다. 기획 모델의 확인 항목은 검토 범주만 지정하고 개별 수치의 원천은 항상 저장한 원 요청으로 고정했다. 새 계약에서는 작업 ID·Revision·해시로 요구서를 되읽은 뒤 원문과 다르면 중단한다. 이름과 배치 등 대상 속성은 별도 검사한다. 검토 의견이 필수 조건을 변경할 권한은 없다. [실제 변경 후 측정](../../../runtime/autonomous/fd191c83-79d9-41a5-afd1-841c1c1de0a9/e50f842d-ea96-4d23-af7e-bc059e44205c/result.json)과 잘못된 -0.5m를 제시한 기획 메모를 전달에서 제외하는 [계약 시험](../../../tests/test_autonomous_agent.py)을 확인했다.

## 두 역할의 실측 비교 · 4차 동결 시험

[전체 과제별 비교](phase6.md). 30B 단독은 16/20, 같은 30B를 두 역할로 사용하면 18/20, 30B 설계와 4B 기획·검토는 15/20이다. 각각 186.123, 210.999, 424.609초다. 혼합의 모델 적재 보고 합계만 203.495초다. 혼합에서 검토 모델이 H03·04의 첫 제출에 동의했지만 독립 검사가 각각 회전·정점과 위치·간섭에서 거부했다. 반대로 H08·13은 독립 검사를 통과하고도 요청을 되풀이하는 검토가 반려해 최종 실패했다. 최종 15/20에는 H12·19의 수정 회복 두 건과 이 오거절 두 건이 모두 반영됐다. 검토 모델과 독립 검증의 역할을 분리할 필요가 있다.

- [저장조 간격 수정](../../../runtime/autonomous/d6e44181-7932-4a54-ae73-d89deddb1c34/e517ffd5-b20b-4da6-bfb7-b66f33fd1a69/result.json)에서 길이 1.4m인 첫 저장조의 시작 X는 -4m다. 검토가 두 번째의 X=-3.4m인 오류를 지적한 뒤 X=-2m로 수정됐다. 최종 측면 간격은 0.60m다. 모델은 마지막 소견에서 간격을 '초과'한다고 적었지만 실제 수치는 정확히 0.60m였다. [후보 IFC](../../../runtime/sandbox/runs/889f8edc-ef23-4e62-8c3e-25ac066e13c8/candidate.ifc)
- [두 개의 판재](../../../runtime/autonomous/d6e44181-7932-4a54-ae73-d89deddb1c34/352abe96-85a8-4af5-a1f9-2745516e6e49/result.json)는 상판 두께 0.5m → 0.55m → 0.05m, 최종 밑면 Z=3.9m인 삼각 판재를 확인했다. [후보 IFC](../../../runtime/sandbox/runs/10fb86ba-dbfd-4ec5-a318-40dc02bb2e7e/candidate.ifc)
- [팬 회전과 이름](../../../runtime/autonomous/d6e44181-7932-4a54-ae73-d89deddb1c34/2c9e49c6-9f07-4b4c-82e1-fb7378147069/result.json)에서 최초 잘못된 이동이 발생했으나 다시 작성해 원점 이동 0m, 180도 회전 및 이름 Return을 확인했다.
- [부재와 그룹](../../../runtime/autonomous/d6e44181-7932-4a54-ae73-d89deddb1c34/e66fdde5-9743-45bc-8169-5546c8c8b521/result.json)은 두 IfcMember와 새 Tracks 그룹의 관계를 확인했다. [급기구](../../../runtime/autonomous/d6e44181-7932-4a54-ae73-d89deddb1c34/8066f25c-dad7-47d9-92cc-0b68ba733f8f/result.json)의 상대 회전과 [기둥 위 원판](../../../runtime/autonomous/d6e44181-7932-4a54-ae73-d89deddb1c34/62671b9f-b724-413c-ab14-27d327af6d0a/result.json)의 실제 형상은 끝까지 실패했다. 후자는 검토 소견에서 밑면 중심과 메시 최솟값도 혼동했다.

같은 30B 두 역할을 우선 구성으로 시험한다. 역할을 분리하면 항상 유리하다는 근거는 없다. 서로 다른 두 모델의 실제 연동 기능은 계속 제공한다.
