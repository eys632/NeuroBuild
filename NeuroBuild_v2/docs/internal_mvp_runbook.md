# 내부 Renovation MVP 실행 안내

아래는 repository의 `NeuroBuild_v2/`에서 실행한다. RTX5090은 physical GPU1만 사용하며 API/모델은 loopback, PostgreSQL은 project 소유 Unix socket이다. 설치·서비스·데이터는 사용자 권한과 project 내부 경로만 사용한다.

## 현재 서버에서 시작·접속

```sh
.conda/bin/python -B scripts/internal.py init
.conda/bin/python -B scripts/internal.py start model worker api
.conda/bin/python -B scripts/internal.py status
```

`init`은 기존 cluster/schema/auth/data를 보존한다. 최초 실행 때 `var/private/operator.json`과 `var/private/operator-login.txt`를0600으로 생성하며 비밀번호를 콘솔에 출력하지 않는다. 서버의 개인 터미널/VS Code에서 두 번째 파일을 열어 로그인 값을 확인한다. 소스·채팅·URL·공유 로그에 복사하지 않는다. 최초 init 전에 `NEUROBUILD_OPERATOR_PASSWORD`를 개인 환경으로 제공할 수도 있다. 이미 생성한 인증 설정은 init이 바꾸지 않는다.

VS Code Remote SSH의 Ports에서 **8000을 비공개 로컬 포워딩**하고 `http://127.0.0.1:8000` 또는 `http://localhost:8000`으로 접속한다. 모델8003은 브라우저 포워딩이 필요 없다. 터미널 SSH를 사용한다면 로컬 컴퓨터에서 다음처럼 연결한다.

```sh
ssh -N -L 127.0.0.1:8000:127.0.0.1:8000 <기존-SSH-host-alias>
```

외부 공개·0.0.0.0·방화벽 변경은 지원 절차에 포함하지 않는다. 다른 로컬 포트가 필요하면 서버 `NEUROBUILD_API_PORT`와 터널의 양쪽 port를 동일하게 맞춘다. Origin/Host는 해당 port의127.0.0.1/localhost만 허용한다. 임의 tunnel 공개 도메인은 허용하지 않는다.

모델 startup은 weight와 kernel 준비 시간이 필요하다. 운영 상태에서 모델·Worker를 확인하고 요청한다. 첫 설치 직후 client probe에서50초 timeout이 관측됐고 이후 실제 browser 실행은 통과했다. 별도 model 재시작 후 첫 Requirement 응답 READY도2.322초에 확인했다. 최초 timeout 원인은 확정하지 않았다. timeout이 성공을 뜻하지 않으며 실패 Job의 IFC Head는 바뀌지 않는다. 같은 Apply를 임의 재실행하지 않는다.

## 실제 사용자 흐름

1. 로그인 후 프로젝트를 만들거나 선택한다.
2. IFC4 파일을 업로드한다(20MiB 이하). Worker가 검증·V0 저장·GLB 표시를 처리한다.
3. 한국어 요청을 입력한다. 예: `창가 파란 책상을 프로젝트 +X축 방향으로 1m 이동해 줘.` 좌표계를 확인하는 checkbox는 프로젝트 XY 기준을 알고 있을 때만 선택한다.
4. 실제 기준 IFC의 가구 목록과 Viewer에서 대상을 검토한다. Viewer 클릭도 후보 선택에 반영된다. 한 개를 명시적으로 확인해야 변경안이 생성된다.
5. 기준 Revision, GlobalId, 이동량과 좌표계를 다시 확인하고 **변경안 승인 및 실행**을 누른다. 대상 확인만으로는 Apply되지 않는다. 대상/변경안을 거절하거나 수정 요청을 새로 작성할 수 있다.
6. 자동 Worker가 IFC를 수정·검증하고 V1을 저장한다. 이전/현재 Viewer와 각각의 IFC 다운로드를 확인한다. 새로고침·API/Worker 재시작 후에도 Review·Proposal·Job은 DB에서 복원된다.

화면 오른쪽은 IFC +X축과 같지 않다. 주황 화살표는 프로젝트 +X, 초록은 +Y다. 표시용 GLB는 IFC에서 생성한 파생물이고 IFC 원본은 덮어쓰지 않는다.

