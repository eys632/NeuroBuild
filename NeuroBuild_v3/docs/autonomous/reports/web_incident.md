# 실제 작업실 지붕 요청 실패 분석 · 2026-12-12 08:04 KST

**실제 요청 4건, 사용자에게 게시된 후보 0건.** 세 번은 IFC 에이전트, 한 번은 기존 고정 업무 방식으로 처리됐다. 두 번은 잘못 배치된 물체를 만들고도 구조 검사는 통과했다. 새 요구사항을 독립 검사로 변환하지 못하면서 수정·검토·게시도 중단됐다. 나머지 두 번은 코드 제출 전에 중지했다. 기존 15/15와 18/20은 미리 정한 검사기를 사용하는 합성 실험이다. 웹 사용성 통과 판단을 철회한다.

## 증거 확보

작업실 SQLite를 읽기 전용으로 열어 jobs, project_revisions, ifc_jobs, agent_events와 ifc_candidates를 대조했다. 작업 수는 고정 DEMO 1건 포함 5개다. 실제 기준은 모두 demo Revision 1이다. SHA-256 `209bd0c79ed2e4aec3fb740360a2efe48712e7d2400b4e52b40c9f18e3b6d227`인 IFC 8,655바이트, 표시 객체 9개. 건물은 12×8m, 바닥 Z=-0.2~0m, 벽 상단 Z=2.8m다. 07:35의 8×6m DEMO는 저장되지 않았다. 아래 시각은 KST다.

| 요청 시각과 ID | 원문 | 실제 흐름 및 웹 최종 상태 |
| --- | --- | --- |
| 07:32:28 `573a4407e265404d9d5ae9d960a7bca2` | 지붕을 덮어줘. 옆 벽면에 딱 맞게 덮어줘. 벽면보다 튀어나오지 않게 말이야. | design → 조회 → 1차 VM 612ms → 구조 통과 → unverified → failed / Unverified requirements |
| 07:33:36 `7852c6bdf7ce4ee5ba0f1a548bf2b808` | 지붕을 덮어줘. | 요약 직후 clarify. 유형·면적·치수·재질 등을 영어로 재질문하고 needs_info를 웹 failed로 저장 |
| 07:35:35 `eabe56a7c2ab4c08b4c6567e19b76ed4` | 지붕을 덮어줘. | 기존 Ollama 경로에서 objective=unsupported, 지원 범위 안내 후 failed. 설계 모델과 VM 호출 없음 |
| 07:36:06 `e79e5c5b9b294428914093b73ba90e80` | 건물에 지붕을 추가해줘. | design → 조회 → 1차 VM 609ms → 구조 통과 → unverified → failed / Unverified requirements |

[소스와 비공개 로컬 백업 명세](../../../runtime/web-reassessment/baseline-31c10e3/manifest.json). 원본 소스 `31c10e35158032309b9ebdb63d8503bc592589ec`, SQLite backup API로 생성한 작업실·이벤트 DB 복구 사본의 integrity_check 정상, 외래 키 오류 없음. 원문·모델 입력·응답·프로그램·게스트 파일은 이 폴더에만 별도 보존했다. 원본 웹 HTTP 패킷과 사용자가 본 화면의 캡처는 없어 DB의 최종 status/error·이벤트를 근거로 한다.

## 생성 코드와 실제 위치

- [첫 모델 응답](../../../runtime/web-reassessment/baseline-31c10e3/573a4407e265404d9d5ae9d960a7bca2/result.json)과 [제출 코드](../../../runtime/web-reassessment/baseline-31c10e3/573a4407e265404d9d5ae9d960a7bca2/code-1.py). 같은 qwen3-coder:30b가 두 역할을 맡았다. 기획 소견에는 불명확한 조건을 적고도 design을 반환했다. 층·객체·선택 벽과 add_slab_representation 예제 및 라이브러리를 조회했다. 다섯 벽을 가져와 사용하지 않고 바닥 상단을 기준으로 삼았다. prism의 배치 행렬을 버리고 바닥 행렬을 사용했다. [독립 생성 장면](../../../runtime/web-reassessment/baseline-31c10e3/c324ee5f-fe8d-4f91-bfa4-5ab2a1c84748/scene.json)에서 기존 바닥과 같은 중심 XY=(0,0), Z=-0.2~0인 판이 두 개다. 결과 SHA-256 `02a8272a5a373c2a2485d69ba1dc7858765351cbab001e7620b7681fb656dd04`.
- [마지막 응답](../../../runtime/web-reassessment/baseline-31c10e3/e79e5c5b9b294428914093b73ba90e80/result.json)과 [제출 코드](../../../runtime/web-reassessment/baseline-31c10e3/e79e5c5b9b294428914093b73ba90e80/code-1.py). 바닥과 root.create_entity 예제·API를 조회했다. 로컬 범위를 월드 좌표로 취급하고 모서리 원점인 상자에 중심값을 적용했다. [실측 장면](../../../runtime/web-reassessment/baseline-31c10e3/9cb5e524-c0c7-46a2-8287-bd34b24f40a9/scene.json)의 새 판 중심 XY=(12,8), Z=0.3~0.5m다. 결과 SHA-256 `12518960836a79ceb3c8fb295fa30b9e4d8d81aa11e86a0b1c184a37fcb9fd3f`.
- 두 코드 모두 IfcSlab에 이름과 사용자 속성을 썼다. 지붕 분류와 실제 덮임을 보증하지 않는다. 결과 SHA-256을 보존 IFC와 대조했다. 게스트 Python 오류·자원 초과·브로커 장애 증거는 없다. 재파싱·구조·테셀레이션은 성공했고 요청한 공간 관계를 확인하는 검사는 시작되지 않았다. 검토 모델의 반려도 없었다.

## 실행 구조의 단절

기존 [CLI](../../../scripts/agent/autonomous.py)는 원본에 동결 rubric이나 실험별 validate_case를 연결한다. 반면 [웹 경로](../../../backend/autonomous_agent.py)의 run_web_job은 원문과 선택 정보만 가진다. Job.plan은 focus와 공개 소견을 만들고 수치·관계·기준면을 확정하지 않는다. [semantic_checks.validate](../../../backend/semantic_checks.py)는 rubric이 없으면 제한된 전체 문장 패턴만 해석한다. 실패하면 checker_job_id 없이 unverified를 반환한다. [placement_guard](../../../backend/placement_guard.py)는 이 경우 즉시 반환한다. Job.execute가 예외로 끝나 시도에는 pending이 남고, collaborate의 검토와 교정에 도달하지 않는다. [웹 게시](../../../backend/autonomous_web.py)는 최종 실패로 종료한다. 확인 질문도 영어 예외로 보였다. 이 기록은 승인 조건을 없애면 두 개의 잘못된 판이 저장될 수 있음을 보여 준다.
