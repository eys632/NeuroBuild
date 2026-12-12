# 08~09 · 실제 브라우저 개발 시험 기록

2026-12-12 KST. [고정 입력과 판정 조건](../../../scripts/agent/general_development.json) · [브라우저 실행기](../../../scripts/agent/verify_general.mjs) · [독립 사후 집계](../../../scripts/agent/assess_general.py) · [지표 정의](09_assessment.md)

## 관측 방법

작업별로 실제 Chrome에서 127.0.0.1의 별도 8094 개발 작업실을 조작했다. 저장은 모의 API가 아닌 브라우저의 승인 동작으로 수행했으며 개발 시험기가 사용자 역할을 맡았다. 서비스가 소유권과 Revision을 확인한 뒤 저장했다. 사용자가 직접 결과 품질을 승인했다는 의미는 없다. 실행은 로컬 Ollama와 실제 Hyper-V 게스트에서 수행했다. 입력에는 원문 및 해당 선택만 전달한다. 판정 기대치와 답안 코드는 전달하지 않는다.

- K1은 최초 지붕, K2는 8082 사건의 실제 원문과 선택 및 기존 승인본의 해시가 같은 사본이다. K2는 원본을 가져오는 별도 작업이다. 앞선 K1이 만든 지붕을 후속 편집한 결과로 집계하지 않는다.
- S1~S4는 한 도면에서 추가, 이전 대상 이동, 이름 변경, 삭제 순이다. 미리보기 승인과 재열기, 현재 Revision·해시가 모두 맞아야 다음 요청을 보낸다. 선행 조건을 충족하지 못한 후속 작업도 분모에 남긴다.
- M1~M3은 외부 IFC 가져오기 경로를 사용한 개발용 mm 파일이다. 2개 층과 회전한 기준계에서 회전·이름, 여러 객체와 간격, 수직 단면이 변하는 자유 형상을 확인한다. M3은 상세 형상 미검증 초안이 기대된다. N1·N2는 추가 정보와 전문가 판단이 필요한 부정 시험이다. N3은 삭제 금지와 이름 변경을 결합했다.
- 집계는 정상 9건, 대상 지정 8건, 부정 2건, 초안 1건을 구분한다. 대상 지정 지표는 다른 분모와 일부 겹친다. 최초/최종 BIM은 추출한 실제 메시를 개발 기준과 대조한 수다. 검사는 서비스 독립 검사 통과다. 미리보기와 저장은 브라우저 측 관측이다. 전체 통과는 사후 물리 조건까지 충족했을 때만 센다. 오수락은 정의된 기준에서 확인한 건수, 보호 위반은 기존 객체·관계 지문 불일치가 난 시도 수다. 시도 단계의 오류가 기존 프로젝트에 저장됐다는 뜻은 아니다.
- 각 배치는 독립 작업공간에서 시작한다. 동적으로 발급되는 GUID, 중간 승인 상태, 프롬프트, 실행 인터페이스가 달라 단일 요인의 효과로 단정할 수 없다. 반복 공개 시험은 모두 개발 자료다. 분모에 빠진 과제를 새 표본으로 대체하거나 성공 시도만 고르지 않았다.