고객 데이터가 없는 샘플:

```sh
CUDA_VISIBLE_DEVICES='' .conda/bin/python -B scripts/demo_fixture.py
```

생성되는 `var/demo/renovation.ifc`, `var/demo/renovation-rotated.ifc`에는 가구2개가 있다. 자동 생성·사람 미검수 fixture이며 기존 같은 이름의 파일은 보존한다.

## 종료·재시작·장애

```sh
.conda/bin/python -B scripts/internal.py stop api worker model
.conda/bin/python -B scripts/internal.py status
.conda/bin/python -B scripts/postgres.py stop
```

개별 재시작은 `stop worker api` 후 `start worker api`다. 모델 재시작은 `stop model` 후 `start model`이다. start는 소유 PID/start ticks가 살아 있으면 중복 시작하지 않는다. 종료는 Linux pidfd로 해당 프로세스를 고정하고 신원을 다시 확인한다. 타인 프로세스나 임의 PID를 종료하지 않는다. 현재 Python이 pidfd wrapper를 제공하지 않아 같은 Linux syscall을 사용한다. 지원되지 않는 kernel에서는 안전하지 않은 kill로 fallback하지 않는다.

Worker는 한 DB session advisory lock을 소유하며 idle0.5초로 대기한다. Stop은 현재 작업을 마친 뒤 끝날 수 있다. 10초 내 끝나지 않으면 `stopping`을 표시하며 강제 종료하지 않는다. stop 후 상태를 확인한다. 모델 guard는 최대12시간 후 자신의 model child group을 종료한다. 장시간 사용 시 모델 상태를 확인하고 다시 시작한다.

| Job | 논리 제한 | 재시도 |
|---|---:|---|
| IMPORT_IFC | 120초 | 없음 |
| ANALYZE | 60초, HTTP client50초 | model unavailable만1회 |
| CREATE_PROPOSAL | 30초 | 없음 |
| APPLY | 120초 | 자동 재실행 없음 |
| BUILD_VIEWER | 120초 | 없음 |

대기 Job만 취소 가능하다. Native hard timeout과 RUNNING 취소는 미지원이다. 논리 제한 이후 결과는 공개하지 않는다. 재시작 시 running은 `interrupted/recovery_required`가 되며 자동 재실행하지 않는다. 운영 화면의 Project/Job/Review/Execution/Revision ID와 오류 코드를 확인한다. 이미 committed인지 불확실한 Apply는 기존 Head와 immutable ExecutionIntent를 먼저 조사한다.

`var/run/internal-services.json`은 소유 서비스 식별 정보, `var/logs/`는 실행 로그, `var/reports/rtx-model.json`은 GPU budget/자기 자식 listener 관측이다. 로그에는 사용자 요청·모델 비공개 추론·credential을 넣지 않는다. access/request/stats 로그를 껐고 각 서비스 시작 로그를 분리한다. 새 API/Worker/model stdout·stderr 로그와 RTX child 로그는 파일당16MiB까지 보존하고 이후 출력은 drain/discard한다. 저장 한계 표시는 파일 끝에 남기며 기존 바이트를 덮어쓰거나 삭제하지 않는다. 반복 재시작의 누적 로그·기존 PostgreSQL 로그·DB·캐시 전체 용량의 quota는 아니므로 운영 화면에서 여유를 확인한다. 기존 로그·IFC·DB·orphan은 자동 삭제하지 않는다. 업로드20MiB/GLB100MiB 제한은 전체 저장소 quota가 아니다. 운영 화면의 저장 용량은 DB에 등록된 metadata 합계와 filesystem 여유이며 모든 파일의 실시간 checksum 검사는 아니다. 파일 다운로드/Apply는 checksum을 검증한다.

PostgreSQL transaction은 IFC 파일을 포함하지 않는다. 검증된 output artifact를 no-clobber+fsync로 확정한 뒤 같은 Worker 연결의 transaction에서 Revision/head/intent/Review/Job을 공개한다. DB commit 실패의 미연결 artifact는 보존되며 자동 정리하지 않는다. DB는 기존001 SQL을 바꾸지 않고002 migration을 추가했다. 기존001 ledger에는 checksum이 없었으므로 최초 기록과 이후 mismatch 거절을 구분한다.

