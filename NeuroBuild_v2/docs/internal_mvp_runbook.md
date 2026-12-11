# NeuroBuild 서버 운영·브라우저 사용 안내

아래는 repository의 `NeuroBuild_v2/`에서 실행한다. RTX5090은 physical GPU1만 사용하며 API/모델은 loopback, PostgreSQL은 project 소유 Unix socket이다. 설치·서비스·데이터는 사용자 권한과 project 내부 경로만 사용한다.

2026-09-29 KST 사용자 준비 확인: 기존 사용자용8000 서비스에서 로그인, 샘플 upload, 실제4B 요청1건, 대상 확인, 별도 승인, V1/Viewer/download까지 새로 확인했다. 서버 서비스는 실행한 상태로 유지했다. 로컬 PC의 포트 포워딩과 브라우저 조작은 아래 절차로 사용자가 수행한다. 새로운 기능·Phase·패키지 설치·코드 변경은 없다.

## 현재 서버에서 시작·접속

```sh
cd /home/eys632/NeuroBuild/NeuroBuild_v2
.conda/bin/python -B scripts/internal.py start model worker api
.conda/bin/python -B scripts/internal.py status
```

현재 서버의 실제 경로다. 다른 checkout에서는 project 경로만 맞춘다. 별도 conda activate나 sudo가 필요 없다. **start 한 번이 private PostgreSQL도 먼저 시작**한다. 정상 실행 중인 model/worker/api는 `already running`으로 재사용한다. start의 `running: true`는 프로세스 생존이며 모델 READY/전체 연결은 다음 상태 확인으로 구분한다. start가 실패했을 때 같은 서버를 무작정 여러 번 띄우지 않는다.

이 서버는 초기화·인증 파일이 이미 준비되어 있어 매번 init할 필요가 없다. 최초 구성만 `.conda/bin/python -B scripts/internal.py init`을 사용한다. init은 기존 cluster/schema/auth/data를 보존하며 최초 인증 파일을0600으로 만든다. 로그인은 **비밀번호 하나**이며 별도 사용자명은 없다. VS Code Remote SSH에서 `var/private/operator-login.txt`를 개인적으로 열어 확인하고 로그인 입력란에만 사용한다. 소스·채팅·URL·공유 로그에 복사하지 않는다. 이 파일을 삭제해 비밀번호를 재생성하지 않는다.

## 상태 확인

```sh
.conda/bin/python -B scripts/internal.py status
.conda/bin/python -B scripts/postgres.py status
curl --noproxy '*' --fail --silent --show-error --max-time 5 --output /dev/null --write-out '%{http_code}\n' http://127.0.0.1:8000/
curl --noproxy '*' --fail --silent --show-error --max-time 5 --output /dev/null --write-out '%{http_code}\n' http://127.0.0.1:8003/health
nvidia-smi -i 1 --query-gpu=index,name,memory.total,memory.free,utilization.gpu --format=csv,noheader
```

| 확인 위치 | 정상 상태 | 의미 |
|---|---|---|
| internal.py status | model/worker/api 모두 `running: true` | 이 project가 관리하는 각 프로세스 생존 |
| postgres.py status | `server is running` | project PostgreSQL 실행 |
| 두 curl 명령 | 각각 `200` | 웹 페이지와 모델 health 응답 |
| 로그인 후 **운영 상태** | api/db/model=`ready`, worker=`running` | 실제 API가 DB/model에 연결되고 DB Worker lock이 유지됨 |
| 운영 상태의 model/profile | Qwen/Qwen3-4B-Instruct-2507 / rtx5090 | 현재 선택한 서비스 설정 |
| 실제 자연어 요청 후 대상 확인 표시 | 해석된 대상, X1m/Y0m | 실제 LLM 추론·Analyze Worker 경로 확인 |

API/Web은127.0.0.1:8000, 모델은127.0.0.1:8003이다. DB55432는 TCP 포트가 아니라 `var/run/postgresql`의 private Unix socket 설정이다. 모델/DB 포트를 브라우저에 포워딩하지 않는다. GPU 확인 명령은 **1번만** 조회한다. GPU 사용률은 요청 사이에0%여도 정상이며 free VRAM만으로 추론 성공을 판단하지 않는다. 모델 자식은 `CUDA_VISIBLE_DEVICES=1`, 내부 logical cuda:0으로 실행한다. GPU0을 조회·선택·fallback하지 않는다.

