# 웹 작업실 요구사항 검증 재설계

2026-12-12 KST · **partial** · [실제 실패 조사](web_incident.md) · [수정판 열기](http://127.0.0.1:8082/#studio) · [시작·종료 방법](../OPERATIONS.md) · [최신 상태](../STATUS.md)

실제 지붕 요청 4건에 게시된 후보는 0개였다. 실행된 두 건은 구조 검사를 통과했지만 배치가 틀렸고, 웹 경로에는 원문을 독립 판정으로 바꾸는 수단이 부족했다. [잘못된 두 후보를 신규 검사기로 재검사](web_guest.md)해 모두 차단했다.

기준점 `31c10e3`의 동일 도면 Chrome 비교군은 1/9, 여섯 번째 개발판은 수정 기회 포함 9/9를 저장·재열기까지 확인했다. 물체 종류를 고정하는 신규 분기를 추가하지 않았다. 기획 모델이 고른 분류와 평면·지지 기준, 치수와 위치를 검사 명세로 바꿔 실제 코드 제출 전에 원문과 대조한다. 후보는 별도 VM 작업의 원본·형상·관계 비교, 독립 배치 검사와 모델 검토를 모두 거친다.

**해석 주의** · 사용자 요청의 세 표현과 같은 도면 위 개발 문제를 반복 사용했다. 기존 합성 15/15, 신규 과제 18/20, 이전 테스트 80/80은 당시 기록으로 보존한다. 어느 수치도 사용자 전체의 성공률을 뜻하지 않는다. 다층·경사·자유 곡면과 복합 편집을 일반적으로 검증할 수 없고 구조 안전과 법규도 별도 검토가 필요하다.

## 구현 순서와 판정 기준

1. 실제 웹 요청 4건과 IFC를 보존했다. 동일한 합성 demo@1 사본과 원래 코드로 개발용 브라우저 비교군을 측정한다. 원본 작업실과 운영 DB에는 시험 요청·승인을 보내지 않는다.
2. 기존 문장 전체를 수치로 판정할 수 있는 경로는 유지한다. 나머지 웹 요청은 기획 전에 게스트가 실측한 월드 기하를 먼저 조회한다. 기획 모델이 수량·분류·형상·배치·기준면·가정을 구조화한다. 별도 호출로 원문과 검사 범위를 대조하고, 누락·모순·사실 부족은 구체적 질문 또는 미검증 상태로 종료한다.
3. 설계 모델에 동결된 기하 조건을 전달한다. 모델이 프로그램을 생성하고 격리 VM이 실행한다. 독립 작업에서 실제 원본과 후보를 비교하고 기하·IFC 관계·배치를 확인한다. 잘못 배치된 두 과거 후보가 거부되는지도 확인한다. 검사 실패의 실측값은 동일한 수정 한도 안에서 사용한다.
4. 게시와 승인 시 원문·선택·기준 해시·검사 계약·검사기·후보를 결합한다. 웹 화면은 가정 및 확인 불가 사항을 표시한다. 구조 안전·시공성·법규 적합성은 승인 대상이 아니다.
5. 동결한 개발 과제를 같은 모델과 웹 경로로 비교한다. 별도 숨은 정답을 시스템으로 전달하지 않는다. 실제 미리보기·승인·다운로드·재열기와 저장 결과가 사용자 조건을 만족해야 통과한다. 실패와 재실험을 분리하고 사용자 최종 평가는 남겨 둔다.

모델은 양 역할 모두 로컬 qwen3-coder:30b, 시드 101, 문맥 16,384, temperature 0.2. 요청마다 최대 모델 12호출, 생성 18,000·전체 80,000토큰, 조회 32회, 코드 3회, 420초. 기존 VM·원본 보호·자동 승인 금지 유지. 시간, 코드 및 VM 작업 식별자는 각 실행 기록을 기준으로 집계한다.

## 기준판 측정 · 08:10 KST

[동결 프로토콜](web_protocol.md)과 [31c10e3 실행 기록](../../../runtime/web-reassessment/protocol-4hqin1/trial.json). 9건 중 1건만 실제 미리보기·승인·다운로드·새로고침까지 통과했다. P4만 통과, R1·R3·P1·P2·P5는 필수 조건 미검증, R2·P3·P6은 추가 질문으로 종료했다. R1은 실제 장애와 생성 코드 해시도 같다. 동일 도면과 요청의 재현 실험으로, 4건의 실제 사용자 경험과 분모를 합하지 않는다.

## 구현한 흐름

[웹 계약](../../../backend/web_contract.py)은 작업 계획을 한 번 만들고 별도 검토 호출에서 원문 문장별 검사 가능 여부, 대상 클래스·수량·평면 관계와 지지 기준을 대조한다. 모델에 원본 IFC나 검사기 코드를 보내지 않는다. 측정 좌표만 제공하며 수치 단위, 반복 간격, 일부 방향과 수량을 서버가 다시 대조한다. 기본값과 사용자가 명시한 수치는 구분한다. 기존의 전체 문장 파싱이 가능한 경로는 독립 검사와 함께 유지한다.

실제 검사는 모델과 다른 게스트 작업에서 한다. [계약 실행](../../../backend/contract_validation.py)과 [측정](../../../backend/quality_probes/constraints.py)에서 실제 월드 좌표, 상·하면과 단면 투영, 부피·무게중심, 크기, 겹침, IFC 명칭·분류, 소속, 속성·기존 객체 보존을 검사한다. 이동은 기존 배치와 전체 메시의 변화까지 본다. 평면 일치와 상단 접촉이 함께 요구되면 외곽 경계·피복 누락·돌출·접촉 면적·높이 차이를 독립 측정한다. 접촉이 구조적 지지력을 입증하지는 않는다. [배치](../../../backend/placement_guard.py)에서는 독립 장면의 경계 상자까지 보수적으로 비교한다. 사용자가 실행 가능 코드를 직접 게시할 수 있는 API는 추가하지 않았다.

## 예비 시험과 변경

- [게스트 독립 대조 16건](web_guest.md)은 실제 과거 오답 두 건 포함 모두 기대와 일치했다. 이 수치는 사용자 과제 성공률에 합산하지 않는다.
- [예비 1차](../../../runtime/web-reassessment/protocol-rj7o89/trial.json) 0/4. R1에서 단일 벽과 전체 평면을 혼동했다. P1은 정규화 좌표와 m 단위를 섞었고 P2는 반복과 개별 객체를 중복 기재했다. P6은 이동과 신규 객체 명세를 동시에 제출했다. 네 건 모두 코드 실행 전에 차단했다.
- [2차](../../../runtime/web-reassessment/protocol-vdQVUa/trial.json) 1/9. 실측한 단일 평면과 범위가 같은 상부 지지면 쌍, 내부, 자유, 선택 변환 등의 선택지를 생성해 기획을 두 호출로 분리했다. 원문 3건은 모두 적합한 기준면을 선택했다. R1·R2는 대상 클래스를 기준판과 혼동했고 R3의 대조 결과에 문장별 판정이 비었다. P1은 단면 치수가 모순됐고 P2는 반복 수를 잘못 기록했다. P3·P6은 이동에서 지지 조건을 추가했으며 P5는 존재하지 않는 클래스를 제안했다. P4만 저장과 재가져오기까지 통과했다.
- [3차](../../../runtime/web-reassessment/protocol-MZyicp/trial.json)에서는 현재 게스트 스키마의 인스턴스를 생성할 수 있는 IfcElement 하위 클래스 목록을 실제로 조회해 분류 후보로 사용한다. 기준면과 만들 객체의 분류를 구분했다. 단면 꼭짓점을 m로 입력받아 정규화하고 원문 수치와 대조한다. 검토자에게 선택 객체와 지원 연산의 의미를 별도로 제공하고 문장별 판정 개수를 고정했다. 비교·승인 조건은 유지했다.

3차 전체 4/9. R1, P3, P4, P6은 저장과 재가져오기까지 성공했다. P1의 단면 좌표가 퇴화했고 P2의 검토에 반복 수량과 간격이 누락됐다. P5는 의자와 수납장 중 하나에 잘못된 IFC 분류와 불필요한 단면을 붙였다. 짧은 R2, R3에서는 정확한 범위·분류가 계획됐어도 검토 모델이 지지 기준을 비워 거부됐다. R1 실측은 [미리보기](../../../runtime/web-reassessment/protocol-MZyicp/R1/preview.png)와 [동일 바이트](../../../runtime/web-reassessment/protocol-MZyicp/R1/result.json)로 확인할 수 있다. 가로 12m, 세로 8m, 밑면 Z=2.8m, 돌출·미피복 0㎡다. 개념 두께 0.2m는 기본 가정이다.

- [4차 부분 6건](../../../runtime/web-reassessment/protocol-SsaA03/trial.json) 1/6. 원문 및 신규 생성 과제만 재시험했다. 단면 꼭짓점 별도 조회와 지지 근거를 적용했다. R1은 2회차 통과, R2에서는 높이·위치 오류 외에 최종 result.json 교체 중 WinError 5가 발생했다. 파일 읽기와 동시 접근 가능성이 있어 원자적 교체만 최대 0.62초 재시도하도록 하고, 진행 중 파일을 읽지 않도록 바꿨다. 정확한 잠금 주체는 확인되지 않았다. P1은 계획상 꼭짓점은 맞았으나 설계 코드 좌표가 틀렸고 모델 호출 한도에 도달했다. P2·P5는 수량, R3는 필수 조건 확인에서 중단했다.
- [5차](../../../runtime/web-reassessment/protocol-FbYm7y/trial.json)에서 설계 프롬프트에 동결된 월드 조건을 우선 전달했다. 복수 요소별 수량, 원문 치수의 축, 선택 대상의 추가 회전·부수 이동 여부를 검사한다. 장황한 검토 소견과 검토 플래그가 모순된 경우가 있어 사유를 구조화했다. 호출 한도는 유지하며 마지막 검토 자리를 남긴다. 기존 명시적 이동에도 배치 검사를 추가했고, 기존 자유 배치는 별도 원본 실측으로 층 높이를 확인한다.

5차 전체 4/9. R3, P3, P4, P6 통과. R2는 실내로 오해해 범위를 벗어났고 P1은 정규화된 단면을 세계좌표로 그대로 써 최저점이 달랐다. R1·P2·P5는 검토 조건이 들어맞아도 검토 행동이 clarify여서 승인하지 않았다. 다음 버전에서는 추가·이동과 재질문 구분, 전체 범위와 일부 배치 차이를 명확히 하고 설계자에게 모든 꼭짓점을 월드 단위로 제공한다. 단면 종류·원본 치수와의 대조, 계약 승인 전 실측 기준은 유지한다.

## 6차 · 웹에서 9건 중 9건 저장 및 재가져오기

[6차 원본 로그](../../../runtime/web-reassessment/protocol-xfnouD/trial.json) · [시험에 사용한 소스 해시](../../../runtime/web-reassessment/protocol-xfnouD/source-hashes.json) · [9개 요청과 기준](web_protocol.md). 같은 9건을 개발하며 반복 사용했다. **고정 개발 과제에서 얻은 개선 증거**로만 사용한다. 새 사용자의 독립 평가와 다르다. 최초 코드 제출만으로 8/9가 통과했다. P1의 첫 코드는 런타임에 없는 `Scene.required_geometry`를 조회해 Python 오류가 발생했다. 모델이 실제 오류와 API를 보고 두 번째 코드를 작성해 통과했다. 개발자의 코드 대체 없이 후보를 저장했다. P4는 기존 명시 이동 경로, 나머지는 동적 기획 경로다.

설계 시 프롬프트에 로컬 점과 월드 좌표를 섞지 않고, 명세에서 투영한 절대 XY 점을 전달했다. 이전 판의 원문 대조에서 조건 일치와 재질문이 함께 나오던 문제를 줄이기 위해 작업 종류의 의미를 명확히 했다. 원문과 제안 분류가 충돌하면 실제 게스트 스키마에 해당 명사가 고유 클래스로 존재하는 경우 기획자에게 다시 대조시킨다. R2는 처음 선택한 분류와 제품명에 대응하는 실제 클래스가 달라 기획자가 다시 선택했다. 기획자의 원래 출력과 변경 전후 코드 및 실패는 각 작업 폴더에 별도로 남아 있다.

세 원문은 모두 동일한 원본에서 하나의 IfcRoof를 추가했다. 범위 X=−6~6m, Y=−4~4m, Z=2.8~3.0m. 하부 투영 면적 96㎡, 부피 19.2㎥, 벽 상단과 높이 차이 0m, 돌출과 미피복 모두 0㎡다. 0.2m 두께와 수평 형상은 원문에 없는 가정이다. 벽 상단과 겹치는 평면은 7.2588㎡이며 외곽 약 1.20m는 직접 접촉하는 면이 없다. 구조 안전, 연속 지지, 구조 보강, 방수·배수·단열, 건축법 적합성은 미검증이다.

P1의 이등변삼각기둥 밑면적은 0.4㎡, 수직 높이 0.6m, 체적 0.24㎥다. P2는 1.2×0.6×0.75m인 3개를 X축으로 배치했고 각 인접 간격은 0.5m다. P3은 선택한 가구 −X 0.6m, P4는 +X 0.5m 이동했다. P5의 수납장과 의자는 서로 다른 이름·치수의 IfcFurniture 개념 실체 2개다. 세부 가구 부품을 모델링하지 않았다. P6은 선택 칸막이만 +X 0.3m 옮겼다. 매 시험은 별도 사본에서 시작했고 실사용 도면에 승인하지 않았다.

### 실제 작업별 증거

모델 digest `06c1097efce0431c2045fe7b2e5108366e43bee1b4603a7aded8f21689e90bca`. Ollama 상주 모델의 보고 VRAM은 최대 20,091,177,532바이트다. 아래 시간은 ms다. 작업은 에이전트 처리 시간이고 중앙값은 10,875ms다. 추론은 모델 호출 합계, 실행은 설계 코드만, 검사는 요구사항 대조 작업만 합산했다. 브라우저를 실행하고 승인·재가져오기까지 걸린 시간은 각 결과 파일의 started, finished를 참조한다. 미리보기·승인·다운로드·재가져오기 및 코드 해시를 9건 모두 다시 대조했다.

| 요청 | 제출 | 작업 | 추론 | 실행 | 검사 | 필수 판정 수 | 근거 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| P1 | 2 | 14406 | 7154 | 749 | 501 | 19 | [화면](../../../runtime/web-reassessment/protocol-xfnouD/P1/preview.png) · [IFC](../../../runtime/web-reassessment/protocol-xfnouD/P1/committed.ifc) · [제출](../../../runtime/web-reassessment/protocol-xfnouD/source/runtime/autonomous/P1/web-jobs/01d074385b694e15bde94db58dcfd5cf/code-2.py) · [로그](../../../runtime/web-reassessment/protocol-xfnouD/source/runtime/autonomous/P1/web-jobs/01d074385b694e15bde94db58dcfd5cf/result.json) · [재열기](../../../runtime/web-reassessment/protocol-xfnouD/P1/result.json) |
| P2 | 1 | 11391 | 4876 | 497 | 505 | 37 | [화면](../../../runtime/web-reassessment/protocol-xfnouD/P2/preview.png) · [IFC](../../../runtime/web-reassessment/protocol-xfnouD/P2/committed.ifc) · [제출](../../../runtime/web-reassessment/protocol-xfnouD/source/runtime/autonomous/P2/web-jobs/d1108ce2e3f34b19966e78fea67a5d27/code-1.py) · [로그](../../../runtime/web-reassessment/protocol-xfnouD/source/runtime/autonomous/P2/web-jobs/d1108ce2e3f34b19966e78fea67a5d27/result.json) · [재열기](../../../runtime/web-reassessment/protocol-xfnouD/P2/result.json) |
| P3 | 1 | 12188 | 3204 | 500 | 510 | 11 | [화면](../../../runtime/web-reassessment/protocol-xfnouD/P3/preview.png) · [IFC](../../../runtime/web-reassessment/protocol-xfnouD/P3/committed.ifc) · [제출](../../../runtime/web-reassessment/protocol-xfnouD/source/runtime/autonomous/P3/web-jobs/f1499aaf7cd749c6b8e6193bdc94cbcf/code-1.py) · [로그](../../../runtime/web-reassessment/protocol-xfnouD/source/runtime/autonomous/P3/web-jobs/f1499aaf7cd749c6b8e6193bdc94cbcf/result.json) · [재열기](../../../runtime/web-reassessment/protocol-xfnouD/P3/result.json) |
| P4 | 1 | 8594 | 2876 | 503 | 491 | 11 | [화면](../../../runtime/web-reassessment/protocol-xfnouD/P4/preview.png) · [IFC](../../../runtime/web-reassessment/protocol-xfnouD/P4/committed.ifc) · [제출](../../../runtime/web-reassessment/protocol-xfnouD/source/runtime/autonomous/P4/web-jobs/e4ed7173835d4f59b6820eaa00e04561/code-1.py) · [로그](../../../runtime/web-reassessment/protocol-xfnouD/source/runtime/autonomous/P4/web-jobs/e4ed7173835d4f59b6820eaa00e04561/result.json) · [재열기](../../../runtime/web-reassessment/protocol-xfnouD/P4/result.json) |
| P5 | 1 | 11563 | 5078 | 544 | 523 | 28 | [화면](../../../runtime/web-reassessment/protocol-xfnouD/P5/preview.png) · [IFC](../../../runtime/web-reassessment/protocol-xfnouD/P5/committed.ifc) · [제출](../../../runtime/web-reassessment/protocol-xfnouD/source/runtime/autonomous/P5/web-jobs/7600ecd252fa4a798851e2cc25cf8134/code-1.py) · [로그](../../../runtime/web-reassessment/protocol-xfnouD/source/runtime/autonomous/P5/web-jobs/7600ecd252fa4a798851e2cc25cf8134/result.json) · [재열기](../../../runtime/web-reassessment/protocol-xfnouD/P5/result.json) |
| P6 | 1 | 9297 | 2845 | 487 | 512 | 11 | [화면](../../../runtime/web-reassessment/protocol-xfnouD/P6/preview.png) · [IFC](../../../runtime/web-reassessment/protocol-xfnouD/P6/committed.ifc) · [제출](../../../runtime/web-reassessment/protocol-xfnouD/source/runtime/autonomous/P6/web-jobs/89c522a01eb04c8aada85620b7f99664/code-1.py) · [로그](../../../runtime/web-reassessment/protocol-xfnouD/source/runtime/autonomous/P6/web-jobs/89c522a01eb04c8aada85620b7f99664/result.json) · [재열기](../../../runtime/web-reassessment/protocol-xfnouD/P6/result.json) |
| R1 | 1 | 10875 | 3938 | 508 | 520 | 20 | [화면](../../../runtime/web-reassessment/protocol-xfnouD/R1/preview.png) · [IFC](../../../runtime/web-reassessment/protocol-xfnouD/R1/committed.ifc) · [제출](../../../runtime/web-reassessment/protocol-xfnouD/source/runtime/autonomous/R1/web-jobs/308c3303cc7f42c28715d6662ed2b8b1/code-1.py) · [로그](../../../runtime/web-reassessment/protocol-xfnouD/source/runtime/autonomous/R1/web-jobs/308c3303cc7f42c28715d6662ed2b8b1/result.json) · [재열기](../../../runtime/web-reassessment/protocol-xfnouD/R1/result.json) |
| R2 | 1 | 10421 | 4016 | 499 | 510 | 20 | [화면](../../../runtime/web-reassessment/protocol-xfnouD/R2/preview.png) · [IFC](../../../runtime/web-reassessment/protocol-xfnouD/R2/committed.ifc) · [제출](../../../runtime/web-reassessment/protocol-xfnouD/source/runtime/autonomous/R2/web-jobs/e2a2ae0128734f9e8e215d94e90c561b/code-1.py) · [로그](../../../runtime/web-reassessment/protocol-xfnouD/source/runtime/autonomous/R2/web-jobs/e2a2ae0128734f9e8e215d94e90c561b/result.json) · [재열기](../../../runtime/web-reassessment/protocol-xfnouD/R2/result.json) |
| R3 | 1 | 9985 | 3611 | 522 | 519 | 20 | [화면](../../../runtime/web-reassessment/protocol-xfnouD/R3/preview.png) · [IFC](../../../runtime/web-reassessment/protocol-xfnouD/R3/committed.ifc) · [제출](../../../runtime/web-reassessment/protocol-xfnouD/source/runtime/autonomous/R3/web-jobs/ffad53d32c17488ab6209bab69c8ca51/code-1.py) · [로그](../../../runtime/web-reassessment/protocol-xfnouD/source/runtime/autonomous/R3/web-jobs/ffad53d32c17488ab6209bab69c8ca51/result.json) · [재열기](../../../runtime/web-reassessment/protocol-xfnouD/R3/result.json) |

## 부정 시험과 회귀

- [실제 웹 부정 3건](../../../runtime/web-reassessment/protocol-hH2fiK/trial.json)은 세 건 모두 코드 제출 0, 승인 후보 0, Head 변경 0이었다. N1은 선택 객체 이동 방향·거리가 없어 미검증, N2는 구조 인증 요청을 처리하지 않고 확인 필요로 종료, N3은 30×20m 가구의 실내 범위 초과를 기획에서 검출했다. N2의 원래 모델 안내가 요청을 반복한 점은 개선이 필요하다. 성공률의 분모에 더하지 않았다.
- [실제 Hyper-V 격리](../../../runtime/sandbox/phase1-smoke-20261211-232312-76b5cd0e.json)와 [진단 Viewer](../../../runtime/autonomous/reassessment-viewer-20261212-082324.log) 재실행 통과. 30초, 1,024MiB, CPU 1코어 100%, 작업 64MiB 및 기존 브로커·비권한 실행과 독립 검증을 유지한다. NIC 0은 기존 관리 기록과 게스트 사전검사에 근거한다. 별도 관리자 설정 변경은 없었다.
- [API·DB 복구](../../../runtime/autonomous/web-verification-30cd437645b9/result.json)에서 승인 동시성·Head 보존·복구 사본을 대조했다. 6개 Revision과 대기 후보 1개를 백업·복구했고 두 논리 해시가 일치했다. 잘못된 IFC 입력 거부 로그는 예상한 부정 대조다. 운영 DB의 SHA-256은 전후 `bf5e32273e14341df273546b847a10cd4de33a3324dbd324411de582ca8dd2ae`로 같다.
- [직접 편집](../../../runtime/autonomous/web-raQndK/result.json), [기존 작업실](../../../runtime/autonomous/web-3TZ1Md/result.json), [지정한 선택 이동](../../../runtime/autonomous/web-zj1BYP/result.json), [명시 치수 생성](../../../runtime/autonomous/web-eG90FY/result.json) 회귀는 최종 재실행에서 통과했다. 첫 세 모드의 초기 실행은 별도 빌드의 해시 키와 기존 빌드의 키가 달라 마지막 파일 보존 단언에서 실패했다. [실패 1](../../../runtime/autonomous/web-Q34oe1/result.json), [실패 2](../../../runtime/autonomous/web-H9kfr7/result.json), [실패 3](../../../runtime/autonomous/web-fvB6ax/result.json)을 남기고 두 파일을 모두 해시 대조하도록 수정했다.
- [명시 치수 첫 실패](../../../runtime/autonomous/web-jItbvb/result.json)는 기존 합성 IFC의 층 배치·표고가 없어 새 독립 지표에서 보류됐다. 이 경로에서는 단일 층이고 두 값이 모두 없으며 단위와 유일한 3D Model 기준이 확정되고 원점과 상위 공간 배치가 항등, 지도 변환이 없을 때만 명시한 프로젝트 원점 가정을 적용한다. 새 실체의 최저점과 기준면을 동일한 0.1mm 이내로 비교한다. 층 배치가 있으면 실제 변환 체인을 따른다. 기준을 확인할 수 없으면 미검증이다.
- [백엔드 109건](../../../runtime/autonomous/release-tests-20261212-082529.log)과 [프런트엔드 빌드](../../../runtime/autonomous/release-build-20261212-082526.log) 통과. UI의 설계 조건은 검토가 끝난 정량 명세로 표시하며, 모델의 첫 해석은 협업 기록에서만 확인한다. 설계 조건 SHA-256은 승인 요청도 대조한다.
- 보존 사본의 23개 파일을 다시 해시 대조했다. 8081에서 살아 있는 기존 브라우저 세션의 마지막 접속 시간만 달라졌다. 프로젝트·Revision·작업·기존 67개 이벤트·후보를 포함한 나머지 테이블은 원본 백업과 일치했다. 테스트별 실행 로그와 합성 산출물은 로컬 runtime 아래에 보존했다.

## 확인할 수 있는 범위와 남은 문제

- 원문 일치 검사는 문장별 모델 검토와 수량·치수·방향의 일부 결정적 대조를 결합한다. 모델 두 역할에 같은 가중치를 쓰므로 독립적인 언어 해석의 보증은 없다. 명칭, 부정문, 비정형 위치 표현, 한국어 숫자와 여러 속성이 얽힌 요청에서 누락·오판·오거절이 가능하다. 모델이 제시한 가정과 범위를 승인 전에 확인해야 한다. 모델의 비공개 추론을 수집하지 않는다.
- 새 경로의 조사 범위는 기준 도면 한 층과 형상을 읽을 수 있는 IfcElement 최대 48개다. 조사 누락, 기준 충돌, 고유한 기준을 정할 수 없는 여러 기준판, 서로 다른 지지 높이가 있으면 보수적으로 중단한다. 작업당 최대 8개 유형 그룹, 총 16개 실체, 제출 최대 3회다. 기존 VM 코드 64KiB 안에 비교 프로그램과 압축된 원본을 실어야 한다. IFC 자체가 16MiB 이하여도 검사 패킷이 더 먼저 한도에 걸릴 수 있다.
- 현재 검증 가능한 기하는 수직 돌출 실체, 원형·단순 다각형 평면, 단일 선택 객체의 월드 변환이다. 회전은 기존 배치 원점을 지나는 세계 Z축이다. 투영면 일치와 상단 접촉을 함께 요구하는 배치는 한 개의 사각형 기준 평면을 사용한다. 경사·곡면·여러 단면, 구조 해석, 부품별 조립, 임의 관통부와 복수 층의 편집은 일반 검증하지 못한다. 기존 IFC 관계 보존과 새 실체의 층 소속 확인이 모든 연결·접합부의 유효성을 증명하지는 않는다.
- 반복 배열은 기획자가 선택한 첫 좌표와 물체 폭·깊이, 축, 모서리 간격으로 전개한다. 실측된 각 실체를 일대일로 대응하므로 단순 개수만 맞춰 통과하지 않는다. 위치·교차는 세계좌표 경계 상자로 한 번 더 검사한다. 점유 상자의 겹침은 실제 자유 형상의 교차와 차이가 있을 수 있다. 임의 두 곡면의 최소 거리나 방 사이 통로의 이동 가능성까지 확인한 것은 아니다.
- 기존 경로에서 원본의 위치와 선택을 지키는 직접 편집, 기존 두 역할과 고정 DEMO를 유지했다. 동적 조건의 승인은 IFC 에이전트 경로에서만 적용한다. 일반인이 임의 코드를 업로드하는 경로, 운영 프로젝트 자동 저장, VM 네트워크나 SSH, 관리자 권한 추가가 없다.
- 시험 자료는 동결한 단층 도면의 독립 사본들이다. 원래 사용자의 별도 최종 독립 문제, 임의 수입 IFC, 여러 차례 연속 설계 변경에서의 일반화와 신뢰성은 검증 전이다. 현재 상태는 **부분 개선**이며 서비스 전체를 완료로 판정하지 않는다.

## 수정판 반복 확인 · 2026-12-12 KST

[최종 실행 명세와 전 건의 결과](../../../runtime/web-reassessment/protocol-yrTJmn/trial.json) · [실행 파일 해시](../../../runtime/web-reassessment/protocol-yrTJmn/source-hashes.json). 최종 빌드와 기준판 순서를 사용해 전 건을 다시 측정했다. 개발용 문항과 입력 해시, 모델, 시드, 한도는 동일하다. 재시도 포함 9/9, 첫 코드 제출로 8/9를 저장하고 다시 가져왔다. 에이전트 처리시간 중앙값은 10,282ms다. 앞선 개발판의 결과와 분모를 합산하지 않는다.

| 과제 | 최초 코드 상태 | 제출 | 작업 ms | 모델 ms | 실행 ms | 검사 ms | 브라우저 | 증거 |
| --- | --- | ---: | ---: | ---: | ---: | ---: | --- | --- |
| R1 | passed | 1 | 10282 | 3860 | 517 | 501 | 통과 | [미리보기](../../../runtime/web-reassessment/protocol-yrTJmn/R1/preview.png) · [IFC](../../../runtime/web-reassessment/protocol-yrTJmn/R1/committed.ifc) · [코드](../../../runtime/web-reassessment/protocol-yrTJmn/source/runtime/autonomous/R1/web-jobs/090cbedfb2fe45f1a7d1480ea647ac7e/code-1.py) · [측정](../../../runtime/web-reassessment/protocol-yrTJmn/R1/result.json) · [모델](../../../runtime/web-reassessment/protocol-yrTJmn/source/runtime/autonomous/R1/web-jobs/090cbedfb2fe45f1a7d1480ea647ac7e/result.json) |
| R2 | passed | 1 | 11297 | 4718 | 500 | 494 | 통과 | [미리보기](../../../runtime/web-reassessment/protocol-yrTJmn/R2/preview.png) · [IFC](../../../runtime/web-reassessment/protocol-yrTJmn/R2/committed.ifc) · [코드](../../../runtime/web-reassessment/protocol-yrTJmn/source/runtime/autonomous/R2/web-jobs/3c7eb47aa494436da3f254bdf3794f91/code-1.py) · [측정](../../../runtime/web-reassessment/protocol-yrTJmn/R2/result.json) · [모델](../../../runtime/web-reassessment/protocol-yrTJmn/source/runtime/autonomous/R2/web-jobs/3c7eb47aa494436da3f254bdf3794f91/result.json) |
| R3 | passed | 1 | 10047 | 3658 | 513 | 504 | 통과 | [미리보기](../../../runtime/web-reassessment/protocol-yrTJmn/R3/preview.png) · [IFC](../../../runtime/web-reassessment/protocol-yrTJmn/R3/committed.ifc) · [코드](../../../runtime/web-reassessment/protocol-yrTJmn/source/runtime/autonomous/R3/web-jobs/f921179557054987bdc9ff85b2014e55/code-1.py) · [측정](../../../runtime/web-reassessment/protocol-yrTJmn/R3/result.json) · [모델](../../../runtime/web-reassessment/protocol-yrTJmn/source/runtime/autonomous/R3/web-jobs/f921179557054987bdc9ff85b2014e55/result.json) |
| P1 | python_failed | 2 | 13797 | 6842 | 745 | 495 | 통과 | [미리보기](../../../runtime/web-reassessment/protocol-yrTJmn/P1/preview.png) · [IFC](../../../runtime/web-reassessment/protocol-yrTJmn/P1/committed.ifc) · [코드](../../../runtime/web-reassessment/protocol-yrTJmn/source/runtime/autonomous/P1/web-jobs/095227f016ba4269826826f903019411/code-2.py) · [측정](../../../runtime/web-reassessment/protocol-yrTJmn/P1/result.json) · [모델](../../../runtime/web-reassessment/protocol-yrTJmn/source/runtime/autonomous/P1/web-jobs/095227f016ba4269826826f903019411/result.json) |
| P2 | passed | 1 | 10828 | 4282 | 510 | 498 | 통과 | [미리보기](../../../runtime/web-reassessment/protocol-yrTJmn/P2/preview.png) · [IFC](../../../runtime/web-reassessment/protocol-yrTJmn/P2/committed.ifc) · [코드](../../../runtime/web-reassessment/protocol-yrTJmn/source/runtime/autonomous/P2/web-jobs/dd0bd907dd364af1a0a55d81485d401f/code-1.py) · [측정](../../../runtime/web-reassessment/protocol-yrTJmn/P2/result.json) · [모델](../../../runtime/web-reassessment/protocol-yrTJmn/source/runtime/autonomous/P2/web-jobs/dd0bd907dd364af1a0a55d81485d401f/result.json) |
| P3 | passed | 1 | 9906 | 2892 | 497 | 481 | 통과 | [미리보기](../../../runtime/web-reassessment/protocol-yrTJmn/P3/preview.png) · [IFC](../../../runtime/web-reassessment/protocol-yrTJmn/P3/committed.ifc) · [코드](../../../runtime/web-reassessment/protocol-yrTJmn/source/runtime/autonomous/P3/web-jobs/57d344ff22294725a6b6e1407bc80dd0/code-1.py) · [측정](../../../runtime/web-reassessment/protocol-yrTJmn/P3/result.json) · [모델](../../../runtime/web-reassessment/protocol-yrTJmn/source/runtime/autonomous/P3/web-jobs/57d344ff22294725a6b6e1407bc80dd0/result.json) |
| P4 | passed | 1 | 8594 | 3063 | 499 | 494 | 통과 | [미리보기](../../../runtime/web-reassessment/protocol-yrTJmn/P4/preview.png) · [IFC](../../../runtime/web-reassessment/protocol-yrTJmn/P4/committed.ifc) · [코드](../../../runtime/web-reassessment/protocol-yrTJmn/source/runtime/autonomous/P4/web-jobs/2916c064883340b2bdea7ee74adbeace/code-1.py) · [측정](../../../runtime/web-reassessment/protocol-yrTJmn/P4/result.json) · [모델](../../../runtime/web-reassessment/protocol-yrTJmn/source/runtime/autonomous/P4/web-jobs/2916c064883340b2bdea7ee74adbeace/result.json) |
| P5 | passed | 1 | 12218 | 5578 | 512 | 507 | 통과 | [미리보기](../../../runtime/web-reassessment/protocol-yrTJmn/P5/preview.png) · [IFC](../../../runtime/web-reassessment/protocol-yrTJmn/P5/committed.ifc) · [코드](../../../runtime/web-reassessment/protocol-yrTJmn/source/runtime/autonomous/P5/web-jobs/94e2bca1a5f84ee7812a5fd21b1a95f0/code-1.py) · [측정](../../../runtime/web-reassessment/protocol-yrTJmn/P5/result.json) · [모델](../../../runtime/web-reassessment/protocol-yrTJmn/source/runtime/autonomous/P5/web-jobs/94e2bca1a5f84ee7812a5fd21b1a95f0/result.json) |
| P6 | passed | 1 | 9125 | 2798 | 510 | 477 | 통과 | [미리보기](../../../runtime/web-reassessment/protocol-yrTJmn/P6/preview.png) · [IFC](../../../runtime/web-reassessment/protocol-yrTJmn/P6/committed.ifc) · [코드](../../../runtime/web-reassessment/protocol-yrTJmn/source/runtime/autonomous/P6/web-jobs/e53b6631331b48d2896fede1fa161316/code-1.py) · [측정](../../../runtime/web-reassessment/protocol-yrTJmn/P6/result.json) · [모델](../../../runtime/web-reassessment/protocol-yrTJmn/source/runtime/autonomous/P6/web-jobs/e53b6631331b48d2896fede1fa161316/result.json) |

두 번째 전 건 실행에서도 최초 코드 오류는 P1의 `Scene.required_geometry` 참조였다. 검증을 통과한 두 번째 코드는 모델이 오류를 확인한 뒤 작성했다. 9건 전부 후보·승인·재가져오기 바이트의 SHA-256과 실행 코드의 SHA-256을 각각 대조했다. 검사는 실제 원본의 3개 표현을 포함하나, 개발에 사용한 문항의 반복이므로 독립 평가 자료와 혼합하지 않는다.

## 로컬 검토 환경

소스 기준점은 `b4f2bbd`다. 08:29 KST [수정판](http://127.0.0.1:8082/#studio)을 별도 작업공간으로 시작하고 상태 응답, 양 역할의 모델 이름, Hyper-V 브로커 ready, 예제 Revision 1의 표시 객체 9개와 빈 작업 이력을 확인했다. 실제 검토공간에는 시험 결과를 자동 저장하지 않았다. 8082의 첫 화면 SHA-256은 `a9b064a1ebc6d024fd647df04f01a65b64af5487cbb9847f8888a5f264b8d28a`다. 8081은 기존 상태로 실행 중이며 첫 화면 SHA-256은 기존 `c2795c4151fddbdab01bc98e4956a13efe1e1e5345af7329d32263fa78af6f42`와 같다. 두 서버는 모델과 VM을 공유한다. 시험용 IFC·화면·실행 로그는 로컬에만 보관한다.
