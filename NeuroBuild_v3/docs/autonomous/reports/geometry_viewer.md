# 보관 IFC 형상의 Three.js 표시 확인

2026-12-12 · [3-spatial 배치](../../../runtime/autonomous/69eb7681-dc95-400f-a184-f3dabed2b82c/batch.json) · `qwen3-coder:30b` · seed 101

**기존 뷰어에서 5개 전체 장면의 메시 27개를 모두 그렸다.** [Chrome 시험 기록](../../../runtime/autonomous/geometry-viewer-noaKTv/result.json)에 각 객체의 ID, 정점·삼각형 수, WebGL 버퍼 수와 렌더링 횟수, 화면과 원본 파일의 SHA-256을 남겼다. 전체 장면 5개와 원기둥 상세 화면을 모두 직접 확인했다.

| 실험과 화면 | 전체 메시 수 | 보관 당시의 독립 검사와 이번 화면에서 확인한 점 |
|---|---:|---|
| [A 바닥](../../../runtime/autonomous/geometry-viewer-noaKTv/A.png) | 2 | 5 × 4 × 0.2 m 바닥과 기존 지붕이 함께 나온다. 두 객체가 겹치는 부분이 있다. |
| [B 지붕 이동](../../../runtime/autonomous/geometry-viewer-noaKTv/B.png) | 1 | 기존 GlobalId의 지붕을 선택했다. 독립 검사에서 전체 정점의 이동량은 (+2, 0, 0) m였다. 한 장의 화면만으로 이동량을 판정할 수 없다. |
| [C 외벽 창문](../../../runtime/autonomous/geometry-viewer-noaKTv/C.png) | 10 | 외벽 네 면에 창이 하나씩 보이고 내부 칸막이에 창이 없다. 게스트 검사에서 개구부 형상과 창별 void·fill 관계를 확인했다. |
| [D 전체](../../../runtime/autonomous/geometry-viewer-noaKTv/D.png) · [원기둥 상세](../../../runtime/autonomous/geometry-viewer-noaKTv/D-detail.png) | 2 | 전체 화면에서 지붕이 원기둥을 가린다. 같은 장면에서 선택 객체만 표시하면 정점 126개, 삼각형 248개의 원기둥이 보인다. 검증된 외곽 치수는 0.799503 × 0.799751 × 0.45 m다. |
| [E 책상 두 줄](../../../runtime/autonomous/geometry-viewer-noaKTv/E.png) | 12 | 직육면체로 표현한 책상 6개가 3개씩 두 줄로 보인다. 게스트가 검사한 통로 폭은 1.2 m다. |

A와 D의 당시 검사 항목에는 기존 지붕과의 간섭 검사가 없었다. 두 결과는 **형상 표시를 확인한 사례**로 한정한다. 이번 기록으로 자유 배치의 적합성, 새 배치 검사 통과, 구조 안전 또는 법규 준수 여부를 판정하지 않았다. D 상세 화면을 만들 때 원기둥의 정점이나 위치를 바꾸지 않았다.

## 검증 경로

