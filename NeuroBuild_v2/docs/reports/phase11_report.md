# Phase11 — Internal Technical MVP 실제 통합 검증

2026-09-29 KST. **내부 기술 MVP의 지정 흐름 PASS.** Product MVP·외부 Pilot·모델 품질의 사람 검수는 완료하지 않았다. Synthetic fixture와 승인 자동화는 **AUTO-GENERATED / NOT HUMAN VERIFIED**다.

최종 browser run `92daccdcb3cd4c11affcb51df133ae0b`은 UTC2026-09-28 15:11:19~15:12:41(KST09-29 00:11:19~00:12:41)에 실제 Chromium153/Playwright1.63, FastAPI socket, 지속 WorkflowWorker, PostgreSQL17.11, Qwen3-4B-Instruct-2507 GPU1, IfcOpenShell0.8.5, server GLB와 software WebGL을 연결했다. 완료 후 fixture API/Worker를 종료했고 schema/artifact는 보존했다.

| 검증 | 실제 결과 |
|---|---|
| 전체 unit/integration 회귀 | 468/468 PASS, skip0,17.560초 |
| 포함된 신규 경계 | durable12, API4, GLB3, service lifecycle5 모두 PASS; 총계에 포함 |
| Frontend | TypeScript/Vite build PASS; 단일 Three bundle 크기 경고 |
| Backend/model dependency | 각각 pip check PASS; npm audit0 vulnerabilities |
| 실제 browser | 아래12개 PASS, page script error0 |

Browser 사례:

1. Basic-Renovation: project→upload V0→한국어→실제4B→후보→대상 확인→Proposal→별도 승인→자동 Apply→V1→Viewer/download.
2. Rotated-Restart: Storey90도/mm fixture, 대상 확인 대기 중 API/Worker 재시작과 reload, 위 전체 경로.
3. Ambiguous-Target: 두 후보를 자동 확정하지 않고 사용자가 선택한 뒤 실행.
4. Unsupported: 미지원 요청은 Apply/V1 생성 없음.
5. Stale Proposal: UI 및 직접 API 재요청 모두 차단.
6. Duplicate request/queued cancel: 같은 요청·승인은 같은 Job, 대기 취소는 변경 없음.
7. Model unavailable: 격리 Worker의 endpoint를 닫힌 loopback port로 바꾸어 실제 transport 실패; 총2attempt만 수행.
8. Actual Worker crash: 자신의 ANALYZE Worker를 pidfd로 중단; 새 Worker가 interrupted/recovery_required로 기록, 자동 replay 없음.
9. Duplicate Worker process: 동일 schema의 두 번째 실행 거절.
10. Real socket protection: 인증 없는 artifact, CSRF/Origin 위반 거절.
11. Invalid IFC: import job 실패, project head 미생성.
12. Actual Viewer raycast/highlight, Target reject, Modify 새 요청, Proposal reject: 별도 승인 없는 Apply/V1 없음.

세 정상 흐름에서 원본 download checksum·byte 보존, V1 parent/Head 정합성, 대상 world +X1m/Y0/Z0, 비대상 world transform 보존, rotation 유지, 중복 승인 후 Apply1개, 각 GLB의 source/revision/GlobalId와 실제 mesh2개를 검증했다. 최종 회전 화면을 직접 시각 검토했다. 대상 확인과 승인 버튼은 서로 다른 API·상태·transaction이다.

실제 browser crash injection은 ANALYZE에 한정한다. **Apply의 DB 연결 상실 및 늦은 결과 publication rollback은 별도의 real-PostgreSQL/IFC integration test**로 검증했다. native 함수를 OS 수준에서 강제 취소했다고 표현하지 않는다. 새 Worker는 이전 session lock 없이 claim/publication하지 못한다. 파일 finalize 이후 DB rollback의 orphan은 기존 Head를 손상시키지 않으며 보존한다.

증거:

- [최종 기계 판독 요약](../../evaluations/browser_mvp/final_verification.json): public synthetic 결과, 테스트 코드 fingerprint, 로그/스크린샷 checksum, runtime 관측.
- Local `var/final-regression-v2.log`, `var/browser-final.log`.
- Local `var/browser-acceptance/92daccdcb3cd4c11affcb51df133ae0b/report.json`, `Basic-Renovation.png`, `Rotated-Restart.png`, `Ambiguous-Target.png`, `viewer-selection.png`, `operations.png`.
- 이전 성공 분리 실행: basic677dff7eb436432b88bb3f4a0a84d6a5, failures7a95ac28ffa74d45a69af2209e112144, selection16c892ae309649be81ee1395877f9c56. 같은 결과를 합산하지 않는다.

수정·실패도 보존한다. 초기 model ABI와 sampler startup 실패, 최초 client50초 timeout, Conda pidfd wrapper 부재, viewer선택 test의 UI 준비 전 click 실패, bounded log 후 GPU mask 누락을 발견했다. runtime/종료/harness wait/dispatch만 수정했고 모델·prompt·정답·정책을 완화하지 않았다. 최종 동일 코드로468개 및12개 browser suite를 다시 통과했다. 상세 경과는 EXECUTION_LOG와 RTX runtime 문서에 있다.

Architecture/security/cross-server review: 기존 Modular Monolith/Application reuse, immutable IFC commit protocol, 한 연결의 session lock/transaction, approval/base/fingerprint 경계 유지. loopback·private socket·단일 운영자 인증·Host/Origin·CSRF·인증된 artifact 검증. GPU0·system/global 환경·실제 사용자 IFC·main branch 미변경. **A100은 이번 실행 NOT_RUN**이며 기존 기록을 이번 성공으로 승계하지 않는다. 모델 의미 품질의 과거 실패와 사람 미검수는 유지한다. 최종 secret/index 및 Git remote 확인은 STATUS/최종 전달 checkpoint에 기록한다.
