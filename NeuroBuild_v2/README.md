# NeuroBuild_v2

브라우저에서 IFC를 업로드하고 한국어 요청을 검토한 뒤, 승인한 가구 이동을 새로운 IFC Revision으로 저장하는 **내부 기술 MVP**다. RTX5090 physical GPU1의 실제 Qwen3-4B-Instruct-2507, PostgreSQL, Worker, IfcOpenShell과 headless 브라우저로 검증했다. Product MVP·고객 Pilot 완료나 모델 품질의 사람 검수를 뜻하지 않는다.

자연어 → Requirement LLM → 실제 IFC inventory 후보 → **대상 확인** → Proposal → **별도 변경안 승인** → 결정론적 IFC 변경·검증 → V1 → V0/V1 3D Viewer·IFC 다운로드.

지원 범위는 IFC4의 단일 `IfcFurniture`, 같은 Storey의 프로젝트 XY 상대 이동이다. LLM은 GlobalId나 IFC를 직접 만들거나 수정하지 않는다. 화면 오른쪽은 IFC +X축과 다르며 단위·좌표 계산과 변경은 코드가 수행한다. 원본/Revision은 immutable이고 stale·중복 Apply를 차단한다.

## 현재 서버에서 사용

Repository의 `NeuroBuild_v2/`에서 실행한다. 설치된 project 환경을 사용하며 init은 기존 데이터를 보존한다.

```sh
.conda/bin/python -B scripts/internal.py init
.conda/bin/python -B scripts/internal.py start model worker api
.conda/bin/python -B scripts/internal.py status
```

VS Code Remote SSH에서 **8000을 비공개로 포워딩**하고 `http://127.0.0.1:8000`으로 접속한다. 로그인 비밀번호는 개인 파일 `var/private/operator-login.txt`에서 확인한다. 비밀번호를 채팅·URL·Git에 복사하지 않는다. 모델8003은 loopback, PostgreSQL55432는 private Unix socket만 사용한다.

샘플 IFC는 `CUDA_VISIBLE_DEVICES='' .conda/bin/python -B scripts/demo_fixture.py`로 만든다. `var/demo/renovation.ifc`를 업로드하고 `창가 파란 책상을 프로젝트 +X축 방향으로 1m 이동해 줘.`를 입력한다. 실제 대상을 확인한 후 변경안을 별도로 승인한다. 정상 흐름에서 Job마다 터미널 명령을 실행할 필요가 없다.

```sh
.conda/bin/python -B scripts/internal.py stop api worker model
.conda/bin/python -B scripts/postgres.py stop
```

상세 재현·재시작·장애 처리·검증 명령은 [실행 안내](docs/internal_mvp_runbook.md)를 따른다. Native hard timeout과 RUNNING 취소는 미지원이다. 논리 deadline 이후 결과 공개는 차단하며 불확실한 Apply를 자동 재실행하지 않는다. 모델 guard는 최대12시간 후 자신의 프로세스를 종료한다.

## 검증과 설계

- [최종 내부 MVP 보고서](docs/FINAL_INTERNAL_MVP_REPORT.md): 실제 완료 범위, 증거, 한계, 사용자 확인 절차.
- [STATUS](docs/STATUS.md), [MASTER PLAN](docs/MASTER_PLAN.md), [DECISIONS](docs/DECISIONS.md), [EXECUTION LOG](docs/EXECUTION_LOG.md): 현재 상태와 변경·실패 이력.
- [Phase7](docs/reports/phase7_report.md), [Phase8](docs/reports/phase8_report.md), [Phase9](docs/reports/phase9_report.md), [Phase10](docs/reports/phase10_report.md), [Phase11](docs/reports/phase11_report.md): 단계별 구현·검증 범위.
- [IFC Engine](docs/ifc_engine.md), [Workflow](docs/workflow.md), [Persistence](docs/persistence.md), [설계](docs/architecture_blueprint.md): 기존 서비스·불변 조건.
- [Backend 환경](requirements/README.md), [RTX runtime](runtime/rtx5090/README.md), [설정](configs/README.md): 프로젝트 내부 재현 정의.
- [과거 모델 평가](docs/phase5x_experiment_register.md): 당시 실패와 **AUTO-GENERATED / NOT HUMAN VERIFIED** 상태를 보존한다. 이번 작업에서는 후보 탐색을 반복하지 않았다.

단일 `v2` 브랜치의 공통 Application Code를 유지한다. `src/`, `migrations/`, `web/`, `scripts/`, `tests/`가 실행 코드이고 `.conda`, `.conda-vllm`, `var/`, model weight/DB/secret/사용자 IFC는 Git에서 제외한다. A100의 과거14B/cu118 실행 기록은 별도이며 **이번 4B 브라우저 MVP를 A100에서 실행하지 않았다**. 서버별 차이는 config/runtime에 격리한다.