## 로컬 PC에서 웹페이지 접속

VS Code Remote SSH의 Ports에서 **8000을 비공개 로컬 포워딩**하고 `http://127.0.0.1:8000` 또는 `http://localhost:8000`으로 접속한다. 모델8003은 브라우저 포워딩이 필요 없다. 터미널 SSH를 사용한다면 로컬 컴퓨터에서 다음처럼 연결한다.

VS Code 아래 패널의 **Ports → Forward a Port → 8000**을 선택한다. Local Address가127.0.0.1:8000 또는 localhost:8000인지 확인하고 로컬 PC 브라우저에서 연다. 자동으로 다른 로컬 port가 지정됐으면 local port를8000으로 맞춘다. 공개 포워딩을 켜지 않는다. PC의8000을 다른 앱이 사용 중이면 그 앱/기존 터널부터 확인하며 서버의 타인 프로세스를 종료하지 않는다.

```sh
ssh -N -L 127.0.0.1:8000:127.0.0.1:8000 <기존-SSH-host-alias>
```

외부 공개·0.0.0.0·방화벽 변경은 지원 절차에 포함하지 않는다. 다른 로컬 포트가 필요하면 서버 `NEUROBUILD_API_PORT`와 터널의 양쪽 port를 동일하게 맞춘다. Origin/Host는 해당 port의127.0.0.1/localhost만 허용한다. 임의 tunnel 공개 도메인은 허용하지 않는다.

모델 startup은 weight와 kernel 준비 시간이 필요하다. 운영 상태에서 모델·Worker를 확인하고 요청한다. 첫 설치 직후 client probe에서50초 timeout이 관측됐고 이후 실제 browser 실행은 통과했다. 별도 model 재시작 후 첫 Requirement 응답 READY도2.322초에 확인했다. 최초 timeout 원인은 확정하지 않았다. timeout이 성공을 뜻하지 않으며 실패 Job의 IFC Head는 바뀌지 않는다. 같은 Apply를 임의 재실행하지 않는다.

## 실제 사용자 흐름

**권장 샘플을 PC로 받는 가장 짧은 방법:** 로그인 후 project 목록의 `사용 준비 확인 20260928T172133Z-792f958a`를 선택하고, 왼쪽 **V0 IFC 다운로드 ↓**를 누른다. 이 파일은 서버의 `var/demo/renovation.ifc`와 byte가 같은 가구2개 synthetic 샘플이다. 이 준비 확인 project는 이미 V1까지 완료했으므로 처음부터 시험할 때는 아래처럼 **새 project**를 만든다. 별도 SFTP나 고객 데이터가 필요 없다.

1. 로그인 후 프로젝트를 만들거나 선택한다.
2. 새 project에 앞서 PC로 다운로드한 V0 IFC를 업로드한다(20MiB 이하). 브라우저의 파일 선택창은 **로컬 PC 파일**을 읽으므로 서버 경로를 그대로 입력하지 않는다. Worker가 검증·V0 저장·GLB 표시를 처리한다. V0와 가구2개가 보일 때까지 기다린다.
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

### 어디까지 가야 정상인가

| 도달한 단계 | 확인한 기능 |
|---|---|
| 로그인·Project 생성 | Web/API·인증·DB 저장 |
| 업로드 후 V0와 두 객체 표시 | Import Worker·IFC 읽기/검증·Revision/Artifact·Viewer 변환 |
| 자연어 해석 후 실제 후보와 이동량 표시 | 실제 LLM 추론·Analyze Job·Review 저장 |
| 대상 확인 후 Proposal, 아직 V0 | Create Job·대상 확인과 Apply 승인 분리 |
| 별도 승인 후 APPLY 완료·V1 | Worker·IFC Engine 수정/validation·새 Revision commit |
| V0/V1 두 Viewer와 IFC 다운로드 | 전체 사용자 흐름 완료 |

요청은 `창가 파란 책상을 프로젝트 +X축 방향으로 1m 이동해 줘.`를 그대로 사용한다. Proposal에서 선택한 책상, 기준 V0, **X1m/Y0m**를 확인한다. 대상 확인만 눌렀을 때 V0가 유지되어야 한다. 별도 승인 후 대상만 +X1m 움직이고 다른 객체는 유지되어야 한다. 모델이 추가 확인을 요청하거나 미지원으로 해석하면 내용을 검토하고 승인하지 않는다. 현재 범위는 IFC4의 가구1개/같은 층/상대 XY 이동이며 벽·문·창·Z·회전·크기 변경은 지원하지 않는다.

