# 2026-12-12 20:23 KST · 12 · 최소 Agent 및 모델 비교 종료

기존 최소 Agent와 API 개선군은 각각 최종 2/5, 실측·이력 추가군은 0/5, 같은 경로의 27B는 3/5였다. 27B가 실제로 종료까지 한 충족 과제는 2/5다. 두 모델 모두 ㄱ자 빈 공간 배치와 실제 아치 관통을 해결하지 못했다. 모델의 오반려와 시스템의 오반려를 구분했다. 기존 8083은 그대로이며 운영 프로젝트에 실험 결과를 저장하지 않았다. 실무 일반화 판단은 보류한다.

[실험 12 기록](generalization/12_minimal_agent.md)

# 2026-12-12 17:37 KST · 11 · 세 실사용 실패 분석과 비교 실험 종료

알려진 세 요청의 재실행에서 A는 설계 제출 전 3건 중단, B는 설계 7회와 IFC 2개, C는 개념 형상 3건 충족이다. 사전 조건 전체 충족은 A 0/3, B 0/3, C 3/3이다. B의 벤치는 부분 충족이고 B의 서측 벽 관통 면적은 0㎡다. 기존 완료 표시는 잘못된 기본 배치 제안이었다. 기존 general-3과 프로젝트를 유지했다. 추가 개발을 진행하지 않았다.

[실제 기록·비교 결과와 3D 증거](generalization/11_root_cause_experiment.md)

# 2026-12-12 15:16 KST · 10 · 고정 후보와 사용자 독립 평가 대기

[범용 Agent 개발 기록](generalization/STATUS.md)

로컬 소스 5ce2b7a와 release.json에 모델·프롬프트·검증기·빌드·격리 증거를 고정했다. 새 작업실은 http://127.0.0.1:8083/#studio 이다. 공개 시험은 정상 7/9 저장과 재열기, 부정 2/2 차단, 자유 형상 초안 0/1, 별도 연속 시험 4/4였다. 실제 요청 재현본은 지름 2m의 막힌 입체여서 실용성을 확인하지 못했다. 삭제와 바닥 생성의 부당 반려, 간격 계획 실패도 남았다. 기존 DB 4개 27개 테이블 내용이 보존됐다. 실무 일반화 성능 및 전체 서비스 완료 판정은 보류한다.

아래 내용은 이전 작업 이력이다.

<!-- generalization -->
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
