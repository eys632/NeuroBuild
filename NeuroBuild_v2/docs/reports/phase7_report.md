# Phase7 durable 연결 복원 — 2026-09-28

현재 checkout에는 이전 대화의 Phase7 파일이 없어 기존 Phase4 RenovationService를 재사용했다. 업무 규칙을 Queue에 복제하지 않고 private WorkflowBuffer와 Revision publication hook으로 연결한다.

대상 확인/Proposal 승인은 각각 영속 응답과 다음 Job 등록을 같은 transaction으로 처리한다. 동일 응답은 같은 Job을 반환하고 다른 내용의 재승인은 거절한다. Import/Analyze/Create/Apply/Viewer job은 queued/running/succeeded/failed/cancelled/timed_out/interrupted 상태를 사용한다. 모델 unavailable만1회 retry, Apply는 자동 retry하지 않는다.

Worker는 session advisory lock 하나와 동일 연결에서 claim·publication한다. 새 lock owner는 남은 running을 interrupted/recovery_required로 남긴다. IFC 검증·finalize 후 Revision/head/실행 intent/Review/Job 완료를 한 transaction으로 공개한다. DB 실패의 finalized orphan은 보존한다. 논리 deadline 후 결과는 rollback하며 native hard timeout/RUNNING 취소는 미지원이다.

실제 PostgreSQL+IFC durable 테스트12개와 기존 회귀 통과. API/Viewer 포함463개 회귀 PASS는 CPU/DB 검증이며 Live 모델·브라우저 검증은 후속 Phase11에서 기록한다. migration001은 미수정; 기존 checksum 없는 ledger에는 최초 checksum을 기록하고 이후 변경은 거절한다. 단일 공통 application code이며 A100 현장 검증은 하지 않았다.
