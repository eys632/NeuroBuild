# Phase 2C · 기본 연산과 게스트 조회 · pass

공통 연산으로 첫 제출이 8/15에서 12/15가 됐다. 좌표계 설명 보강 후 별도 창문 시험 2/3, 변형 3/3. [실제 연산](../../../backend/agent_probes/bimkit.py) · [후속 평가](phase6.md)

**실제 VM에서 라이브러리 양성 대조 2건 통과.** 모델 최초 제출 성능은 별도 시험한다. IFC4의 단위와 배치 변환, import 실수를 줄이기 위해 [기하 연산 라이브러리](../../../backend/agent_probes/bimkit.py)에 월드 행렬·범위·프로파일·돌출·메시·제품 표현·관계 연산을 추가했다. [조회 코드](../../../backend/bim_knowledge.py)가 같은 VM에서 실제 함수 시그니처, 스키마 속성, 로컬 치수와 배치 행렬을 검사한다.

개발자가 작성한 양성 대조가 처음에는 층 포함 관계를 지원하지 않는 IfcProxy에서 실패했다. 작업 ID는 `47d957eb-889a-4e09-9887-aedc89660fa0`, `ccdc03ae-5a37-451e-b690-a1bca67d95a7`이다. 제품 연산의 대상은 물리적 IfcElement로 명시하고 삼각 메시 시험은 IfcBuildingElementProxy를 사용했다. 기존 합성 지붕과 합성 시험실 각각에서 원형과 다각형의 치수, 메시 배치, 스키마, 독립 재파싱을 확인했다. 미존재 엔티티에 대한 응답은 null이다. [시험 기록](../../../runtime/autonomous/library-01362bb80d1e4a11a5c2c6953e85a566.json)

`.venv\Scripts\python.exe -B scripts/agent/check_library.py` 실행 시 A와 C 입력 모두 succeeded와 passed가 필요하다. [개발용 변형 3개와 동결 기준](phase6.md)


## 4B 분리 비교

시드 101, A~E 각 1회, 16,384 컨텍스트, temperature 0.2, top_p 0.9, 구조화 JSON 제출 한도 4,096토큰과 동일한 독립 검사기를 사용했다. [라이브러리 제공 전](../../../runtime/autonomous/9e2edf7e-2d73-4029-aec9-fc955c47ef95/batch.json) 5회 모두 제출, 5회 Python 실패였다. [제공 후](../../../runtime/autonomous/9da013e0-7751-449a-887b-aa1bbab292b4/batch.json) 5회 모두 제출, B 1회 요구사항 통과, 3회 Python 오류, A 1회 IFC 구조 오류였다. A는 이미 입체인 상자를 단면으로 다시 돌출했다. 정상 종료 후 별도 검증기가 잘못된 SweptArea를 검출했다. 회복 여부를 Phase 3에서 독립 평가한다.

실행 명령은 각각 `.venv\Scripts\python.exe -B scripts/agent/autonomous.py --model qwen3:4b --structured --seeds 101` 및 같은 명령에 `--library`를 추가한다. 연결한 작업은 code-N.py가 모델이 직접 작성한 코드이고 executed-N.py는 그 앞에 공통 라이브러리를 붙인 게스트 실행 원문이다. 둘의 SHA-256을 별도로 저장한다.


개발 변형 V01~V03, 동일 4B 시드 101 JSON에서 [미제공](../../../runtime/autonomous/309adde8-f438-4582-8478-28fcdc83fa89/batch.json) 첫 제출 0/3 모두 Python 오류, [제공](../../../runtime/autonomous/5fdfb4d6-3548-4129-b177-ffd87bd1be34/batch.json) 첫 제출·최종 1/3이다. V01만 통과, V02는 동일 진단 반복, V03은 요구사항 실패다. 모듈 버전과 개별 호출 기록은 각각의 batch.json, source, 작업 UUID/result.json에 있다. 두 조건의 수정 예산이 달라 최초 제출만 직접 비교한다.

## 30B·15회 · 12/15

