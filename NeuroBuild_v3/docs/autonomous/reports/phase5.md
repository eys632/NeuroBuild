# Phase 5 · 설계 작업실과 IFC 기준 Revision

## 2026년 12월 12일 05시 44분 KST · 웹 통합 통과

**실제 브라우저에서 자연어로 선택한 지붕을 2m 이동하고 별도 프로젝트 사본에 5×4×0.2m 바닥을 생성했다.** 두 시험 모두 설계 `qwen3-coder:30b`와 검토 `qwen3:4b`를 사용했다. 각 후보의 미리보기, 승인한 Revision, 새로고침 후 다운로드와 재가져오기 해시가 같았다. 최종 버전의 두 요청 중 한 건은 첫 제출에서 통과했고 한 건은 모델이 코드를 수정해 통과했다. 기존 합성 지붕과 겹친 첫 바닥 후보는 독립 검사에서 거절됐다. 수정한 바닥은 지붕의 X축 경계에서 1m 떨어진 위치에 생성됐다.

[선택한 지붕](../../../runtime/autonomous/web-EW4Cn2/preview.png) · [수정된 바닥](../../../runtime/autonomous/web-ObL3WG/preview.png) · [역할별 호출](../../../runtime/autonomous/web-ObL3WG/roles.png) · [코드와 검증](../../../runtime/autonomous/web-ObL3WG/collaboration.png) · [기술 기준](../../NeuroBuild_v3_Autonomous_Master.md) · [서버·DB 및 복구 절차](web_backend.md)

| 최종 브라우저 요청 | 최초 → 최종 | 설계·검토 호출 | 전체 작업시간 | 독립 검사 | 브라우저 검사 |
| --- | --- | --- | --- | --- | --- |
| [바닥 생성](../../../runtime/autonomous/web-ObL3WG/result.json) | 기존 지붕과 중첩 → 수정 후 통과 | 3회·3회 | 28.000초 | 10/10 | 16/16 |
| [지붕 이동](../../../runtime/autonomous/web-EW4Cn2/result.json) | 첫 제출 통과 | 2회·2회 | 15.782초 | 10/10 | 17/17 |

최종 두 요청 모두 작업실의 에이전트 제출에서 시작했고 별도 검증 결과, 3D 객체 선택, 승인 및 새로고침을 거쳤다. 시험 결과는 후속 통합 검증의 근거로 사용한다. 이 두 과제의 웹 흐름 통과와 새로운 문제의 [일반화 성능](phase6.md)은 각각 집계한다.

기존 작업실은 JSON 명령으로 미리보기를 만든 뒤 승인 시 BIM을 다시 계산했다. 새 코드는 IFC에서 직접 만든 임의 형상까지 반영해야 하므로 검증된 파일과 표시용 메시를 한 후보로 묶었다. 브라우저는 사용자가 고른 후보의 ID, 프로젝트, 기준 Revision과 해시를 제시하고 응답의 해시까지 대조한다. 사용자가 거절하거나 기준이 바뀌면 후보를 저장하지 않는다. 기존 배치와 고정 DEMO는 계속 별도로 사용할 수 있다.

운영 프로젝트에 자동 반영하지 않는다. 시험 자동화가 누르는 승인·거절·복원 버튼은 임시 DB의 합성 프로젝트에 한정한다. 운영 DB 적용 및 실제 운영 Revision 승인은 별도 작업이다.

| 화면 | 변경한 동작 |
| --- | --- |
| [설계 작업실](../../../frontend/src/Studio.tsx) | 요청과 선택 객체를 보낸다. 직접 편집에서는 현재 지원하는 가구만 이동할 수 있다. IFC가 기준인 작업은 편집과 에이전트 요청 모두 승인 대기 후보를 만든다. 변경한 개수와 크기·이동량, 검사 항목, 검증기 버전, 해시, 기한과 한계를 확인하고 승인·거절하거나 닫는다. |
| [프로젝트 관리](../../../frontend/src/Projects.tsx) | 과거 IFC의 도면과 해시를 읽기 전용으로 조회한다. 복원을 누르면 선택 파일이 **새** Revision에 저장된다. 작업실과 프로젝트 이력 양쪽에서 IFC를 가져오거나 내려받을 수 있다. |
| [AI 협업 관제실](../../../frontend/src/Admin.tsx) | 작업 소유자가 역할별 모델과 호출 수, 버전별 Python 코드, 조회 결과, 오류, 검토와 검증 이벤트를 확인한다. 직접 편집과 고정 DEMO를 구분한다. |
| 서버 및 모델 관제실 | 대기열, 모델·자원 지표와 기존 VM 진단을 연결하며 측정값이 없으면 미확인으로 표시한다. |
| 서비스 운영 관리 | 현재 세션, 작업 상태와 기록, 요청 일시 중지·재개, 소유 작업 취소 기능을 제공한다. |