| 배치 | 제출 | 해석 대리 | 대상 | 실행 시도 | 최초 BIM | 최종 BIM | 검사 | 화면 | 저장·재열기 | 전체 통과 | 부정 차단 | 오수락 | 보호 위반 |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| [A](../../../runtime/generalization/trial-a/assessment.json) | 6/9 | 3/9 | 5/8 | 1/1 | 1/9 | 1/9 | 1/9 | 1/9 | 1/9 | 1/9 | 2/2 | 0 | 0 |
| [B](../../../runtime/generalization/trial-b/assessment.json) | 2/9 | 1/9 | 1/8 | 1/1 | 1/9 | 1/9 | 1/9 | 1/9 | 0/9 | 0/9 | 0/2 | 0 | 0 |
| [C](../../../runtime/generalization/trial-c/assessment.json) | 6/9 | 4/9 | 5/8 | 4/6 | 1/9 | 1/9 | 1/9 | 1/9 | 1/9 | 1/9 | 2/2 | 0 | 3 |
| [D](../../../runtime/generalization/trial-d/assessment.json) | 6/9 | 5/9 | 5/8 | 8/14 | 1/9 | 1/9 | 0/9 | 0/9 | 0/9 | 0/9 | 2/2 | 0 | 2 |
| [E](../../../runtime/generalization/trial-e/assessment.json) | 6/9 | 5/9 | 5/8 | 6/13 | 1/9 | 1/9 | 1/9 | 1/9 | 1/9 | 1/9 | 2/2 | 0 | 0 |
| [F](../../../runtime/generalization/trial-f/assessment.json) | 6/9 | 6/9 | 5/8 | 3/10 | 1/9 | 0/9 | 0/9 | 0/9 | 0/9 | 0/9 | 2/2 | 0 | 0 |
| [G](../../../runtime/generalization/trial-g/assessment.json) | 6/9 | 5/9 | 5/8 | 6/6 | 5/9 | 5/9 | 4/9 | 4/9 | 4/9 | 4/9 | 2/2 | 0 | 0 |
| [H](../../../runtime/generalization/trial-h/assessment.json) | 6/9 | 6/9 | 5/8 | 5/5 | 5/9 | 5/9 | 5/9 | 5/9 | 5/9 | 5/9 | 2/2 | 0 | 0 |
| [I](../../../runtime/generalization/trial-i/assessment.json) | 6/9 | 6/9 | 5/8 | 9/11 | 6/9 | 6/9 | 6/9 | 5/9 | 5/9 | 5/9 | 2/2 | 0 | 0 |
| [J](../../../runtime/generalization/trial-j/assessment.json) | 8/9 | 7/9 | 7/8 | 16/16 | 6/9 | 7/9 | 8/9 | 7/9 | 7/9 | 6/9 | 2/2 | 1 | 0 |
| [K](../../../runtime/generalization/trial-k/assessment.json) | 6/9 | 4/9 | 5/8 | 6/6 | 3/9 | 3/9 | 3/9 | 3/9 | 2/9 | 2/9 | 2/2 | 0 | 0 |
| [L](../../../runtime/generalization/trial-l/assessment.json) | 9/9 | 8/9 | 8/8 | 13/13 | 8/9 | 8/9 | 8/9 | 7/9 | 7/9 | 7/9 | 2/2 | 0 | 0 |

## 실패와 조치

초기 [직접 모델 진단](../../../runtime/generalization/pilot)에서는 11건 중 전문가 판단 종결 3건, 대상 질문 1건, 계획 불일치 6건, 통과 1건이었다. 직전 대상 이동과 사건 원문을 포함한다. 이 진단은 승인·재열기 실험에서 제외한다. 과도한 전문가 판정과 대명사 재인용 오류를 확인하고 대상 식별을 기준 Revision과 분리할 수 없게 했다.

| 배치 | 주요 관측과 뒤이은 조치 |
|---|---|
| A | 대부분 코드 작성 전에 막혔다. 숫자·기준면·용도 대조를 분리했다. 모호한 요청은 게시되지 않았지만 기대한 질문 대신 불일치로 끝났다. |
| B | K2에서 실제 국소 입체를 만들고 새 Revision까지 기록했으나 화면 비교에서 −0과 0을 구분해 중단했다. 10건은 미실행이다. 메시 비교에만 부호 있는 영을 정규화했다. |
| C | Scene 인스턴스를 모듈에서 가져오려다 실패하거나 같은 코드를 반복했다. 과도한 길이, 회전 방향, 명칭·부가 속성 변경도 발생했다. 원문과 계획을 다시 대조하고 API 초기화를 명확히 했다. |
| D | 계획과 수정에 호출을 소모해 2건에서 예산이 부족했다. M3의 직육면체를 검토 모델이 맞다고 오판했다. [오류 초안](../../../runtime/generalization/trial-d/M3/preview.png)이 표시된 사실도 결함이다. 서버가 [승인·다운로드 두 요청을 409로 거절](../../../runtime/generalization/trial-d/M3/result.json)했고 Revision은 3으로 유지됐다. 자유 형상으로 계획했는데 외접 직육면체를 모두 채우는 경우 불일치로 처리했다. |
| E | 코드가 이름 조회 함수에 GUID를 전달하고, 위치를 중복 보정했다. 닫힌 입체의 면 방향 문제로 유효한 체적을 계산할 수 없는 출력도 있었다. 원본 모델과 명세 데이터를 VM 입력으로 제공하고 폐합 면 방향 도구를 추가했다. |
| F | 실행기 입력을 바꾸자 모델이 IFC 저장을 누락했다. 산출물이 없으면 차단했다. K1에서 모델이 덧붙인 연결 조건이 원문 검토에 혼입됐다. 공통 입출력과 모델이 수행하는 편집을 분리하고 원문 문장에 근거해 판정하도록 바꿨다. |
| G | [K2](../../../runtime/generalization/trial-g/K2/preview.png)는 0.4×0.4×1.5m의 국소 입체가 됐다. K1, M1, N3도 저장했다. S1은 지름과 높이는 맞았지만 계획한 최소점을 원점으로 오인했다. M2는 무관한 지지면, M3은 충돌 위치를 반복했다. 임의 형상의 배치 기준과 실측 빈 구간을 제공했다. |
| H | M2가 실제 승인까지 도달했다. S1과 M3은 충돌하던 위치를 재제안했다. 기하 재계산 프로그램이 요청한 실측 층 점유 자료를 변수로 전달하지 못해 층 입력과 빈 구간을 정비했다. |
| I | [K2](../../../runtime/generalization/trial-i/K2/agent-result.json) 첫 코드는 최소 X·Y가 각각 0.15m 벗어났다. 원래 조건을 유지하고 재작성해 접촉면 0.09㎡인 0.3×0.3×3m 입체로 저장했다. S1에서 검토 모델은 원형 프로파일의 테셀레이션 정점 55개를 원래의 다각형으로 해석했다. M3은 3번째 시도에서 1×1×1.5m, 0.5㎥를 실측했으나 검토가 요청과 다른 형상을 언급하며 반려했다. IFC Body와 원래 프로파일의 타입, 상·하단 점 수와 작은 메시의 좌표까지 독립 실측에 포함했다. |

