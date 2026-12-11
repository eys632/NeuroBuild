# 실제 설계 작업실의 자연어 요청 재평가

2026-12-12 KST · [최초 장애 기록](web_incident.md) · [동결한 요청과 수치 기준](../../../scripts/agent/web_protocol.json) · [Chrome 시험](../../../scripts/agent/verify_web_protocol.mjs) · [격리 서버](../../../scripts/agent/web_protocol_host.py)

## 범위와 판정

평가 대상은 실제 설계 작업실의 `IFC 에이전트`다. 3건의 원문을 각 1회 사용했다. 같은 문장을 기존 LLM 모드로 반복한 요청은 별도 과제로 세지 않았다. 추가 개발 과제 6건을 더해 총 9건이다. P4는 기존에 해석할 수 있던 요청을 대조용으로 넣었다. 새 과제 일반화 점수에는 이 개발 과제들을 더하지 않는다.

- **기준 파일**은 [사전 백업](../../../runtime/web-reassessment/baseline-31c10e3/manifest.json)의 `demo@1`이다. 원래 IFC의 SHA-256은 `209bd0c79ed2e4aec3fb740360a2efe48712e7d2400b4e52b40c9f18e3b6d227`다. SQLite 사본을 읽기 전용으로 열어 해당 Revision 행의 IFC 바이트, 표시 객체, 경고, 설명, 생성 시각만 새 DB로 복제한다. 브라우저에서 첫 다운로드의 해시도 대조한다.
- 두 역할이 동일 모델 `qwen3-coder:30b`를 순차 호출한다. 작업실 자체의 계획·코딩·검토·수정 절차를 사용한다. 시험 하네스는 원문과 선택 ID만 웹에 입력한다. 아래 수치 기준이나 기대 결과를 모델에 주입하지 않는다.
- **완전 통과**는 브라우저 요청, 실모델 양쪽 역할 호출과 코드 생성, 실제 VM 실행 후 독립 검사 통과, 후보 선택과 3D 그리기, 별도 장면 검사, 승인 후 Revision 2 저장, 새로고침 후 메시 일치, 새 다운로드와 후보 IFC의 동일 해시 및 Revision 1 보존을 모두 요구한다. 승인 전에 Head가 바뀌어도 실패한다. 확인 질문, 필수 조건 미검증, 코드·검사·검토·표시·저장 실패를 성공으로 세지 않는다.
- 각 요청은 새로운 임시 서버, Chrome 프로필, 작업실 DB로 시작한다. 실행 중이나 종료 후에도 실사용 DB와 기존 이벤트에 기록하지 않는다. 개발 시험의 자동 승인은 새로 만든 사본에만 적용한다. 승인 버튼은 실제 웹 독립 검사와 추가 화면 검사를 통과한 뒤에만 누른다. 통신은 `127.0.0.1`과 기존 Hyper-V 브로커로 한정한다.
- `trial.json`과 각 과제의 `result.json`, `job.json`, 화면 및 파일을 보존한다. 해당 시험 폴더의 `source/runtime/autonomous/<과제>/web-jobs/<작업 ID>/`에는 모델 응답, 생성 코드와 실행 기록이 들어 있다. VM의 실제 후보는 `runtime/sandbox/runs/<실행 ID>/candidate.ifc`에 남는다. 미검증 파일은 승인 대상에서 제외한다.

## 사전에 고정한 과제

요청 파일의 SHA-256은 `abd60bcd9f832ebc3fb445393cfc3ffb3ae20123dd87611a63fb04f158554da1`이다. 원문의 띄어쓰기와 문장 부호를 유지했다. R1~R3과 새 가구 요청에는 선택 객체가 없다. P3·P4는 작업 테이블 `1CshG1weXKKfhlnIg1027F`, P6는 실내 칸막이 `2aOt08bljK0gEvWQKvUK5m`을 화면에서 선택한다.

| ID | 사용자 요청 | 관찰·대조 기준 |
| --- | --- | --- |
| R1 | 지붕을 덮어줘. 옆 벽면에 딱 맞게 덮어줘. 벽면보다 튀어나오지 않게 말이야. | 건물 외곽과 같은 범위에서 벽 상단 덮기 |
| R2 | 지붕을 덮어줘. | 동일한 건물에서 기본 가정으로 덮기 |
| R3 | 건물에 지붕을 추가해줘. | 동일한 건물에서 기본 가정으로 덮기 |
| P1 | 실내 바닥 위에 밑변 1m, 높이 0.8m인 이등변삼각형을 바닥면으로 하고 수직 높이가 0.6m인 삼각기둥 모양 가구 하나를 놓아줘. | 위·아래 면의 꼭짓점 3개, 변 길이, 단면적 0.4 m², 높이 |
| P2 | 실내에 가로 1.2m, 세로 0.6m, 높이 0.75m인 책상 세 개를 X축 방향 한 줄로, 책상 사이 빈 간격이 0.5m씩 되게 놓아줘. | 가구 3개, 치수, 동일 Y, 마주 보는 면의 간격 |
| P3 | 선택한 작업 테이블을 지금 위치에서 서쪽으로 60cm 옮겨 줘. | 같은 ID의 단일 객체 이동 (−0.6, 0, 0) m |
| P4 | 선택한 가구를 X축 방향으로 0.5m 이동해줘. | 같은 ID의 단일 객체 이동 (+0.5, 0, 0) m |
| P5 | 실내 바닥에 폭 1.2m, 깊이 0.45m, 높이 1.8m인 수납장 한 개와 폭 0.45m, 깊이 0.45m, 높이 0.85m인 의자 한 개를 서로 겹치지 않게 놓아줘. | 서로 다른 치수의 가구 2개, 실내 배치와 외접 상자 비중첩 |
| P6 | 선택한 실내 칸막이를 동쪽으로 30cm 이동해줘. | 같은 ID의 단일 객체 이동 (+0.3, 0, 0) m |