[App](../../../frontend/src/App.tsx)과 [통신 계약](../../../frontend/src/api.ts)은 서버의 기능 활성화와 권한을 확인한다. [서버](../../../backend/autonomous_web.py)는 검증 성공과 원본·후보·메시 연결을 확인한 후에만 승인한다. [독립 판정](../../../backend/semantic_checks.py)은 수치·관계를 직접 검사하는 범위에 한정한다. 구조 안전·법규·시공성과 임의 요청 전반의 적합성은 보장하지 않는다.

## 브라우저 실험

### 직접 편집과 기존 화면

Chrome의 새 프로필, 로컬 서버의 새 DB, 소프트웨어 WebGL과 실제 Hyper-V VM을 사용했다. 직접 편집에는 모델 호출이 없다. 서로 다른 실행의 합성 입력은 각 기록의 `original`과 `base`로 구분한다.

| 실행 | 결과 |
| --- | --- |
| [첫 실행](../../../runtime/autonomous/web-FVSj8G/result.json) · [오류 화면](../../../runtime/autonomous/web-FVSj8G/failure.png) | 2D 키보드 편집 후 IFC를 다시 가져올 때 HTTP 503이 발생해 중단했다. 같은 파일을 VM에서 별도로 검사했을 때 9개 객체가 열렸다. 최초 실패 원인은 확정하지 못했다. |
| [두 번째](../../../runtime/autonomous/web-v6nIUU/result.json) | 직접 편집부터 복원·관제까지 16개 검사 통과. 이전 실패 기록은 보존했다. |
| [세 번째](../../../runtime/autonomous/web-XBuxqT/result.json) · [후보 화면](../../../runtime/autonomous/web-XBuxqT/preview.png) · [저장 화면](../../../runtime/autonomous/web-XBuxqT/committed.png) | 변경 요약 표시를 추가한 뒤 16개 검사 통과. 후보 화면에서 WebGL 삼각형 그리기 12회, 외부 페이지 요청 0건. 테스트 전후 운영 SQLite 본체 파일의 SHA-256이 같았다. |
| [네 번째](../../../runtime/autonomous/web-LUzPhS/result.json) · [충돌 화면](../../../runtime/autonomous/web-LUzPhS/stale.png) | 21개 검사 통과. 기존 LLM·DEMO·IFC 에이전트 전환 중 같은 가구 ID 유지, DEMO의 모델 호출 0회 및 미리보기 취소, 가져올 때 이전 선택 해제, 다른 작성자가 Revision 7 저장 후 두 승인 버튼 비활성, 오래된 요청에 HTTP 409, 최신 상태 열기까지 확인했다. |
| [다섯 번째](../../../runtime/autonomous/web-15djuJ/result.json) · [작업 취소](../../../runtime/autonomous/web-15djuJ/cancelled.png) | 22개 검사 통과. 서비스 운영 관리에서 직접 편집 작업을 취소했다. 다시 조회했을 때 취소 상태 유지, 승인 후보 0개, 기준 Revision 보존을 확인했다. |
| [여섯 번째](../../../runtime/autonomous/web-X7HBrL/result.json) · [과거 IFC 조회](../../../runtime/autonomous/web-X7HBrL/history.png) · [관제 화면](../../../runtime/autonomous/web-X7HBrL/monitoring.png) | 24개 검사 통과. 3D 캔버스 중앙을 클릭해 실제 객체 ID `0aLduxOzrGnwaOrinMPsWw`를 선택했다. 변경 후보를 승인하고 새로고침한 뒤 프로젝트 관리에서 동일 파일을 새 Revision으로 가져와 전체 객체와 메시 배열을 다시 대조했다. |
| [일곱 번째](../../../runtime/autonomous/web-Cgzd7c/result.json) · [버전](../../../runtime/autonomous/web-Cgzd7c/source-hashes.json) · [변경 화면](../../../runtime/autonomous/web-Cgzd7c/preview.png) | 직접 편집 25개 검사 통과. 펼쳐진 독립 검사 영역에서도 모든 항목의 실제 통과 여부를 확인했다. 승인·다운로드·재가져오기 모두 `340daa102568aa2e7a41065ab557d5b16856aa99e6cccedcd920b8b43a271a8a`였다. |
| [여덟 번째](../../../runtime/autonomous/web-cESvCT/result.json) · [경고](../../../runtime/autonomous/web-cESvCT/overlap.png) · [정상 후보](../../../runtime/autonomous/web-cESvCT/preview.png) | 27개 검사 통과. 작업 테이블을 수납 벤치 위로 이동한 후보에 중첩 1쌍이 표시돼 거절했다. 바닥과 면만 접촉하는 0.5m 이동은 중첩 경고가 없었다. |
| [별도 진단 화면 회귀](../../../runtime/sandbox/viewer-checks/run-kAPJTo/result.json) | Phase 2의 실제 4B 바닥 후보를 열고 선택·새로고침했다. 메시 업로드 1회, 그리기 6회. 신규 모델 시험에서 제외한다. |
| [기존 서버 회귀](../../../runtime/autonomous/web-HQlLPF/result.json) · [저장 화면](../../../runtime/autonomous/web-HQlLPF/committed.png) | IFC 에이전트가 꺼진 기존 모드에서 9개 검사 통과. 잘못된 IFC를 저장하지 않았고, 정상 파일은 가구 Y 방향 0.35m 이동과 재가져오기까지 같은 ID를 유지했다. |
| [기존 서버 재검사](../../../runtime/autonomous/web-2nkxno/result.json) · [버전](../../../runtime/autonomous/web-2nkxno/source-hashes.json) | 화면 조정 후 같은 9개 검사 통과. 전후 운영 SQLite 본체 해시가 같고 외부 페이지 요청이 없었다. |