## 종료·재시작·장애

```sh
.conda/bin/python -B scripts/internal.py stop api worker model
.conda/bin/python -B scripts/internal.py status
.conda/bin/python -B scripts/postgres.py stop
.conda/bin/python -B scripts/postgres.py status
```

먼저 사용 중인 요청이 끝났는지 확인한다. `internal.py status`에서 세 서비스 모두 `running: false`, PostgreSQL status에서 `no server running` 또는 stopped가 정상이다. PostgreSQL이 종료된 상태의 status 명령은 exit code가0이 아닐 수 있다. `stopping`이 보이면 아직 종료 중이므로 DB를 내리지 말고 서비스 상태를 다시 확인한다. 다른 사용자의 프로세스를 찾거나 전체 Python/GPU 프로세스를 일괄 kill하지 않는다.

개별 재시작은 `stop worker api` 후 `start worker api`다. 모델 재시작은 `stop model` 후 `start model`이다. start는 소유 PID/start ticks가 살아 있으면 중복 시작하지 않는다. 종료는 Linux pidfd로 해당 프로세스를 고정하고 신원을 다시 확인한다. 타인 프로세스나 임의 PID를 종료하지 않는다. 현재 Python이 pidfd wrapper를 제공하지 않아 같은 Linux syscall을 사용한다. 지원되지 않는 kernel에서는 안전하지 않은 kill로 fallback하지 않는다.

Worker는 한 DB session advisory lock을 소유하며 idle0.5초로 대기한다. Stop은 현재 작업을 마친 뒤 끝날 수 있다. 10초 내 끝나지 않으면 `stopping`을 표시하며 강제 종료하지 않는다. stop 후 상태를 확인한다. 모델 guard는 최대12시간 후 자신의 model child group을 종료한다. 장시간 사용 시 모델 상태를 확인하고 다시 시작한다.

### 재부팅·SSH 재연결 후

서버에 다시 SSH로 접속해 위 project directory로 이동한 뒤 `internal.py start model worker api`와 상태 확인을 반복한다. SSH 연결이 끊겨도 서비스가 남아 있을 수 있으므로 먼저 확인하고 재사용한다. 재부팅 후에는 자동 부팅 서비스가 없으므로 start가 필요하다. 기존 `var/postgres`, `var/artifacts`, `var/viewers`, `var/private`와 review/job 데이터는 그대로 둔다. 재설치/initdb/DB 삭제 없이 저장된 Project/Revision을 다시 열 수 있다. VS Code의8000 포워딩도 다시 확인한다.

### 오류가 날 때

| 증상 | 안전한 확인·조치 |
|---|---|
| model unavailable/종료 | status와 model health를 확인한다. 중단된 상태면 `.conda/bin/python -B scripts/internal.py start model`을 실행하고 준비를 기다린다. 프로세스는 살아 있는데 health가 계속 실패하면 `var/reports/rtx-model.json`, `var/logs/rtx-model.log`의 오류 코드를 확인한다. startup 중 중복 실행하지 않는다. |
| Worker stopped/queued가 진행되지 않음 | DB가 ready인지 확인한 뒤 `.conda/bin/python -B scripts/internal.py start worker`를 실행한다. `WORKER_ALREADY_RUNNING`이면 이미 DB lock을 가진 Worker가 있으므로 새 Worker를 더 시작하지 않는다. |
| API 페이지에 접속 불가 | 서버의8000 curl부터 확인한다. 서버200인데 PC에서 실패하면 Remote SSH 연결·비공개 포워딩·로컬8000 주소를 확인한다. API 자체가 멈췄다면 `.conda/bin/python -B scripts/internal.py start api`를 사용한다. |
| 로그인 실패/403 | private credential 파일의 현재 비밀번호, localhost/127.0.0.1:8000 주소를 확인하고 새로고침 후 로그인한다. credential 파일·DB를 지우거나 Host/Origin/CSRF 검사를 끄지 않는다. |
| port가 이미 사용 중 | managed 서비스가 정상 실행 중이면 재사용한다. 그렇지 않으면 `var/run/internal-services.json`의 해당 서비스 로그 경로를 확인한다. 정체가 다른 프로세스를 종료하거나0.0.0.0으로 우회하지 않는다. PC의 local port 자동 변경도 점검한다. |
| GPU1 VRAM 부족/guard BLOCKED | 위 GPU1 조회와 `var/reports/rtx-model.json`의 reason을 확인한다. 자원이 확보된 뒤 start model을 다시 실행한다. 기존 모델이 실행 중일 때의 free 값과 새 모델 전체 startup에 필요한 여유는 다르다. 안전 margin을 임의로 낮추거나 GPU0/타인 프로세스를 사용하지 않는다. |
| DB unavailable | `.conda/bin/python -B scripts/postgres.py status` 확인 후 중단됐다면 `.conda/bin/python -B scripts/postgres.py start`를 사용한다. 기존 DATA를 삭제하거나 새 cluster로 덮어쓰지 않는다. |
| interrupted / recovery_required | 해당 Job·Project·Proposal·Revision/Execution ID를 기록하고 현재 Head와 V0/V1을 확인한다. 불확실한 Apply를 자동 복구하거나 새 승인으로 다시 실행하지 않는다. 이미 commit됐는지 판단할 수 없으면 자료를 보존하고 점검을 요청한다. |