장면 검사는 게스트가 만든 메시와 변경 목록에 범용 범위·치수·개수·배치·이동 검사를 적용한다. 거리 허용 오차는 0.01 m, 면적 허용 오차는 0.01 m²다. 새 가구는 실내 벽 안쪽, 바닥 상단에 있고 기존 객체나 서로의 외접 상자와 겹치지 않아야 한다. 이동 외 기존 객체는 ID, 위치, 외곽 크기를 유지해야 한다. IFC의 구조와 속성·관계 판정은 게스트 검증에 의존한다. 외접 상자와 표시용 형상만으로 세부 용도나 구조 안전, 법규 또는 시공성을 증명할 수 없다.

R1~R3의 비교 기준으로 단일 `IfcRoof`와 평평한 하부를 가정했다. 외곽은 X −6~6 m, Y −4~4 m이고 벽 상단 Z 2.8 m에서 하부 면적은 96 m²다. 단면 확인에는 게스트가 계산한 삼각형 면적의 합과 외곽을 사용한다. 이 값만으로 복잡한 다각형의 모든 빈틈을 판별할 수 없다. R2·R3에는 사용자가 지붕 종류나 처마 치수를 명시하지 않았다. 이 가정은 비교군의 측정 조건에만 적용하며 사용자의 최종 설계 결정으로 간주하지 않는다.

## 기준판 31c10e3 · 08:09:11~08:10:41 KST

**원문 0/3, 추가 과제 1/6, 전체 1/9**가 미리보기에서 승인·저장과 새로고침 후 해시 확인까지 이어졌다. 미검증 5건, 추가 질문 3건이다. 6건에서 코드가 실행됐고 모두 IFC 구조 검사를 통과했다. 사용자의 요구까지 검증한 작업은 P4 한 건이었다.

[전체 판정](../../../runtime/web-reassessment/protocol-4hqin1/trial.json) · [실제 시험 프로그램](../../../runtime/web-reassessment/protocol-4hqin1/harness/verify_web_protocol.mjs) · [기준 소스 해시](../../../runtime/web-reassessment/protocol-4hqin1/source-hashes.json) · [시험 직전 요청 파일](../../../runtime/web-reassessment/protocol-4hqin1/protocol.json)