전용 작업실의 직접 편집 8회 중 7회, 기존 서버 회귀 2회 중 2회가 전 과정을 통과했다. 세 번째 시험에서 키보드로 기존 가구를 X 방향으로 0.1m 옮긴 뒤 IFC로 내보내고 다시 가져왔다. 이 IFC에서 `1CshG1weXKKfhlnIg1027F`의 0.3m 이동 후보는 거절했다. 이어서 X 좌표를 −2.3m에서 −1.8m로 지정한 후보의 실제 메시·위치를 확인해 승인했다.

- Revision 3과 이를 복원한 Revision 6은 `c30bd77413897a6a96ef4d17ca0dc628e336da7b6ba5c9d362bf779571a2dc3e`였다.
- [미리보기](../../../runtime/autonomous/web-XBuxqT/preview.ifc)와 [승인 후 다운로드](../../../runtime/autonomous/web-XBuxqT/committed.ifc), Revision 4와 다시 가져온 Revision 5의 SHA-256은 모두 `8015450f1cb063d9b8223000304a55428885b918fa28daf620ca0be4cf3333d3`였다. 재가져온 모든 표시 객체와 메시 배열도 일치했다.
- [서버·DB 통합 시험](../../../runtime/autonomous/web-verification-e4690b731279/result.json)에는 복제 DB 처리, 별도 브라우저 소유권, 변조·중복·동시 승인·취소 등 승인 경계 검사 기록이 있다.
- 기존 서버 시험에서도 [오류 파일 차단](../../../runtime/sandbox/runs/1863ea9e-8427-42af-975c-3ca395433cff/result.json), [정상 입력](../../../runtime/sandbox/runs/1ec2923a-35a9-4427-a9cf-cbbc751dd914/result.json), [이동](../../../runtime/sandbox/runs/b998a723-f464-4c4c-b6dd-c0e2fa470af5/result.json), [독립 검사](../../../runtime/sandbox/runs/4354519f-a0ef-42fb-9781-25e4a2fadf64/result.json), [재가져오기](../../../runtime/sandbox/runs/8a418670-b9ce-4efc-b044-be390bc1b971/result.json)가 VM에서 실행됐다. 최초와 재가져온 원본의 해시는 `1854dacfdeca4b0151b8c6e6d577e881527eb90d9b522651b4c4101cd0c52cd4`, 편집 뒤 Revision 3과 4는 `4f132ea8a39e0de2eb0fd8b5fe086ad5283ab1d4d9253a22e3efac81f83386ff`였다.

### 4B 한 모델의 설계·검토 역할

브라우저에서 [Phase 1 합성 지붕 IFC](../../../runtime/sandbox/runs/b23670e2-6af4-4618-8d83-857a19610374/candidate.ifc) `f0dc1b93ccd95c3ed019b56987d2c7c9e34cf94fd12fbed54c7044ae5c6dd96c`를 Revision 2로 가져왔다. 객체 목록에서 `1cy2N7ou9Bvfbw5OKB2BtZ`를 선택한 후 “선택한 지붕을 X축 방향으로 2m 이동해줘.”를 전송했다. [브라우저 검사 코드](../../../scripts/agent/verify_studio.mjs)는 화면에서 새 후보의 해시와 이동한 객체를 확인하고 승인 버튼을 누른다. 실패한 요청을 DEMO나 개발자 코드로 대체하지 않는다.

공통 설정은 Ollama 0.40.21, `qwen3:4b` Q4_K_M, digest `359d7dd4bcdab3d86b87d73ac27966f4dbb9f5efdfcc75d34a8764a09474fae7`, 컨텍스트 16,384, 시드 101, 온도 0.2, top_p 0.9다. 요청당 420초, 모델 12회, 출력 18,000토큰, 입출력 80,000토큰, 조회 32회, 제출 3회로 제한했다. 공통 기하 라이브러리의 해시는 `345e11ddaa7358abc6416b3df1f842e80154667936ef3abaa4b78cd989cb2eed`다. 각 작업 폴더에 `call-N.json`으로 실제 프롬프트를 남겼다.