1. [시험 스크립트](../../../scripts/agent/verify_geometry_viewer.mjs)가 배치 ID와 seed를 고정하고 A~E의 작업별 성공 상태, 독립 검사, 기준 IFC와 후보 해시를 확인했다. 서로 다른 Runner 및 독립 검증 작업의 `candidate.ifc`와 `scene.json`이 각각 바이트 단위로 같았다. 보관 원본 36개의 실행 전후 SHA-256도 일치했다.
2. Chrome 159.0.8154.58에서 `127.0.0.1` 전용 임시 서버의 메모리 사본을 열었다. [Phase 1 ResultViewer](../../../frontend/src/SandboxDiagnostics.tsx)와 [Three.js Viewer](../../../frontend/src/Viewer.tsx)를 수정 없이 사용했다. 별도 D 상세 화면만 같은 Viewer에 해당 객체 한 개를 전달했다.
3. WebGL 2의 실제 화면 그리기 호출에서 위치와 인덱스 버퍼를 확인했다. 뷰어가 적용하는 중심 이동과 32비트 부동소수점 변환을 반영해 검증된 메시와 배열을 비교했다. 같은 형상이 반복될 때도 별도 버퍼 수가 객체 수에 맞는지 확인했다. 브라우저의 객체 목록과 대상 ID 선택 결과도 대조했다. 렌더러는 ANGLE SwiftShader이며 RTX 추론이나 GPU 성능 측정은 수행하지 않았다.
4. 전체 장면 5건에서 뷰어의 다운로드 링크로 받은 IFC와 장면 파일을 브라우저에서 각각 SHA-256으로 대조했다. 모든 화면에서 캐시를 무시한 새로고침 후 메시가 다시 그려졌다. 브라우저 예외와 외부 페이지 요청은 각각 0건이었다.
5. 이 시험에서는 모델 추론, VM 통신, 호스트 IFC 파싱, 운영 서버와 DB 접근을 수행하지 않았다. `latest.json`을 사용하지 않았다. 기존 시험 결과를 다시 표시하는 절차이므로 새 LLM 시도나 추가 독립 검증 성공으로 집계하지 않는다.

## 작업별 원본과 다운로드 SHA-256

각 실험 링크는 원래의 모델 작업 결과를 연다. Runner와 검증기 ID는 해당 게스트 작업 기록으로 연결된다. 각 IFC는 Runner 기록과 같은 폴더의 `candidate.ifc`다.

| 실험 | Runner | 독립 검증기 | IFC SHA-256 |
|---|---|---|---|
| [A](../../../runtime/autonomous/69eb7681-dc95-400f-a184-f3dabed2b82c/efe1d285-f4e0-4b39-8e19-3562851a9b0c/result.json) | [783cf9f2](../../../runtime/sandbox/runs/783cf9f2-61c9-4632-a467-e3d77151096c/result.json) | [f502ce86](../../../runtime/sandbox/runs/f502ce86-6753-4607-9ca0-9d14fb508bbe/result.json) | `d468c6765bc355c64869dea2780f047c766722d6171ea03a5c52903358b2a8dc` |
| [B](../../../runtime/autonomous/69eb7681-dc95-400f-a184-f3dabed2b82c/e62edf3d-6108-427a-bd88-1ce1a93bf514/result.json) | [e669ee51](../../../runtime/sandbox/runs/e669ee51-7fbe-4a5e-b747-9f5c1105433d/result.json) | [1170131a](../../../runtime/sandbox/runs/1170131a-9612-4caa-9f97-858576720107/result.json) | `a8ab5f4556744ff52e957d86a8633e9ff2e44da5e6363529450c95df2ca67bbe` |
| [C](../../../runtime/autonomous/69eb7681-dc95-400f-a184-f3dabed2b82c/b489e568-e1ea-4c5c-a745-0e5bae1f63e0/result.json) | [90a89c2a](../../../runtime/sandbox/runs/90a89c2a-3fa3-40ec-914d-1129e9f84f8e/result.json) | [192472df](../../../runtime/sandbox/runs/192472df-9f92-4fce-a188-8c1372e1d00f/result.json) | `e6058fbcd1a75bbe83478cf152eb1e9a674ae9f5edbd9315bf1815edeabe6314` |
| [D](../../../runtime/autonomous/69eb7681-dc95-400f-a184-f3dabed2b82c/56240054-ef8d-4b77-871e-81c6242ff8c7/result.json) | [ec8ff5a6](../../../runtime/sandbox/runs/ec8ff5a6-5af2-469c-af9c-a3fa8486783d/result.json) | [9879f9d6](../../../runtime/sandbox/runs/9879f9d6-3f6f-4eec-b355-279c4c28d766/result.json) | `54f1dc157a0bb4439e2968dd9794d773778d37c831d3002961a2536ed374e4bc` |
| [E](../../../runtime/autonomous/69eb7681-dc95-400f-a184-f3dabed2b82c/d36efdc1-b4d4-41e2-928a-314714464571/result.json) | [0b7eeaec](../../../runtime/sandbox/runs/0b7eeaec-54f9-4281-b41d-6e1e2b504f55/result.json) | [e8b37b42](../../../runtime/sandbox/runs/e8b37b42-2d8b-4c9a-a16f-e368db4ef2c3/result.json) | `b22561d50beb09fe661e5a353efc6109645efc75b47f81fe46df449d97781099` |