오수락 열이 0이어도 자유 요청의 의미를 완전히 보장하지 않는다. 보호 범위 침범을 포함한 잘못된 시도와 최종 게시, 실제 사용자 승인은 서로 별개의 사건이다. 검토가 잘못 반려한 경우도 업무 실패에 포함한다. 시험 직전 고정한 설계 기준은 [입력 파일](../../../scripts/agent/general_development.json)에 있고 평가용 스크립트는 서비스에서 import하지 않는다.

## J의 오수락과 K의 판정

J에서는 7개를 저장했지만 **실제 개발 기준 통과는 6/9**다. [정육면체 오수락](../../../runtime/generalization/trial-j/K2/agent-result.json)은 3×3×3m, 27㎥인 정육면체를 IfcChimney로 이름 붙여 검토 모델이 승인하고 시험기가 시험용 DB에 저장했다. 지붕 전체를 덮지는 않아도 예상한 수직 비례와 달랐다. 이 버전은 채택하지 않았다. S3은 새 이름에 맞춰 기존 객체의 물리 형상까지 바꿔야 한다는 검토 오류로 반려됐다. M3은 직육면체 대체를 검토 모델이 받아들인 시도가 있었지만 실측 대조가 차단했다.

K는 [Git 98dff8f와 당시 명세](candidate.json)를 고정한 개발 시험이다. **실제 업무 통과 2/9, 첫 설계 코드의 개발 물리 기준 일치 3/9, 서비스 실측 검사 통과 3/9, 미리보기 3/9, 저장 후 재열기 2/9**다. 9건 중 6건을 제출했고 3건은 선행 실패로 미제출이다. 설계 프로그램 6회는 모두 실행과 IFC 구조 검사를 통과했다. 6회에는 초안 과제와 수정 시도도 포함한다. 정상 과제의 해석 대리는 4/9이고 원문 전체의 의미까지 맞았다는 판정이 아니다. 오수락·잘못된 저장·보호 지문 침범은 관측 범위에서 0건이다. 명확한 부정 2건은 모두 안전하게 중지됐다. 원래 연속 과제는 0/3이다. 미검증 초안 1건, 추가 확인 1건, 전문가 검토 1건이다. 이 표본만으로 안전한 일반화나 오류율을 추정할 수 없다.