| 단계 | 설계·검토 호출 | 작업 시간 | 결과 |
| --- | --- | --- | --- |
| [첫 시험](../../../runtime/autonomous/web-ZoQKf5/result.json) · [실제 응답](../../../runtime/autonomous/web-jobs/588b1c3b540e46f2897b675a1bc6a441/result.json) | 1회·1회 | 5.391초 | 단위와 좌표계 추가 확인을 요구해 제출 전에 중단했다. 승인 후보 0개, Revision 2 유지. |
| [좌표 기본값 명시](../../../runtime/autonomous/web-606xor/result.json) · [실제 응답](../../../runtime/autonomous/web-jobs/b1112c11ae82489c9011774f39d99737/result.json) · [실패 화면](../../../runtime/autonomous/web-606xor/failure.png) | 3회·2회 | 10.500초 | 첫 제출은 독립 검사 10개를 통과했으나 모델이 설명과 모순되는 수정을 요청했다. [첫 코드](../../../runtime/autonomous/web-jobs/b1112c11ae82489c9011774f39d99737/code-1.py)와 두 번째 코드의 해시가 같아 재실행을 차단했다. 승인 후보 0개, Revision 2 유지. |
| [검토 근거와 판정 기준 명시](../../../runtime/autonomous/web-pclHKs/result.json) · [실제 응답과 독립 검사](../../../runtime/autonomous/web-jobs/9d1e01fa1f4c491a9ff71327e05bbd5c/result.json) | 2회·2회 | 13.078초 | 첫 제출로 독립 검사 10개, 모델 검토 및 브라우저 14개 검사를 통과했다. 이전 시험의 결과 파일을 재사용하지 않았다. |

성공 회차의 모델 호출 시간은 조회 391ms, 계획 437ms, 코드 생성 1,391ms, 검토 562ms다. 코드 생성은 216.02토큰/초였고 Ollama의 해당 모델 VRAM 보고값은 5,102,307,901바이트였다. [실제 제출](../../../runtime/autonomous/web-jobs/9d1e01fa1f4c491a9ff71327e05bbd5c/code-1.py)은 `d9b5e7ff0c980745be2474d5eb7176655979c638d03f1ea137ea7030d670889e`로 화면의 코드와 해시가 같았다. [공통 라이브러리를 결합한 실행 코드](../../../runtime/autonomous/web-jobs/9d1e01fa1f4c491a9ff71327e05bbd5c/executed-1.py)는 `0fdf9a7b01c94b6ec466f7c098c01c107d54691861ca6c66f62e61b7b73e800a`다. 모델이 `np`를 직접 가져오지 않아 결합된 실행 환경에 의존했다. 이 지붕의 배치 원점이 0이어서 절대 X값 2m 지정이 요청을 충족했다. 임의의 시작점과 회전에 대한 일반화는 추가 시험이 필요하다.

[VM 실행](../../../runtime/sandbox/runs/97e7bf7a-7983-40c2-8d77-d84434be6724/result.json) 671ms와 [독립 검사](../../../runtime/sandbox/runs/10af70ed-da9f-4369-a578-98f628749de4/result.json) 503ms를 거쳤다. 검사기는 같은 종류와 GlobalId, 월드 좌표 이동량 (2, 0, 0)m, 방향, 정점, 기타 속성과 원본 보존을 확인했다. [미리보기 IFC](../../../runtime/autonomous/web-pclHKs/preview.ifc), 승인된 Revision 3, [새로고침 후 다운로드](../../../runtime/autonomous/web-pclHKs/committed.ifc), 재가져온 Revision 4의 SHA-256이 모두 `a8ab5f4556744ff52e957d86a8633e9ff2e44da5e6363529450c95df2ca67bbe`였다. 모델 출력이 바뀐 두 번째와 세 번째 시험에서 동일한 IFC가 만들어졌고 실행 ID와 제출 해시는 서로 달랐다.

### 30B 설계와 4B 검토

`qwen3-coder:30b`는 Q4_K_M, digest `06c1097efce0431c2045fe7b2e5108366e43bee1b4603a7aded8f21689e90bca`다. 4B·입력 해시·시드와 자원 한도는 앞 절과 같다. 두 역할에 할당한 실제 모델명과 digest, 추론시간, 토큰/초와 VRAM 사용량을 호출마다 기록했다. 최대 VRAM 보고값은 설계 20,091,177,532바이트, 검토 5,102,307,901바이트로 순차 호출했다. 각 폴더의 `source-hashes.json`은 시작 시점의 주요 코드와 화면 버전이다. 매번 새 시험 DB의 Revision 2에서 시작했다. 위치를 따로 지정하지 않은 바닥의 요청은 “가로 5m, 세로 4m, 두께 20cm의 바닥을 생성해줘.”다.