창 4개의 GlobalId는 `2$tof$2d933h6kxV7_kw2Q`, `1ATOHQAYr2_x913iC40C$e`, `2cFk$NaXT76w83XCONf3GH`, `3wfP_tiTb0evVvitS6b3PR`다. 원기둥은 `1SJzG1rKTAew0kNmTqgB3x`다. 각 장면의 전체 목록은 Chrome 시험 기록의 `reports[].objects`에서 볼 수 있다.

프로젝트 루트의 PowerShell에서 아래 명령으로 새 증거 폴더를 생성한다. 기존 로컬 배치 기록과 게스트 산출물, 프로젝트의 프런트엔드 의존성, Chrome이 있어야 한다.

```powershell
.\.tools\node-v22.21.1-win-x64\node.exe scripts/agent/verify_geometry_viewer.mjs
```

## 추가 확인 · 4-regression

[4-regression 배치](../../../runtime/autonomous/08a513ba-52ac-4501-833d-3d27c3ecdd9e/batch.json)의 seed 101에서 **A~E 모두 브라우저 검사를 통과했다.** [새 Chrome 시험 기록](../../../runtime/autonomous/geometry-viewer-t235SE/result.json)에는 전체 장면 5개와 D 상세 화면이 있다. 전체 장면에 있는 메시 27개의 위치·인덱스 버퍼와 화면 그리기를 확인했다. 각 IFC와 장면의 SHA-256은 Runner, 독립 검증기, 브라우저에서 일치했다. 화면 6개 모두 새로고침 후 다시 그려졌고 브라우저 예외와 외부 요청은 0건이었다. 보관 원본 36개는 그대로였다. 이 결과는 기존 모델 실행을 재생해 얻었으며 새로운 모델 호출이나 VM 실험으로 집계하지 않는다.

