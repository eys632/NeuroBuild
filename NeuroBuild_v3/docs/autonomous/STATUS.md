# 2026-12-12 08:29 KST · 웹 작업실 실사용 재검토 · partial

[8082 수정판](http://127.0.0.1:8082/#studio) · [실패 조사](reports/web_incident.md) · [개발용 시험 기준](reports/web_protocol.md) · [독립 검사](reports/web_guest.md) · [실험 결과](reports/web_reassessment.md) · [운영 방법](OPERATIONS.md)

소스 `b4f2bbd`로 수정판을 127.0.0.1:8082에 시작했다. 시작 시 PID 20384다. 기존 8081과 도면 및 작업 이력을 분리했다. 자연어 요청을 시험할 때는 **IFC 에이전트**를 선택한다.

실제 원래 요청 4건에서 후보 0건. 고정 개발 과제의 웹 기준판 1/9, 6차와 최종 재확인은 각각 첫 코드 8/9, 수정 포함 9/9였다. 부정 시험 3건 차단, Hyper-V 독립 대조 16건 기대 일치, 백엔드 109건과 프런트엔드 빌드, 실제 VM 격리와 UI 회귀를 확인했다. 개발 과제 점수로 서비스 완료를 선언하지 않는다. 사용자 독립 평가와 다층·비정형·연속 설계 변경 검증은 남아 있다.

아래는 기존 CLI 실험 이력이다.
<!-- evaluation -->
## 최신 실험

2026-12-11T22:00:57.019860+00:00 UTC · 6-confirm-mixed · finished · 4건 기록

실행 명령 `.\.venv\Scripts\python.exe -B scripts/agent/autonomous.py --model qwen3-coder:30b --reviewer qwen3:4b --library --seeds 101 --attempts 3 --suite negative --label 6-confirm-mixed`

[배치](../../runtime/autonomous/0b67aae2-5f70-4050-84a1-126be606f227/batch.json) · [로그](../../runtime/autonomous/0b67aae2-5f70-4050-84a1-126be606f227/progress.log)
<!-- end evaluation -->