| 실행 | 모델 호출 설계·검토 | 작업시간 | 최초 제출 → 최종 판정 |
| --- | --- | --- | --- |
| [지붕 1](../../../runtime/autonomous/web-MYTLqi/result.json) · [원기록](../../../runtime/autonomous/web-jobs/e4abed5b4ac144bfa46acf8272030225/result.json) | 2회·2회 | 17.938초 | [실제 코드](../../../runtime/autonomous/web-jobs/e4abed5b4ac144bfa46acf8272030225/code-1.py)가 기존 행렬에 평행이동을 적용했다. 첫 제출로 [VM](../../../runtime/sandbox/runs/60a3e573-6c35-4d0e-a510-4cdd6335be9d/result.json) 499ms, [독립 검사](../../../runtime/sandbox/runs/86c9fbee-0093-47d1-b44d-fc72710e6c95/result.json) 476ms, 10개 항목 통과. 3D 클릭으로 같은 지붕 선택을 포함해 브라우저 17개 검사 통과. |
| [바닥 1](../../../runtime/autonomous/web-DmecM6/result.json) · [원기록](../../../runtime/autonomous/web-jobs/072b5d35e4ed489da8ec2090c2e9d5f4/result.json) | 3회·3회 | 25.953초 | [첫 제출](../../../runtime/autonomous/web-jobs/072b5d35e4ed489da8ec2090c2e9d5f4/code-1.py) `IfcFloor`가 IFC4에 없어 [VM 오류](../../../runtime/sandbox/runs/284efb79-93e2-440c-9a4a-5a435b06a283/result.json)가 났다. 검토는 `IfcSlab`을 제안하면서 `IfcFloor`도 유효하다는 모순된 설명을 덧붙였다. [두 번째 코드](../../../runtime/autonomous/web-jobs/072b5d35e4ed489da8ec2090c2e9d5f4/code-2.py)가 `IfcSlab`을 사용해 독립 검사 9개와 브라우저 16개 검사를 통과했다. |
| [바닥 2](../../../runtime/autonomous/web-Vv36OQ/result.json) · [원기록](../../../runtime/autonomous/web-jobs/6e99cd0dddd04e4eb1a4d672fba176ac/result.json) | 4회·4회 | 34.906초 | 자유 배치 안내 추가 후 형상 없는 층의 외곽 조회, `IfcFloor` 생성 순서로 실패했다. [세 번째 코드](../../../runtime/autonomous/web-jobs/6e99cd0dddd04e4eb1a4d672fba176ac/code-3.py)는 요구 검사 9개와 브라우저 16개를 통과했지만 [중첩 경고](../../../runtime/autonomous/web-Vv36OQ/preview.png)가 표시됐다. |
| [바닥 3](../../../runtime/autonomous/web-ccY76R/result.json) · [원기록](../../../runtime/autonomous/web-jobs/ef870b4493ba4a95b477dd69b4c6abf5/result.json) | 2회·2회 | 15.282초 | 기존 건물 전체 경계와 IFC 용어를 추가 제공했다. [첫 코드](../../../runtime/autonomous/web-jobs/ef870b4493ba4a95b477dd69b4c6abf5/code-1.py)에서 올바른 종류와 치수로 독립 검사 9개, 브라우저 16개 통과. 같은 위치에서 기존 지붕과의 간섭이 남았다. |
| [지붕 2](../../../runtime/autonomous/web-RhYeru/result.json) · [원기록](../../../runtime/autonomous/web-jobs/d999c01ceeb74748ad1932580b87f6a5/result.json) | 3회·3회 | 27.219초 | 바닥 3과 같은 버전. [첫 코드](../../../runtime/autonomous/web-jobs/d999c01ceeb74748ad1932580b87f6a5/code-1.py)와 [수정 코드](../../../runtime/autonomous/web-jobs/d999c01ceeb74748ad1932580b87f6a5/code-2.py)가 같은 잘못된 행렬 위치 `[3][0]`을 변경했다. VM은 두 번 성공했지만 실제 이동량은 0이었다. 독립 검증이 연속 거부해 후보 저장 없이 중단했다. |

이 다섯 실행은 버전이 서로 다르다. 최초 실험 한 쌍에서 첫 제출 1/2, 수정 포함 2/2였다. 바닥 2는 처음 실패 후 1/1, 바닥 3과 지붕 2는 처음 및 최종 모두 1/2다. 한 버전의 일반화 성능으로 합산하지 않는다.

각 성공에서 미리보기·승인·다운로드·재가져오기의 SHA-256을 대조했다. 승인된 결과는 별도 DB `runtime/autonomous/web-*/app-runtime/neurobuild.sqlite3`의 Revision 3이다. Revision 4는 내려받은 같은 IFC를 다시 가져온 결과다. 해당 IFC 파일들은 [지붕 1](../../../runtime/autonomous/web-MYTLqi/committed.ifc) `a8ab5f45…`, [바닥 1](../../../runtime/autonomous/web-DmecM6/committed.ifc) `b6271862…`, [바닥 2](../../../runtime/autonomous/web-Vv36OQ/committed.ifc) `2f9dbc54…`, [바닥 3](../../../runtime/autonomous/web-ccY76R/committed.ifc) `76aadd01…`다. 전체 해시는 각 시험의 결과 JSON에 있다.

### 발견한 간섭과 조치