| 화면 | 모델 작업 | 후보 IFC | 독립 검증 | 다운로드 SHA-256 |
|---|---|---|---|---|
| [A 바닥](../../../runtime/autonomous/geometry-viewer-t235SE/A.png) | [37687e3f](../../../runtime/autonomous/08a513ba-52ac-4501-833d-3d27c3ecdd9e/37687e3f-aa42-4aa2-80e3-592306d603f5/result.json) | [c1dece7d](../../../runtime/sandbox/runs/c1dece7d-b834-4b59-b4f5-7054396a23a4/candidate.ifc) | [0827a183](../../../runtime/sandbox/runs/0827a183-985e-4a13-ad64-ff6f0943cd4a/result.json) | `0081b0a3b3ab7e7115b0ffdc9648a572ac5d6f1398d4b30c521ffb5b17430c0c` |
| [B 지붕](../../../runtime/autonomous/geometry-viewer-t235SE/B.png) | [c6c36797](../../../runtime/autonomous/08a513ba-52ac-4501-833d-3d27c3ecdd9e/c6c36797-1858-462e-a766-fa36aa255dd8/result.json) | [281577df](../../../runtime/sandbox/runs/281577df-df68-42dd-aded-4b2f41a37fca/candidate.ifc) | [37507b18](../../../runtime/sandbox/runs/37507b18-22c4-4f83-ab6c-2687d7f61d3d/result.json) | `a8ab5f4556744ff52e957d86a8633e9ff2e44da5e6363529450c95df2ca67bbe` |
| [C 창문](../../../runtime/autonomous/geometry-viewer-t235SE/C.png) | [e2404f65](../../../runtime/autonomous/08a513ba-52ac-4501-833d-3d27c3ecdd9e/e2404f65-202f-4197-9913-0d3ff4a9b096/result.json) | [cfa01d90](../../../runtime/sandbox/runs/cfa01d90-f501-4264-b291-16251f60ed2b/candidate.ifc) | [0473c1b2](../../../runtime/sandbox/runs/0473c1b2-84ba-4e6a-acee-2b898f77b8b1/result.json) | `8b12d122b5a2908c4ab4f3bafde70445dd8f7014eb4c0155a48ac658c6d0937a` |
| [D 전체](../../../runtime/autonomous/geometry-viewer-t235SE/D.png) · [상세](../../../runtime/autonomous/geometry-viewer-t235SE/D-detail.png) | [48898bca](../../../runtime/autonomous/08a513ba-52ac-4501-833d-3d27c3ecdd9e/48898bca-c3d2-41b1-9a1a-d78a159679c9/result.json) | [83d503f5](../../../runtime/sandbox/runs/83d503f5-1598-447b-8152-4d354beaff2e/candidate.ifc) | [1d2c2ad0](../../../runtime/sandbox/runs/1d2c2ad0-fa0a-40ae-b973-b6d21ab4a59d/result.json) | `8a015f95951652bd17d4a3300452aa43cacd3d2af7106725f3827aa3fc1db9f9` |
| [E 책상](../../../runtime/autonomous/geometry-viewer-t235SE/E.png) | [3b22a7a9](../../../runtime/autonomous/08a513ba-52ac-4501-833d-3d27c3ecdd9e/3b22a7a9-ba0f-4b23-b1cd-64dda94c5a15/result.json) | [792697cd](../../../runtime/sandbox/runs/792697cd-d2d7-4a33-82fa-de5112443a86/candidate.ifc) | [4614f557](../../../runtime/sandbox/runs/4614f557-7efa-43f9-9b3d-af690e4b1402/result.json) | `0774d8e4a0d8948bb5174e7d059b429ba414fc7c291018deb6f6e2d03145fe29` |

- A의 바닥과 지붕은 일부 겹친다. B의 지붕은 기존 GlobalId를 유지하며 게스트가 측정한 세계 좌표 이동량은 (+2, 0, 0) m다.
- C에서는 각 외벽에 하나씩 창문 4개가 보이고 내부 칸막이는 유지됐다. 선택한 창문 ID는 `1IEr0jOyP5Fvz92gYzSGOA`, `1EeCgA9JnC2B89z0kfXrAi`, `1WKnAhotj2GuG8Lj$dGngF`, `2u20eeNRfDmuR5o_NF8HTd`다.
- D의 원기둥 `2J4YUDNwT8QBXtkFj9KpPY`은 원래 지붕에 가려진다. 같은 장면에서 이 객체만 표시해 정점 126개와 삼각형 248개로 된 실제 메시를 확인했다. A와 D의 배치 간섭은 보관된 검사 기준에 포함되지 않았다.
- E에는 책상 6개가 세 개씩 두 줄로 배치됐다. 게스트가 측정한 통로 폭은 **4.9 m**로, 사전에 정한 최소 1.2 m 조건을 만족한다. 이전 배치의 1.2 m와 실제 배치 간격이 다르다.

아래 명령으로 이 배치를 확인한다. 옵션 없이 실행하면 [기존 3-spatial 재실행 기록](../../../runtime/autonomous/geometry-viewer-blTvHb/result.json)과 같은 대상을 연다. `--batch` 뒤의 UUID 누락, 알 수 없는 옵션, 경로 형식의 값, 불필요한 인자는 브라우저 실행 전에 각각 거절됐다.

```powershell
.\.tools\node-v22.21.1-win-x64\node.exe scripts/agent/verify_geometry_viewer.mjs --batch 08a513ba-52ac-4501-833d-3d27c3ecdd9e
```