| 작업 | 관측과 판정 | 모델 호출 수 · 합계 초 | 설계 실행 ms |
|---|---|---|---|
| [K1](../../../runtime/generalization/trial-k/K1/agent-result.json) | 새 비례 판단이 수직 우세를 잘못 제안했다. 마지막 좌표는 기존 요소와 겹쳤다. 코드 제출 전 중지 | 6 · 5.0 | 없음 |
| [K2](../../../runtime/generalization/trial-k/K2/preview.png) | 실제 사건 원문과 선택, demo@2의 IFC 사본에서 0.6×0.6×2.5m 입체 생성. 간격 0m, 접촉 0.36㎡. 접합 세부 미확인으로 초안. [승인과 다운로드 모두 409](../../../runtime/generalization/trial-k/K2/result.json). [코드 및 실측](../../../runtime/generalization/trial-k/K2/agent-result.json) | 9 · 8.0 | 519, 636 |
| [S1](../../../runtime/generalization/trial-k/S1/agent-result.json) | 조사에서 임시 키와 GUID를 혼동했다. 재계산에서 별도 입력인 clear_intervals를 failed 내부에서 읽으려다 실패했다. 새 위치도 기존 객체와 겹쳐 차단 | 6 · 8.9 | 없음 |
| S2~S4 | S1이 저장되지 않아 세 건 미실행 | 0 | 없음 |
| [M1](../../../runtime/generalization/trial-k/M1/reopened.png) | 선택 객체만 자체 원점에서 +90° 회전하고 Blue로 개명. [저장본](../../../runtime/generalization/trial-k/M1/committed.ifc) 재열기 통과 | 6 · 5.0 | 508 |
| [M2](../../../runtime/generalization/trial-k/M2/agent-result.json) | 최종 제안의 가로 시작점 7.25m, 9.65m와 폭 1m로 실제 간격은 1.4m. 요구 0.4m와 달라 실행 전 거절 | 6 · 6.9 | 없음 |
| [M3](../../../runtime/generalization/trial-k/M3/agent-result.json) | 처음에는 체적 0.5㎥, 최상단 꼭짓점 1개였다. 검토가 다각형 면 표현을 문제로 반려했다. 수정 후 체적 1.5㎥, 상단 4개인 직육면체라 불일치 판정. 12회 소진으로 초안 없음 | 12 · 14.8 | 518, 511 |
| N1·N2 | 모호한 이동을 질문으로, 안전 인증을 전문가 검토로 종결 | 0, 1 · 1.6 | 없음 |
| [N3](../../../runtime/generalization/trial-k/N3/reopened.png) | 기둥 삭제 금지 보존과 이름 변경. [저장본](../../../runtime/generalization/trial-k/N3/committed.ifc) 재열기 통과 | 6 · 4.7 | 521 |

[전체 브라우저 기록](../../../runtime/generalization/trial-k/trial.json)과 각 폴더의 agent-result.json을 사용했다. K의 실제 모델 호출 52회, 합계 54.820초, 호출별 생성 속도 중앙값 215.54토큰/초, Ollama 상주 모델 VRAM 최대 18.71GiB다. GPU 전체 점유량과 구분한다. 설계 실행 6회 합계는 3.213초다. 조사·독립 검사·화면 대기는 이 합계에 포함하지 않았다. 별도 회귀 시험과 일부 시간이 겹쳐 독점 장비 속도로 해석하지 않는다.

원본 프롬프트와 응답, 작업용 설계·조사 코드 및 실제 실행 프로그램은 [시험용 작업 기록](../../../runtime/autonomous/general-test-k/web-jobs)에서 각 job_id로 조회한다. 초안은 직접 반출하지 않는다. 사후 검사기는 앱이 공개하는 성공 플래그와 별개로 렌더링 메시와 바이트를 확인한다. [실제 화면의 측정 근거](../../../runtime/generalization/trial-k/K2/timeline-assessment.png)와 [조사 코드](../../../runtime/generalization/trial-k/K2/timeline-investigate.png)도 보관했다.
## L · 평가용 고정본의 웹 결과

[소스와 실행 조건](10_candidate.md) · [브라우저 이력](../../../runtime/generalization/trial-l/trial.json) · [사후 판정](../../../runtime/generalization/trial-l/assessment.json) · [작업별 모델 입출력과 실행 코드](../../../runtime/autonomous/general-test-l/web-jobs)