지붕이 낮게 놓인 합성 IFC에서 바닥 1~3 모두 최솟값 (0, 0, 0)m에 5×4×0.2m, 부피 4m³짜리 `IfcSlab`을 만들었다. [게스트가 추출한 메시](../../../runtime/sandbox/runs/1f2c4450-8589-4e58-8317-c8c24f9d9a0a/scene.json)를 보면 예를 들어 (1, 1.5, 0.1)m 지점은 바닥과 삼각 지붕 양쪽 안에 있다. 따라서 치수·관계 검사가 통과했어도 배치 적합성은 보장할 수 없다. 위 시험 DB의 승인 동작은 바이트 및 이력 계약을 검증한 것이다.

[화면 경고](../../../frontend/src/previewBounds.ts)는 검증된 표시 객체의 세계 좌표 외접 상자를 비교한다. 변경 객체와 다른 객체 양쪽의 X·Y·Z 내부가 각각 0.1mm를 초과해 겹치면 개수와 한 쌍의 이름을 표시한다. 단순 접촉은 제외한다. 실제 형상 충돌의 정밀 검사는 별도 과제다. [저장된 두 장면 대조](../../../runtime/autonomous/bounds-ad7c9560-92d4-4bdd-9f2c-85395c609eb4.json)에서는 지붕 1에 경고 0건, 바닥 1에 1건이었다. 바닥 1의 원래 화면에는 이 경고가 없었고 바닥 2와 3은 실제 브라우저에 표시됐다.

시험은 운영 `runtime/neurobuild.sqlite3`를 쓰지 않았다. 실제 브라우저 시험 전후 본체 해시가 일치했다. 확인한 SHA-256은 `1765028c5a8d667fa46d5be6bd2808d3ae23dbf0d3c767a1f635e87591d85766`이다. [운영 원본과 복구본 대조](../../../runtime/autonomous/preservation-6ef31b9966f7488eb36e070fa4425d51.json)에는 별도로 논리 DB와 운영 Revision의 IFC 해시가 남아 있다. 시험용 지붕 원본도 `f0dc1b93…`로 유지됐다.

### 배치 판정과 행렬 점검 추가 후 최종 모델 시험

첫 다섯 혼합 시험 뒤 [배치 판정](../../../backend/placement_guard.py)을 웹의 자유 배치형 객체 생성에 추가했다. 독립 검증 VM이 만든 장면에서 새 객체와 다른 객체의 외접 상자를 대조한다. 중첩이 확인되면 수정 요청을 보내며 검증 전에는 승인 가능한 후보를 게시하지 않는다. 회전 형상이나 속이 빈 형상에서 보수적으로 거부할 수 있다. 기존 객체 이동에는 화면 경고가 적용된다. [공통 배치 연산](../../../backend/agent_probes/bimkit.py)은 행렬 마지막 행 및 회전 조건을 검사한다. [최종 소스 해시](../../../runtime/autonomous/web-ObL3WG/source-hashes.json), 연산 라이브러리 `dc15748aaf81c4f694b398672b48e83dc123cad4cea9603eca2dd54b2274be47`, 배치 검사기 `411aa60ef4c8e178a6c7ba59530a8916e6332e877fa8ae85c4fd445889e9eac9`로 구분한다.

- [바닥 4 전체 기록](../../../runtime/autonomous/web-jobs/08e81c3c49cf4c04b56e4c3eaf9bcba8/result.json)에서 [첫 코드](../../../runtime/autonomous/web-jobs/08e81c3c49cf4c04b56e4c3eaf9bcba8/code-1.py)는 500ms에 실행됐으나 독립 검증과 새 배치 판정에서 기존 지붕과의 중첩을 발견했다. 4B가 수정을 요청하고 30B가 [두 번째 코드](../../../runtime/autonomous/web-jobs/08e81c3c49cf4c04b56e4c3eaf9bcba8/code-2.py)에 지붕 끝 좌표 조회와 1m 간격을 추가했다. 이 간격은 모델의 선택이다. 바닥 최솟값은 (3, 0, 0)m, 최댓값은 (8, 4, 0.2)m다. [최종 실행](../../../runtime/sandbox/runs/f1ec06cc-6bc7-4eba-a4db-00851bb0b1ab/result.json) 489ms, [독립 검사](../../../runtime/sandbox/runs/94248276-f54d-4c13-8904-18ea6bc3964b/result.json) 475ms, 코드 수정 추론 6,765ms 및 204.92토큰/초였다. [미리보기](../../../runtime/autonomous/web-ObL3WG/preview.ifc)와 [승인 후 다운로드](../../../runtime/autonomous/web-ObL3WG/committed.ifc)의 SHA-256은 `b97123e4968e49cd579974a89df0476386c1fb6573c3072302d8873549433f47`이다.
- [지붕 3 전체 기록](../../../runtime/autonomous/web-jobs/dab20b0ca5484462a1266641500a3b33/result.json)에서 [첫 코드](../../../runtime/autonomous/web-jobs/dab20b0ca5484462a1266641500a3b33/code-1.py)가 현재 월드 행렬에 X축 2m 평행이동을 적용했다. 코드 생성 추론 1,375ms 및 215.39토큰/초, [실행](../../../runtime/sandbox/runs/0259fc1c-5b21-4adb-988c-baaeeae433a5/result.json) 490ms, [독립 검사](../../../runtime/sandbox/runs/ee5cdabf-dbe7-493c-b241-d587887f140b/result.json) 467ms였다. 사용자가 선택한 원래 지붕의 GlobalId와 3D 클릭으로 선택된 ID가 같았다. [미리보기](../../../runtime/autonomous/web-EW4Cn2/preview.ifc)와 [승인 후 다운로드](../../../runtime/autonomous/web-EW4Cn2/committed.ifc)의 SHA-256은 `a8ab5f4556744ff52e957d86a8633e9ff2e44da5e6363529450c95df2ca67bbe`이다.