**Apply 재실행 금지 상황:** 승인 뒤 통신이 끊겼거나 Worker가 중단되어 결과가 불확실한 경우, 이미 V1/성공 Job이 있는 경우, stale Proposal 또는 recovery_required가 표시된 경우다. 페이지를 새로고침해 서버 상태부터 확인한다. 대기 취소만 지원하며 RUNNING 취소와 native 연산 강제 timeout은 지원하지 않는다.

| Job | 논리 제한 | 재시도 |
|---|---:|---|
| IMPORT_IFC | 120초 | 없음 |
| ANALYZE | 60초, HTTP client50초 | model unavailable만1회 |
| CREATE_PROPOSAL | 30초 | 없음 |
| APPLY | 120초 | 자동 재실행 없음 |
| BUILD_VIEWER | 120초 | 없음 |

대기 Job만 취소 가능하다. Native hard timeout과 RUNNING 취소는 미지원이다. 논리 제한 이후 결과는 공개하지 않는다. 재시작 시 running은 `interrupted/recovery_required`가 되며 자동 재실행하지 않는다. 운영 화면의 Project/Job/Review/Execution/Revision ID와 오류 코드를 확인한다. 이미 committed인지 불확실한 Apply는 기존 Head와 immutable ExecutionIntent를 먼저 조사한다.

`var/run/internal-services.json`은 소유 서비스 식별 정보, `var/logs/`는 실행 로그, `var/reports/rtx-model.json`은 GPU budget/자기 자식 listener 관측이다. 로그에는 사용자 요청·모델 비공개 추론·credential을 넣지 않는다. access/request/stats 로그를 껐고 각 서비스 시작 로그를 분리한다. 새 API/Worker/model stdout·stderr 로그와 RTX child 로그는 파일당16MiB까지 보존하고 이후 출력은 drain/discard한다. 저장 한계 표시는 파일 끝에 남기며 기존 바이트를 덮어쓰거나 삭제하지 않는다. 반복 재시작의 누적 로그·기존 PostgreSQL 로그·DB·캐시 전체 용량의 quota는 아니므로 운영 화면에서 여유를 확인한다. 기존 로그·IFC·DB·orphan은 자동 삭제하지 않는다. 업로드20MiB/GLB100MiB 제한은 전체 저장소 quota가 아니다. 운영 화면의 저장 용량은 DB에 등록된 metadata 합계와 filesystem 여유이며 모든 파일의 실시간 checksum 검사는 아니다. 파일 다운로드/Apply는 checksum을 검증한다.

운영자가 DB/IFC/미연결 artifact를 직접 정리할 필요는 없다. 저장/복구 설계는 [최종 검증 보고](reports/phase11_report.md)에 있으며 기존 원본과 Revision을 덮어쓰지 않는다.

## 개발자 참고: 새 checkout의 환경 재현

현재 서버에서 웹을 사용하는 데 아래 재설치나 전체 테스트는 필요하지 않다.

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