## 새 checkout의 환경 재현

사용 가능한 Conda executable로 `.conda`/`.conda-vllm`을 만들되 기존 환경을 삭제하지 않는다. 먼저 필요한 공간을 확인한다. 이번 설치 후 여유 약327GiB가 관측됐으며 미래 여유를 보장하지 않는다. GPU packages/모델은 backend와 분리한다.

```sh
export CONDA_PKGS_DIRS="$(git rev-parse --show-toplevel)/NeuroBuild_v2/var/cache/conda/pkgs"
conda create --yes --prefix .conda --file requirements/backend-linux-64.conda.lock
.conda/bin/python -m pip install --require-hashes --no-deps -r requirements/backend-linux-64.pip.lock
.conda/bin/python -m pip install --require-hashes --no-deps -r requirements/web-linux-64.pip.lock
.conda/bin/python -m pip install --no-build-isolation --no-deps -e .
conda create --yes --prefix .conda-vllm --file runtime/rtx5090/python-linux-64.conda.lock
.conda-vllm/bin/python -m pip install --require-hashes --no-deps -r runtime/rtx5090/model-runtime.lock
.conda/bin/python -B scripts/download_model.py runtime/models/qwen3-4b-instruct-2507.json
.conda/bin/python -B scripts/bootstrap_web.py
export PATH="$(git rev-parse --show-toplevel)/NeuroBuild_v2/var/tools/node-v22.20.0-linux-x64/bin:$PATH"
npm --prefix web ci --ignore-scripts
npm --prefix web run build
PLAYWRIGHT_BROWSERS_PATH="$(git rev-parse --show-toplevel)/NeuroBuild_v2/var/browsers" .conda/bin/python -m playwright install chromium
```

Node archive SHA256, npm lock, Python/Conda/artifact hashes는 repository에 있다. Browser Chromium153은 Playwright1.63과 함께 설치한다. 시스템 Python/driver/CUDA/global npm/pip --user는 변경하지 않는다. RTX loader는 model child에만 Conda lib 경로를 적용하고 FlashInfer sampler의 SM120 startup 오류를 피하기 위해 공식 PyTorch sampler 경로를 명시했다. 모델·prompt·parser 품질 기준을 바꾸지 않았다.

## 검증 재현

```sh
export NEUROBUILD_TEST_DSN="$(.conda/bin/python -B scripts/postgres.py dsn)"
CUDA_VISIBLE_DEVICES='' .conda/bin/python -B -m unittest discover -s tests -q
CUDA_VISIBLE_DEVICES='' .conda/bin/python -B scripts/browser_acceptance.py
CUDA_VISIBLE_DEVICES='' .conda/bin/python -B scripts/check_repository_secrets.py --staged
```

브라우저 acceptance는 실제 실행 중인 local4B를 사용한다. 별도 schema와 `var/browser-acceptance/<run-id>/`를 만들고 fixture API/Worker만 시작·종료한다. 개인정보/실제 고객 IFC를 사용하지 않는다. `--suite basic|failures|selection`으로 관련 경계만 검사할 수 있다. Failure suite는 격리 Worker의 endpoint를 닫힌 loopback port로 바꾸고 자신의 fixture Worker만 강제 종료한다. 모델 server와 기존 사용자 DB는 삭제하지 않는다. 브라우저 WebGL은 CPU software renderer를 사용해 GPU0을 쓰지 않는다.

실제 A100 실행은 이번 검증에 포함하지 않았다. A100 profile/runtime 문서의14B/cu118 표기는 과거 checkpoint이며 이번 RTX4B 완료의 증거가 아니다. 공통 Application을 유지하되 A100에서 모델·runtime·browser까지 현장 검증하기 전 양 서버 완료로 표현하지 않는다. 현재 결과는 내부 기술 MVP이며 Product MVP·고객 Pilot·상용 운영·구조/법규/충돌 안전 보장이 아니다.
