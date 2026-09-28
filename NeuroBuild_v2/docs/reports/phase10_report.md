# Phase10 — 최소 운영 정보와 사용자 서비스

2026-09-29 KST. 운영 화면은 API/DB/model/Worker 상태, 활성 model/profile, Job 오류·recovery_required, Project/Job/Review/Proposal/Revision/Execution 관계, 등록 artifact 수·bytes와 filesystem 여유를 표시한다. 전체 환경변수·비밀번호·모델 추론 원문은 노출하지 않는다. model health는 로컬 alias 확인이며 의미 정확도 보장이 아니다. Worker 상태는 같은 schema의 advisory lock 소유 여부다.

`scripts/internal.py`는 private PostgreSQL과 user-owned polling Worker/API/model을 init/start/status/stop한다. registry/start ticks와 Linux pidfd를 확인하고 소유 서비스만 종료한다. 같은 DB schema의 중복 Worker는 advisory lock으로 거절한다. 모델은 별도 기존 guard lock·endpoint 점유 검사·GPU1 fresh resource gate를 거친다. 로그는 저장량을 제한하면서 pipe를 계속 비워 native 실행을 막지 않는다. 기존 데이터·로그·orphan 자동 삭제는 없다. 상세 명령과 용량 제한의 정확한 범위는 [runbook](../internal_mvp_runbook.md)을 따른다.

실제 Conda Python의 pidfd wrapper 부재를 발견해 Linux syscall로 동일 의미를 유지했다. PID mismatch·실제 owned child 종료, occupied model endpoint, GPU mask dispatch,1MiB 출력을512byte로 제한하면서 child가 끝나는 경계5개 테스트 PASS. Browser에서도 대기 review를 두고 API/Worker 종료·재시작, 중복 Worker 거절, 강제 중단 후 interrupted를 검증했다. [Phase11](phase11_report.md)에 결과를 연결한다.

운영 한계: native hard timeout/RUNNING 취소 없음; 불확실한 Apply는 자동 replay하지 않는다. model guard 최대12시간, 모든 저장소의 전역 quota/자동 cleanup 없음. 공용 서비스·다중 사용자·systemd·Redis/Celery·분산 lease는 추가하지 않았다. A100 runtime 실행은 이번 범위에서 검증하지 않았다.