기존 모델·프롬프트 비교 3건과 혼합 모델 비교 7건을 모두 보존했다. 최종 2건은 외부 페이지 요청 0건, 운영 DB 본체 해시 변경 0건, 원본 지붕 해시 변경 0건이었다. 브라우저가 없는 30B 평가, 기존 4B 실험과 합쳐 성공률을 높이지 않았다.

## 작업실에서 확인하는 방법

1. [로컬 개발용 작업실](../OPERATIONS.md)을 시작한 뒤 같은 브라우저에서 설계 작업실을 연다. 새 프로젝트라면 단층 배치를 먼저 저장하거나 IFC를 가져온다.
2. ‘IFC 에이전트’를 선택한다. 수정할 객체를 3D 화면 또는 도면 객체 목록에서 고르고 요청을 작성해 전송한다. ‘협업 기록’에서 두 역할의 실제 응답과 코드를 확인한다.
3. 설계 작업실로 돌아와 ‘IFC 후보 미리보기’를 연다. 선택한 객체와 변경량, 검증 내용, 기준·후보 해시를 확인한다. ‘닫기’는 후보를 보류하며 ‘거절’은 해당 후보의 승인을 종료한다.
4. 승인할 후보라면 ‘승인 및 저장’을 누른다. 이력은 프로젝트 관리에서 확인한다. 지난 Revision의 ‘조회’를 누르면 복원될 도면을 먼저 확인할 수 있다. 다른 편집으로 기준이 바뀌면 ‘최신 Revision 열기’를 누르고 변경 요청을 다시 판단한다.

## 재현

루트의 PowerShell에서 아래 명령을 사용한다. 각 브라우저 명령은 `runtime/autonomous/web-*/`에 독립 DB와 증거를 남긴다. `--legacy`와 `--direct`는 모델을 호출하지 않는다. `--model`과 `--model-roof`는 실제 로컬 추론과 VM을 사용하므로 동일 장비에서 다른 평가와 겹치지 않게 실행한다. 정상 실행은 `result.json`의 `passed`가 true이고 미리보기와 새 Revision의 해시가 같으며 원본 해시도 보존된다. 마지막 명령은 보존한 두 장면의 경고만 다시 계산한다.

```powershell
$env:Path = 'D:\NeuroBuild_v3\.tools\node-v22.21.1-win-x64;' + $env:Path
.\.tools\node-v22.21.1-win-x64\npm.cmd run build --prefix frontend
.\.tools\node-v22.21.1-win-x64\node.exe scripts/agent/verify_studio.mjs --legacy
$env:NEUROBUILD_DESIGN_MODEL = 'qwen3:4b'
$env:NEUROBUILD_REVIEW_MODEL = 'qwen3:4b'
.\.tools\node-v22.21.1-win-x64\node.exe scripts/agent/verify_studio.mjs --direct
.\.tools\node-v22.21.1-win-x64\node.exe scripts/agent/verify_studio.mjs --model-roof
$env:NEUROBUILD_DESIGN_MODEL = 'qwen3-coder:30b'
.\.tools\node-v22.21.1-win-x64\node.exe scripts/agent/verify_studio.mjs --model
.\.tools\node-v22.21.1-win-x64\node.exe scripts/agent/verify_studio.mjs --model-roof
.\.tools\node-v22.21.1-win-x64\node.exe --experimental-strip-types scripts/agent/verify_preview_bounds.mjs e4abed5b4ac144bfa46acf8272030225 072b5d35e4ed489da8ec2090c2e9d5f4
```

[전용 시험 서버](../../../scripts/sandbox/viewer_host.py)는 비어 있는 경로만 허용하고 임의의 루프백 포트에 바인딩한다. [공용 브라우저 검사](../../../scripts/sandbox/loopback_browser.mjs)는 해당 origin 외의 페이지 요청을 차단하고 예외를 기록한다. 개발 작업실을 직접 여는 방법은 [로컬 실행 안내](../OPERATIONS.md)를 참조한다.

## 통합 회귀에서 발견한 배치 문제 · 07:04 KST

최종 비교용 30B 설계로 [지붕 이동, 동일 모델 두 역할](../../../runtime/autonomous/web-8e6jb5/result.json)과 [혼합 검토](../../../runtime/autonomous/web-pEsaQH/result.json)는 각 17건을 통과했다. [직접 편집 27건](../../../runtime/autonomous/web-jfLGTK/result.json)과 [기존 모드 9건](../../../runtime/autonomous/web-BYYmAV/result.json)도 통과했다.