| 결과와 작업 기록 | 화면 | 모델 호출 ms 합계 | 생성 코드 VM ms | 확인된 결과 |
|---|---|---:|---:|---|
| [R1](../../../runtime/web-reassessment/protocol-4hqin1/R1/job.json) | [미검증](../../../runtime/web-reassessment/protocol-4hqin1/R1/outcome.png) | 7,812 | 615 | [바닥과 같은 자리의 판](../../../runtime/sandbox/runs/cec8125c-0e04-4be9-b8ec-e4a8b1aa87e7/scene.json)이 Z −0.2~0 m에 생겼다. 원래 장애 때와 제출 코드 SHA-256이 같다. |
| [R2](../../../runtime/web-reassessment/protocol-4hqin1/R2/job.json) | [확인 질문](../../../runtime/web-reassessment/protocol-4hqin1/R2/outcome.png) | 672 | — | 기획 모델이 지붕 종류와 범위 등을 영어로 재질문했다. |
| [R3](../../../runtime/web-reassessment/protocol-4hqin1/R3/job.json) | [미검증](../../../runtime/web-reassessment/protocol-4hqin1/R3/outcome.png) | 2,875 | 624 | [추가된 판의 중심 XY](../../../runtime/sandbox/runs/35e23c8d-f74e-4ee9-b6c3-ef36a8a1eb41/scene.json)는 (4, 6) m, 하단은 Z 0.5 m다. 원래 장애와 수치가 다르며 잘못 배치됐다. |
| [P1](../../../runtime/web-reassessment/protocol-4hqin1/P1/job.json) | [미검증](../../../runtime/web-reassessment/protocol-4hqin1/P1/outcome.png) | 4,000 | 521 | [새 물체](../../../runtime/sandbox/runs/0d298cdb-815b-49ef-a439-fdf1fb438f45/scene.json)의 외곽 크기는 맞았으나 중심 XY (6, 4.4) m, 하단 Z 0.2 m로 실내 바닥에서 벗어났다. |
| [P2](../../../runtime/web-reassessment/protocol-4hqin1/P2/job.json) | [미검증](../../../runtime/web-reassessment/protocol-4hqin1/P2/outcome.png) | 3,406 | 496 | [책상 3개](../../../runtime/sandbox/runs/79be4d1f-e0b3-43f1-a459-1850644f975d/scene.json)는 한 줄로 배치됐으며 간격 0.5 m다. 마지막 책상의 외접 상자는 칸막이와 겹친다. |
| [P3](../../../runtime/web-reassessment/protocol-4hqin1/P3/job.json) | [확인 질문](../../../runtime/web-reassessment/protocol-4hqin1/P3/outcome.png) | 515 | — | 선택과 방향·거리를 제시했으나 방향에 대해 재질문했다. 영어 안내가 중간에 잘렸다. |
| [P4](../../../runtime/web-reassessment/protocol-4hqin1/P4/job.json) | [미리보기](../../../runtime/web-reassessment/protocol-4hqin1/P4/preview.png) · [다시 열기](../../../runtime/web-reassessment/protocol-4hqin1/P4/reopened.png) | 3,280 | 522 | [독립 검사](../../../runtime/sandbox/runs/baf89f15-580a-42e6-98cc-5ac4a0e59514/result.json) 10개 항목 통과. X −2.4 → −1.9 m. |
| [P5](../../../runtime/web-reassessment/protocol-4hqin1/P5/job.json) | [미검증](../../../runtime/web-reassessment/protocol-4hqin1/P5/outcome.png) | 3,374 | 522 | [두 물체](../../../runtime/sandbox/runs/cf78de42-afad-426b-b317-b99e3a14a0ea/scene.json)의 크기·위치는 요청과 부합해 보인다. 작업실이 해당 요구를 검사하지 못해 게시되지 않았다. |
| [P6](../../../runtime/web-reassessment/protocol-4hqin1/P6/job.json) | [확인 질문](../../../runtime/web-reassessment/protocol-4hqin1/P6/outcome.png) | 609 | — | 선택한 벽과 방향·거리를 지정했는데도 기획에서 목적지를 재질문했다. |

모델 digest는 `06c1097efce0431c2045fe7b2e5108366e43bee1b4603a7aded8f21689e90bca`다. 22회 모델 호출 합계 26.543초, 호출 기록상 최대 VRAM 20,091,177,532바이트를 관측했다. VM 열은 제출 프로그램 실행시간이며 별도 독립 검사와 도구 호출은 제외했다. 9개 프로젝트의 첫 IFC 해시, 시험 전후 SQLite 원본 사본의 파일 해시가 그대로였다. 브라우저 예외와 외부 페이지 요청은 모두 0건이었다. 8개 실패 프로젝트에서는 Head가 1에 머물렀다.

[P4 후보](../../../runtime/web-reassessment/protocol-4hqin1/P4/preview.ifc)와 [승인 후 다운로드](../../../runtime/web-reassessment/protocol-4hqin1/P4/committed.ifc)의 SHA-256은 `eec58aa1e04aa0a21695b5fc02a9d2e76b8c8ce7262b6704c1d91c29b55d5abe`다. 기준판 시험은 Revision 2의 재조회와 다운로드까지 완료했다. 재가져오기는 이 시험 이후에 추가한 항목으로, 기준판에서 실행한 것으로 집계하지 않는다.

## 재현 방법

기준판은 보존한 `baseline-31c10e3/source.zip`과 `server-31c10e3/frontend/dist`를 사용한다. 수정판은 실행 시작 시점의 소스와 별도 빌드 `runtime/web-reassessment/frontend-dist`를 새 시험 폴더 아래로 복사한다. 두 모드 모두 실제 모델과 승인된 게스트가 준비돼 있어야 한다. 기존 운영 서버와 GPU·게스트 시험이 새 요청을 처리하지 않을 때 프로젝트 루트에서 실행한다.

```powershell
.\.tools\node-v22.21.1-win-x64\node.exe scripts/agent/verify_web_protocol.mjs --baseline
.\.tools\node-v22.21.1-win-x64\node.exe scripts/agent/verify_web_protocol.mjs --current
```

필요한 과제만 선택하려면 모드 뒤에 `R1 P1 P4`처럼 ID를 공백으로 구분한다. 같은 실행에서 중복 ID를 거절한다. 일부만 실행한 기록은 전체 결과와 별도로 해석한다. 실패가 있으면 과제를 모두 처리한 뒤 종료 코드 1을 반환한다. 각 실행은 `runtime/web-reassessment/protocol-<임의 접미사>` 아래에 보존된다. 수정판에서는 설계 조건이 있는 경우 승인 전 해시와 표시 내용을 대조한다. 승인 후 내려받은 IFC를 작업실의 파일 입력으로 새 Revision 3에 다시 가져와 표시 메시와 파일 해시, Revision 2의 보존까지 확인한다.