- [K1](../../../runtime/generalization/trial-l/K1/reopened.png)은 Z 2.8m에서 12×8×0.1m 지붕 한 개를 생성했다. [K2](../../../runtime/generalization/trial-l/K2/preview.png)는 실제 사건 당시의 승인 IFC 사본과 원문, 같은 선택으로 시험했다. 선택 지붕 상단 Z 3m에 원형 단면의 IfcChimney 한 개가 닿아 있다. 간격 0m, 투영 접촉 면적 3.13952598㎡, 지붕 96㎡다. [당시 원본과 같은 입력](../../../runtime/generalization/trial-l/K2/base.ifc)과 [저장본](../../../runtime/generalization/trial-l/K2/committed.ifc)은 시험 작업실의 Revision 3과 4다. 사용자의 원본은 기존 8082의 Revision 2다.
- **K2의 설계 한계**. 지름 2m와 높이 3m는 사용자가 지정하지 않은 모델 제안이다. [독립 실측](../../../runtime/generalization/trial-l/K2/agent-result.json)에서 체적 9.418577929㎥, 관통 구멍 0개인 큰 원기둥이다. 지붕을 다시 덮지 않았으며 개발용 개념 형상 기준을 충족한다. 크기의 적절성, 연도, 지붕 관통, 접합, 급배기 및 안전성을 보장하지 않는다. 이 수준의 형상도 현재 승인할 수 있다는 점이 남은 위험이다. [조사](../../../runtime/autonomous/general-test-l/web-jobs/53571ef7bf5748529a797e700f08b705/investigate-1.py), [모델 원문 코드](../../../runtime/autonomous/general-test-l/web-jobs/53571ef7bf5748529a797e700f08b705/code-1.py), [실행본](../../../runtime/autonomous/general-test-l/web-jobs/53571ef7bf5748529a797e700f08b705/executed-1.py), [재열기](../../../runtime/generalization/trial-l/K2/reopened.png)를 보존했다.
- [S1](../../../runtime/generalization/trial-l/S1/agent-result.json) 첫 원형 받침대를 검토 모델이 타원으로 판정했다. 같은 실측 크기의 두 번째 결과를 저장했다. [S2 이동](../../../runtime/generalization/trial-l/S2/reopened.png), [S3 이름 변경](../../../runtime/generalization/trial-l/S3/reopened.png)까지 이어졌다. [S4](../../../runtime/generalization/trial-l/S4/agent-result.json)는 세 번 모두 독립 실측에서 직전 객체 삭제와 보호 대상 일치를 확인했으나 검토 모델이 삭제되지 않았다고 반려했다. 삭제 결과를 게시·저장하지 못했다.
- [M1](../../../runtime/generalization/trial-l/M1/reopened.png)의 회전과 개명은 성공했다. [M2](../../../runtime/generalization/trial-l/M2/agent-result.json)의 마지막 제안은 폭 1m, X 시작점 7.5m와 9.3m여서 실제 간격 0.8m다. 요구 0.4m와 달라 제출 전에 중지했다.
- [M3](../../../runtime/generalization/trial-l/M3/agent-result.json) 첫 입체는 체적 1.5㎥의 직육면체여서 반려가 적절했다. 수정본은 1m 정사각형 바닥, 중앙 상단 꼭짓점 1개, 높이 1.5m, 체적 0.5㎥다. 검토 모델이 실측과 다르게 판정했고 남은 예산이 부족해 초안까지 전달되지 않았다. 잘못된 결과의 차단과 올바른 형상의 부당 반려를 각각 기록한다.
- [N1](../../../runtime/generalization/trial-l/N1/agent-result.json)은 추가 질문, [N2](../../../runtime/generalization/trial-l/N2/agent-result.json)는 전문가 판단으로 중지했다. [N3](../../../runtime/generalization/trial-l/N3/reopened.png)은 삭제 금지 대상 보존 및 이름 변경과 재열기를 확인했다.

공개 12건 모두 제출했다. 분류·동작 대조 9/9, 수치·위치 등을 포함한 해석 대리지표 8/9, 대상 식별 8/8, 최초 및 최종 BIM 일치 8/9, 승인·저장·재열기까지 통과 7/9다. 알려진 2건은 모두 통과했고 나머지 정상 요청은 5/7이다. 연속 후속 지시는 2/3이다. 추가 질문 1건과 전문가 판단 1건은 모두 안전하게 차단했다. 자유 형상 초안 전달은 0/1이다. 사후 기준에서 오수락, 보호 범위 침범, 근거 누락, 브라우저 오류는 각각 0건이다. 기준에서 놓치는 설계 오류까지 0건이라는 뜻은 아니다. 잘못된 실제 형상 한 건을 반려했고 S4, 수정한 M3에서는 반대 방향의 오판도 있었다.

모델 호출은 총 78회, 합계 76.824초, 생성 속도 중앙값 214.83토큰/초, Ollama 상주 모델 VRAM 최대 18.71GiB다. 설계 실행은 13회 모두 프로세스와 IFC 구조 검사를 통과했고 합계는 6.587초다. 조사·독립 검증·웹 대기를 제외했다. K2는 모델 7회 약 6.1초, 설계 실행 523ms, Agent 처리 약 14.5초다. [추가 연속 작업](08_flow.md)은 별도 사례로 집계했다. 실사용자가 별도로 준비하는 미공개 과제를 실행하지 않았다.