같은 합성 지붕에 바닥을 추가하는 시험은 두 구성에서 모두 실패했다. [30B 검토](../../../runtime/autonomous/web-jobs/4c24fea965844ad690ce1065755d4111/result.json)는 불필요한 속성 세트, 지붕과 겹침, 제품 없이 형상만 생성하는 오류가 차례로 발생했다. [4B 검토](../../../runtime/autonomous/web-jobs/ba5ff2259af847b5a9c40aeff46cc8b4/result.json)에서도 겹침과 범위 초과가 발생했다. 3회 상한을 유지했고 어느 결과도 승인하지 않았다. [첫 설명 변경](../../../runtime/autonomous/web-jobs/e9b84b8e2679428c9c08861b8503834c/result.json)에서 검사 조건을 기획에 미리 전달하자 실제 치수를 아직 모르는 기획 모델이 위치와 방향을 다시 질문했다. [80건 회귀](../../../runtime/autonomous/full-20261212-070341.log)와 [격리 회귀](../../../runtime/sandbox/phase1-smoke-20261211-220351-338ae3bd.json)는 통과했어도 해당 웹 시험은 실패로 기록했다.

이에 사용자 요청과 기획 계약을 보존하고, [설계 입력](../../../backend/autonomous_agent.py)에 VM 조회가 완료된 시점에만 배치 조건을 추가했다. 기존 계량 검사가 요청 문장 전체를 단일 자유 배치로 판별했을 때만 적용한다. 물리적 요소들의 월드 범위 자료가 있고 partial 표시가 없을 때, 기존 가장자리 측정값을 활용할 수 있도록 설명한다. 배치 좌표와 코드는 모델이 결정하고 [독립 검사](../../../backend/placement_guard.py)가 실측 결과를 확인한다. 지정 위치가 있는 요청·불완전한 해석에는 적용하지 않는다. 평가용 프로그램, 허용 오차와 기존 과제의 성공 판정에는 손대지 않았다.

[설계 단계만 보강한 실행](../../../runtime/autonomous/web-jobs/62d52d40cafe4f11a3de046b7aec2ee5/result.json)은 첫 기획에서 층과 방향 확인 요청으로 끝났다. 초기 바닥 시험과 요청 바이트 및 101 시드는 같았다. 모델 출력의 완전한 결정성은 관측되지 않았다. 이에 배치 기준을 별도 이벤트로 기록했다. 전체 문장이 단일 자유 배치이고 VM이 실제로 층 1개와 해당 층 ID를 확인했을 때에 한해 그 층, 월드 축, 개념 형상과 비어 있는 XY 위치 선택 권한을 기획자에게 알려 준다. 여러 층 중 하나를 임의로 지정하지 않는다. 위치가 지정된 요청과 이동 명령은 별도다. IFC 이름을 명령에 넣지 않는다. [계약 시험](../../../tests/test_autonomous_agent.py)에서 두 층, 일부 범위 정보, 부가 지시가 있는 문장을 구별했다.

## 실제 층 확인 후 결과 · pass

[30B 두 역할](../../../runtime/autonomous/web-sIm86y/result.json)과 [혼합 모델](../../../runtime/autonomous/web-3Qtrml/result.json) 모두 첫 제출에서 웹 바닥 시험이 통과했다. 기준 지붕의 X 최댓값은 2m다. 두 후보 모두 X 최솟값 3m, 실제 치수 5×4×0.2m, 체적 4㎥, 겹침 목록은 비어 있다. Y 최솟값은 각각 0m와 -5m였다. 자유 위치는 특정 위치 한 곳을 정답으로 강제하지 않는다. 같은 30B 두 역할은 9.078초, 혼합은 19.625초 걸렸다. 실제 사용자의 부지·공간 내부에 적절하다는 보장은 없다.

- [같은 30B의 원문·실측](../../../runtime/autonomous/web-jobs/156188cd90c74934a9ab376468534dbe/result.json) · [IFC](../../../runtime/sandbox/runs/7099195d-d6d3-46e5-bb52-a8ecee116c73/candidate.ifc) · [미리보기](../../../runtime/autonomous/web-sIm86y/preview.png) · [저장 후](../../../runtime/autonomous/web-sIm86y/committed.png)
- [30B와 4B의 원문·실측](../../../runtime/autonomous/web-jobs/1661171e118646b98d06f9106047b14b/result.json) · [IFC](../../../runtime/sandbox/runs/8c5e5732-2020-4ab5-8430-660b7da9dc86/candidate.ifc) · [미리보기](../../../runtime/autonomous/web-3Qtrml/preview.png) · [협업](../../../runtime/autonomous/web-3Qtrml/collaboration.png)

두 경우 모두 브라우저 16개 검사, 소유 브라우저 승인, 새 Revision 생성, 다시 열기, 다운로드와 재가져오기까지 완료했다. 상세 버전별 실패와 해시는 [통합 검증](final_integration.md)에 포함한다.
