# Phase8 보호된 내부 API — 2026-09-28

FastAPI가 ProjectApplication/JobRepository를 통해 project/upload/requirement/target review/proposal approval/job/revision/artifact를 연결한다. IFC native 작업과 LLM은 Worker에서 처리한다. HTTP는 job ID를 반환한다.

최소 단일 운영자 password hash와 서명 session(HttpOnly/SameSite Strict), CSRF header, exact Host/Origin을 적용했다. Artifact route도 로그인 필요. 환경 proxy/외부 모델 fallback은 없다. Upload20MiB/JSON64KiB 제한, 경로 입력 없는 canonical ArtifactRef, 오류 코드만 공개한다. 상대 storage key 외 절대 서버 경로/traceback/secret은 응답하지 않는다.

실제 PostgreSQL+Artifact API integration4개 PASS: 로그인/Host/Origin/CSRF, upload/download/중복/다른 project, 별도 승인 E2E, oversized/extra-authority/validation 오류. Queue12개와 기존 테스트를 함께 포함한463개 회귀 PASS. TestClient 모델 double은 real4B/browser 결과가 아니다. 실제 socket/browser 보안과 재시작 검증은 Phase11에 남아 있다.

현재 lifecycle wrapper로 API/Worker 사용자 권한 실행 가능. API는127.0.0.1만 bind하고 Uvicorn proxy headers/access log는 끈다. PostgreSQL은 private Unix socket이다. A100 공통 API code는 유지하며 현장 실행은 미실행.