[공통 연산 30B](../../../runtime/autonomous/metrics/f68f8487-fd95-48b7-b252-265df84326ae.md)의 첫 제출은 A·B·D·E 각 3/3, C 0/3이었다. 동일 입력·시드·온도·컨텍스트에서 기초 예제만 제시했을 때의 8/15와 비교하면 분류와 메시에서 실패했던 D와 E가 개선됐다. 라이브러리와 그 문서, 게스트 배치·속성 조회까지 함께 바뀐 효과다. 30B는 첫 제출과 수정 포함 모두 12/15다. 기존 기준을 변경하지 않았다.

`.venv\Scripts\python.exe -B scripts/agent/autonomous.py --model qwen3-coder:30b --label 3-kit-30b --library --attempts 3`로 실행했다. 현재 버전과 동결 당시 설명 문구 차이는 source/backend/bim_knowledge.py를 참조한다. 실제 호출 프롬프트는 각 작업 call-N.json에서 확인할 수 있다.

## 보강한 좌표 설명의 별도 시험 · 05:35 KST

[변형 과제 30B](../../../runtime/autonomous/metrics/d719d212-b200-4747-b584-bc34b51e31d0.md)는 시드 101, 3개 모두 첫 제출 통과, 합계 24.266초. [창문만 3회](../../../runtime/autonomous/metrics/fd70e7d8-34c9-4a85-b6b4-8be66f510ef8.md)에서는 101이 두 번 수정한 뒤에도 형상에서 실패했고 202와 303은 첫 제출에 성공했다. 외벽 4개 모두 1.2×1m 개구부, 하단 0.9m, 제거 체적 0.24㎥, 관통 및 주변 벽 잔존, 내벽 보존과 일대일 관계를 확인했다. 이전 15회에 이 결과만 골라 합산하지 않는다. 좌표 설명 변경의 영향은 새 배치로 분리한다.

- [시드 202 모델 프로그램](../../../runtime/autonomous/fd70e7d8-34c9-4a85-b6b4-8be66f510ef8/c3e0e74a-d9c8-4dcc-a710-86b51b916f42/code-1.py) · [측정](../../../runtime/autonomous/fd70e7d8-34c9-4a85-b6b4-8be66f510ef8/c3e0e74a-d9c8-4dcc-a710-86b51b916f42/result.json) · [IFC](../../../runtime/sandbox/runs/17bededd-2f51-4d51-9208-85b8ccf0b822/candidate.ifc)
- [시드 303 판정](../../../runtime/autonomous/fd70e7d8-34c9-4a85-b6b4-8be66f510ef8/388ab488-5c0a-4cba-b531-6c018b0123a0/result.json) · [IFC](../../../runtime/sandbox/runs/1d1ea958-5f4d-4a80-a878-e4d1cc3e4c57/candidate.ifc)

명령은 위 30B 연산 배치에 각각 `--suite development --seeds 101`, `--cases C`만 추가했다. 전용 건축 명령 없이 기준 다섯 종류에 실제 통과가 생겼다.

## 추가 공간 정보 · 05:39 KST

자유 위치의 바닥을 기존 지붕과 같은 원점에 두면 요구 치수만 충족한 채 겹칠 수 있었다. 첫 번째로 빈 공간을 고르도록 안내했다. 설계가 입체 표현 없는 IfcBuildingStorey의 형상 범위를 조회해 실패한 뒤 3회째에 치수는 맞았지만 원점 배치가 유지됐다. [이전 웹 근거](../../../runtime/autonomous/web-Vv36OQ/result.json). 미리보기에는 겹침 주의를 추가했다. 기존 동결 시험의 수락 조건을 바꾸지 않았다.

두 번째로 VM의 조회 단계가 물리적 요소별 로컬 상자 여덟 꼭짓점을 월드 좌표로 변환하고 전체 최솟값·최댓값을 계산한다. 최대 첫 12개이며 대상 수가 더 많으면 partial=true다. 표현 없는 요소는 제외한다. 단위는 m다. 치수나 위치를 정해 주지 않고 겹침을 피할 수 있는 판단 근거를 제공한다. 이 상자는 보수적이며 오목한 형상의 정확한 충돌 판정이나 건물 내부 배치를 보증하지 않는다. 층과 바닥판 용어 차이도 명시했다. [변경 후 게스트 양성 대조 2건](../../../runtime/autonomous/library-63b82a2f07d04591b31f5d712b1efae9.json) 통과.
