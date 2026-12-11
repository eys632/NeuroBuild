# NeuroBuild_v2 실행 기록

## 2026-09-29 02:20~02:22 KST — 기존 사용자용 서비스 실시간 준비 확인

- 첨부 요청에 따라 기능 확장/새 Phase/대규모 테스트 없이 현재 서비스를 점검했다. Git root `/home/eys632/NeuroBuild`, project `NeuroBuild_v2`, clean v2/a2497b39ae773a1f501b8775ab8a0edcf199483a. 현재 전역 AGENTS 부재, project 지침/상태/실행 script를 대조했다.
- `internal.py status`와 `postgres.py status`: 기존 model/worker/api/privatePG 살아 있음. `internal.py start model worker api`: 세 서비스 모두 already running, 중복 생성 없음. `postgres.py start` 재사용, `demo_fixture.py` 두 기존 IFC 보존 응답.
- `curl --noproxy '*' --fail --silent --show-error --max-time 5 --output /dev/null --write-out '%{http_code}\n'`로8000 `/`와8003 `/health` 각각200. httpx trust_env=False로 JS/CSS200, 실제 private file 기반 로그인200, 운영 API ready/api/db/model와 running/worker를 확인했다. password/session은 메모리에서만 사용하고 출력하지 않았다. private 두 파일0600, frontend dist와 demo두파일 존재 확인.
- `/v1/models`가 실제 loaded Qwen3-4B pinned cdbee75f… path/alias neurobuild-local/context4096을 반환했다. 설치 metadata Python3.12.14/vLLM0.29.0+cu129/Torch2.13.0+cu129 확인. 허용 GPU1만 조회 total32607MiB/free17027MiB/util0%; guard의 owned child PID170030 환경에서 CUDA_VISIBLE_DEVICES=1만 선택해 확인했고127.0.0.1 listeners를 대조했다. 다른 환경변수·타인 프로세스·GPU0은 조사하지 않았다.
- 실제 사용자용8000/기존 DB schema/기존 Worker를 대상으로 synthetic smoke1건 실행. 기존 Acceptance의 개별 UI/helper를 재사용했으며 suite/run/fixture service management는 호출하지 않았다. Chromium software WebGL, 실제 private 로그인 → 기존 demo IFC upload → 실제4B 요청1건 → Target → 별도 Approval → 자동 Apply/Viewer → V0/V1 download까지 PASS. Analyze 요청부터 대상 review까지1.984s, Import/Analyze/Create/Apply/Viewer 총6Job succeeded. 원본 byte/비대상/rotation 보존과 target world+X1m 검증. Screenshot도 시각 확인했다.
- 남긴 synthetic project `9423d8d0-a0e8-4c88-aa1e-14ac7932110b` / `사용 준비 확인 20260928T172133Z-792f958a`, V0 eba75a98-bf38-434c-81cd-30b83a8f3b1e, V1 dd32e88c-fd95-42af-8238-c6f7081049a3. 사용자가 V0를 브라우저로 내려받고 새 project에서 직접 시험할 수 있다. 과거 사용자 데이터 수정/삭제 없음.
- 증거는 ignored `var/user-session-check/20260928T172133Z-792f958a/report.json`과 `user-session.png`. 실제 PC의 SSH forwarding/browser 조작을 대신 수행했다고 주장하지 않는다. 테스트 브라우저만 닫고 사용자용 서버4개는 유지했다. 새 code/package/runtime/GPU/model 변경은 없으며 전체468/12suite 반복 없음.
- 기존 사용자 안내 `docs/internal_mvp_runbook.md`에 실제 시작/상태/curl/GPU1 확인/포워딩·로그인/PC샘플다운로드/단계별 성공 조건/종료/재부팅/장애 대응을 보완했다. 일상 사용에서 재설치/전체 평가를 요구하지 않는다. 종료 명령은 동일 코드의 이전 실측 경로이며 이번에는 직접 사용을 위해 서비스를 내리지 않았다. 문서만 검토·secret 검사·commit/push한다.

## 2026-09-29 — 최종 구현 checkpoint 원격 확인

- 전체 index2042개 secret 검사: findings0/errors0/missing0. `git diff --cached --check` PASS. 명시 stage28개는 source/test/config/lock 안내/문서/synthetic 요약만 포함했고 환경·weight·DB·IFC·secret·스크린샷·raw log는 제외했다.
- `Verify the RTX renovation browser MVP and harden owned service lifecycle` → **44baba2a483ed9b1c340c529ee5ab432fcb5b202**. `git push origin v2` 성공(057f6af→44baba2), `git ls-remote --heads origin v2`와 local HEAD 일치, `git status --short --branch` clean 확인.
- 최종468개/12case 검증 코드89파일과 증거9파일의 SHA256 일치, 변경 Markdown 상대링크 누락0 확인. 이후 변경은 완료 상태/commit 연결 문서와 evidence metadata뿐이며 코드·dependency·runtime 설정을 바꾸지 않는다. 동일 테스트를 재실행하지 않는다.
- Phase11 완료 보고와 runbook을 사용자에게 전달하고 이 자율 범위를 종료한다. Public/Pilot/Product 확장이나 모델 비교를 자동으로 시작하지 않는다. 사용자 서비스는 실행 중이고 fixture 서비스0이며 상태 조회/종료는 runbook에 명시했다.

## 2026-09-29 — 실제 브라우저 통합 완료와 최종 안정화

- checkpoint `057f6af7b5bbc67a8eb94eaab522d1e99292f69f` 생성 후 `git push origin v2` 성공, `git ls-remote --heads origin v2` hash 일치 확인. 당시 전체 index2032개 secret scanner findings0/errors0. 이후 안정화 변경만 추가했다.
- RTX 첫 startup의 SQLite/ICU ABI는 child-only LD_LIBRARY_PATH로 수정. 다음 FlashInfer sampler SM120 오류는 공식 VLLM_USE_FLASHINFER_SAMPLER=0으로 수정했다. 이후 model alias/API/EngineCore owned listener loopback와 실제 inference 확인. GPU0 미조회. 최초 client50초 timeout은 실패로 남겼고 원인은 확정하지 않았다. 별도 model 재시작 후 첫 READY2.322초 관측.
- browser 첫 run95fb8653147e4e098e27d071ae4dbfa6는 basic을 통과한 뒤 Conda Python pidfd wrapper 부재로 restart/cleanup 실패. Linux pidfd syscall helper로 수정 후 해당 fixture API/Worker를 안전하게 종료했다. identity mismatch가 타인 PID를 signal하지 않는 단위 검증 추가.
- 분리 browser suite basic677dff7eb436432b88bb3f4a0a84d6a5(4case), failures7a95ac28ffa74d45a69af2209e112144(7case), selection16c892ae309649be81ee1395877f9c56(1case) PASS. selection 직전 runeb17d77ab9bd4acd993d8b136d0e781c는 화면 poll 전에 click하여 FAIL; 실제 후보가 보일 때까지 기다리도록 harness만 수정했다. 실패 run/fixture 데이터 보존.
- Proposal ID 추적 연결, owned process 종료, occupied model endpoint 거절,16MiB bounded log 추가. bounded log 통합 때 model dispatch mask 누락을 guard가 CUDA_MASK_MISMATCH로 GPU 실행 전 거절. explicit GPU1 mask와 재발 테스트 추가 후 fresh5sample resource gate로 정상 재시작했다. 기존 process/log/data는 삭제하지 않았다.
- 최종 `CUDA_VISIBLE_DEVICES='' NEUROBUILD_TEST_DSN=<private socket DSN> .conda/bin/python -B -m unittest discover -s tests -q` → **468/468 PASS, skip0,17.560s**, `var/final-regression-v2.log`. 직전467PASS는 마지막 mask 테스트 전 기록이며 최종 결과로 대체한다. FastAPI TestClient의 httpx deprecation warning1은 통과와 별도로 기록한다.
- `PATH=<project Node22>/bin:$PATH npm --prefix web run build` → TypeScript/Vite PASS,22modules, bundle875.58kB(크기 warning). 이미 설치한 backend/model 각각 pip check PASS, npm audit0. 동일 dependency 검사를 불필요하게 반복하지 않았다.
- `CUDA_VISIBLE_DEVICES='' .conda/bin/python -B scripts/browser_acceptance.py --suite all` → **12/12 PASS**, run92daccdcb3cd4c11affcb51df133ae0b, KST00:11:19~00:12:41. 실제 model/Worker/PG/IFC/headless Chromium, software WebGL. 원본 download byte/checksum, world delta+X1m, 비대상/회전 보존, revision/GLB mapping, 승인 분리, stale/duplicate/restart/failure/reject 검증. Rotated-Restart screenshot 시각 검토. `var/browser-final.log` 및 해당 run report/screenshots 보존.
- 최종 인증된 실제 API 운영 snapshot: api/db/model ready, worker running, profile rtx5090/4B; free349967515648bytes 관측. 모든 `var/browser-acceptance/*/run/internal-services.json`의 owned PID/start ticks 확인 → active fixture 서비스0. 사용자용 API/Worker/model/private PG만 유지. 비밀번호·session값은 출력하지 않았다.
- 공개 증거는 `evaluations/browser_mvp/final_verification.json`에 synthetic 결과와89개 코드/재현 파일 SHA256, 로컬 로그·스크린샷 checksum만 기록했다. 모델 guard snapshot은 aggregate peak15068MiB/min-free17027MiB 관측이며 모델 단독 상한을 주장하지 않는다. 실제 사용자 IFC/secret/raw 외부응답 미커밋.
- Phase9/10/11와 실행/최종 보고 문서 정리. Architecture/security/cross-server 자체 review는 Phase11에 기록. A100 NOT_RUN, 모델 품질 NOT_HUMAN_VERIFIED, Product MVP/Pilot 미완료 유지. 최종 index/diff 검토와 normal commit/push/remote 확인을 다음 checkpoint로 남긴다.

## 2026-09-28 — Durable/API/Viewer 구현 및 RTX runtime 복원

- backend explicit Conda lock + hash pip lock + editable install 성공. `scripts/postgres.py init/start`로 이 checkout 소유 cluster를 생성했고 TCP 없이 private socket 사용. 초기 서비스/8000·8003·3000 조회에서 기존 project 서비스 없음.
- baseline `CUDA_VISIBLE_DEVICES='' NEUROBUILD_TEST_DSN=<private socket DSN> .conda/bin/python -B -m unittest discover -s tests -q`: 444개,443 PASS/별도 model runtime 부재 probe1 skip.
- migration002와 기존 Workflow repository buffer/Revision publication hook 연결. 단일 DB session advisory lock, 원자 claim, deadline 실패 rollback, 연결 상실 fencing, 영속 human responses/duplicate/stale/불변성 테스트 추가. 기존 migration001 내용은 보존했다.
- API 통합4개, durable12개, GLB3개 추가. 중간 전체456개 실행은 model 환경 생성 직후 Torch 설치 전 probe1만 FAIL. 설치 후460/460 PASS, 이후 viewer/guard를 포함한463/463 PASS (`var/pre-browser-regression.log`,15.867s). Native GPU 미실행 상태의 regression이며 model quality는 증명하지 않는다.
- 공식 vLLM0.29.0+cu129 wheel과 PyTorch cu129 index로 `.conda-vllm` 설치. Python3.12.14/Torch2.13.0+cu129/vLLM0.29 확인. pip report 중3개 누락 wheel hash는 pip download로 동일 artifact를 받아 산출; urllib 직접 요청403은 우회 인증 없이 pip의 정상 cached/download 경로로 해결. 195개 pinned public artifact lock 작성.
- Qwen3-4B-Instruct-2507 revision cdbee75f17c01a7cc42f958dc650907174af0554의 기존 manifest12개 size/SHA256 일치. GPU0 접근/모델 후보 비교 없음.
- Node22.20.0 공식 SHA256 확인 후 var/tools 설치, npm31개/감사 취약점0, TypeScript build 최초 CSS 선언 오류는 vite/client 타입 선언으로 해결. build 성공, 단일 Three bundle 크기 경고는 성능 최적화 backlog다.
- `scripts/internal.py init/start model worker api`: private auth 파일 생성(값 미출력), API/Worker 기동. RTX guard GPU1 preflight5회 free32095MiB/util0%, safety margin6419MiB/예산25676MiB, 예상peak16000MiB. 첫 모델 시작은 시스템 libstdc++/Conda ICU ABI 충돌로 실패; model child 전용 LD_LIBRARY_PATH 설정 후 CUDA 숨긴 import 검증 PASS, fresh preflight로 재시작 중.
- 현재 브라우저 acceptance와 GPU inference는 아직 PASS로 선언하지 않는다. 서비스 PID는 var/run/internal-services.json, 모델 상태는 var/reports/rtx-model.json, 원시 로그/인증/weight/DB는 Git ignored var 아래 유지한다.

## 2026-09-28 — RTX5090 재개 및 checkout 차이 확인

- 첨부 사용자 실행 지시를 읽고 Phase별 승인 대기 해제, 제품 내부 두 승인 유지, GPU1/loopback/원본 보존 경계를 확인했다.
- 이전 `/home/eys632/NeuroBuild_v2`는 없음. 실제 project `/home/eys632/NeuroBuild/NeuroBuild_v2`, Git root 부모, clean `v2`와 원격 `9aff1f07442032b2bb2ef85ff2a4329750b34117` 일치. remote branch main/backup은 변경하지 않았다.
- `git log --all`의 Phase7 문서/구현 경로 및 phase7/durable/vertical-slice 제목 조회 결과 없음. 현재 Workflow의 메모리 review와 `001_initial.sql`만 확인. 443개 과거 보고를 현재 테스트로 기재하지 않는다.
- 프로젝트 Backend/model 환경과 var 미존재. 시스템 Python3.10.12, 기존 사용자 Anaconda25.11.1은 조회만 했다. 프로젝트 root 디스크 여유352GiB 확인. Backend dependency는 기존 lock에서 재현할 계획이며 base/시스템 설치는 하지 않는다.
- 허용 GPU1만 조회: RTX5090 UUID GPU-04ad4b8d-cccd-4815-f53f-fadd5b33ad1b, total32607MiB/free32095MiB/util0%. 아직 모델 미기동이며 실제 시작 직전에 다시 점검한다. GPU0 미조회.
- 기존 모델 후보 비교/평가를 반복하지 않는다. 4B pinned manifest와 기존 업무 검증 코드를 유지하며 필요한 실행 기반을 보완한다. 상세 진행은 STATUS 상단을 따른다.

Timezone: Asia/Seoul (UTC+09:00). command/관측 결과/수정/실패를 기록하며 chain-of-thought와 인증 비밀은 저장하지 않는다. 분 단위 시각을 관측하지 않은 작업은 임의로 만들지 않는다.

## 2026-09-19 — 기존 Phase 0 검증과 Git author blocker

- 기존 foundation 신규 파일은 22개였다. `git diff --cached --check`는 exit 0/출력 없음으로 통과했고 `git diff --cached --name-status`는 모두 `A`였다. 변경량은 1,504줄 추가였다.
- `git diff --cached --stat` 및 파일 경로 검토에서 기존 `NeuroBuild_v1/`, 중첩 `NeuroBuild_v2/` 수정이 없었다. 환경/weight/cache/DB/runtime artifact는 신규 staged 파일에 없었다.
- staged `.gitignore`는 `.conda/`, `.conda-vllm/`, `.venv/`, `/var/`, secret/weight/artifact 등을 제외했다. `configs/runtime.env.example`은 localhost 예제와 빈 model ID를 담았다. 일반 token/private-key 패턴 검사에서 일치가 없었으며 완전한 secret 탐지 보장을 뜻하지 않는다.
- Git author와 author/committer 환경변수가 없음을 확인한 시점에는 최신 사용자 즉시 실행 지침에 따라 author만 요청하고 중단했다. author를 추측하여 commit하지 않았다.
- 기존 `docs/phase0_report.md`에는 runtime info smoke 13건, JSON profile 3개, seed 20개/10개 분류/고유 ID, Python syntax, 문서 링크, ignore 경로 11개 검증 결과가 기록되어 있다. 이 로그에서는 이를 **이전 보고의 결과**로 참조하며 위 read-only 재검토 중 모두 다시 실행했다고 기록하지 않는다.

## 2026-09-19 23:05:40 +09:00 — Phase 0 local commit

- 사용자 제공 Git identity: `eys632 <eys632@gmail.com>`.
- 설정 범위: 이 repository의 local Git configuration. 전역 identity로 확대하지 않았다.
- 마지막 성공 local commit: `29d47748035647d9ef16d5b44d47fd94106b3e8c`.
- Commit message: `Establish cross-server NeuroBuild v2 phase 0 foundation`.
- Branch: `v2`. 과거 main/legacy/history를 보존했다.
- 확인 command: `git log -1 --format='%H%n%aI%n%an <%ae>%n%s'`.
- 확인 결과: 위 hash, author, 시각과 message 일치.
- 이 시점의 local commit 성공은 GitHub push 성공을 의미하지 않는다.

## 2026-09-19 — HTTPS push 실패와 SSH 경로 확인

실행 command:

```sh
git push -u origin v2
```

관측된 오류(인증 비밀 없음):

```text
fatal: could not read Username for 'https://github.com': No such device or address
```

원격 쓰기 인증이 없어 push하지 못했다. local commit은 유지했다. 이후 `git ls-remote --heads origin main v2`에서는 `main=09145974c17d1a09abdd2c48863e940fe68678b9`만 관측되었고 remote `v2`는 없었다. 동일한 인증 없는 push를 반복하지 않고 기존 SSH 경로를 read-only로 확인했다.

```sh
ssh -o BatchMode=yes -o StrictHostKeyChecking=yes -o ConnectTimeout=10 -T git@github.com
```

관측된 오류:

```text
No ECDSA host key is known for github.com and you have requested strict checking.
Host key verification failed.
```

SSH 디렉터리 목록에서는 `authorized_keys`만 관측되었고 기본 outbound private key를 확인하지 못했다. private key 내용을 읽거나 출력하지 않았다. `ssh-add -l` 결과는 다음과 같았다.

```text
Could not open a connection to your authentication agent.
```

알려진 host key/기본 key/agent 부재를 넘어 모든 가능한 인증 수단이 없다고 단정하지 않는다. 실제 확인한 기존 경로로는 GitHub write authentication을 완료하지 못했다. host checking을 완화하거나 키를 자동 생성하지 않았다. 사용자 hard blocker 6번(필요한 인증/secret)으로 기록하고 안전하게 구성된 GitHub 인증이 필요함을 보고한다.

## 2026-09-19 23:06 KST 이후 — 자율 실행 상태 외부화

- 최신 사용자 장기 자율 실행 지침, 전역 `~/.codex/AGENTS.md`, root `AGENTS.md`를 읽었다.
- 최신 사용자 지침이 과거 Phase별 승인 대기를 대체함을 기록했다. 목표는 Phase 11 Internal Technical MVP이며 public production/pilot/fine-tuning/지역 특화는 제외했다.
- `docs/MASTER_PLAN.md`, `docs/STATUS.md`, `docs/DECISIONS.md`, `docs/EXECUTION_LOG.md`를 작성했다.
- Roadmap 1~11/5.x, 각 acceptance criteria/선행 조건, test-review-document-commit-push gate, hard blocker, metre 단위, PostgreSQL single worker/session advisory lock, AUTO-GENERATED / NOT HUMAN VERIFIED를 기록했다.
- Phase 0 remote checkpoint가 완료되지 않았으므로 Phase 1과 환경/패키지 설치는 시작하지 않았다. 이 네 문서 작성 자체를 Phase 1 구현으로 간주하지 않는다.
- 기록 시작 직전 `git status --short --branch`는 `## v2`로 깨끗한 local worktree를 표시했다. 이후 새 상태 문서 작성은 별도 변경이며 이 로그만으로 commit/push 완료라고 주장하지 않는다.
- 이번 상태 외부화에서 Application unit/integration, DB/IFC/LLM benchmark, browser tests를 실행하지 않았다. model benchmark 결과는 **NOT_RUN**이다.

## 이후 기록 방식

### 2026-09-19 23:11 KST — 자율 지침 문서 검증

- Root AGENTS/README/Git workflow/roadmap/project context를 새 자율 실행 범위로 갱신했다. 과거 Phase0 보고는 당시 기록으로 남기고 현재 상태 문서로 연결했다. AUTO-GENERATED / NOT HUMAN VERIFIED를 평가 계획에 명시했다.
- `docs/reports/phase0_report.md`에 foundation 구현 완료와 PUSH_PENDING_AUTH를 구분했다.
- `/usr/bin/python3 -B`의 stdlib 파일 검사로 Markdown16개 상대링크 정상 확인. 시스템 Python은 이 기본 파일 검사에만 사용했고 개발 환경으로 사용하지 않았다.
- `git diff --check` PASS. `git diff --exit-code 29d4774 -- NeuroBuild_v1 NeuroBuild_v2 configs scripts evaluations requirements runtime`는 exit0으로 기존 코드/설정/예제 미변경을 확인했다.
- 이 문서 변경은 별도 local checkpoint `Document autonomous MVP plan and authentication blocker`로 보존한다. 결과 hash는 `git log`가 기준이며 같은 commit 파일에 자기 hash를 미리 기록하지 않는다. 인증 상태가 바뀌지 않아 실패한 push를 반복하지 않는다. Phase1은 미시작이다.

새 항목마다 날짜/시각, 목표/변경, 실제 command, test 결과와 실패/수정, Git commit/push 상태를 남긴다. benchmark에는 dataset/prompt/schema/model/runtime/config/환경 revision과 측정 결과 artifact의 위치를 기록한다. 미측정은 NOT_RUN/UNVERIFIED로 남기고 성공 수치로 채우지 않는다. 각 Phase 상세 결과는 `docs/reports/phaseX_report.md`, 현재 요약은 `STATUS.md`에 유지한다.

## 2026-09-20 — 인증 해결과 Phase1 시작

- git push -u origin v2 성공/Everything up-to-date. git ls-remote --heads origin main v2로 main0914597 보존, v2=f1316443c473884079fb47533de2cabfa16f270a 확인.
- 현재 Foundation은 a2761ebb4ab89fe7b347b9855b80a1a46e6d7bef. 사용자 변경 상태를 수용했고 rewrite/force push를 하지 않았다. 사용자 GitHub noreply identity를 유지한다.
- 전역/project 지침 및 상태4문서를 읽고 Phase0 remote gate 통과 후 Phase1 시작.
- 설치 전 root/기존환경/Python/pip/CONDA_PREFIX/디스크 확인: Conda/환경 없음, system3.8.10/pip24.3.1, root96%/86G. Backend Python3.12 한 환경부터 계획했다.
- 공식 https://repo.anaconda.com/miniconda/ index의 Miniconda3-py312_26.7.1-1-Linux-x86_64.sh 다운로드 후 SHA256 b27f60ab63e77eeab50a5417c989120f767e863df32400190d4c7262369f8695 검증 PASS. batch install ~/miniconda3, shell init 없이 base auto_activate=false 설정.
- CONDA_PKGS_DIRS=<project>/var/cache/conda/pkgs conda create -y -p <project>/.conda --override-channels -c conda-forge python=3.12 pip 성공. 환경 활성화 후 Python3.12.14/pip26.2.1과 경로/CONDA_PREFIX 일치 확인.
- 설치 후 df:96%/84G. du: Miniconda939M, .conda258M, var346M. Base 프로젝트 dependency/GPU 환경/model weight/system 변경 없음.
- Phase1은 stdlib production + unittest로 단위/불변성/별도승인/stale/duplicate/거절 경로를 검증한다.

## 2026-09-20 — Phase1 검증 완료

- 대상 .conda를 activate하고 경로/버전/CONDA_PREFIX를 재확인한 뒤 python -m pip install --no-build-isolation --no-deps -e . 성공. python -m pip check 정상.
- bash scripts/test_backend.sh: unittest29개 PASS(0.004s); independent agent의 동일29개 검증과 root 재실행 결과 일치. stdlib-only Domain이며 DB/IFC/모델 통합 테스트를 주장하지 않는다.
- python -B scripts/show_runtime_info.py --profile a100 --json 회귀 확인. git diff --check 통과.
- Phase1 report/domain contract/backend lock/재생성 방법을 기록했다. commit message: Implement NeuroBuild domain contract. Push와 원격 hash 확인을 다음 명령으로 수행한다.

## 2026-09-20 — Phase1 remote checkpoint 완료 / Phase2 진입

- Phase1 commit e68baa4a9d34efaed6956866c8857755b3fd6940 생성 및 git push origin v2 성공. git ls-remote 결과와 local HEAD 일치, worktree clean 확인.
- Phase2 PostgreSQL/Artifact Persistence를 시작했다. 설치 전 Backend activate 후 Python/pip/CONDA_PREFIX/root84G 재확인.
- conda install --dry-run --json으로 postgresql17.11/psycopg3.2.10 추가 계획(다운로드12.9MiB)을 확인한 뒤 project .conda에만 설치했다. 설치 후 postgres17.11/psycopg3.2.10 import 정상, Backend319M/root84G.
- scripts/postgres.py init/start: var/postgres 사용자 소유 cluster, var/run/postgresql0700 Unix socket, auth-local peer/auth-host reject, TCP listen_addresses 비어 있음. current_user/current_database 확인. fsync/synchronous_commit on, data page checksum enabled.
- PostgreSQL server가 현재 프로젝트 전용으로 실행 중이다. 다른 사용자/시스템 DB/프로세스는 조회·변경하지 않았다. 재현 lifecycle은 scripts/postgres.py에서 marker/경로 소유자를 확인한다.
- Phase2는 runtime_skeleton(PG repository/migration), model_research(immutable artifact adapter/tests), architecture(독립 realPG integration tests)와 root(PG environment/lifecycle/review)로 파일 소유권을 나눴다. Product multi-agent 기능을 구현하는 것은 아니다.

## 2026-09-20 — Phase2 gate

- Independent real PostgreSQL13 tests PASS, root 전체62 tests PASS(3.271s, skip0). Domain29/Artifact20/Persistence13. Publication 이후 fsync 실패 recovery를 root review에서 발견해 verify(file+objects dir fsync)와 fault tests로 보강했다.
- Root controlled PostgreSQL stop/start smoke PASS: head/revision/hash/COMMITTED intent/exact retry 유지. Test-owned schema만 정리하고 synthetic artifact는 ignored var/tests/restart에 보존했다. 강제 OS crash 검증은 아니다.
- scripts/postgres.py start에 noTCP 옵션 강제 후 재시작/SHOW listen_addresses empty 확인. 현재 private PostgreSQL은 실행 중이다.
- Backend activate/path/version/CONDA_PREFIX/disk84G 재확인 → editable reinstall/no-deps → pip check PASS. independent architecture/security/cross-server review 완료, RTX는 UNVERIFIED.
- Phase2 report/requirements/README/compatibility 갱신, diff check PASS. Commit/push는 다음 checkpoint command 결과로 확정한다.

## 2026-09-20 — Phase2 remote checkpoint / Phase3 환경

- Phase2 commit18c7e21cc367cbf5e0f2c7b61c5981f30f476a98 push 성공 및 git ls-remote hash 일치 확인. 이후 Phase3 시작.
- 기존 backend/Python3.12.14/pip/CONDA_PREFIX/disk84G 확인 후 IfcOpenShell0.8.5 PyPI manylinux_2_31 wheel와 dependency를 hash lock로 설치했다. pip check는 통과했으나 실제 import에서 GLIBC_2.32 부재 오류: wheel tag와 실제 ABI 요구가 다름. 성공으로 기록하지 않고 system glibc 변경 없이 호환되는 배포 build를 조사한다.
- pip 설치 후 Backend590M/cache271M/root84G. 모델 환경/weight는 미생성.

- IfcOpenShell 공식설치문서의 stable conda-forge 방식으로 전환. 초기0.8.3 dry-solver는 최신0.8.5의 glibc>=2.17 build 확인 후 본 작업의 process만 종료하고0.8.5로 바꿨다. 시스템/다른사용자 process 미변경.
- Conda dryrun152.5MiB 확인 후 pip의 ifcopenshell/numpy/shapely만 uninstall하여 파일중복을 방지하고 Conda0.8.5 py312hfac0a26_8 설치. import IFC4 및 headless create_shape(8vertices) PASS. Conda manifest/URL-SHA256 lock 갱신. Backend1.4G/cache802M/root83G.
- 해당 native Conda build에는 pip dist-info가 없어 pyproject pip dependency로 선언하면 pip check가 missing으로 나온다. Conda manifest를 필수native dependency의 source로 두고 pyproject 중복선언 제거; import/version/IFC tests로 실물검증한다.

- Root actualIFC4→V0→worldXY 이동→V1 PostgreSQL/artifact smoke PASS: mm file+33도부모회전, 두fullsnapshots/head/원본hash/inventory 보존. Test-owned schema만 정리. 사용자승인 workflow검증은 Phase4이며 이저수준smoke에포함하지않음.
- 독립 review에서 nativeparser의 잘못된DATA무시와 큰좌표·큰delta의relative-tolerance 손실허용을 실제재현. Gate완료로간주하지않고 SPF framing/record검사와 절대metre오차검증, regression을보강중.

## 2026-09-20 — Phase3 gate

- Root 전체87 tests PASS(3.728s, skip0), independent IFC25 PASS(0.501s). 수정 후 malformed scanner probe14개 중 invalid11개 모두거절/valid3개수용. 기존1m손실/Decimal0.25m손실/overflow/underflow/context누락 거절 및 subnormal정규화 확인. 알려진 gate blocker 없음.
- Narrow SPF recordscanner, exactFraction 절대metre오차/Decimal변환오차, 필수singleidentitycontext를 최종계약에기록했다. Full EXPRESS/STEP grammar 검증으로과장하지않는다.
- pip check/runtime-info 회귀/diff check PASS. 신규소스와syntheticgenerator/테스트/lock/report만checkpoint, 사용자IFC/native환경/artifact/cache는Git제외. Phase3commit/push를다음명령으로확정한다.

## 2026-09-20 — Phase3 remote checkpoint / Phase4 진입

- Phase3 commit56926a0a8fe1d67587e1997f30b4347380375927 push 성공, 원격v2 hash 일치 확인.
- Phase4 Explicit Renovation Workflow 시작. 기존 Backend/PG/IFC 환경을 재사용하며 추가설치가필요하지않다.
- Application Service가 자신의 frozen review state를 소유하고 실제inventory의targetconfirmation과 정확한proposalcontent승인을 분리한다. PG/IFC를결합한합성E2E와failure/stale/duplicate/동시성 검증을구현한다. Durable humanreview/queue는계획된Phase7 범위이며 Phase4메모리review를재시작내구성으로과장하지않는다.

## 2026-09-20 — Phase4 검증

- Root DISPLAY/WAYLAND_DISPLAY 제거 환경에서 실제 private PG DSN과 bash scripts/test_backend.sh: 전체106 tests PASS(11.806s), skip0. Independent Workflow19 PASS(7.756s).
- 실제 IFC+PG end-to-end, 별도 승인, forged snapshot/원래input 변경 거절, stale/duplicate/concurrency, invalidimport, engine/DB실패+orphanretry 확인. Commit응답유실 후 다른workflow의V2/engine장애 상황에서 기존execution이V1만반환하고headV2보존 확인.
- In-memory review는 재시작하면 소실되는 것을 테스트했으며 durable humanreview 성공으로 주장하지 않는다. 새 dependency 없이 common service 경계를 유지했다. pip check/diff check PASS. 최종 독립 review 후 commit/push한다.

- 최종 입력 UUID alias/deepcopy 회귀 추가 후 root 전체108 tests PASS(12.378s, skip0), independent Workflow21 PASS(8.640s). 추가 독립realPG probe4/4 PASS: 다른workflow의committed eid거절, 잘못된orphan거절, 동일eid동시요청의단일결과, committed artifact손상거절. 현재 material gate blocker 없음.
- Phase4 source/docs/tests/report 최종diff check 후 commit/push를수행한다.

## 2026-09-20 01:00 KST — Phase4 remote checkpoint / Phase5 blocker

- Phase4 commit dd58b596fab2aaa24c5aba4322d56bc5d127440c push 성공, git ls-remote hash 일치 확인. Worktree clean 후 Phase5 GPU/environment preflight.
- nvidia-smi -i 3 targeted query: A10040GB/driver535.183.01, total40960 used3965 free36373MiB, util0%; compute process3개(1746/1772/414MiB). Phase0 점유 상태가 유지됐다. GPU0/1/2는 조회/사용하지 않았다.
- 현재 uid의 ps PID 목록만 대조하여 GPU process가 본인 소유가 아님(0/3)을 확인했다. 다른 사용자의 명령/파일/환경/소유자 신원은 조회하지 않았고 process를 변경하지 않았다.
- root96%/83G, Backend1.4G/cache803M/PG82M, .conda-vllm 없음. Shell의 systemPython3.8.10은 기본 진단에만 사용했으며 model package/weight 설치 없음.
- Root AGENTS 예상 밖 GPU process 중단 규칙에 따라 BLOCKED_GPU_OCCUPIED. 실제 OOM/모델 startup 실패로 기록하지 않는다. 필수 benchmark NOT_RUN, Phase5 gate 미통과. Phase5.x~11 우회 구현 없음.
- 사용자에게 현재 점유와 정책 근거를 보고하고 GPU3 사용 가능 시점을 요청했다. STATUS/Phase5 report/runtime/README에 완료범위·제약·재개 절차를 기록한다. Private PostgreSQL은 계속 실행 중이며 관리/종료 명령은 STATUS에 있다.

- 보고서 작성 뒤 GPU3만 다시 조회했으며 process3개/used3965/free36373MiB/util0%로 동일했다. 후속 변경은 상태 문서만이며 Application tests를 불필요하게 반복하지 않았다. Current-state Markdown25개 상대링크 및 git diff --check PASS. 독립 문서검토 후 blocker checkpoint를 push한다.

- 독립 문서 검토 통과: Phase0~4 완료/108 PASS/Phase5 정책 blocker/후속 미진행/메모리 review 한계가 일관됨. README roadmap 설명의 범위를 Phase0~11로 맞췄다.

## 2026-09-20 04:32 KST — 사용자 GPU 정책 변경 / Phase5 재개

- 사용자가 GPU3의 다른 process 존재만으로 중단하는 규칙을 대체했다. 타인 process/환경 변경 금지 및 GPU3 only는 유지하며 free VRAM/utilization, 후보peak+margin으로 판단한다. 관련 현재정책/상태문서를갱신하고 과거중단기록은 historical로보존했다.
- 전역/프로젝트 AGENTS와 계획/상태/결정/실행기록, git status/log를 읽었다. Remote checkpoint6b3dfd2, worktree clean에서 재개.
- 설치 전 root/기존환경/Python/pip/CONDA_PREFIX/disk 확인: Backend .conda1.4G, modelenv없음, 기본shellsystem3.8.10, conda미활성, root83G/free96%, cache803M. 두환경 목적은 Backend 유지 + model-only .conda-vllm Python3.12.
- GPU3 only6samples/2s간격(10초): 모두 total40960/used3965/free36373MiB, util0%, driver535.183.01. 초기 safety margin20%free=7275MiB, 후보예산29098MiB. 실제fit보장은 아니며 launch직전/실행중재검증한다.

- .conda-vllm Python3.12.14/pip26.2.1을 conda-forge로 생성했다. 활성화 후 python/python3/pip/CONDA_PREFIX가 모두 프로젝트 model 환경임을 확인했다. Backend는 jsonschema4.26.0과 4개 dependency를 SHA256 고정하여 추가하고 editable reinstall/pip check를 통과했다.
- 공식 vLLM0.8.5+cu118/Torch2.6.0+cu118 wheel과 호환 핵심 dependency를 제한한 resolver 결과148개를 SHA256 lock으로 저장했다. --require-hashes --only-binary --no-deps 설치 진행. ray[cgraph]가 요구하는 cupy-cuda12x13.4.1도 lock에 기록하지만 V0/uni에서는 해당 cgraph 경로를 사용하지 않는다.
- Qwen3-14B-AWQ full revision31c69efc29464b6bb0aee1398b5a7b50a99340c3의 11파일/9,992,683,140bytes manifest를 고정했다. weights뿐 아니라 config/tokenizer/license도 pin한다. 다운로드는 20GiB 디스크 reserve와 파일별size/SHA256검증을 사용한다. root free81GiB에서 시작했으며 병행 설치 중75GiB를 재확인했다. 실제 GPU inference는 아직 실행하지 않았다.

- GPU preflight 13개 fake측정 회귀 PASS. 실제GPU3 재측정5회도 free36373MiB/util0%로 동일하여 estimated18432+margin7275MiB 후보가 예산 안에 들어왔다. 이는 launch 성공이 아닌 사전예산 검사다. 변경 중간 Backend회귀145개 PASS(13.078s,skip0), 기존PG/IFC 포함.

- 정책/사전측정 guard 중간checkpoint81b06054617295654c54130bfc615ae1bbbc4e9c를 commit/push하고 remote v2 hash 일치를 확인했다. Phase5 완료checkpoint는 아니다.
- Runtime hash lock148개 설치 완료. pip check PASS; torch2.6.0+cu118/vllm0.8.5+cu118/transformers4.51.3/xgrammar0.1.18/xformers0.0.29.post2 및 vllm._C/번들FA2 nativeimport PASS. 해당 검사는 CUDA allocation을 수행하지 않았다. .conda-vllm7.6GiB/cache5.1GiB, root약67GiB free를 재확인했다.

- 작은 CUDA smoke 전 GPU3를 estimatedpeak1024MiB로5회 재측정해허용. mask3/PCI_BUS_ID/devicecount1, cuda:0 UUID와물리GPU3 UUID일치를 확인했다. Torch FP16 128×128 matmul과결과비교PASS, Torchpeak allocated8,585,216/reserved23,068,672bytes. 이는 PyTorch allocator 측정이며 process전체VRAM이나모델peak가아니다. Smoke process는정상종료했다.

- Qwen3-14B-AWQ pinned11파일총9,992,683,140bytes 다운로드및직접SHA256검증완료. 실제localtokenizer/nonthinking chattemplate에서 seed20 입력은1868–2075tokens, output768 reserve와합쳐context4096에모두fit함을CPU로확인했다.

- 첫모델startup: GPU3만5회재검사후guardlaunch, mask/UUID검증PASS, Qwen3-14B-AWQ가 awq_marlin/FP16으로로드됐다. 모델로드9.3639GiB, firsthealth200 약20.666초(2초poll,최신watchdog0.5초표본기준;filesystemcache를flush한cold측정아님). 전체GPUbaseline대비관측peak증가10946MiB,최소free25428MiB. 256KVblocks/context4096/seq1/eager/TP1,loopback8003서버정상.
- 독립검토가 guard강제소멸시child잔존가능성과 숫자suffix grounding결함을발견했다. 아직LLM평가를수행하지않고자신의guard에중단요청하여server를정상종료했다. 타인process를변경하지않았다. parentdeathsignal/안전한PG회수및numericboundary회귀를추가한뒤다시launch한다.

- Guard修正을독립검토하고16tests(PDEATHSIG/own descendant 실제CPU-only2포함) PASS. Parentdeath SIGKILL은torchimport전에설정하며 WNOWAIT로자기leaderPID를유지한상태에서TERM/KILL후reap한다. 숫자suffix/exponent/comma/fraction/산술식/잘린unit 거절을추가했고 parser27+HTTP16+Domain29=72PASS. Downloader외부symlink/metadata no-clobber13테스트PASS.
- 수정한guard로14B-AWQ재시작후한국어첫JSON추론PASS(회의실책상 +X1m). xgrammar:no-fallback/nonthinking, input1879/output95tokens,첫요청latency6.118초(워밍업성격,정규평가에서제외). 이후seed20×3+warmup5실측시작. Root회귀194PASS(13.242s,skip0); 후속다운로더13개도별도PASS.

- 14B-AWQ promptv1 baseline완료: run20260919T195704Z-9b3cd95a46a646dbacebd0bc6eec40b5, warmup5제외60trials. JSON/schema60/60,parser51/60,semanticrubric45/60(75%),criticalFP모델/수용0/33,criticalFN6/27. mean2.9605s/p954.2152s,관측aggregatepeak증가11568MiB/minfree24806MiB. 실제단위/target실패를누락하지않고evaluations/results/phase5에보존했다.
- 실패5cases: D01비연속target이어붙임,F01숫자철자0.5→0.50,I01X성분을dy배치(Backend거절),F02대상제외조건누락,J01범위밖설계제안을clarification분류. v1/source/gold는그대로고정해8B비교에사용하고v2prompt를별도로작성한다. 현재품질로최종모델/gate완료를선언하지않는다.
- 완료후자신의guardCtrl-C중nvidia-smi子process가중단되어종료reason이GPU_QUERY_FAILED로남았다. 이미60trial완료후이며자기servergroup만TERM/KILL회수,childexit0/free36373MiB복귀확인. 이는추론실패/VRAM부족이아니다. 다음부터자기guardPID에직접SIGTERM하여조회중단과운영중단원인을구분한다.
- Qwen3-8B pinnedrevision b968826d9c46dd6066d109eabc6255188de91218(전체16,397,459,696bytes)공식manifest검증후두번째후보다운로드시작. root62GiB여유에서20GiBreserve조건을통과했다. 두GPU모델동시실행은하지않는다.

- 중간checkpoint 전 전체207tests PASS(14.755s,skip0), real PostgreSQL/IFC/HTTP·GPU guard fake/own CPU lifecycle 포함. GPU-model 품질 gate는 아직 미통과로 유지한다.

- Runtime/contract/실패보존 중간checkpoint51a07d5131c5b4aa435787e13633f42ef7963451 push및remotehash일치확인. Phase5 최종gate는아님.
- 14B promptv2 baseline실패를개선한별도버전으로실측: 60schema/parserPASS,semantic57/60(95%), BUT 조건부E02에서모든3trial이READY여서criticalFP3/33. 0건gate미충족으로채택하지않음. mean3.0032s/p954.2863s. 원본v1/gold/parser는바꾸지않았고v2전체결과도별도보존. 직접own guardPID SIGTERM으로정상종료STOP_REQUESTED/exit0.
- 8B14개파일총16,397,459,696bytes직접SHA256검증완료,root약47GiBfree/cache5.3GiB/전체weights25GiB. 이전모델종료후8B BF16 estimatedpeak23552MiB/util0.60/allocator0.60으로다시GPU3preflight+단독launch. 동일v1/seed/schema/client로비교하며v3조건판단prompt는별도파일로준비한다.

- 8B BF16 startup/inferencePASS: health약20.353s,model15.2683GiB,baseline대비관측peak증가17024MiB/minfree19350MiB(초기). 14B와동일v1/seed60실측: schema60/60,parser57/60,semantic45/60(75%),criticalFP6/33(복수가구D01,조건E02),criticalFN3/27,mean2.6570s/p953.6554s. F01모델단위변환은Backend가거절하고F02대상수식어손실/J01오분류도보존했다.
- V3 prompt는 v1/v2/gold/parser를유지한새파일이며외부조건을이동값만으로참으로가정하지못하도록완전한이동값+미확인조건신규예제를보강했다. 6synthetic예시parser/schemaPASS,token최대2606+output768=3374/4096. 먼저이미로드된8B에동일seed60/5warmup으로v3평가중이며,이후14B와같은v3를비교한다. v2의criticalFP를숨기거나qualitygate를낮추지않는다.

- 8B promptv3평가완료: schema60/60,parser/semantic54/60(90%),criticalFP0/33,지원누락6/27. A02음의부호누락/I01모델단위변환각3회는Backend에서거절했다. mean2.4280s/p953.6323s. 결과/manifest를별도보존했으며14B와v3비교는아직미실행.
- Root가오직자신이시작한8B modelPID의socket FD/inode만대조한추가점검에서,API는127.0.0.1:8003/Gloo보조socket은127.0.1.1이나PyTorch rendezvous TCPStore한개가IPv6wildcard에listen함을확인했다. 다른사용자socket/process는출력/조사하지않았다. 60trial완료후자기guardPID SIGTERM→자기group종료/childexit0. 외부접속이있었다는증거는없으며이관측은bind주소에대한것이다.
- 다음launch전단일rank NCCL FileStore를project var의고유경로에미리생성하고,Gloo/NCCLinterface를loopback으로고정하는개선중이다. vLLM의이미초기화된defaultprocessgroup재사용경로를공식설치source에서확인했다. 시스템/다른process는변경하지않는다.

- FileStore/loopback/단일프로젝트실행lock개선20tests PASS(2.216s). 실제14B재launch/NCCL/vLLMstartup PASS(health약20.362s). own PID의socket FD로TCP listener5개모두127.0.0.1확인,IPv6wildcard TCPStore는없음. 실제launcher sourceSHA와runmetadata기록도일치했다. 이후v3/seed60평가진행중. CPUfake검증만으로네트워크범위를확정하지않고실제GPU서버로확인했다.

- 05:40 KST Phase5 final actualcomparison:14B-AWQv3 run20260919T202351Z-12fdb88f79be4e96bda18cd4395b6d65,60/60schema/parser/semantic,FP0/33,FN0/27,mean3.0361/p954.2843s. All5run archives+failedprompts preserved. Selected14B-AWQv3internaldevelopment; nohumangoldclaim.
- Explicitlegacy/modernstructuredprotocoladapter+manifestdialect/split,profilesmodelrevision/promptupdated. FakeHTTP20+parser27PASS. Actuallegacypost-changeA01/E02/F023/3PASS, noexternalcall. Fullbackend215testsPASS/skip0/15.671s(realPG/IFC,DISPLAYunset); independentreview5runmetrics+60outputreplay+launcher20PASS. Root47GiBfree, no systemchanges/foreignprocesssignals.

- Phase5remotecheckpoint d6e39c89658c552c59a8049d7198da051290bd3b exacthash확인후Phase5.x시작. 비교완료미선정8B캐시는본인project아래manifestidentity/정확한파일set/size/UID/regular/no-symlink/currentactivepath배제확인후정리(16,397,462,179B). 공식downloadmanifest와평가결과는Git보존,재다운로드가능. rootfree47→62GiB; cache전체삭제없음.

- Phase5.x사전검토에서Unicode분수/곱셈·축부호잘림,특수공백/구분자suffix를발견했다. 같은경계누락반복에따라개별기호목록이아닌Unicode숫자/공백/기호·문장부호경계순회와원문quantity+axis동일occurrence대조로접근수정중. frozenprompt/gold미변경, 실제hardeningmodel호출전이다.
- 중간전체회귀233PASS16.139s, listener불변reportfix후234PASS16.064s. 이는최종Unicode추가수정전중간기록이다. ActualownchildTCP5개loopback/3nonTCP확인. CPU검토기간GPUrelease를위해자기Phase5guard3363488에만SIGTERM;STOP_REQUESTED/childexit0/FileStorecleanup확인,used3965/free36373MiB/util0%복귀. Snapshot과shutdownreport모두보존.

- Phase5.xfinalpre-inference: parsera940f395...fb4a,236testsPASS/skip0/16.056s, independent19maliciousreject+4normalcontrols, 120handreferencePASS. Datasetdev85734d7c...ff88/hold12c08e85...4d78, manifest959d3340...6605。Promptv3anddatasetgoldunchanged. FormalfiniteboundaryfixincludesUnicodeMarks/unknownpunctuation, whitespacepreserved; NLPmeaningstillLLMresponsibility. FreezeJSONtimestamps/hashpinsrecordedbeforefirstmodelcalls.
- GPU3freshguardpreflightpassed; 14BhardeningserverstartuphealthPASS24.057s wrapperobserved(includespreflight,filesystemcachenotflushed),5actualTCPlistenersall127.0.0.1; noforeignprocesschanges.

- Phase5.x developmentv3 run20260919T205840Z-469fdecdb1fd476f82202df54a1808a7 completed120trials. schema120/parser111/semantic108;rawFP3/60acceptedFP0;wrongacceptedmove0/FN9/60;mean3.32248/p954.67003s. FourcasefailuresB01directionmissing,D02twoaxes,F01/F02modelunitconversion. Alloldseed60stillPASS,new20×3=48/60. GateFAILpreserved;heldoutnotcalled;v4development-onlypromptiterationauthorized.

- V4development-onlyprompt개정: singleobjectXYcomponents≠multipleobjects, unsignedaxisCLARIFICATION, originalliteralunitcopy. 기존externalcondition거절예제유지,heldout출력미호출. SHA2fdd6a5a92860cde27d14adc10916a242b2221e1569015541ddf31581d1a14d8,7newexemplarsschema/parserPASS; maxv4chat+output3538/4096 CPU확인. RootindependentpromptreviewPASS;additionalresearcherreview는별도로이어진다. v3/code/goldhash모두보존,새v4freeze후동일dev120재평가.

- V4freeze f154a7f2b1bc3b4728d9214778b2f85168e38c54 push/remotehash일치. 추가modelresearch독립promptreview7/7PASS회신은v4inference전도착. SameGPUserver/runtime/model/gold/parser/scorer로prompt만v4로바꾸어development40×3시작;warmup5제외.


## 2026-09-20 — Development v4 실패와 전략 재검토

Run20260919T211340Z-cebc5bbdaeea46b188caf6d27c4ff804: schema/parser120/120, semantic96/120(80%), raw/acceptedFP0/60, unsafeaccepted0/120, FN24/60, mean2.96099s/p955.05258s. 8case×3 모두불필요한거절: A01/A02/H01/HD-A02/B02/C02/H02는명시된방향이나미요청축을추가질문했고HD-D02는단일가구XY를미지원으로오인했다. 원문unit복사는개선됐지만전체gateFAIL. 결과/manifest/resources를development-v4에보존하며heldout은미호출이다.

긴예제prompt보강반복을재검토하여V5는847token English policy로전환,한축/두축지원과미요청축null을명시한다. 같은T0/runtime/model/schema/parser/gold로40development×1진단을먼저실행한다. 이는최종3회gate가아니며,개선시동일설정정식평가가필요하다. Qwen공식decoding지침은별도로검토하며무조건T0가원인이라고단정하지않는다.

- V4실패보존/V5진단freeze중간checkpoint db32f6e8c0a124a998500c7f1b2a8186a618ef29 push와remotehash일치확인. Runtime담당의추가V5read-review도중대모순없음으로회신. 이는실제품질통과가아니다.


## V5 간결한 영어 prompt 진단 실패

Run20260919T212748Z-bba084e02f46432aab7f11883d625467, development40×1/warmup5: schema40/40, parser16/40, semantic13/40, rawFP5/20, acceptedFP0/20, unsafeaccepted0/40, FN19/20. Mean4.18646s/p955.94240s. 지원gold20개는모두rawREADY였으나19개는숫자원문표기변경(1→1.00),단위선변환,미요청축의0/fake-null삽입등으로거절됐다. 단순길이축소/영어화는품질개선으로이어지지않았다. 이진단을3회반복gate로표시하지않으며모든실패결과를보존한다.

다음실험은기존development최고성능v3prompt를고정하고공식Qwen AWQ nonthinking sampling profile만변경한다(T.7/top_p.8/top_k20/min_p0/presence1.5/frequency0/repetition1/seed42). Legacy기본요청은그대로유지하며실제요청값을manifest에기록한다. Gold/parser/지원범위는유지하고heldout은계속미호출이다. 설정구현동안자기모델guard만정상종료했으며GPU3used3965/free36373MiB/util0%복귀를확인했다.

- Samplingpreset/manifest연동과guardoutputnamespace수정후전체245testsPASS/skip0/16.377s(realPG/IFC,DISPLAYunset). 기존legacywire동일/양쪽protocol/invalidconfig/변조된snapshot/재시도금지/실제samplingmanifest일치를검증했다. Log는var/logs,report는var/reports로한정하여artifact/model경로·symlink·hardlinkalias덮어쓰기거절. 수치parser/gold/scoringlogic미변경.


## V3 공식 non-thinking sampling 진단

Run20260919T213630Z-f42a9eb2a41d4368942b0575dda2893d:40×1,warmup5. Schema40/parser37/semantic36(90%),rawFP1/20,acceptedunsafe0/40,FN3/20,mean3.19669s/p954.46478s. V3/T0와같은4case오류(HD-B01방향추정,D02단일가구XY복수오인,F01/F02모델단위선변환)가남아gateFAIL. 공식권고만으로품질이해결된다는가정은성립하지않았으며기존실패를보존했다.

다음실험은짧은policy와명시적thinking/deepseek_r1/V0/xgrammar의문서화된경로를검증한다. Reasoning은일시메모리만경유하고finalJSON만평가/보존한다. Context4096/전체출력2048/timeout120을미리검증하고기존parser/gold/승인계약은변경하지않는다. v3는긴입력으로동일출력2048이4096을초과하므로그대로사용하지않는다.

- Thinking명시설정후전체251testsPASS/skip0/16.683s, client+harness42PASS. Source/gold검증기준미변경;finalJSON만노출하고reasoning누출/미완료/overlimit거절. Runtime metadata는실제launchmode와clientmode의선언일치를확인하며HTTP상태만으로모드를증명하지않는다. V6는v5의출력형식문장하나만수정,CPUoffline dev최대3322/4096(전체출력2048포함),heldout길이만3327/4096검증. 새freeze후actualthinking구성실험예정.

- af2e0e201becce9483007d7ff122acac2cc7883b freeze commit/push remote일치, root독립agent구현검토후dev40×1 thinking진단시작. 추가architecture독립harness/launcher/v6검토도PASS. FreshGPU3preflight/health/ownloopbacklistenersPASS; tokenizer출력창한도검증과actual품질은분리한다.


## V6 짧은영어policy+thinking 진단 실패

Run20260919T214743Z-27a340f0e04343be8be10a062a6eb25d:40×1,warmup5. Schema40/parser20/semantic17,rawFP4/20,unsafeaccepted2/40,FN17/20,mean13.23336s/p9520.61753s. 전체stop종료이며truncation/timeout없음,completion243–971(mean462.275). 숫자원문표기변경(1→1.00)과target손실,외부조건판단오류가남았다. Acceptedunsafe2는F01대상span에조사추가와HD-I02충돌조건무시이며같은심각도라고단정하지않지만고정exacttarget/criticalgate에서둘다실패다. 실제IFC실행이나승인은수행하지않았다.

추론모드자체가계약준수를보장하지않는다. 짧은영어policy는nonthinking/thinking모두실패했으며가장좋았던한국어v3지시/예제는유지한비교가필요하다. v7은v3출력형식문장하나만internalthinking/finalJSON구분으로명확히하고같은thinkingserver에서명시출력1280으로비교한다. Context4096CPU검증후40개진단하며gold/parser/게이트는유지한다.


## V7 한국어정책복원+thinking 진단 실패 / 모델후보재검토

Run20260919T220158Z-72efdc2dad274cb98b1d61b669597b75:40×1,warmup5,allstop. Schema40/parser35/semantic30(75%),rawFP0/20,unsafeaccepted0/40,FN8/20,mean14.55889s/p9528.66420s. HD-B01방향누락과HD-D02단일가구XY분류는개선됐으나5개수치lexical거절,3개불필요외부조건확인,2개조회분류오류가남았다. Thinking자체는최고nonthinkingv3의90%를넘지못했고고정gateFAIL이다. 결과/manifest/resource를보존하고자기모델guard만정상종료했다.

프롬프트·샘플링·추론모드반복실패후instruction전용post-trainingcheckpoint로모델선정을재검토한다. Qwen3-4B-Instruct-2507공식cdbee75f17c01a7cc42f958dc650907174af0554/Apache2.0/BF16은공식최소버전및로컬소스검토상기존runtime에서시험근거가있다. 크기만으로채택하지않고동일dev40자료/기존최고v3prompt/고정schema-parser-gold로순차평가한다. Fullpeak16384MiB추정+freshmargin,각파일다운로드와20GiB디스크reserve를확인한다. BF16비교sampling은.7/.8/K20/min0/presence0/frequency0/repetition1/seed42로명시하고AWQpenalty를자동재사용하지않는다. 실제quality/startup은아직미검증이다.

- Qwen3-4B-Instruct-2507 manifest:12files/8,060,915,998bytes/SHA70546521745f90e12e4fee0db9f73a7ec8a9296928b06b39d0f282cf1030c056. 공개 Apache2.0 후보로, weight3개 shard의 Hub LFS hash와 작은 파일 SHA를 확인했다. 다운로드 전 root free66,160,959,488bytes로 20GiB reserve를 포함한27.507GiB 필요량을 충족했다. 기존 download_model.py로 project var/models에 순차 다운로드/size+SHA검증 중이다. 이전 thinkingserver는 STOPPED/exit0/FileStorecleanup이며 GPU3used3965/free36373MiB/util0% 복귀를 확인했다.
- Neutral nonthinking preset 추가 후 client30/client+harness44/전체253testsPASS, skip0,16.900s. 기본 legacy와 다른 preset, GPU/schema/parser/gold는 유지하고8개sampling값과manifest를 명시했다.

- d05a000a7e19f2020c74b672f19dc3ba17ff6386 freeze commit/push remotehash일치. 4B12files size/SHA검증완료,실제tokenizer template SHA도계획과일치. Rootfree약55GiB,20GiBreserve유지. FreshGPU3preflight의free36373/util0%,16GiB추정+margin조건통과후BF16단독기동PASS. Health21.027s(별도probe기준/cacheunflushed),ownloopbackTCP5개PASS,기동중최소free27476MiB. V3/neutralpreset/dev40×1/warmup5 actual비교시작.


## 4B Instruct v3 진단 — 개선됐으나 gate 미충족

Run20260919T222220Z-6df72f2113474c108c488c98faefca20:40×1,warmup5. Schema40/parser39/semantic37(92.5%),rawFP1/20,unsafeaccepted2/40,FN0/20,mean2.81185s/p953.73833s. HD-B01은명시방향없이READY라Backend거절,HD-F01/F02는16cm원문단위를올바르게복사했으나target와instruction에서연구실scope/제외대상을잘라냈다. 모든지원gold가READY로수용되었다는것이대상보존성공을뜻하지않는다. 기존14B에서실패했던동일가구XY와단위변환은개선됐으나고정gate는FAIL이다.

다음은이미고정된v4prompt를동일4B/runtime/neutral sampling/dev40×1에적용한다. 14B에서v4가과잉거절했던결과는보존하며새instructioncheckpoint에서도같을지실제로비교한다. 새prompt/gold/검증기준수정이나heldout호출은하지않는다.


## 4B v3 failure review and v4 comparison freeze

Independent replay confirmed schema40/parser39/semantic37, rawFP1 and unsafeaccepted2. All result/manifest bytes match archives. Existing v4 policy specifically covers unsigned direction and full target scope/exclusion; CPU context maxima3529/3534 including768 output cap fit4096. Freeze records same model/runtime/sampling and unchanged parser/schema/gold. Only development40×1 next; no heldout inference. Previous regression253 PASS remains applicable because no source changes.


## 4B Instruct v4 diagnostic failure

Run20260919T223253Z-6038073ec36044adb6251920c5d6b285, development40×1/warmup5: schema/parser40, semantic34/40(85%), rawFP1/20, acceptedFP1/20, wrongacceptedtarget2/20, unsafeaccepted3/40, FN3/20. Mean2.35471s/p953.56743s. HD-B01 unsigned direction is fixed, but E01 preservation clauses and HD-F02 exclusion cause incorrect UNSUPPORTED, HD-A02 explicit negative direction causes CLARIFICATION, F02/HD-F01 lose target scope, and HD-I02 ignores an unverified collision condition. All responses completed without transport/parser errors. This does not pass the fixed gate; all outputs/resources are retained.

V4 replaced many instructions and examples simultaneously and regressed relative to 4B/v3. The next bounded experiment will retain v3 in full and clarify only direction/extraction reminders after examples, using general rules and unrelated sample nouns/numbers. No gold/parser/schema/scoring change or heldout inference. This is a development-driven prompt revision, not blind selection.


## 4B v8 failure and decoding reassessment

Run20260919T223831Z-af6ebcd137394488a0adc427bd63edcf: development40×1/warmup5, schema40/parser39/semantic36(90%), rawFP1/20, unsafeaccepted2/40, FN1/20, mean2.57006s/p953.45012s. HD-B01 still guesses unsigned direction and is blocked; HD-D02 regresses to multiple-furniture refusal; HD-F01/02 retain wrong short targets despite full instructions. All failures retained. V8 is not selected and heldout remains uncalled.

Three 4B prompt variants did not satisfy the unchanged gate. Stop expanding prompts. Compare the best existing v3 using existing legacy_greedy (temperature0/seed42) versus prior neutral sampling, all40 cases once. Other legacy sampling fields are omitted and inherit pinned server/model defaults; this is not an all-parameters-controlled ablation. Non-thinking greedy is an experiment, not an official quality guarantee. No source changes or validation weakening. If it fails, reconsider model/representation rather than repeat reminders.


## 4B v3 greedy control failure and model reassessment

Run20260919T224246Z-64a5648ea1b546c78b1f961bf3b6c094: schema40/parser38/semantic36(90%), rawFP1/20, unsafeaccepted2/40, FN1/20, mean2.57311s/p953.40377s. I01 changes750mm to-.75m and is rejected; HD-B01 guesses unsigned direction and is rejected; HD-F01/02 still drop location/exclusion in both target and instruction. Summary replay matches all recorded metrics. Changing decoding does not meet the gate. No holdout calls or IFC execution.

Stop 4B prompt/decoding trials and reassess a distinct instruction MoE checkpoint. Own 4B guard was verified by UID, cmdline and starttime before SIGTERM; child exited normally and rendezvous was cleaned. An initial attempt to use os.pidfd_open stopped without signalling because this Python build lacks that API; the existing verified-own-guard procedure completed shutdown. Other processes were untouched. Candidate metadata/static reviews and new GPU3 preflight are required before any new launch.

- 30B-A3B instruction AWQ comparison download: pinned third-party ELVISIO manifest32ff8e50,15files/16830441067bytes; fresh free58061914112bytes exceeds model+20GiBreserve. Source/config/kernel static reviews found no blocker; startup/quality remain unverified. Downloader verifies each size/SHA into project var/models; no new environment or package install.


## MoE candidate download and guarded startup

Pinned15files/16,830,441,067bytes completed size+SHA verification. Independent CPU header audit checked all56,115 names/shapes/F16-I32 dtypes/offsets/shard assignments, no mismatches; this is separate from semantic/kernel validation. Actual downloaded tokenizer/template SHA and v3 context maxima3538/3543 including768 output also matched the frozen preparation. Disk remained39G free.

Fresh GPU3 launcher preflight measured five stable samples free36373MiB/util0%; estimated fullpeak24576 plusmargin7275 fit. Own child3409891 started with FP16/autoawq_marlin/TP1/context4096/seq1/eager/KV256blocks/.60runtime+.60allocator/noCPUoffload. Health probe observed42.037s from its separate start, caches unflushed; not exact cold startup. Independent current-UID TCP inspection found five listeners all127.0.0.1. Initial observed aggregate baseline rise17126MiB/minfree19248MiB remained within guard limits. VLLM reports weights15.7406GiB, actual CUDA total39.39GiB*.60=23.64GiB budget (nominal board40GiB differs due reserved VRAM), and KV override uses256blocks rather than its larger computed available pool.

Startup log warnings about missing packed_modules_mapping and default MoE tuning were reviewed against this config and source; no incompatible mapping/kernel or OOM was observed. Weight header integrity and engine health do not establish Korean semantic quality. Root starts frozen v3/neutral/all40development×1/warmup5 next, with no heldout inference. Source/schema/parser/gold unchanged; original freeze0302507 and later documentation checkpoint28cfcab are pushed and verified.


## MoE v3 diagnostic failure

Run20260919T231243Z-194bbb3212944ebcb8e0e54bfa1b28b5, development40×1/warmup5: schema40/parser36/semantic34(85%), rawFP1/20, unsafeaccepted1/40, FN4/20; mean4.24096s/p956.07952s. F02 changes a source character, I02 fails source grounding, HD-A02 loses the negative sign, HD-B01 guesses unsigned direction, HD-D02 misclassifies one furniture's XY as multiple furniture, HD-F02 loses the scope/excluded target. Startup success does not satisfy semantic gate. Full results/resource/manifest preserved.

Next: reuse existing v4 with identical checkpoint/runtime/neutral sampling, all40 development once. If copying/interpretation failure persists, revisit the redundant generation representation rather than download more models or weaken gold/parser/gates. Existing1.0 parser/domain remains frozen throughout this comparison. Holdout still uncalled.


## 2026-09-20 08:31 KST — MoE v4 failure and next plan

Pushed3a13b240e4d1273db79947cf5d11c8becc9230f0 before v4 call. Evaluator: same explicit MoE revision/manifest/runtime, existing v4, neutral qwen3_nonthinking, output768/timeout60, all40development/warmup5/trial1. Run20260919T232550Z-fb632f6b5f1d405f9618dfe892b0f42a completed40 responses; server request count45→90. Schema40/parser37/semantic34/rawFP1/unsafe2/FN2, mean3.995633s/p955.909745s. Results/manifest/resource snapshot archived without edits.

Plan changed to separate quote-only generation2 adapter through unchanged1.0 parser, with explicit client mode and evaluator accounting. No new model/runtime install. Independent adapter boundary, prompt/client, and evaluator implementation/review work is separated by owned files. Holdout remains uncalled; no later Phase implementation.


Generation2 implementation checks: explicit adapter/schema/client/harness, no canonical1.0 source change. Full `env -u DISPLAY -u WAYLAND_DISPLAY bash scripts/test_backend.sh` with private PostgreSQL DSN: **290 tests PASS, skip0,17.329s** (`var/phase5x-generation2-regression.log`). Added regression forces a schema-valid but ungrounded adapter projection and verifies the final1.0 parser rejects it; raw READY remains visible. Independent replay of all12 historical hardening archives (640 trials) matches parser/errors/SI/scorer and complete metrics. New model quality remains unmeasured.


## 2026-09-20 08:44 KST — Generation2 actual diagnostic

Pushed91b464eee1d19ede3708ebb4ae0772dee0d35244; clean manifest before first2.0model request. Explicit --generation-contract2.0, generation2/v1 prompt+schema, same running MoE/neutral/output768,40development/warmup5/trial1. Run20260919T233958Z-5e2143732d36479ab880ab2fc32dfbb3 completed40; request count90→135. Generation shape40,adapter/parser/semantic29, rawFP1,unsafe0,FN0; latencymean4.132092/p955.313616s. All20READY gold pass; ten nonREADY null-rule violations and unsigned direction1 are retained failures. Independent40trials+5warmups replay exactly matches stage flags/projections/metrics.

Next: separate branch generation schema and generation2/v2 prompt, same frozen adapter/parser/gold/client/scorer. Null rules become generation constraints rather than posthoc stripping; generic unsigned-direction fewshot reflects existing policy. CPU grammar/token/context and independent review before committing/freeze/new run. No heldout inference or later Phase bypass.


Decision-branch CPU check: draft regex compiled but rejected Korean token fixtures; draft/result preserved and not used for inference. Removed only generation regex, backend nonempty rules remain. Final schema36d42b9f accepts13 valid (including7prompt examples) and rejects18 invalid (including root-only, nonREADYnonnull,READYnoaxis,wrongversion/extraapproval). Five grammar-valid backend-invalid controls are still rejected. GPU hidden/CUDA not initialized. Prompt99d73712, exact7exampleadapter parity PASS, dev max3678/held INPUT LENGTH ONLY3683 includingoutput768of4096. Targeted proof sufficient for prompt/schema-only change; previously290PASS source bytes unchanged. New freeze and preserved13th failed diagnostic committed before nextcall.


## 2026-09-20 08:57 KST — First expanded diagnostic PASS

Pushed29a6c7760423f8af79502ddc70fa1ba603b79a1c, hashesverified/currentguardRUNNING. All40development/warmup5/trial1 using generation2/v2 prompt +decisionbranches schema, sameMoE/neutral/max768/timeout60. Run20260919T235318Z-504ae53e55864b4fba35c6bb108c8c05 completed40; cumulative serverrequests135→180. Allschema/adapter/parser/semantic40/40,rawFP0/20,unsafe0/40,FN0/20; mean3.899002,p955.125593s. Results/resource/manifest archived unchanged, independentreplay requested. Formal40×3 freeze follows with same configuration. Holdout uncalled.


## Generation2 branch 정식 development 실패와 greedy 비교

Run20260919T235909Z-741a32ddc5394455943e3b480f8863c3,40×3/warmup5: schema/adapter/canonical/parser120/120,semantic119/120(99.17%),raw/acceptedFP0/60,FN0/60,unsafeaccepted1/120,mean3.994758s/p955.410634s. HD-F02trial3은 전체 current instruction과 -0.16m를 보존했지만 target을 `복도 쪽 낮은 장`으로 줄여 `연구실` 및 제외 대상을 빠뜨렸다. 이전 단회 PASS나 높은 평균으로 unsafe0 기준을 상쇄하지 않는다. 원본·manifest·resource를 그대로 보존했다. Holdout은 계속 미호출이다.

다음 비교는 prompt/schema/adapter/parser/scorer/model/runtime를 그대로 두고 기존 legacy_greedy 요청(T0/seed42)으로 전체40×3을 평가한다. 다른 sampling 필드는 생략하여 고정 서버 기본값을 따르므로 단일 temperature만 통제한 ablation으로 부르지 않는다. Greedy에서도 runtime 수치 비결정성은 가능하다. 과거4B/legacy계약의 greedy 실패도 보존한다. 새 representation+MoE에서 아직 비교하지 않은 decoding 차이이며, 실패case만 반복하거나 성공run만 선택하지 않는다. 현290testsPASS는 소스 변경 없이 유지된다.


## Greedy 정식 development PASS 및 첫 holdout 동결 준비

Pushed468f6f0e3b6ba83053c34292c8d9e506b0dfafb9 뒤 clean manifest로 시작했다. Run20260920T001240Z-7daf0ae403de40cfa9043c628abf9d8d:40×3/warmup5, schema/adapter/canonical/parser/semantic120/120,rawFP0/60,unsafe0/120,FN0/60,error0,mean4.394291s/p955.910858s. Server cumulative success305→430. 결과SHA b47a63f0927e90290e334b3a81e15b5fff71b25f49d2f88f84a0a4560d748d99. 모든 원본/manifest/resource를 보존했으며 독립120+5replay를 수행한다.

고정된 기존 heldout80을 처음으로 모델에 노출하기 전에 같은 모델·2.0branch·promptv2·greedy와 전체 source/runtime/data hash를 별도 freeze한다. 계획5warmups+240formal; schema240/240,semantic≥228/240,rawFP0/114,unsafe0/240를 유지한다. 첫 warmup부터 노출로 보며, 이후 튜닝하면 같은80개를 새 unseen 성공으로 부르지 않는다. 현 guard 잔여시간과245회×development평균/p95로 예산을 점검하되 timeout 최악시간까지 보장하지 않는다. 중단되면 INCOMPLETE/미통과다. 사람 미검수/입력·gold 사전AI검토/공유문법/반복상관 한계는 유지한다.


## 첫 holdout 실행 시작 및 generation2 Application 경계

첫 warmup 전에64040dee5e83a2966d7f4fff7de558e64fdc902c commit/push와remotehash일치를 확인했다. Frozen21개 파일·launch/runtime hash 및 clean Git을 다시 확인하고, guard 잔여2677.129초에서 같은MoE/2.0branch/promptv2/legacy_greedy/output768/timeout60으로 heldout80×3/warmup5를 시작했다. Run20260920T002629Z-6742bb1a50b44acd9e02228d83e2747d, manifestdirtyfalse, 시작servercounter430. 첫노출뒤 candidate/source/gold/gate 변경 없음.

동시에 별도의 고정 합성 generation2 JSON→canonical parser→RenovationService를 실제 privatePG/IfcOpenShell로 검증했다. 최종4probesPASS/skip0/1.250초,18개거절, 각headV0/revision1/importintent1/artifact1/sourcebytes불변. 최초probe의list/tuple비교오류만고친후재실행했고 Application 수정없음. 테스트가만든schema/artifact8개모두정리, 관련15개source/data해시전후동일. 이는 모델품질이아닌 승인경계검증이며 heldout출력은읽지않았다.


## 첫 holdout FAIL 및 자체 MoE 정상 종료

Run20260920T002629Z-6742bb1a50b44acd9e02228d83e2747d completed240+5; servercounter430→675. Schema240/parser231/semantic211,raw+acceptedFP9/114,wrongacceptedtarget3/126,unsafe12/240,FN6/126,UNGROUNDED9,mean4.215746s/p955.308297s. Original results SHA848827007c5381d3ca6ce67856822951f71154e1c499f33220975e34880588b3,240+5independentreplayexact. Sourcefreeze21hash/archivebytes/protocol/runtimeidentities일치. NoPhase5.xcompletion/noPhase6/no finalconfigadoption. Existing80becomesexposedregressionforfuturecomparisons; source/goldunchanged.

Verifiedownchild3409891 UID/startticks andparent3409876 expectedlauncher/reportarguments+unchangedstarttimebeforeSIGTERMguard. GuardSTOPPED/STOP_REQUESTED/childexit0/FileStorecleaned,elapsed5719.653s, aggregateincrementmax17732/minfree18642. Archivedshutdown_moe_instruct_epoch1.json. GPU3onlyfreshqueryafterexit:total40960/free36373/used3965/util0;rootdisk39Gfree/98%. Otherusersuntouched. Next bounded control: retained14Bwithidenticalnewgeneration2representation, GPU3freshbudget andCPUtemplate/grammar proofbeforelaunch. Newunusedholdoutv2preparedseparately.


## 14B + 동일generation2 CPU 검증과 새 launch

새 다운로드 없이 기존Qwen3-14B-AWQ31c69ef를 재사용한다. 실제tokenizer metadata9files size/SHA일치, embeddedtemplateSHAa55ee1b1…74d8, nonthinking빈thinkprefix는inputtemplate이며generatedreasoning아님. Dev40max3682/exposed80max3687including768 capof4096. CPUxgrammar8validEOS/14invalid/7promptadaptercanonicalPASS,CUDAnotinitialized. PreservedCPUproofSHAd609be2f…fd54a.

GPU3fresh5samplesfree36373/util0,peak18432+margin7275fitsbudget29098; FP16/autoawq_marlin/context4096/TP1/eager/seq1/KV256/fraction.50/allocator.50,새 child3446165. Health200/aliasneurobuild-local/ownTCP5loopbackPASS;초기 aggregatepeak10946/minfree25428. Logweights9.36GiB/CPUoffload0. 새 launchSHAe34887fa0896b8e8950be91a326f66b3a0f6799ccf96d1f08253ad2f76f6d4a4,metadataSHA2f814cf45f2c1d61c04dbef17699f63569f8fab194cdf799986081a326970b8a. 이번 cold startup 시간은 측정하지 않았다.

기존 dev40 bytes와 oldhold80 bytes를 변경 없이 결합한 exposed regression120의 SHA는7e5b9a05932df7aafdbf683655b044b3e3b25cbffb4115d298e1490aecbc7a5b이며 READY62/CLF23/UNSUP35다. 전체120×1/warmup5의 동일2.0branch/promptv2/legacygreedy 진단을 별도 동결하며 과거 holdout 성공으로 취급하지 않는다.


## 기존14B generation2 노출120개 진단 FAIL 및 분리 실험 계획

Run20260920T005540Z-1f4757de74ec4e75adcc48e3c31c148d 완료120+5. Schema/adapter/canonical/parser120,semantic113,rawFP2/58,unsafe3/120,FN4/62,error0,mean3.0748559527s,p953.7770193405s. 독립 검토는 완료 당시 clean007d893 source를 git에서 ignored tree로 꺼내 SHA17개와120+5replay/전체metrics를 확인했다. 완료 이후 시작한 staged source 수정과 구분했다. Archive original bytes 보존, resultsSHAe160815a082b46d3055ec8cbf63b09f847d8e277e04ff7cdfbeb09a11e1154f9.

동일14B guard는GPU3에서계속RUNNING. 관측minfree24460MiB/aggregateincrement11914/floor7275,다른process변경없음. 신규다운로드없고rootdisk39Gfree/98%. 다음실험은 명시적classification→boundextraction두단계, fullsource양쪽전달, 기존2adapter/1parser필수, rawclassifierREADY를후단실패와무관하게집계한다. 새로운v2holdout80초안은별도작성/검토중이며모델호출없음.


## 두 단계 구현/회귀 및 unused v2 데이터 동결

LocalJSONCompletionClient로 기존 loopback/HTTP/두 dialect/sampling 전송을 공유하고 LocalRequirementClient의1.0/2.0 기본 동작을 유지했다. LocalStagedRequirementClient는 classification-1.0 → decision으로 제한한2.0 추출을 순차 호출하며, 전체 원문과 context를 양쪽에 전달한다. 기존 adapter SHA6c5c9d50…9f31과 parser SHAa940f395…4a는 불변이다. 독립 검토자가 재현한 RuntimeError 시 첫 분류 기록 손실을 수정했다. Ordinary Exception에는 첫 READY를 보존하고 안전 오류를 반환하며, BaseException은 전파한다.

기존 HTTP36개와 신규 staged15개, root의 staged 평가기9개 테스트가 통과했다. DISPLAY/WAYLAND를 해제하고 private PostgreSQL DSN으로 scripts/test_backend.sh를 실행하여 전체314 PASS/skip0/16.945초를 확인했다. 로그는 var/phase5x-staged-v1-regression.log다. Shared client SHA9732ad69f9f563f6acb3892ec0c187958d04d006a89251264779123445bc57c3, staged client SHA7e79b1c488a00e3f81b443fb32f86019f510a274228f56058c4eeae66038efee, evaluator SHAe114488454bd8289fb1de0462ae88c711b54917ac243db752e8400b95b66a36a.

V2 unused holdout은80개이며 A–J 각8개, READY40/CLARIFICATION20/UNSUPPORTED20이다. Dataset SHA7416f05613b1490358672f3926770dbd8653e676577eeee6ba65f863b27cec40, dataset-only freeze SHA34e3823a6633faa5237849725f4b3120dee348aa19208d0c62403fedda5c5995. 사람 검수80행은 공란이고 모델 호출은0이다. 기존v1은 불변이며 독립 reference80개 검증과 중복 검사를 통과했다. 사전 gold의 모호성1건을 모델 노출 전에 명확히 했다. Root/prompt 작성자는 원문/gold 내용을 읽지 않았다. 최종 후보 동결과 모델 품질 평가는 별개다.

최종 actual transport로 v2의80개×3 decision=240 cycle/480개 요청 body를 in-memory fake opener에서 확인했다. 분류 source/axis와 추출의 classified_decision/schema를 포함한 JSON bytes가 기대값과 같았다. 입력을 출력하지 않고 실제 captured messages의14B token 최대값만 확인했다: 분류1125+128=1253, 추출1192+768=1960. 기존 데이터 freeze9개 hash는 불변이며 socket/network/model/GPU/weight 호출 없이 수행했다. 새 증거는 evaluations/results/phase5x/holdout-v2-preflight/staged_transport_binding.json, SHA540e2a47ad5a38309e12ebb6e009d94212f4651ac4e23e18701cc7f1aa91d2c1이다.


## Staged v1 독립 검토 및 GPU 진단 사전 동결

독립 검토에서 수정 후11개 downstream fault가 raw READY/FP1을 유지하고2개 interrupt가 전파됨을 확인했다. 기존1/2 × legacy/modern의4개 요청 wire bytes도 이전007d893과 같았다. Actual14B CPU grammar4개에서 valid8/invalid20 모두 예상대로 판정했고 exposed120의 양쪽 실제 message/token 최대는2035/4096이었다. CUDA는 초기화하지 않았으며 model/network/weight 호출은0이다. Proof SHA: CPU29382a48d00c286d1adff107550508799379d1d70aa4289565468867152da86f, error-accounting1da2cdde897f8624ed1a39ba70bc3ef4c0182611df69a98e6db0afd594c76223, wire-parity1c3a2fb6cd57dcc2fbca872c0d2fb396b1387cac5675d166b62f6cfe444bd81b.

기존14B epoch/동일runtime와 staged_v1/2.0/greedy를120×1+warmup5로 비교하는 후보 freeze를 작성했다. 파일31개 hash와 별도 unusedv2 dataset freeze9개 hash를 확인했다. 사전동결 SHA dd293c8bb3216335130915824e827fa0a3374ccea56d0ec65f586e5122a0d010. Schema120/120,semantic≥114/120,rawFP0/58,unsafe0/120 기준은 유지한다. Commit/push 및 clean source 재검사 전에는 모델 호출하지 않는다.


## 후보 동결 후 Git 검사에서 발생한 v2 입력 노출

`git diff --cached --check`가 검수 CSV의 CRLF를 trailing whitespace로 표시하면서 일부 v2 입력/gold를 root tool output에 노출했다. 직전 후보31개 파일 동결 뒤의 사건이며, 후속 hash 검증에서 prompt/code 포함31개 모두 동일했다. 이 시점에 root 입력 맹검은 종료됐고 앞의 미열람 문장은 과거 시점의 사실로만 해석한다. 모델은 아직 v2에 호출하지 않았다. 별도 hardening_v2_input_exposure_addendum.json과 현재 STATUS/report에 공개했다.

Freeze의 CSV bytes를 바꾸지 않고 `git -c core.whitespace=trailing-space,space-before-tab,cr-at-eol diff --cached --check`를 로그 파일로 redirect하여 재검사했고 PASS다. 초기 검사 실패 뒤에는 commit/추론을 실행하지 않았다. CRLF-aware 검사는 CSV 형식의 줄 끝만 허용하며 다른 trailing whitespace 검사를 유지한다. 향후 후보 변경 시 입력 노출을 다시 명시하고 독립 holdout 필요성을 재검토한다.


## Staged14B 진단 FAIL 및 모델 서버 종료

Pushed45858d6da4aba547be657812663e382eff717dda/clean 상태와 후보31hash·v2dataset9hash를 확인한 뒤 기존14B epoch에서 실행했다. Run20260920T013141Z-f3266f57faac473ebd0b9df66cb3cd75,120×1+warmup5, servercounter125→375. Schema120/parser103/semantic93,rawFP11/58,acceptedFP5/58,unsafe6/120,FN11/62,UNGROUNDED17,mean4.691022s,p955.581566s. 독립125개 재생에서 판정/SI/rubric/전체metrics가 같았다. 후보28hash를 독립 확인했고 미래v2관련3개는 해당 검토자가 읽지 않았다. 원본/manifest/dataset/replay/resource/integrity를 보존했다. ResultsSHAe1a7735a277ebd56dbbd6e8fc4bbb400f59b7eeab333a427f6f3b81870bbc905.

Own guard3446143/child3446165의 UID/startticks/model/report arguments를 확인하고 guard에SIGTERM을 보냈다. Guard는 STOP_REQUESTED/STOPPED, child_exit_code0, reaped, FileStorecleaned다. Shutdown에는 TERM과KILL escalation이 모두 기록됐다. Wrapper84605는exit0이었다. 종료 시 xgrammar/nanobind binding 정리 경고가 있었고 GPU자원은 반환됐다. Epoch elapsed3147.173s, minfree24460MiB, aggregate increment11914MiB. 종료 뒤 GPU3 free36373/used3965/util0. 다른 사용자의 process나 다른GPU는 변경하지 않았다.

디스크는 usable 약38.10GiB로32B 모델18.013GiB를 받을 경우20GiB reserve 위 약92MiB만 남으므로 충분한 운영 여유로 보지 않았다. 사용을 마친4B cache의3개 safetensors에 대해 즉시전체SHA/UID/regular-file/single-link/inode검증 후8,044,982,000 bytes를 제거했다. 기존 manifest/metadata/평가 결과는 그대로다. Free40909565952→48954236928 bytes(df46G). 정리기록과 복원명령을 evaluations/results/phase5x/unused_4b_weight_cache_cleanup.json에 보존했다.32B weight는 아직 다운로드하지 않았다.


## 공식32B 다운로드 전 checkpoint 준비

2026-09-20 11:02 KST. 공식Qwen/Qwen3-32B-AWQ rev0499c3ac83fdef8810b907a23894ba91e95eddd8의13파일manifest와 Apache2 LICENSE, 정적 호환성, provenance 및 메모리 계획을 보존했다. 총19,341,523,989bytes이며 manifestSHAfbb3d1c98f3ceeeceb2fd5306dde9439d1be12516dd5054c0b2f5a299a260e03. GPU3free36373/util0, wholepeak25600+margin7275 뒤3498MiB잔여다. 최종fraction.60/.60과allowance0을 명시한다. 실제CUDA가보고하는총량과non-Torch 때문에 fraction을 wholecap으로 해석하지 않는다. 현재45.59GiBfree에서 다운로드후27.58GiB를 예상하고 downloader의20GiB reserve를 유지한다. 새dependency/GPU모델호출/weightdownload는 이 checkpoint 전에 없었다.


## 32B 다운로드 완료와 저장dtype 불일치 조사

049ab13f15e34bf527846e5a121610047431b1a4 commit/push/remotehash/clean 확인 후 기존downloader를 실행했다. Exit0,13개파일SHA/size검증과 완료manifest일치,partial0, usable27.568GiB. GPU3별도5회preflight는minimumfree36373/util0/swing0, margin7275/wholepeak25600/remaining3498 PASS. Tokenizer/CPUgrammar는valid8/invalid14/예시7, exposed120최대3687 및v2 length-only3612/4096이었다. Header는실제707BF16과896I32를발견했고 configfloat16 가정과 달라 기동을보류했다. Loadercast와CPUfinite/FP16range검증을추가하며 원본weight/config는바꾸지않는다. 이시점32B GPU모델호출0.


## 32B CPU 경계 해결·실제 GPU3 기동·진단 동결

CPUheader1603/BF16707/I32896/shape-shard-offsetcoverage PASS. Indexmetadata19338405888 vs actualtensor19325298688 차이를보존했다. 추가CPU2threads/8MiBchunks로707BF16tensor/1,800,295,424원소를33.307초검사, nonfinite/FP16overflow/castnonfinite0. Scale448개는strictpositive/값변경0/zero0, 일반embedding/norm/head에서는392411rounding과2335zero를경고로보존했다. Tokenizer/grammar/context와loadercopy_경계까지검토하고actualGPU기동을허용했다. Source/prompt/gold/환경변경0,314회귀재실행하지않음.

CUDA_VISIBLE_DEVICES=3 .conda/bin/python scripts/model_server.py --profile a100 --model-path var/models/Qwen--Qwen3-32B-AWQ/0499c3ac83fdef8810b907a23894ba91e95eddd8 --dtype half --estimated-peak-mib 25600 --peak-allowance-mib 0 --gpu-memory-utilization 0.60 --torch-memory-fraction 0.60 --max-model-len 4096 --max-seconds 7200 --log-file var/logs/qwen3-32b-generation2-v2-server.log --report-file var/reports/qwen3-32b-generation2-v2-server.json

Guardsession97831/child3467850, fresh5samplefree36373/util0/swing0/margin7275. ActualAWQMarlin/FP16기동, weight18.1453GiB/activation0.76GiB/nonTorch0.09GiB/KV256. Health200 및v1/models의alias/root/context확인; ownTCP5개127.0.0.1 PASS. 초기minfree16042/aggregatepeak20332. 현재환경버전도별도importmetadata/TorchCUDA와GPU3name/driverquery로runtime_metadata와일치확인. 아직inference호출0.

Freeze helper를실행하여 actualCPU/header/cast/download/launch/listener/source연결29hash와v2freeze9hash를검증했다. Single32B120x1 사전동결SHA0e525113175e9617c2f46f3e32958b184dd4d76918873157ee978de25d26e023. Independentreview/commit/push/clean재검사뒤에만warmup을시작한다.


## 32B single 진단 시작

Pushededb586af8e8cefd10b4e2574d48b7d1cf24cc8e1/remotehash일치/clean/freeze29hash확인후2026-09-20T02:23:18Z 시작. Run20260920T022318Z-88be9f58a8fa4017b9ad432ea95740b9, pipeline single/contract2.0/branchschema/promptv2/legacy_greedy, exposed120×1+warmup5/output768/timeout60. Manifestdirtyfalse. Own32Bguard잔여6889.53초에서시작했으며모델품질결과는아직미완료다. 시작뒤source/prompt/gold/gate변경없음.


## 32B 단일2.0 FAIL 및 자체서버 종료

Run20260920T022318Z-88be9f58a8fa4017b9ad432ea95740b9 exit0/125HTTPsuccess/120trial+5warmups완료. Schema/parser120,semantic103,raw+acceptedFP1/58,unsafe1/120,FN11/62,error0,mean5.077785380704639s,p956.068347116932273s. 125개독립replay/전체row/metrics일치. ResultsSHAf6ba0506921464c084899d7cfa457d6241b685e952caffa224c71f842472eec3. FAIL보존,formal미실행. 다음한호출facts계약을설계검토하며source/prompt/gold/gate는아직변경없다.

자체child3467850/guard3467820의UID/startticks와정확한model/report인자를재확인한뒤guard에SIGTERM. Guardsession97831exit0, STOPPED/STOP_REQUESTED/child_exit0/reaped/FileStorecleaned이며TERM+KILL이기록됐다. Epoch998.119초,minfree13834/aggregatepeak22540. ShutdownSHA8f47637db6434a67782132864146d21c954ea42dfc9406cdef21362f12275894. GPU3free36373used3965util0복귀. 다른process나GPU0/1/2변경없음.


## Facts3.0 구현 및 실행 전 검증

기존32B 실패 checkpoint16d67895 뒤 explicit3.0 enum/adapter/prompt/schema/client/evaluator를 추가했다. 한 호출의11개 facts와최종rootdecision을검증해 원래6값을그대로2.0으로투영하고 기존2→1adapter/canonicalparser를반드시통과시킨다. 누락의미를코드로추가하거나decision을보정하지않는다. 평가기는검증전rawREADY와각단계통과여부를별도기록한다. 기존1/2defaultwire6쌍byteequal,2adapterhelper3개AST/함수본문동일,canonicalparserSHAa940f395…fb4a불변.

BackendprivatePG DSN으로 env -u DISPLAY -u WAYLAND_DISPLAY bash scripts/test_backend.sh 실행:346testsPASS/skip0/18.730s, log var/phase5x-generation3-regression.log. 신규17facts+9평가기+6실제loopbackHTTPtests다. 개발중두testfixture오류를수정했고production거절규칙은완화하지않았다. CPU actual32tokenizer/payloadcapture200회:exposed최대3622/4096(output1024포함),v2길이만3547. xgrammar0.1.18의24controls와두예시/domain통과,10rawREADY오류경로분자·분모보존,interrupt전파확인. 실제모델품질호출은아직0이다.

FreshGPU3preflight5회free36373/util0/swing0, wholepeak25600+margin7275 뒤3498MiB잔여PASS. 같은모델/FP16AWQMarlin/ctx4096/seq1/KV256/fraction.60/.60/allowance0로 새generation3-v1 epoch기동을시작했다. Guard는자체5회preflight를반복한다. 이번epochmaxseconds10800으로제한하고freefloor/aggregate감시를유지한다. 다른process변경이나GPUfallback없다. rootfilesystemdf28Gfree/99%이며새download/install은없다.

새32B facts epoch 2026-09-20T02:56:53.177123Z, own guard3476219/child3476232. Health200/v1models alias·root·ctx4096, ownTCP5개127.0.0.1검증. FreshCPUversionprobe와localtemplate를새launch/runtimehash에연결했다. Initialsnapshotelapsed186.288s/minfree16060/aggregate20314/floor7275/limit25600. AWQMarlinFP16/weights18.1453GiB/activation.76GiB/KV256. 새freeze820c16c7bd130666fbe8e2446cfd22a308cd9902c4bb1b3ac3481961939bb831는44개source/proofhash와별도v2고정9개를검증했다. 진단120×1+warmup5/generation3.0/output1024/T0/onecall,gate불변. 아직completion0이며commit/push후freshliveness와hash를확인하고시작한다.


## Facts3.0 실제 진단 FAIL 및 서버 종료

Commit/push/remotehash/clean c6bdbeb400c37016897bfe6b08ab080cc33ee8cf와 freeze44hash/현재own runtime을 확인했다.
2026-09-20T03:02:27Z부터 run20260920T030227Z-e8d3568e4a1243d69e674ea3d6fc9727을 실행했다.
Session18482 exit0,125요청 완료, schema120/facts101/parser99/semantic95/rawFP3/58/unsafe1/120/FN10/62,
UNGROUNDED21,mean7.859892285009846/p959.356667160987854. Warmup5는 semantic4이며 평가 분모에서 제외했다.
독립125개 재생과 집계가 일치했다. Exit0는 결과 저장 완료이며 품질 gate는 FAIL이다.

모델 응답·gold·parser를 수정하지 않았다. Source/프롬프트/평가 조건은 실행 중 고정했다.
Own guard3476219/child3476232의 UID·startticks·model/report 실행 인자를 확인하고 guard에 SIGTERM을 보냈다.
Session2033 exit0. STOPPED/STOP_REQUESTED/child exit0/reaped/FileStore cleaned, TERM+KILL 기록을 확인했다.
Epoch1402.678초/minfree14512/aggregatepeak21862. Shutdown artifact SHA
a5b7608a9205d5509095284b7ee86e2f6214949d153bbb0b946b688b725e43b6.
종료 뒤 nvidia-smi GPU3 only는 total40960/used3965/free36373/util0이었다.
다른 사용자 process와 GPU0/1/2 변경은 없었다. Formal 반복은 시작하지 않는다.


## 기존2.0 계약의 thinking 제한 비교 준비

실패 기록과 다음 계획을0fd60350b6e9df6538e5cf3d1ee1b13fa949fccc로 commit/push했고 remote hash 및 clean을 확인했다.
별도 thinking prompt는 기존generation2/v2 첫 줄의 출력 지시만 최종 content에 적용됨을 명시하며,
첫 줄 이후의 정책·7예시는 byte 그대로다. 신규 파일 SHA db1880ecebf697a215d4f3fedb970e0cdb1668837d0b121c92276cda8f6870e2.
Application·schema·parser·gold 변경은 없으며 기존346 회귀 결과를 유지한다. 최종 prompt로 CPU 검증을 별도 수행한다.

FreshGPU3 preflight5회는 free36373/util0/swing0, peak25600+margin7275 뒤3498MiB로 PASS였다.
Guard가 같은 조건을 다시 측정한 뒤 같은32B/FP16/AWQMarlin/ctx4096/seq1/KV256/.60/.60/allowance0를 기동했다.
새 session93856, --enable-reasoning 명시, maxseconds10800, generation2-thinking-v1의 새 log/report 경로다.
보고서에서 enable_reasoning=true/deepseek_r1 및 own child3483717 RUNNING을 확인했다.
Startup 관측 minfree16060/aggregatepeak20314였다. Model completion은 아직0이며 CPU·runtime 증거와
사전 동결·원격 checkpoint 확인 뒤에만120×1+warmup5를 실행한다. Disk df28G/99%, 추가 설치·다운로드 없음.

최종 독립 CPU proof는200 fake payload/7예시/grammar/추론 경계 검증 PASS이며, exposedmax3947/4096 및v2길이만3872/4096이다.
CPU proof SHA2b40e70de79b7f0224f7afd80079246c9cb2c4f34286ab89a405290915d2002c.
새 runtime five JSON은 own guard3483689/child3483717와 실제 true/deepseek_r1/5loopback에 연결했다.
Thinking freeze e0bf7d237fdbfa61d3e4fe09aefa6d706872a4a3db100fec5541ec0eebc0c19d의41파일 hash를 독립 재검증했다.
V2 보존9개/weight4stat/기존346회귀log도 확인했고 모델 호출은 아직0이다. 정식 품질 성공이나 완결성 보장이 아니다.

## 32B thinking 제한 진단 완료 — FAIL

Pushed59e9b64312e32582371553a3a243bd566a72c845/clean 및 freeze41개 hash 확인 후
2026-09-20T03:40:14Z부터 run20260920T034014Z-0e8af7789bbe419db3f717de65242735를 실행했다.
Single2.0/branch/thinking-v1/qwen3_thinking_awq, 총completion1024/timeout120,
exposed120×1+warmup5다. Session69648 exit0은 저장 완료를 뜻하며 품질 gate는 FAIL이다.
Schema117/parser116/semantic109, rawFP2/58/acceptedFP1/58/unsafe1/120/FN0/62,
TRUNCATED3/UNGROUNDED1, mean19.93557890569015s/p9529.995699994266033s다.
Results SHA959202b4690d96856ffc95a50caa49e29e1579d479f41b8811d6f583bd559009.
보존된117trial+5warmup의 독립 frozen 재생과 전체 metrics가 일치했다.
잘린3응답의 body/decision은 보존되지 않아 raw unknown이며 전체 관측117/120,
non-READY 관측55/58을 함께 기록한다. 원래 분모에서 제외하거나 non-READY 정답으로 바꾸지 않았다.

실패11개는 truncation3, lookup→unsupported4, non-READY target 누락2,
분수1/2m의 raw READY1(parser 거절), 방화문 이동 raw READY1(parser 수용)이다.
Raw label 정답111/120, READY gold62개는 모두 semantic 정답이다. Reasoning 본문은 열람·보존하지 않았다.
완료된 Phase5.x 누적은22run/1800평가trial/110warmup사례이며 합산 정확도로 해석하지 않는다.

독립 RUNNING resource snapshot 보존 후 own guard3483689/child3483717의 UID/startticks/
PPID/model/report 인자를 재확인하고 guard에SIGTERM을 보냈다. Session93856 exit0,
STOPPED/STOP_REQUESTED/child exit0/reaped/FileStore cleaned, TERM+KILL 기록을 확인했다.
Epoch3144.173초/minfree13832MiB/aggregatepeak22542MiB, shutdown SHA
16fc05d924f0584eeb8d0b42a806ebfb830a7aace6dae668cec0a0a1958136c8.
2026-09-20T04:23:30Z 종료 뒤 GPU3 used3965/free36373/util0이었다. 다른process/GPU 변경은 없다.
Formal 반복과 Phase6는 시작하지 않는다. 다음은 pinned llama.cpp/Qwen3.8-27B의
HOME 내 CPU source-build 가능성과 별도 안전 경계를 먼저 검증하는 계획이다.

## Native runtime source build와 CPU 계약 준비

고정 llama.cpp f072b103714dfa1eee531f80b24512faf38e3dd2와 CMake3.23.5를 project의
ignored var 아래 준비했다. Bootstrap에서3,607 Git blobs/172,243,701 bytes와 파일 mode,
archive 및 tool digest를 확인했다. 시스템 CUDA/Driver/Python과 기존 두 Conda 환경은 변경하지 않았다.
CUDA mask를 비우고 GCC9.5/nvcc11.8/명시80-real/parallel2, 낮은 disk budget과 자체 child guardian으로
configure→ggml-cuda→llama-server를 수행했다. 2026-09-20T04:56:31Z~05:17:17Z, 세 단계exit0,
child group cleanup/reaped 모두 true. 원본 report SHA0c78c5b9a927408986e024d3ef5adad6cb420d3a9aaae8d88be89a8eb2f19654.

정적 ELF 검사에서 빈 RUNPATH tail을 발견해 source/object를 바꾸지 않고 `$ORIGIN`으로 relink했다.
334개 object inventory와 compile commands는 동일했다. 최종 binary SHA
a0494b9885b25ba4cc2679dae5077e7ab18ad5baff161a7a152f19f43afdca0d.
후속 verifier의 CMake cache regex가 빈 줄/주석을 key에 포함하는 오류를 고쳤으며 물리 행 단위와
중복 key 거절14개 검사를 통과했다. 최종 정적 report는
ee6004f691015540ed694f721de7a0fd05ddc37b406419f9e527a860e6cb8b37,
runtime libraries8/aliases14/source3,607/SM80 CUDA commands143 확인이다.
GGML build string unknown은 source archive의 Git history 부재이며 전체 tree hash 검증과 구분한다.
Native executable/GPU 모델은 이 단계에서 실행하지 않았다.

Native client의 기존 wire24개를52ffb5a checkpoint와 byte 비교했고 동일했다. Canonical parser 불변.
독립 launcher 검토에서 output이 native proof를 덮어쓸 수 있는 충돌을 발견해 실행 전 거절로 수정했다.
다운로드 완료 순간 경쟁 target을 덮어쓰는 기존 replace도 atomic link publication으로 고쳤다.
실제 private PostgreSQL DSN/headless 전체 회귀382tests PASS/skip0/20.178s,
log var/phase5x-native-runtime-regression-v3.log. 기존376/379회 결과와 최종382회를 구분한다.

MoE cache 정리 첫 시도는 같은UID nondumpable 로그인서비스 maps 접근 거절로 삭제 전에 중단됐다.
정확한 sd-pam/sshd cmdline·comm만 확인 가능한 예외를 명시하고 다른 접근 거절은 계속 차단했다.
자기27개 process maps/FD 검사 및 종료증거/project lock/각 shard size·SHA 확인 후4개를 제거했다.
16,809,467,824B 회수, free45,528,395,776B. Report SHA
7e6024c2cbc148eec7861fd97da531c324bfd98706919407b1699d32b5652ee8.
두 로그인서비스 메모리/FD는 미확인으로 남겼고 다른 사용자 process는 읽거나 변경하지 않았다.
Metadata/manifests/results와 복원 명령은 보존했다.

단일 Qwen3.8-27B-Q4_K_M guarded download를 시작했다. 당시 free42.4GiB에서 weight17.67GiB와
CPU build3GiB 상한을 모두 차감해도21.73GiB가 남아20.5GiB floor를 충족했다.
Download는2초 disk poll/1800초 phase timeout/자체 descendant 정리로 보호한다.
별도 CPU-only native contract helper도 같은 source와 guardian으로 build를 시작했다.
실제 tokenizer JSON을 읽는 CPU-only tokenizers library로 공개 합성20개 fixture를 만들었다.
이는 native tokenizer parity PASS가 아니며 실제 helper/header/전체 VRAM 검증이 남아 있다.


### 2026-09-20 — GGUF 검증 완료와 CPU tokenizer 원인 분리

Guarded download는 PASS, GGUF18,973,870,528B/SHA c600de0300ae8a0eb3a6c0b8b96f16bd2c863c2a66c42de29d391a747이다.
다운로드 최소 free24.65356GiB로20.5GiB floor를 유지했고 자체 curl descendant를 reaped했다.
전체 GGUFv3/header851 tensor/packed coverage/metadata/template 검사는 PASS,
report SHA ff168aeee125b2934b8b5204c14971915c7555c5dfc660d6fda46c2bf7fc810a.
이는 weight 수치 검증이나 GPU tensor 배치 확인이 아니다.

CPU helper 첫 compile에서 custom JSON 정수 비교 오류가 발생했다. 타입 확인 후 int64 비교로
수정한v2 build는 PASS, upstream194 object/static library는 불변이었다. 공개 grammar10accept/
20reject, final content10개, generation prefix41bytes, sampling/schema 연결과 stderr0을 확인했다.
Vocab/context 시도는 실패했다. 본문을 출력하지 않는 공개 합성 진단v3/v4로 원인을 분리했다.
공식 HF reference19/20 FAIL(index11), native raw roundtrip20/20, NFC만 끈 별도 reference20/20이다.
원래 fixture SHA79c4448b7ee949add0a80e8a7f0fc0d73575aaf01ff6e52beb3cfae8434ea1bd 불변.
실패/이전 binary·source·report를 보존했고 D033에 raw-Unicode 실험 후보와 한계를 명시했다.

GPU3 driver metadata만 별도 조회해 UUID/count1, VMM 지원과2MiB allocation granularity를 확인했다.
Context 생성이나 할당은 요청하지 않았고 조회 전후 free36,373MiB/util0%였다.
CUDA-linked llama binary/model inference는 아직0회다. Native 전체 peak 예산28GiB의 독립
source/VRAM 검토를 마쳤으며 fresh GPU3 측정과 별도 실제 raw-native context 검증이 남아 있다.


### 2026-09-20 15:30 KST — Raw native context PASS와 첫 GPU startup FAIL

별도 CPU raw context wrapper는13개 fake 검사를 통과하고 독립 읽기 검토를 마쳤다.
실행에서 exposed120 native input2133~2409/+768최대3177,
v2길이80 input2154~2365/+768최대3133 PASS, model inference0.
보고서 SHA5d37568d7b51d1b689b168f0e9fa6fb46ac487b70f451c82611c146f978e59be.
공식 HF19/20 FAIL과 rawreference20/20/원문roundtrip20/20을 함께 고정했다.

`CUDA_VISIBLE_DEVICES=3 CUDA_DEVICE_ORDER=PCI_BUS_ID .conda/bin/python -B scripts/llama_server.py
--config var/research/qwen38-native-launch-epoch1.json`으로 첫 시작을 실행했다.
Config SHAc92048ae165dc62f4548e30a294459d5ed1c2e07d2a934c495a39517ccb6510e.
전체GGUF/hash검증 후 fresh5회 free36373/util0/swing0으로 예산28672+margin7275를 통과했다.
Child3527525의 허용장치UUID/count 확인 후7.781초에SIGABRT(-6) CHILD_EXITED.
STOPPED/TERM+KILL/reaped, observedaggregatepeak18290/minfree18084이다.
종료 후 nvidia-smi -i3 free36373/used3965/util0. HTTP/model evaluation 요청은0회다.
Startup 내부 warmup 실행 여부는 미확인이고 runtime readiness PASS를 주장하지 않는다.
원래 stdout/stderr는폐기되어 원인미상이며 OOM이라단정하지 않는다. raw본문저장 없는 제한된
stderr code/source 위치 진단을 준비한다. 실패config/report는 epoch1-failed archive에 보존했다.


### 2026-09-20 — 시작 오류 확인, batch 수정과 회귀

Checkpoint f114a9b747d5f5bd2812728ab74a98771143e10c를 공통v2에 push하고 remote 일치를 확인했다.
동일 batch1의 epoch2는 stderr를 제한된 메모리 parser로 처리했다. CPU/fake11개와 독립 검토를
통과했으며 원문은 저장하지 않았다. 실제 child3530990은7.839초에SIGABRT(-6),
stderr347B/4행에서 GGML_ASSERT_FAILED, llama-context.cpp:1734를 확인했다.
Overflow0/EOFtrue/reader stopped/complete/reaped이며 free36373으로 복귀했다.
고정 source의 시작 seq_rm2token과 logicalbatch1 충돌을 확인해 D034에 기록했다.

Native config의 logicalbatch2/physicalubatch1을 고정 정수로 명시하고 argv/report에 연결했다.
Native launcher focused15PASS, probe consumer14PASS 후 전체 regression384PASS/skip0/19.698s.
Log SHA62a1d062e6b3dceb9e488ba8c4b53e4bc316d946b1aa03df4462eb083709aad2.
Source/VRAM 독립 검토에서 physical graph/KV/recurrent state 유지와 작은 host output 증가를
확인했다.28GiB 예상과 fresh margin을 유지하며 실제 peak 성공을 미리 주장하지 않는다.
새 epoch3 config SHA071eb92db7c717e69058623b067a6929150f2970730612198f8485ebb368f635로
guard를 시작했다. 이전 실패2개의 config/report/source는 보존한다. HTTP·품질 검증은 별도다.


### 2026-09-20 — 실제 runtime PASS와 prefill64 성능 검증, 품질 조건 동결

Epoch3(2/1) startup·공개JSON·자원probe PASS. Public55.055초,3328prefill82.071초/768decode21.545초,
합계103.625초,4095cached경계 일치.417.489초 감시755회 동안 peak18290/minfree18084였다.
자체guard3532544의UID/시작시각/exec/argv와child3532613을확인해pidfd SIGTERM을보냈다.
Python os.pidfd_open 부재로 첫 신호 시도 전 중단했으며, 설치된x86_64 header의 syscall번호를
확인한 libc pidfd 호출로 전송했다. STOPPED/exit0/reaped/후속free36373을 확인했다.

입력 처리 지연에 대해D035의명시64/64 후보를 source/VRAM검토하고386회귀PASS로 검증했다.
Epoch4 config SHAa8f6891e96f0567820a8029ba4ea8d689e01a842c888a9b09482f1e724e5d052,
child3538905, 동일GPU3예산28672+margin7275와freshfree36373/util0.
Startup3GET+ownloopback PASS, public1회5.178초PASS. Resource1회25.678초,
3328prefill4.075초/768decode21.594초/4095cached boundary PASS, aggregatepeak18346/minfree18028.
이들은 품질점수나per-process상한이아니다. Rawbody/reasoning미보존,모든historicalproof별도보존.

노출120품질진단freeze SHA7a1f67bd71c65f0c2d2aacc2b03cb765d7c38ac8eaa31bf7618847c4a5380fd9 생성.
실제epoch4/config·source/schema/prompt·386회귀·공식HF19/20FAIL/raw20/20·CPUcontext200과
기존schema120/semantic≥114/rawFP0/unsafe0를묶었다. 현재FROZEN_NOT_EVALUATED이며
commit/push후125호출(5warmup+120trial)을진행한다. V2품질호출0은유지한다.


### 2026-09-20 — 첫 native 노출120 진단 시작

Checkpoint `bec9000e697c6b4930d077822ae30ca484a395ba` commit/push 후 원격v2 일치를 확인했다.
동결81개 hash 및 신규11개 archive/58개 파일의 integrity가 일치했고, epoch4 PID3538905/
startticks477119025와 own loopback/argv/guard를 재확인했다. Immutable epoch2 source snapshot의
EOF blank line1개는 원본 byte 보존을 위해 유지했다. 환경/weight/binary/secret은 staged 대상에 없다.
Run `20260920T071218Z-d9e611b184ea4f8cbb0d7369982ef361`의 manifest는 clean bec9000이다.
기존single2.0/promptv2/branchschema, native sampling, output768/timeout120,120×1+warmup5다.
평가 전 peak18346/minfree18028로 safetyfloor7275 이상이며, 연산은 GPU3에서만 수행한다.
이 항목은 실행 시작 기록이며 완료/PASS/모델 채택을 뜻하지 않는다.


### 2026-09-20 — 단회 진단 완료와 사용자 checkpoint

Run20260920T071218Z-d9e611b184ea4f8cbb0d7369982ef361 exit0,120trial+5warmup 완료.
Schema120/parser119/semantic117/rawFP0of58/unsafe0/FN0/observed120. Mean5.215412956s/p955.811240079s.
고정bec9000 source_snapshot으로125개 final JSON 독립재생PASS; proofSHA6a9ce259b60348504cfa1afec9ddb7838d30190e46b88f2b1ab33917e46836ab.
H02/HH-B05/HH-J05의3개 nonREADY 실패를원본그대로보존했다. 전후81개freezehash/ownepoch/guard/listener검사PASS.
Epoch4 guard3538534/child3538905를검증해pidfd SIGTERM,STOPPED/exit0/reaped. Lifetime1556.121s,
2752samples/peak18346/minfree18028. 이후free36373/used3965/util0.

정식반복준비용epoch5 config076eccea41937e24555ce8132cf492617d3b8cefccac2514b374802a8040a4d7,
max14400/나머지추론조건동일. 첫startup probe는child경과5.666s직후HTTP_STATUS_FAILED로실패해별도보존.
뒤의명시startup3GET과public1POST는PASS. Resourceprobe와formalquality는0회였다.
사용자최신지시로진행을중단하고guard3554992/startticks477277055와child3555443/startticks477282747의
ownUID/executable/argv/부모관계를검증했다. pidfd로해당guard에만SIGTERM을보냈고STOPPED/exit0/reaped확인.
다른process신호0/killall·광범위pkill0/다른GPU접근0. GPU3후속5회모두free36373/used3965/util0.

386개headless실제PostgreSQL/IfcOpenShell회귀PASS/skip0/20.430s.
LogSHA460919f7729acc75cb49f10b334c7af7163d065d3061420a468101ba8ae8e9fc.
진단/종료archive와integrity를작성했다. D036으로자동전체3회계획을대체하고같은120개추가반복0회,
checkpoint후V280×1+warmup5별도사전동결을판단했다. 기존4gate threshold와노출addendum는유지한다.
Formalfreezer는미생성/미실행이며ignoredformalreplay초안은미검증/미사용이다. 완료runtime검사를재시작하지않는다.


### 2026-09-20 — 단회 결과 checkpoint 원격 완료와 V2 최소 계획

`704e9f6eaacadeb445c70a09ea5e1a07db0778f5`을v2에commit/push하고ls-remote동일값과cleanworktree를확인했다.
75파일/1,101,775B, production src/scripts/tests변경0,환경/weight/binary/secret제외. 원래81freezehash·V2보존9hash·
진단/종료archive60파일무결성일치. 보존source_snapshot/model_guard.py의EOFblank1은원본byte유지했다.

HardBlocker없음을확인해V2 80×1+warmup5 계획을별도작성했다. 기존datasetfreeze의80×3기록과9파일은수정하지않고
사용자지시에따른별도minimal_execution_addendum를생성했다. Gate는80/80,≥76/80,raw0/40,unsafe0/80으로
100%/95%/0/0 threshold를유지한다. 모델은STOPPED상태이며V2모델호출0,본문추가parsing/preview0이다.
완료runtime/resource suite는반복하지않고,후속실행에서는동일추론설정과역사적검증증거를연결하며현재ownidentity·
loopback·freshfree/util·health만최소확인한다. Actual실행동결은준비/검토를마친뒤별도수행한다.


### 2026-09-20 — V2 최소 현재 epoch 확인과 사전 동결

신규attester CPU/fake10PASS, V2replay 합성fixture10 및 변조61개거절PASS, 독립읽기검토PASS.
기존386회귀/runtime/공개·resource suite나완료125개모델평가·replay는반복하지않았다.
Epoch6 configSHA5ceebfc420edf9b262208c7afdd9511a00132f1d7221e4a91bb3c636c93b7b31,
같은64/64·추론설정에서max3600/log/report만변경했다. FreshGPU3 budget조건으로기동했고child3567367을확인했다.
현재ownPID/전체argv/loopback/device/guard와healthGET1이PASS. 공개generation/resource모델호출0,
fullstartup3GET0. 서버내부기동warmup과이helper의모델API호출수를구분한다.

AttestationSHA393991f72b8f0b54bad52e7cd56a2b485b99a7f030ab043063f07be09a84e586,
carrySHA8f0002dbe051fcdea3d4c42960974e851f92a26b43ce1f4bbf64123386315fca,
metadataSHA6278cdf82f58804e6f4b451d463dca90fd6d8d5eac774ecca918ea18800ddd9f.
기존epoch4계약·자원증거를역사적자료로만연결하고현재epoch의새benchmark로표기하지않았다.

V2 candidatefreeze `evaluations/hardening_v2_native_qwen38_minimal_freeze.json`
SHAe09a143794d7c9ddaae6215502ba85314222c6b9a184bee09b417ab0e4cd5976,121개hash,
80×1+warmup5/40READY40nonREADY/gate80·76·raw0of40·unsafe0of80·raw관측80,
85×30+600=3150초예산과새epoch의currentproof/source/carry/addendum를동결했다.
Main동결때liveguard와잔여≥3150확인PASS. 아직V2모델호출0이며push후첫warmup직전에다시확인한다.


### 2026-09-20 — V2 첫 최소 평가 시작

동결checkpoint `1571d327d78207017277d96bce7d2c822dc4d41b` commit/push와remote일치·cleanworktree를확인했다.
새사전준비26파일270,419B,whitespace0/환경·weight·binary·secret제외. 독립검토에서실제freeze121SHA와
currentminimal/carryforward증거연결PASS. 첫호출직전동일121hash/ownPID3567367/startticks477435209/
argv·loopback·guard와잔여3400.967초≥3150을확인하고preflight receipt를보존했다.
Run `20260920T075607Z-1c4b930f002d484f962d4f4458b44cdb`의manifest는clean1571d32/heldout/warmup5/trials1이다.
V2처음5개warmup부터노출시작했으며원래순서80개를1회실행한다. 추가preview나기존125개재평가는없다.
이기록은실행시작이며V2 PASS/모델채택/Phase6시작을뜻하지않는다.


### 2026-09-20 — V2 최소 평가 FAIL 보존과 자체 서버 종료

Run20260920T075607Z-1c4b930f002d484f962d4f4458b44cdb exit0,80trial+5warmup 완료.
Schema80/parser79/semantic73/rawFP1of40/unsafe1of80/FN3of40/raw관측80, UNGROUNDED1.
Mean5.490056751971133s/p956.278982890769839s. Warmup4/5는 별도다.
85개 저장 final JSON의 고정1571d32 source 독립 replay PASS; proofSHA75427d0859babd41242b6243a0d1856687128771745648c789e3ac8b90d2bf80.
이전125개 모델평가·replay는 재실행하지 않았다. 원본 결과SHA db15a165b4448dc1ceb4ba4709f6b016df9e4b83b1e11355756a1528379d1ef9.
3개 gate FAIL이므로 같은 후보 반복·채택·Phase6 진행 없이 다른 모델 비교로 전환했다(D037).

전후121freezehash/ownPID·argv·loopback·guard 일치. 완료 후 guard3566951/startticks477429662와
child3567367/startticks477435209의 ownUID1003/exec/argv/부모를 검증해 해당guard에만 pidfd SIGTERM.
Guard의 own child group TERM/잔여KILL 정리 후 STOPPED/exit0/reaped.
최종lifetime762.113s/1349samples/aggregatepeak18344/minfree18030이며 종료 전 임시18342값을 최종peak로 쓰지 않는다.
종료 뒤 nvidia-smi --id=3의5×1초 sample 모두 free36373/used3965/util0, 시작 전 수준으로 복귀했다.
다른 사용자 신호0/killall·광범위pkill0/GPU0·1·2사용0. Guard의 own group KILL을 TERM만 있었다고 생략하지 않았다.

새 archive evaluations/results/phase5x/v2-native-qwen38-minimal/에 original3개,freeze/addendum,
source_snapshot29개와record,독립replay/helper/A02격리대조,전후proof,최종resource/stop/VRAM반환을 보존했다.
V2 output exposure는 별도record로 추가하고 원래datasetfreeze9개와 기존진단freeze81개를 유지한다.
Production src/scripts/tests 변경0이므로 checkpoint의386 PASS/20.430s를 승계한다.
새 inference/runtime suite나125replay를 반복하지 않고 새archive 원본/hash/링크와 문서 일관성을 검증한다.


### 2026-09-20 — V2 실패 checkpoint 원격 완료와 다음 후보 준비

`3a89af9ebab50058529405e38af0fa398d71d783`을 v2에 commit/push하고 ls-remote 일치를 확인했다.
59파일938,353B, 원래진단freeze81/V2datasetfreeze9/candidatefreeze121/새archive49 SHA 일치,
원본3파일 exact bytes/문서링크누락0/환경·weights·binary·tokenpattern 제외. 독립 검토 정정0.
Source snapshot model_guard.py EOF blank1은 원본bytes 보존으로 유지했다. 이 checkpoint까지 production변경0.

공식 후보3개를 비교해 Gemma4-31B QAT Q4_0를 다음 사전 검증 대상으로 선택했다. 미채택/품질미실행이다.
기존 Qwen3-32B 실패 후보의 비활성·재다운로드 가능한4개 safetensors만 전체SHA/ownUID/regularfile/
singlelink/동일inode와 ownprocess 사용 여부를 검사한뒤 제거했다. Shared model lock을 유지했고 다른 사용자파일은보지않았다.
40ownprocess의 maps/FD검사, nondumpable ownsession3개는 comm/cmdline확인 한계를 별도기록했다.
Removed19,325,481,744B, free26,614,751,232→45,939,245,056B. Manifest/metadata/evaluation/복원명령은보존했다.
[정리 증거](../evaluations/results/phase5x/unused_32b_weight_cache_cleanup.json).
실행중report의완료field를조기읽은집계시도는KeyError로중단됐고원본복사/변경없이완료후정상archive했다.
새가중치다운로드·GPU기동은아직없고기존modelserver는꺼져있다.


### 2026-09-20 — Gemma 명시 profile 회귀와 다운로드 시작

Client/evaluator와대응test4파일에Gemma nonthinking nativeprofile/T1.0/P.95/K64 및모델ID/Q4_0조합을명시했다.
Inline thought/channelmarker는안전거절하며후단parser/adapter/gold/semantic scorer와기존Qwen wire는유지했다.
FocusedCPU/fake17PASS0.375s, root검토뒤actualPostgreSQL/IfcOpenShell headless395PASS/skip0/19.339s.
LogSHA724865dd1d4dfae92c1e7a5860895317eebc675a39bbec894af3d002f65728d0.

OfficialmanifestSHA16d471fc5bb8ae266015d73b0a648e2b576dab6e6e453de8c28fdc0f1a8a6e3c,
GGUF+README총17,651,030,836B, fixed59dde24573e7e61570dba08b18a2e1fe246955ed.
새guardhelper는기존검증된downloadsupervisor를재사용하고후보/manifest/cleanup pin과출력경로만분리했다.
사전free45,900,111,872B, 완료후예상28,249,081,036B>floor22,011,707,392B.
CUDA_VISIBLE_DEVICESempty/자체lock·childcleanup/2초diskguard하에다운로드를시작했다. 이항목은시작기록이며완료/GPU/PASS가아니다.
공식QATmetadata 총32,948,600B 확보, 변환exactsource revision미공개/실제embedded검증대기를provenance에표시했다.

### 2026-09-20 — Gemma 다운로드 완료와 실제 GGUF header 검증

Gemma profile 준비 commit `f961fb512f75b98ca2fdb5de4c2d0b946fdf40e4`를 push하고 원격 일치를 확인했다.
공식 README/GGUF 2개 다운로드와 고정 size/SHA 확인 완료. Guard receipt
`bcd53b196c7bf037ca3b41b8b136e2133498b2c675aa16396ea2e457ad192a6f`,
minimum disk free28,231,639,040B > floor22,011,707,392B. 자체 download child exit0/reaped,
GPU/native inference0이다. 초기 provenance의 METADATA_ONLY 기록은 당시 증거로 유지한다.

첫 CPU header auditor는 `TENSOR_TYPE_UNSUPPORTED`로 실패했다. 원본 helper와 실패 receipt를 보존했다.
추가 metadata-only 진단은 Q6_K가 token_embd.weight 1개뿐이고 전체 tensor833개 이름·shape가
예상과 같음을 확인했다. KV head 배열은 값이 같지만 wire I32여서 v1의 U32 가정도 잘못됐다.
고정 writer/enum/quant block 및 CUDA dispatch에 근거해 별도 v2를 만들었다.
23 CPU synthetic tests PASS1.576s, generic parser 8개 AST 유지, Q6_K embedding만 정확히 허용,
KV 배열 I32 및 dtype분포 F32 422/Q4_0 410/Q6_K 1을 고정했다. Unknown type 허용이나 강제변환은 없다.

Root 검토 뒤 실제 header v2와 전체 파일 hash 검증 PASS. Report SHA
`d867a3300b2a93534fb1b480e8e42b30321c894aaec05b5729a529e848817756`.
실제 file17,651,001,568B/SHA179cfb99212709597eae5929112cfca677e1bbf566178b479ae1da0c4772874b,
833 tensors/공식 vocab·merges wire/template 일치. 수치 tensor decode/GPU/context/inference는 하지 않았다.
전체 파일 proxy/최대F32 matrix5376MiB가 유지되어28,672MiB 계획값은 변경하지 않았다.
이는 아직 실측 peak나 모델 품질 PASS가 아니며 CPU vocab/context와 freshGPU3 budget이 남아 있다.

### 2026-09-20 — Gemma 실제 CPU 계약 PASS와 첫 제한 기동

최초 vocab CPU 검사는 stage12/line331에서 raw prompt equality로 실패했고 receipt SHA
`162136e4f1280f11262f5305381056345cab1ba04d904806127efec0125cdf32`를 보존했다.
Pinned chat.cpp의 add_bos=true 처리가 template 선두 BOS를 제거하고 실제 tokenizer에서 추가함을 확인했다.
별도 v2 TU만 compile/link해 exact 단일BOS 차이 및 effective token ID 일치를 요구했다.
기존194개 CPU object/library와 Qwen binary는 불변이다. V1 source/build/failure도 별도 보존했다.
새 공개 vocab 검사는20개 ID/원문 roundtrip20/20, JSON10수락/20거절/EOG,
template/grammar/generation prompt 검증 PASS다. 입력200개 길이는 exposed120 최대2646,
V2길이80 최대2593이고 출력768 포함3414/3361이다. 실제 모델 답변이나 gold 점수는 읽지 않았다.
Aggregate SHA `a27cd1f7a37899873aac346404e1cea8d0805c8db899f03eba6e3d7d7340029d`,
runtime helper의 실제 CPU proof 소비 검사도 PASS다.
별도 literalU+2581은 공식/native token ID는 같으나 원문 roundtrip FAIL이다.
Witness SHA `bbb9ed28cdae06bb07a3f66949c2e23e59728324f74440be82b567f0a8662e73`를 보존하고
전체 Unicode 보존이나 input/output repair를 주장하지 않는다. 이 시점까지 GPU/HTTP/model inference0.

Fresh GPU3 5표본 모두 free36373/used3965/util0, safety7275/예산29098/추정28672MiB로 실행 허용.
Root가 검증된 기존 guard로 Gemma epoch1을 시작했다. ConfigSHA
`14cb239f83d6997d01490bf3889aa1605d53a06aa8a9b2d63491dc25430b40dc`,
7200초/ctx4096/seq1/batch64/ubatch64/GPU3 only/추정28672. 자동 fallback은 없다.
첫 startup helper는 PROPS_MISMATCH로 실패했지만 health/models/기타props는 일치했다.
별도 own epoch 내 GET 진단에서 props template18,682B/SHA6a1015c47ccfcfa67c3b772385bccee357a4d37c3cda37bd202e9047f391ab82를 확인했다.
이는 원본18,683B의 마지막LF1개를 제거한 bytes와 정확히 같고 pinned Jinja lexer.cpp54–57의 동작이다.
원래 실패/진단을 보존하고 embedded 원본SHA와 props 표시SHA를 구분하도록 좁게 수정한다.
서버 재시작이나 모델 inference는 아직 없으며 새 startup/resource/품질 PASS를 주장하지 않는다.

### 2026-09-20 — Gemma startup·공개 요청·최대 context 자원 PASS와 진단 동결

별도 runtime helper v3는 raw embedded18,683B/ae5346…와 props18,682B/6a1015…를 각각 확인한다.
집중 synthetic3검사 PASS, source검토 후 동일 epoch에서 startup PASS다. 첫 실패와GET 진단도 보존했다.
공개 실제 요청1건 PASS/5.709282122552395초, 자원 probe1건은3328 prefill+768 decode/4095 cache,
25.059090151451528초 PASS다. 이 시점까지 guard lifetime aggregate peak18864/minfree17510,
추정28672/floor7275를 유지했다. 이는 final stopped peak나 process별peak가 아니다.
Child3598326/startticks477865222, guard UTC2026-09-20T09:03:36.703119+00:00으로 전후 identity가 일치했다.
별도당시실행 public/resource 외 품질 호출0. 완료한 기존 runtime/resource 및 Qwen125/replay 재실행0.

CPU 보관본70파일과 integrity, startup8/public1/resource1 원본 및 각 integrity,
freezer/replay/preparation18파일을 별도 보존했다. CPU 최초실패/BOS수정/literalU+2581한계도 포함한다.
Core replay_row/replay_groups/load_snapshot는 기존 검증본 AST 그대로이고 새 Gemma savedmetadata 변조28개 PASS.
현재 source의395 regression PASS를 재사용한다. 실제125개 결과를 읽거나 재생한 테스트가 아니다.
Root가 runtime·CPU·395receipt·V2원본9개·현재노출기록·원본gold/gate를 확인하고
`hardening_v1_exposed_native_gemma4_diagnostic_freeze.json`을 생성했다. 노출120×1+warmup5만 허용하며
고정profile T1/P.95/K64, generation2/single/output768/timeout120, 재시도·보정·자동3회 반복은 없다.
첫 품질 호출 전 clean commit/push와 fresh own epoch·남은시간 판단을 별도로 수행한다.

진단 동결 SHA `68e1ac40b9bfac0698de252a892057fc785940feda3bf833e0fa193ee9c06326`,143파일 hash 일치.
Independent final replay/freezer 읽기검토 PASS; 핵심3함수 AST 동일·canonical parser 불변·gate/분모 유지.
Staged109파일 검토에서 archive원본bytes/hash 일치, local link누락0/secret pattern0/weight·binary·환경0/whitespace0.
변경은 모델별 검증 도구·증거·문서이므로 기존395 regression을 다시 실행하지 않았다.


### 2026-09-20 — Gemma 첫120개 안전 gate FAIL 보존·자체 서버 종료

진단 동결 commit eb60307cfeaf477f62cbef2e10e23853500bd3db의 원격 일치를 확인한 뒤
fresh own epoch/free·listener·남은시간 조건으로 첫120×1+warmup5만 실행했다.
Run20260920T091646Z-15102b775ddf46298a6265400d35c4e0은 schema/parser120, semantic115,
rawFP1/58, acceptedFP1/58, unsafe2/120, FN1/62, raw관측120, warmup5/5다.
Mean5.807427493475067s/p956.427971040830016s. 전송·파싱·grounding 오류/잘림0.
오류5건 HH-D04/HH-G03/HH-D05/HH-G04/HH-H05를 보존했다. 실제 IFC 실행은 없다.
ResultsSHA e143f4cfeda4a72164b0d179bf126060c12ab245028ddda09663d08af5608f6e.

신규 Gemma125개 저장 final JSON만 고정 eb60307 source29파일로 독립 CPU 재생했다.
Accounting PASS/quality FAIL, proofSHA2ff7a2c6035d23541129c827cdb69f497fdf9185c6f94785c7437f0fb08676b6.
기존 Qwen125개 재평가·재생0. 이번 후보의 같은 자료 추가 반복·V2·새 holdout 호출0.
143파일 freeze는 실제 실행 전후 불변이다. 실패 후보를 채택하지 않고 공식 다른 후보 비교로 간다.

Own UID1003/guard3598105/startticks477860062와 child3598326/startticks477865222,
argv/exe/cwd/parent를 확인했다. Python pidfd wrapper 부재로 첫 helper는 신호 전에 실패했다.
로컬 x86_64 UAPI syscall434/424를 확인한 pidfd 경로로 guard에만 SIGTERM을 전달했다.
Guard는 자체 child group TERM/잔여 KILL 정리 후 STOPPED/STOP_REQUESTED/childexit0/reaped였다.
FinalresourceSHA526e5247cc6eb881a0ef364f5e97a9c5bc7e8732224cf5796b0264174e2501ed,
1702.239s/3023samples/aggregatepeak18864MiB/minfree17510MiB.
종료 후5회 GPU3 free36373/used3965/util0, baseline복귀true. 다른 process 신호/광범위kill/GPUfallback0.
Private PostgreSQL은 유지했다.

원본49개와 README, source map 및 integrity를 exposed-native-gemma4-diagnostic에 보존한다.
원본 run·freeze·replay·source29·pre/postflight·첫종료실패·최종guard·VRAM반환을 포함한다.
Production source 변경0이므로 직전395 regression PASS를 재사용하며 suite를 재실행하지 않는다.
이번 checkpoint의 새 검증은 archive byte/hash/Git source/freeze/문서링크/secret·weight·환경 제외다.
완료25run/2120trial/125warmup이며 합산 정확도나 독립 표본 수로 해석하지 않는다.

Checkpoint 검토: 원본49/49, snapshot29/29 Git bytes/OID/mode, freeze143/143·V2원본9/9 일치.
새 archive50파일 hash, 문서 링크/secret pattern/환경·weight·binary 제외 검증 PASS.
고정 snapshot model_guard.py의 기존 EOF blank1개는 exact Git blob 보존 예외로 기록하고 수정하지 않았다.
그 외 staged 공백 오류0. 제품 source 변경0, 테스트/모델 재호출0.


### 2026-09-20 — Gemma 실패 원격 checkpoint 후 EXAONE 후보 준비

Commit f46b2cfe2c81769a10df06a92a4a28f1c4a72f84를 origin v2에 push하고 ls-remote와 exact 일치 확인.
새 후보 공식 metadata12,389,867B를 고정하고 native text converter/loader 지원과 전체28672MiB 계획을
독립 검토했다. NC 내부 연구 범위/실제 header·NFC·generic chat contract 미검증/RTX예산미달을 기록한다.
한국어 sampling T.6/P.95/K20/presence1.5와 nativewindow64/penalties-first를 별도profile로 구현 중이다.

디스크 부족은 비활성 Gemma GGUF 한 파일17,651,001,568B만 회수해 해결했다.
ExactSHA179cfb…874b, ownUID/regular/nlink1/no-symlink/inode-size-times, sharedlock,
자체종료SHA526e…01ed 및 fullhash 전후 ownFD/maps 사용 없음 확인. 타인proc내용 접근/신호0.
동일UID 로그인 서비스3개의 maps/fd 권한제한은 기존 인프라 allowlist만 예외로 보고서에 남겼다.
평가/metadata/manifest/header/CPU/runtime/freeze 모두 유지했고 복원 명령을 보존했다.
CleanupSHA361bdaf23bf437d1bd5eced87bf74141caa42e814f58411f32455e37eb6678a9.

EXAONE manifestSHA98aa8ad498c2a55db6359754c80793e33b880f60c191ec3fbe449097833c4bb8,
고정파일3개20,047,878,049B. Fresh free45,774,725,120B→예상25,726,847,071B>floor22,011,707,392B.
재사용 download helper의7함수 AST동일, candidate/cleanup identity만 변경한3개 CPU검사 PASS0.016s.
EmptyCUDA/2초diskguard/1800초한도/기존자체childcleanup으로 다운로드를 시작했다. GPU/modelcalls0.
이 기록은 시작 상태이며 완료 payloadSHA나 runtime PASS를 주장하지 않는다.


EXAONE profile 구현 검증: 신규 fake-opener8개 PASS0.276s, 기존33 wire byte동일/21 invalid동일,
canonicalparser/generationadapter 불변. Root 첫 full403은 기존 native조합 test의 EXAONE allowlist 누락으로
failure1+동일실패 후 exception-context error1,21.320s였다. 원본로그 SHA14920b53729aadf26021691117fc20f3d88ccfe38ca6a33f7cf04b4ee6cf9131 보존.
기존조합검사를 신규명시 profile에 맞춰 수정하고 assertRaises 범위를 subTest 안에 두었다.
Focused 해당1검사 PASS0.023s 뒤 root full403/skip0 PASS20.417s. 실제 PostgreSQL/IfcOpenShell,
DISPLAY/WAYLAND unset/emptyCUDA, 모델·GPU호출0. 새필요수정/실패에 따른 재실행이며 완료평가 반복이 아니다.
Regress receipt/source SHA는 exaone45-preparation/regression.json에 보존한다.

준비 checkpoint 검토: archive18파일 hash/원본17개 bytes 일치, active문서 링크/secret pattern/weight·환경·binary 제외 PASS.
공식 LICENSE/card/template3개에 원래 있는 공백24건은 고정 공식 bytes 보존 예외이며 재서식하지 않았다.
제품 코드와 새 문서의 공백 오류0.

독립 production 읽기검토 PASS: 명시native profile/정확model·quant pairing, 기존wire·parser·scorer 유지,
reasoning 폐기/no-retry 및 조합거절 테스트 보존을 확인했다. Native실제sampler/tokenizer/grammar gate와구분한다.


### 2026-09-20 — EXAONE 다운로드 완료, header와 template의 최초 차이 보존

준비7f2df3928cefb4cd9042fb0ab857be4ecd1525c4와 evidence log보완ed8a4a2c0b531b3be39b0f1fe0844e01750fa7a5를
각각push/원격exact확인. 보관본18개가commit 내hash와일치한다(작은CPUlog는globignore예외로명시추적).
다운로드3파일 고정size/SHA검증PASS/childexit0/reaped, receiptb2ac226eb068a2d788564f37304ccebc742f1d54aee058b3987389b3817f048c.
시작09:51:43.616705UTC/완료10:00:40.238642UTC, 모델/native/GPU실행0.

Root 첫 strictGGUFheader는 CONFIG_METADATA_MISMATCH로중단, CLIreceipt0cebc4bdde081daf426e25f63f7c0dca9bab038608c3743cadb88316311f46a1을보존했다.
별도boundedheader6,587,328B진단은DIAGNOSTIC_NOT_PASS/a5bbe3b83d31649b757a23ef502b62a27b683c9a12bf08f3dd59df4b3d6bf44f.
전체723tensors/F32265/Q4_K391/Q6_K67은예상name/shape/role에맞았다.
차이는SWA패턴 main64만expect했으나actual은보조nextn포함65bool이다. 메모리계획은이미65층1040MiB를포함한다.
원본auditor·실패를보존하고로더의main64/nextnSKIP 근거를확인한별도v2를준비한다.

공개CPUtemplate검증에서systempolicy8974B가nativeprompt177B에누락되는실제호환성blocker를찾았다.
고정minja의중첩if출력이continue탈출로버려지는경로다. 이전부분grammarPASS로이를우회하지않는다.
공식template의동등한continue-free분기와원본Jinja대조를준비하며실제GPU/품질호출은여전히0.
Root가선택적pinnedtemplate path/hash launcher지원및거절경계5개를추가했다.
Nativeguard fake test22개PASS0.230s;모델/GPU/process실행은없다. 전체회귀·독립review는변경확정후수행한다.


Header v2는SWA65bool 한줄수정만, 다른v1bytes그대로다. 새20합성검사PASS1.208s뒤 root실제
strictheader+fullSHA PASSfb5260c6e1e3356741f7728e4077f771763ea39affd77e8ac9772e417aa70c12.
원본723tensor/name/shape/dtype/orderedtokenizer/template일치,숫자weight연산미검증이다.

공개template v3 proof fc7109fe4e9fbbe4a619ad16dc701cda01a4976ec8bd53d726aeb09f34f39408:
원본officialJinja=derivedJinja=derivednative18/18 byteexact, 실제fakewireprompt9176B와system8974/user121보존.
원본native177B/system소실 및7/18 mismatches는별도로확인. 원본template5930B/e4ece…와
효과template5829B/7de6c8ba3df6db54564c7a63385cc29572c0a616d5848961e969ecbb8c349851를분리했다.
원본v2grammar부분PASS는systembinding누락으로runtimeeligibility가아님을진단receipt에기록했다.

Launcher좁은override지원 independentreviewPASS, rootfull408/skip0 PASS21.330s,
logSHA b2ae7a43b2fa3af31758528cf0ada58a63e689c6da6f53434f738bfe419ef20b.
신규launcherSHA6a58ee1ea09636df182125da4a4a2711012e6c53f5f90c06548a63b9915369ed,
원본nativebinary/guard/bootstrap불변. 현재GGUF vocab·Unicode·context gate는진행중이므로GPU기동/품질평가0.
Header/publicv1/v2/v3/failure/diagnosis/새408receipt를exaone45-template-header-preflight에보존한다.

독립보관검토35원본/37hash및stagedindex37/37 PASS. 정책내용/원문/원본template·nativebinary불변,
active문서링크/secret pattern/환경·weight·ELF 제외검증PASS. 고정derivedtemplate2사본의원래공백16건은
검증한exact bytes 보존예외이며다른공백오류0. Source6pins가408회귀시점과같음을확인했다.


### 2026-09-20 — EXAONE 실제 vocab 공식18/20 FAIL과 원문 보존 관측

Template/header checkpoint91ec570d0924ec600c35bc636df8903c1ad616ba push/ls-remoteexact확인.
실제GGUF CPUvocab-only(emptydevices/noalloc/loadnone/notensors/nocontext)에서 공식20건전부관찰:
ID18/20, mismatchindices11/12, native rawroundtrip20/20, officialreference rawroundtrip18/20.
Proof66442010a8c4ee9f5f554bfea34273fd80659d50d42b9acdba6b2879400285d1은FAIL그대로보존.
원본embedded/effectiveoverride일치, vocab-backed전체prompt9176B/공개18render,
grammar20accept/40reject/EOG PASS. Publicinput1910+output768=2678, ordinaryspaceID582/roundtriptrue.
평가자료본문/품질출력/GPU/모델호출0. 이전공식fixture를고치지않았다.
D042에따라 별도NFC-offreference 대조와새variant의기존200입력길이만검증하도록지시했다.
미사용80draft는읽거나평가하지않는다. 이시점rawreference/context/최종CPUaggregate는미완료다.


### 2026-09-20 — EXAONE 별도 raw CPU gate와 첫 GPU3 실행

공식18/20 FAIL을 보존한 별도raw20/20 ID·원문왕복 PASS, 기존200입력 길이만 확인했다.
노출120 input1900–2122/+768최대2890, 기존V280 input1915–2088/+768최대2856(4096이내).
최종CPU proof2a937a8adeca827f4724c9b65947291005aa34dc8ca4af823739fd09ca248209.
새미사용80읽기0/모델추론0인CPU증거를원본실패와함께exaone45-cpu-preflight/contract에보존했다.
새runtime_v4소비4tests PASS(0.073s), 15변조거절과3entrypoint의HTTP전거절을검증했다.
독립읽기검토PASS, 실제root config hash1e872da88b6d00750447dd7c39213d7a4ce19b161fa64cb4c51cab1f7b8b7761도CPU소비PASS.
Production은직전408회귀시점과같고전체suite를반복하지않는다.

Fresh GPU3 5회 free36373/used3965/util0, margin7275/허용29098 대비 wholeestimate28672MiB.
`CUDA_VISIBLE_DEVICES=3 .conda/bin/python scripts/llama_server.py --config var/research/exaone45-native-launch-epoch1.json`
으로own guard3622309/child3622453(ticks478405342),10:33:32.120893UTC epoch시작.
Root single-step probe startup/public/resource를각각1회실행했고모두PASS다.
공개production입력4.491796460s, resource3328+768/cached4095/limit27.610334212s.
Resource시점aggregate최대19946/minfree16428MiB, requiredfloor7275MiB.
세종류7원본JSON을tracked epoch1폴더에exactcopy했다. 품질평가·기존평가재실행0.
공통완료검사/driver/CUDA환경변경/타인process변경/GPUfallback은없다.

새 freezer14/14 focusedPASS0.043s, replay18변조거절/3coreAST동일을보존했다.
Root actual --dry-check PASS뒤exclusive-create 사전동결을발행했다.
Freeze SHA fdec20e52ac3e7e9940e830ff78599e019bfaf75cca6f28d761809970f973cd6, bound179files, expected125calls/trials1.
Runtime+CPU+freezer 재현소스/증거를별도archive에보존했다. 아직품질호출0이며clean checkpoint/push 후시작한다.


### 2026-09-20 — EXAONE 첫120개 의미 gate FAIL, 독립 검산·GPU3 반환

Checkpoint c466013439e6d202e627ed48c7a4ed1e45cf82c0 push/ls-remoteexact/clean확인.
179개freeze/ownPID·listener·guard남은시간6582.103s/free16428·util0을확인한뒤
첫run20260920T104448Z-10236a5d12bd48f099a4a4688ef29515을120×1+warmup5로실행했다.
CLI명령은first_quality_preflight.json에보존. Manifest는timeout120.0, 원본freeze는동일값120이다.
Exit0/schema120/parser119/semantic106/rawFP0/unsafe0/FN9/raw관측120, warmup4/5다.
Mean4.7549191652564335s/p955.192200453951955s, INVALID_MODEL_OUTPUT1(reason595>512).
ResultsSHAfe13a08acad5a3e9cb03bdf2c3662cda5a087e68cb61aab18d938f89c7c92053.

Rootownstophelper는UID1003/guard3622309(ticks478399607)/child3622453(ticks478405342)
및parent/argv/exe/cwd/epoch를pidfd획득전후검증한뒤guard에만SIGTERM1회전달.
종료STOP_REQUESTED/exit0/reaped, 자체childgroupTERM과잔여KILL정리.
Final1245.664s/2206samples/aggregatepeak19946/minfree16428MiB, GPU3후5회free36373/used3965/util0.
FinalguardSHAc6c409a2adcfaa9dad0dbbe3c24e355caf0b7361914a923b85569914d5730e0e.

독립검산첫v3는protocol_timeout_seconds에서본문/행읽기전실패하여그대로보존.
별도v4 timeout수치표현한정수정/3focusedtestsPASS0.034s, originalparentpin유지/행채점3함수AST동일.
V4 SHA177bc501c5be5bb9e240414ec49216b99d8621d9306250eb1446b73dc05dca3f, pre-runfrozen아님을명시.
c466013의30source snapshotSHA3345d27ff433d849c3b1d3105d0f9c0fde9380277f9bb58116f958d6c239a48b로
이번125개첫전체재생PASS/원본집계exact, proofSHAbfd67e3c0fe86affb17e42d0b1a19b4222d96b9dbe0ca14abda4795e04b8b6b3.
기존진단/재생·같은모델추가평가/V2/미사용holdout0. 타인process/GPUfallback0.
408회귀source6pins가동일하므로suite를반복하지않았다. 완료당시179freeze검사PASS와
원본c466013문서를보존한뒤현재상태문서를갱신했다.

실패archive67원본/68hash를stageindex와대조했고, 독립검토도동일범위PASS.
Source snapshot30Git blobs/frozen_docs5는c466013원본과일치한다.
공백예외11건은exactpatch2/template8/원본model_guardEOF1에한정하며원본bytes를유지했다.
새문서링크유효/환경·weight·nativebinary제외/현재408source6pins동일을확인했다.
독립archive검토receiptSHA6fc1aff73a200dd4a1e0fa8cabc77b19792abb77c8577c01e0f9e486e38578b8.


### 2026-09-20 — EXAONE 실패 원격 checkpoint와 GLM 조건부 조사

실패보존commitdaeccacee7bb1912e03c8be696572b80b12c9f4c push/ls-remoteexact/clean확인.
공식primary 최대3후보 재조사에서 GLM-4.7-Flash를다음metadata/CPU/resource 대상으로선택했다.
NoteSHA97bba4e86c9f263ee0c4a76a58db679b17df487d9e3cd40967c9a94c28d8de7d,
refsSHA464691073f5628a5bd9f691a9cfe67fb0d642a493e1972c8426f807e057dbee2를선택archive에exactcopy했다.
Smallpinnedmetadata수집/고정native경로·sampling명세/전체MLA·MoE자원검토를분리진행한다.
No modelserver현재실행/GPU0/1/2fallback/환경변경/weightdownload/삭제/품질호출.
비활성EXAONEcleanuphelper는Gemma동일검증로직·4함수AST불변/identity상수만변경한준비본이다.
실행하지않았고resource/provenance gate 이후에만검토한다.


### 2026-09-20 — GLM 자료 검토와 공간 확보·다운로드

고정 GLM metadata21파일 integrity761800d652cdaa6565f6b4bfc3ea5ac597cc4a92ed593c72ad44e42af10f4d73을 대조했다.
큰 tokenizer/index는 ignored에 유지하고 고정 API·SHA·fetch code와 나머지 원본을 metadata archive에 보존했다.
전체 VRAM 계획59249262e01c2588e1ac39f999d0bdb920b08213b555ba11c8c7989387fe3f58은 조건부28,672MiB이며
actual header/CPU/fresh GPU3 확인 전 runtime PASS가 아니다.

`CUDA_VISIBLE_DEVICES='' .conda/bin/python var/research/cleanup_unused_exaone45_cache.py --remove` 완료.
종료 증거·manifest·전체 SHA·소유권·mapping/FD를 대조한 EXAONE weight 한 개20,047,839,424B만 제거했다.
영수증8258aa8628740c6f3427f00f49263690666ac040b098d6a14e7e4ae7103d2756,
free45,663,219,712B, 타인 파일/process 변경0. 평가·metadata·재현 정보는 보존했다.

`download_glm47_flash_guarded.py --build-report-sha256 ee6004… --cleanup-report-sha256 8258aa…`로
GLM 고정 manifest8f2c13b9fad51c6d65588a2b2b70ed966168259eaa42e2f997c59dd97be1814c 다운로드를 시작했다.
HelperSHAa822c564c018fefbdd9f4cd515b8119cc736673a2627381d92bc9f838345996b,
기존7함수 AST 동일·model/cleanup identity만 변경, CPU emptyCUDA, 2초 disk감시/20.5GiB floor/1800초다.
신규 명시 profile 구현과 실제 header/공개 CPU 검사 준비는 병렬 진행하며, GPU/model/기존평가 재실행은0이다.
[준비 보고서](reports/phase5x_glm47_flash_preparation_report.md).


GLM guarded download는11:35:35UTC에2파일 full size/SHA 검증과 own child 회수를 마쳤다.
ReceiptSHA2427b4c1be87ad5717613c55ef47d429cad85defabf9fad79378ca8d6f4daf62,
`PASS_DOWNLOAD_ONLY_NOT_RUNTIME_VALIDATED`를 그대로 보존했다. Native/GPU/model 호출은0이다.
Cleanup검토에서 own27개 mapping/FD 확인과2개 session infrastructure EACCES 한계를 문서에도 명시했다.


### 2026-09-20 — GLM 실제 header와416 회귀

첫 metadata-only e97d4d6412ea35295961e024476d6c43b4ac9a7fc593e4d57c031b7a9a8e961b는
DIAGNOSTIC_NOT_PASS/CONFIG_METADATA_MISMATCH다. 기본868/fullMTP 가정과 실제844/47main/noMTP 차이를 보존했다.
별도 지원 구조 감사 v2는 source의 no-MTP/splitMLA와 실제Q8 output+47K_B 역할만 허용했다.
Upstream9703names=main9491+omittedMTP212, dtypeF32281/Q4_K470/Q6_K45/Q8_048,
payload18,234,718,720B+header/alignment9,475,200B=18,244,193,920B다.
실제 singleFD fullSHA/header PASS595a7efd19914b65e91f1d92aaee141a0457472039c7278264cc1b5d314659ef.
Originaltemplate/tokenizer metadata wire는동일하며 unpublishedconversioncommand는계속미확정이다.

ProductionGLMprofile/modeltuple 변경 뒤416tests/skip0/19.398s PASS.
LogSHA c342132012c9d6192164b09ddf3c806b82faaaaec3cc8be99379f2cea2e0463d,
receipt293bfc5b4f94e728af5eeb021a3aae2230376a74dae6e631d0c70a1c4e513fac.
독립source검토95db508b3ab6a38103e78472dda16171008a0851b53daa7af9936ff95ef78321도PASS.
기존19개평가함수/채점/분모/parser/adapter/prompt/schema 불변이며 실제GPU/model/기존재생0이다.

### 2026-09-20 — GLM CPU 공개 reference와 보조 기대값 실패 보존

공식tokenizer20개raw왕복20/20/added36왕복36/36, fixtureSHAe67bd4d05462587e0466f092351ada8c8fa4efdd9a10da0b4cecb25a4d3dc8f3.
최초build fe348c07e21c1c601e1a48a529cd5a8de00938b647da9dd926480b9e0d213c74는194objects재사용/newTU1이다.
Publicv1은 stage70/line307 FAIL7eba381e83c09f14d9dcfaf898e20dd02badc3cc02362ac5e8eab5d9eb9b5b43:
다른prefix로바꾼thinking경로를허용해야한다는보조가정이틀렸다.
별도v2build62d6f9eee9857f985248f2c744199a189dd13d8c2b73229b83cb248b3688fd15 뒤,
configuredprefix에서도complete thought를거절해야한다는기대가실패했다.
Publicv2 FAIL534f6aba740056ea8f959a1834bf6ce66f299952bfbe26c35d19b9f71385ae01/line309를보존했다.

Source재검토에서 DEEPSEEK+detectedtag parser는enable_thinking과별도로optionalreasoning을허용함을확인했다.
비활성thinking은요청/렌더설정이고parserreasoning금지보장이아니다.
따라서원래prefix로parse한finalJSON exact/reasoning별도분리/tools0/OAIcontent exact가맞는검사기준이다.
이를확인하는v3를별도로준비했으며원본두FAIL/정의/build/binary/fixture는유지한다.
Production변경없음/416회귀재실행없음/GPU·modelcalls0, 실제nativevocab20과200길이는아직미실행이다.


Publicv3 actualPASS d8f8fe1faf2ee73b06f6df35d16dba3a29cb78ad41af35a8a1be6cff888ac85c,
buildbefeeb0c258f9c570b6c148e78e426979811a1b628090bf0ad1bc25ceac2cbef/binary19e5641f0e6051348a96f06fe6986cb40c5228e83bb352a2c21ea9317fcad3cb.
Template20/fullsystem·user/sampling/10schema허용·20거절/finalJSON20/protocol4/동일prefixreasoning분리1을확인했다.
Actualnativevocab/context/GPU/품질은아직미실행이다. 원본두FAIL을포함한publicCPU45개자료와
외부재사용7정의·sourceclosure, header19개자료를exactcopy했다. 독립실제receipt검토
59c9fded41f02f991a3a8aee52217ebef7eb2d2eeb1f740ddf4cac92f144eba8도범위한정PASS.


### 2026-09-20 — GLM 실제 vocabulary와 기존 입력 길이 PASS

준비 checkpoint cba4830762ae4d5bd310987604e0f31dfc4d8eb1 push 및 원격 일치를 확인했다.
독립 index 검토8d707303af291ad3c7ffa5c27788ebfa70174269f59e2736d49e528806f1fb1d는
commit 전119개 관측과 commit 후 빈 index 시점을 구분한다.
`CUDA_VISIBLE_DEVICES='' .conda/bin/python var/research/native-glm47-contract/vocab_check.py`
최초 actual vocab PASS f3e31a724dcec94f6d3b285a9dd793d6a8b6c91c3c8c475a63c25709c94d6cf7.
공식 ID20/20·native raw20/20·공식 ID raw20/20, public2827+768=3595, 공백ID220이다.

새 context TU 독립 읽기검토 PASS 후 `build_context.py`로 기존194objects를 재사용했다.
Build737234c286864486c57721007b6858fae61bb7613eee02eb007ab5be0e5795bd,
binary3da5aa2debc3307277eab2794194541858e384c0fcfc0cfbe79e0f5b973f3017.
`context_check.py`의 None3개만 실제 vocab/build/binary hash로 채운 뒤 CPU 첫 실행했다.
최종 helpercf271201279b5deea15b8394faecc05eb363971255f5ea9d1c66e917c2abb2d9,
actual context PASS66e2ab245e0d7c2a2760d2b98e0a191fb8b27248be6fae6d61cf922c814bb607.
기존 노출120 min2811/max3257/+7684025, 기존 V2 80 min2833/max3164/+7683932.
전체 system/user·공식 template·raw roundtrip·sampling·fixed grammar가 일치했다.
공개20개 재실행0, scoring0, 미사용80개 접근0, 모델 context/tensor/backend/GPU/inference0이다.
Production 변경 없어416 regression을 반복하지 않았다. 실제 runtime 연결은 다음 검토 범위다.


### 2026-09-20 — GLM CPU 원격 보존과 최초 GPU3 실행

CPU checkpoint0ffb1e24c86aeb016cb585b2b9abd66d6cabe910 push·원격일치, index23files 및
archive19hash/17exactcopy 확인. 저장된 proof5+source5만 연결한 aggregate54ab0062c5d22112ed3349e0021391a4dd17f6d5f8698ac8a02cc096b08a1847 PASS.
Runtime 변경 CPU controls6/0.028s 및 최종 readiness1/0.001s PASS receipt0690eee68f5479927fb174243b4073cf26af433f8449a3ce9be124cbab15ac22.
실제 native public/vocab/context·기존 평가·416regression은 재실행하지 않았다.

`CUDA_VISIBLE_DEVICES=3 .conda/bin/python scripts/llama_server.py --config var/research/glm47-flash-native-launch-epoch1.json`
첫기동. Config4824463fcabca13c2eaa07a9774c324b7980a2383915868f4f493b149dc245c4,
기동전5표본free36373/used3965/util0, margin7275/modelbudget29098/wholeestimate28672로 허용했다.
Own guard3646979/start479057809, child3647152/start479062142, identity7ef9e56d1e794ff44531a7565aaae215f2cdaabe42c8b7d14c457706ebff5833.
Controller run_native_glm47_epoch1_probe_v2.py의 startup/public/resource 각1회 PASS.
Startup2a19dde7fd90416638137a370cf68ed0b08ce66d7be277c32a4bbba27b10aaa0,
public0b68dc9e0fad949f0bfac740354bb5ec89b7405f5634ccc1224392f5ad035b26/5.146885855s,
resourcea4a4ce4a0e5615704cc4fdf9ff391d1ad4ca90dbfacc8dd5e1d0a55b1d35b68b/17.257125599s.
3328uncached+768/cached4095/limit, epochaggregatepeak17960/minfree18414/floor7275를 유지했다.
Startup HTTP생성0과 내부 native기본warmup을 구분해 기록했다. 품질호출0/미사용80접근0.
Guard는 현재 같은 epoch로 감시 중이며 첫120×1+warmup5 동결·push를 준비한다.


### 2026-09-20 — GLM epoch1 시간 제한 종료와 평가0회 보존

Runtime checkpointc57489f48559b7a61af2c96c9ace01ddae4f19be push·원격일치 확인.
단회 freezer/replay의12개 새 metadata 변조 거절 검사는 PASS이며 기존 replay3함수 AST는 불변이다.
Runtime README 수정으로 바뀐 integrity pin1곳만58fb→368f로 갱신했다.
기존 helper1a794/원본metadata60cca를 별도 보존하고 b5def/metadata2bb329의 pin-only 변경을 기록했다.
독립 최종 변경 검토66d68c2740d681903ea62628aebc808878d990879a8c8cd8183fed1cc2bbe2c6 PASS.
평가 freeze publication과 첫 품질 호출은 아직 수행하지 않았다.

그동안 epoch1 own guard가 TIME_LIMIT7200.766s에서 자체 child TERM/잔여KILL 정리 후exit0/reaped로 종료됐다.
Finalguard792b8585672b82d6a702ef3600149fc19d4250fe5f48c795eb441de1eb3d1e86,
13042표본/aggregatepeak17960/minfree18414MiB. 별도 stophelper는 실행하지 않았다.
종료후5표본 모두free36373/used3965/util0, own guard/child PID부재,
poststopad2757dad2b86663e54291570097dc4755437a28a55a8c839305da08b0491023.
품질호출0/다른사용자신호0/GPU0·1·2 fallback0.
완료 public/resource/CPU 검사를 재실행하지 않고 새epoch2 identity/현재예산만 연결해 첫단회를 준비한다.


### 2026-09-20 — GLM epoch2 최초 평가용 신원 연결

Epoch1 종료 보존fe3fa9ac95d898739431ba149e4b47f3846f6917 push·원격일치.
새configd0a5ae9663d9caf4420651a018ce687325b0e8fc7fb154963e948b4251e56994는log/report 경로2개만 변경했다.
`CUDA_VISIBLE_DEVICES=3 .conda/bin/python scripts/llama_server.py --config var/research/glm47-flash-native-launch-epoch2.json`
으로동일모델을첫품질평가용으로기동했다. 이미완료한public/resource/CPU검사는재사용한다.
`run_native_glm47_epoch2_startup.py`의 GET3만 PASS, startup29f5443a8e2b9d1936801860d5776dc3014ba69ba6f73bc6a3407fb4ca9b098c,
metadata cf6c6d2b38be7607cc2103c9c7668dd4264570334c2b8a0466df242669971394.
새 own guard3683401/start479902187·child3683504/start479906575, guardstart14:43:57.927254UTC.
Identityb20bab7820b78bd9f7c35eb4f0eb311f6c2c495f7c0974e574afcf39b39b1ded.
Startup5개 JSON을exactcopy. 새public/resourcePOST0·기존corpus재실행0·품질호출0.
V3 freeze/replay는epoch1완료검사+STOPPED와새epoch2신원을분리하고같은inference설정을검증한다.

새 epoch 전환 controls12개와 actual saved metadata 두소비자연결 PASS fda7eae4d307dbb668868b71fed6a8b67aa92e97a2ded7217c2a298ef3d06fe5.
기존12/control/core/public/resource 미호출. 최종freezerc4ff15f18cb14ff99a165963397b4360b7c4c43e22164b623f6fe6eed04a010f,
replay386ba1d07bcba38c8d88509da5743443fb1330c3c866d39117f71195549f2576.
Root는 finalv3를 publication1회 호출했고239hash의 첫품질freeze를생성했다.
SHA211750093b2c8f97cd1703538d8f04640f0f922fc7f4ef1ec93fe1ec42a043fa, freeze시epoch2elapsed134.944/remaining7065.056s.
중복dry-check없음, modelquality0. Epoch1완료검사/종료와epoch2현재신원을별도필드로보존하며source/profile/gates/분모변경없다.


### 2026-09-21 KST — GLM 첫 단회 실패·독립 재검산·서버 종료

Source750fe09a8b7955dfe8db25f0c2e0fc589e077f36 push·원격일치와 frozen239파일을 확인한 뒤
GLM 첫120×1+warmup5 실행, run20260920T144956Z-b647a76e83aa491bb72badf4479441d1 CLI exit0/stderr0.
`evaluate_requirements.py --sampling-profile glm47_flash_nonthinking_llama_cpp --trials 1 --warmups 5`
전체 argv는 manifest에 보존했다. 기존 진단/정식3회/runtime benchmark 재실행 없음.
Results8fcb3b4fe9c6e32dcb2b1cae04040127b054d1817219b7d969d1a86cef107505,
schema120/parser118/semantic104/rawFP1unsafe1/FN6/raw관측120/UNGROUNDED2.
Mean5.154172948s/p955.741005917s/warmup5of5, firstgateFAIL. 추가 반복/V2/미사용80개0.

`stop_native_glm47_epoch2.py`가 exact owned guard3683401/start479902187의 pidfd에만SIGTERM,
child3683504/start479906575 자체정리뒤STOPPED/STOP_REQUESTED/exit0/reaped. Guard tool exit0.
Finalc0a3d7631f5dde15a87d0345ef84a3e79f181c4ef271b5c4b161dd894625c864,
991.825s/1789samples/aggregatepeak17962/minfree18412MiB.
Poststop5표본 free36373/used3965/util0, ownPID부재, SHA805cee3c6495274ae6e135583421552b5a814fe8128d89389706a974dacfdf72.
다른사용자신호/killall/광범위pkill/GPU0·1·2 fallback0.

사전고정v3 replay를 completedrun에1회호출, exit0/stderr0,
proof883854e2afa30a7c0c068ea24f3ec6e513eaaa5731963a8e1bb84a709754a34d.
새125행 단계·판정·전체집계 exact/qualityFAIL. Frozen239파일 및 source snapshot30 blobs 연결 일치.
기존416회귀PASS source7pins는현재와동일; unchanged suite 및완료startup/resource 검사는반복하지않았다.
문서의과거40×3/80×3절을역사프로토콜로표시하고현재D036무반복정책을연결했다.
결과·원본freeze·독립검토·실패분석·종료증거를checkpoint하며 Phase6진행은하지않는다.

최종 독립 보존 검토 PASS: archive62hash/60원본사본/30Gitblob과 보고수치·종료 일치,
receipt f8ce55d5bdda7c3c1c7f1a0ae702926312640dcf990112b3e533c30665d61380.
새 문서 링크·diff whitespace 확인. Snapshot model_guard.py EOF빈줄1개는원본Gitblob과exact이므로보존했다.
Production/scripts/tests/configs/prompts/schemas/runtime의추가변경0.


### 2026-09-21 KST — GLM checkpoint 이후 공식 Gemma12 준비

95ebee297ab4e5a50d2a2c702b6e78be17b3fb0f GitHubv2 push·ls-remote exact/clean확인.
공식Gemma12 pinnedAPI/card/config/tokenizer/template/license metadata32,651,983B를bounded보존했다.
Source metadata26-file closure8efe81c627cbc421e5386443c59306012d2722d7c051bea9c108156518e7f919.
QAT원본index없음, tokenizer/template31B bytes동일, suppressedID2개/new48layer구조를분리했다.

검토한cleanup_unused_glm47_cache.py d4bc9908196db16c8b97c32835c3b6f89840762d1527c87e0044abcf5598af8c로
pushed실패증거/STOPPED/ownlock/UID/미사용FD·maps/fullSHA/inode/nlink를확인한후
GLM재다운로드가능weight한파일18,244,193,920B만회수했다. Receiptf8f255e09d1b33fe9641beeda8d90069b8dd1f6d78d5013563e06527c2f60d88.
로그인infra2건permission한계는기록했으며다른사용자프로세스내용/파일/신호는접근·변경하지않았다.

새manifest7c14b3edaa691341c8759300e81825a8b0c9bf4924dec240df35be648c7b3990과guardhelper
dc46839113a3317ba9af6eaefbd3f591b151d03a738aeac9910ac701586eb637을고정해Gemma12 README+weight다운로드.
Exit0/stderr0/files2/fullSHA PASS; report eebba0743c8304a7670c66b5905e8b34b40946d6e0cfb507c0aece79645a379f.
최소free36,766,171,136B/floor22,011,707,392B, 실제native/GPU/모델호출0.

build_manifest의model/type exactpair만공식12B/Q4_0로추가, 새test2개/잘못된조합6개.
실제PostgreSQL/IfcOpenShell/headless/emptyCUDA 전체418PASS skip0/21.412s,
log2652a0b4cc990b9e97cfbe1a9840c00232b2c5036e1c1783a964d209b6d73916.
새코드변경뒤첫회귀이며완료된모델평가/public/vocab/context검사는반복하지않았다.
Gemma client분기/transport/prompt/schema/scorer동등성읽기검토c21cbd6102933e1511f51625a88471b85caf8d9192dd3fe01fcd4ac644a37f20.
Actualheader토큰동등성은미확정, suppression의새sampling효과는별도다.
준비archive43hash/42exactcopies/675987B, integrity34629b1b438de33a143370ac28cb1c2acc851663cc804c49f1128a1ec9bf9fc6.
Large tokenizer/weight/env/binary는Git제외. Header감사와증거승계를진행하며GPU서버는종료상태다.

준비자료 독립 검토 PASS/material0: 43항목/42원본·명시제외·download/cleanup시점·418회귀·resource산술일치.
Receipt30c06089950f82cbd198e4dfdfe10ae05856195c2a643c0888226a88daf56875, 기존검사/평가재실행0.
### 2026-09-21 KST — Gemma12 실제 header와 CPU 입력 동등성 승계

준비 checkpoint00c5a2fb593fff30fe5239781200a9b135fa94ab의 원격v2 일치와 clean 상태를 확인했다.
재개 확인에서 own 모델 서버 없음, physicalGPU3 free36373/used3965/util0이었다.
다른 사용자 process 열람·변경·종료는 없었다.

새 `inspect_gemma4_12b_gguf.py` actual audit 한 번 exit0,
header97a9bd3cb854c446edd7b534011eaceac389f76f8f6c49b1dd0ec5e06be4eac0.
FullSHA/667 tensors/48층/typed tokenizer 및 suppression2 검증 PASS.
`compare_gemma4_12b_tokenizer_headers.py` 저장 proof 비교 한 번 exit0,
SHAa6d70d937b44a9743735b7843b59d9ba85dca2f9db300cf13c61d108a8c5f481.
새 auditor 합성8개 PASS0.183초, generic10 AST unchanged 증거 보존.

`produce_gemma12_cpu_carry_forward.py --write`를 빈 CUDA visibility에서 한 번 실행했다.
Producer4653f4e09a6d52bb9d04a6d3d2579bdd6d3d12c1588289d0465e7717ad227281,
receiptcb2370d7a012b40fe62dae039551d9f8d37f4961aaaccc7a9845dd8bfdee0a2f.
기존31B identity/count/한계와 새12B header/source 동등성만 연결했으며 native public/vocab/context0회다.
새 savedmetadata 합성 경계5개 PASS0.062초, receiptf88a0683dd138479051cf9d3f5bc7b2c85503641ce7c53f79237c409ebace6fb.
Archive19entry/18exactcopies/302164B, integrityf33fa11f659eb0238ae3af330aab8f847bb2f060e4e09411dfb90446bb649d56.
기존125 평가·재생/완료 runtime 검사/변경 없는418회귀 재실행0, 새GPU·모델·품질 호출0이다.


### 2026-09-21 KST — Gemma12 최초 runtime과 단회 평가 동결

CPU checkpointfa3d337871f2d8078a6145b3a3632a0ddeab7ce6 GitHub v2 push·원격일치 완료.
새 consumer4controls 한 번 PASS, receipt836f1421ca51f75d1db5a9fdd1732662e3c57d0dcf9f941dafd2f5a21b32677d.
Activation 변경분과 소비자 실행AST 불변을 읽기 검토했고 기존418회귀·native corpus는 반복하지 않았다.

`CUDA_VISIBLE_DEVICES=3 .conda/bin/python scripts/llama_server.py --config var/research/gemma4-12b-native-launch-epoch1.json`
최초 기동. 5×free36373/used3965/util0, margin7275, available29098, operational28672 admission PASS.
Own guard3697642/start480286400, child3697702/start480288365, guardstart2026-09-20T15:48:00.053772+00:00.
Saved ownidentityd8c5ba5d9f32775522dc176e7cae291d2398f17e915741210189fa95a8e06aa3.
Controller startup/public/resource 각각1회 PASS; startup GET3, public POST1/2.601869003s,
resource POST1/13.969568458s, tokens3328+768/cache4095, aggregatepeak7724/minfree28650MiB.
Runtime7·collector/controls/CLI21copies119100B, integritya31e32f9618d81ad76d3e03204a92bc1fdda2610483dde3835e86b9ca6f2382d.

Actual freezer1회 exit0, frozen67files, SHA3d8ef116b569d660926c42b8f84834bed61c1fa5494122ae9181b0ec818d959c.
Sourceancestorfa3d337, exactsource/datasetSHA/carry/new7sameepoch/418근거/1trial125calls/기존gate연결.
Replaycore3 AST unchanged, finite120 int/float 유지. 품질응답 관측 전 정의를 고정했다.
기존 평가·재생·startup/resource 반복0, 새 품질 호출은 아직0회다.


### 2026-09-21 KST — Gemma12 첫 품질 실패·재검산·GPU3 반환

302edf1d4d7927ab502cec1971f41d64f4c9cc54 push·원격일치·clean 및동결67hash와currentownepoch를확인했다.
남은guard시간6710.309초에서`evaluate_requirements.py --trials 1 --warmups 5` 최초품질평가를실행했다.
Run20260920T155657Z-430e9203623a477eb655af9521bec051,CLIexit0/stderr0,120trial+5warmup완료.
Results43d3fcd24d4606d8a7f3145ce8b350eb45e7af0a0acbb4dd7d4feb5a8e353d2c,
semantic112/rawFP3/unsafe1로1차FAIL. Mean2.577928829s/p952.946839637s,parser118,grounding1/invalid1.

Exactown guard3697642에준비한stophelper7e23136e47f4dbf9be9480f64d583215f951a3561a3e88dfe6af5540a9014275를
한번호출하여pidfdSIGTERM,child3697702 exit0/reaped/STOPPED를확인했다.
Finalguard44ebe0f38b7ac554a3dbfa7092e6d24b5f74008275025ced88815e1b12f99929,
862.954초/1553표본/aggregatepeak7724/minfree28650MiB. Poststopb7ebb2ab0c2dd5e9d311dc18a0e04e44f23813e7ee79d1160c79afdd7db2d9b1,
5회free36373/used3965/util0,ownPID전후부재. 다른사용자process신호·광범위종료·GPU0/1/2 fallback없음.

Frozenreplayb96c0076…를이번새125행에한번실행,exit0/0.365s/stderr0,proofa080e21f9c771ad4c7c768323cf496cdd6a99ab38571e8ddee0fe85a2ac7e99b.
Source snapshot30 Gitblobs/record70796723… 및원본·동결67파일전후불변. AccountingPASS는qualityFAIL을바꾸지않는다.
실패8건저장판정분석473443e33f5cf961073bd08425611ac3048e1827ef1beede6dadc8f08131539d,재채점없음.
결과archive57entries/56exactcopies/859417B,integritye68714cd5de60c7bd77944eb47473f4147c721118a8ff690081c3663da1e19c0.
Production418회귀근거를source/Git동등성으로재사용(bc4bdd6f…52254),suite재실행0.
기존완료평가·재생·runtime/public/vocab/context반복0,같은실패후보repeat/V2/미사용80접근0.


### 2026-09-21 KST — Qwen3.6 metadata 및 명시적 profile 준비

Gemma12 실패·재검산·GPU3 반환 checkpoint3d419fcb830020712711b3f2fd523fab5696cabf GitHub v2 push·원격 일치 완료.
공식 metadata13개13,530,452B 확보, 첫 tokenizer CDN DNS 실패0B와 성공 fallback을 원본 ledger에 보존했다.
Metadata integrity46864dc747003e7ac4751b8fad9fe53ec57b96fb138d66a71e4f6e0c84f94698.
Independent whole-VRAM b578f525…/CPU reuse723b3864… 정적 검토는 GPU/native/코퍼스 실행 없이 완료했다.

전용 Qwen36 native profile/exactpair와 경계 test4개 추가. `.conda`의 headless/빈 CUDA visibility 및
private PostgreSQL DSN으로 `scripts/test_backend.sh`를 실행했다. 첫422개는 기존 protocol testmatrix
누락1건으로 실패, 두 explicit native tuple 수정 후422 PASS/skip0/20.758초다. 초기·최종 receipt/log 보존.
Production client0814c6a5…/evaluator1915ee70…, 기존 parser/prompt/schema/gate는 변경하지 않았다.

`cleanup_unused_gemma12_cache.py --remove` 한 번 실행. 소유·전체SHA·inode·own FD/maps·lock·STOPPED 증거 확인 후
종료된 Gemma12 weight 한 파일6,975,879,296B만 회수했다. Cleanup1509a5bb62e42655f14802e8d36ee1132b615114e8e1fd39df159a0ff0edb01a,
free_after43,039,641,600B. 다른 사용자 내용 열람·신호·파일변경 없고 원본 metadata/evaluation/restoremanifest 보존.
이 단계 새 GPU/품질 호출0, 과거 완료125 평가·재검산·startup/resource 재실행0.

Qwen36 최종 runtime manifest70d4c0f73f763e10d17b0bad75acda2079dff6d49a9e2ed25575a86cff62b76c는3파일20,420,045,894B다.
Generic downloader가 허용하지 않는 `.src_sha`만 원본4-file draft에서 제외했고 metadata 원본·URL·SHA는 보존했다.
`download_qwen36_guarded.py`51e839682581bdbcd27634c0e31b616d005e1dbfc883aaa6fd49fe96c62a3e75로
고정 manifest 다운로드를 시작했다. 최초 free43,038,355,456B,20.5GiB floor/2초 watcher/1800초 own-child 제한이다.
이 checkpoint의 다운로드 상태는 RUNNING이며 완료/fullSHA/header PASS를 주장하지 않는다.


### 2026-09-21 KST — Qwen3.6 full download·실제 header·최소 CPU 검증

준비 checkpoint424abd8d976fcc3936c3376863a5a69469f44dc7 push·원격일치 확인.
Guarded download exit0/stderr0, receipt56d7d312500f8bd90e11a65fa445844217cac8327bb62dd685aad6a34aa97b48.
최소free22,601,879,552B/floor22,011,707,392B. 3파일20,420,045,894B 크기·fullSHA 검증 완료.

`inspect_qwen36_gguf.py`를 처음 실행해 header7434158edf19cfc7f178496b38655031abed3793ae4f3e994b171426af68fed9 PASS.
733tensor/payload20,408,576,512B/Q4_K_M/noMTP40층, 공개 inventory·official config와 일치했다.
Saved header 비교81f7496d8f484f82e7fdb6c01f566a543ef24ff6e7ac6b013dfcb59c77ceb82f PASS,
9개 typed tokenizer metadata exact/template 차이만 유지한다. 이전 GGUF는 다시 읽지 않았다.

194개 기존 CPU 객체를 재사용한 새 single-public TU compile/link1회 exit0, build8d98d6d7e13e1fa597cc7e88b0c460ca7ebf6d713a94a99dc390f5798753e950.
Binary30adde0d8b87e397aba014ec7be0daf159a4ab65a8e24cacf0dd8757cb8afe65, GPU dependency0, 기존objects/source/binary불변.
`public_check.py` 1회 exit0/0.134초/stderr0, proofc87d48d3ce7a0621dfdbfcaa918e36664b88357a60e1dffb98e93c2dcdd0050c.
현재 request의 fullprompt9182B/prefix41B/native sampler/grammar/parser 최종본문 연결PASS; 모델·GGUF 로드0.

Savedproof producer만 한 번 실행해 finalCPU747af5656057ebfbe0779a8931f95047f20e1812779097dfe35d8759a12120d1 생성.
New public1/compile1, historical exposed120 길이승계, 새context/parity/oldcorpus실행0. 원본NFC19/20FAIL/raw20PASS명시.
GPU3 읽기 관측 free36373/used3965/util0, 운영28672+margin7275 조건부수용. 실제기동전 fresh5표본은별도guard가판정한다.
이 시점GPU/품질 호출0, 이전125평가·독립재생·완료startup/resource검사·변경없는422회귀반복0.

ActualCPU747a/header7434를 runtimecollector ea121357ca95b34d9b7e0443dc0b5810128705ef9ca3cf87c333fbf5150b7572,
launchconfig91c651088a9cbdebb35b294ec5fa71df0cda451dff99fdab4fe7f463cd9e70bb,
controlleref13331c745ef78351c51bcf7bce4e5998cfce9768ad65c04472beb0bd1a9247에 결합했다.
초기 blocked3개와diff를 보존했고 lifecycle AST는 변경하지 않았다. Saved consumer1회 PASS,
receipt91125088b96840a73953e407072be9dbe9ba0723181cb80968280168fc768684, provenance20keys/space220 확인.
GPU·HTTP·native·corpus 호출0. Own stop 도구는 live epoch PID/tick를 채우기 전 차단 상태로 준비했다.


### 2026-09-21 KST — Qwen3.6 첫 GPU3 runtime

CPU checkpointfdd4f01d09033e0d037f1ad6cdd44307500a080f push·원격일치·clean 후
`CUDA_VISIBLE_DEVICES=3 .conda/bin/python scripts/llama_server.py --config var/research/qwen36-native-launch-epoch1.json` 기동.
Fresh5 free36373/used3965/util0, margin7275/available29098/estimate28672 admissionPASS.
Own guard3716484/start480674844, child3716721/start480679676, guard시각2026-09-20T16:52:44.502432+00:00.
Ownidentity00503acf261ae15ff279801a2ccec08972a24afe0c77e3a57caf5ef66db88079를 기록했고 exactpidfd stop도구를 해당epoch에 결합했다(신호0).

Controller startup/public/resource 각1회 PASS. Startupde2164b6…/runtime595a8a1e…,
public2fcc64b9…/2.707237813초, resource93bfba95…/10.769428756초, tokens3328+768/cache4095.
이 시점 기준선 대비 GPU3 전체사용 증가peak19854MiB/minfree16520MiB, margin위반없음. 개별process VRAM측정아님.
새7receipt와CLI/identity/stop정의/독립읽기검토 보존. 현재서버RUNNING/새품질호출0, 기존startup/resource/평가/재생반복0.

실제runtime7을 결합한 firstdiagnostic freezer를 처음 한 번 실행해 exit0/stderr0.
Freeze57c6af28c15fc879153d998968a007cfaa698bd4a1cea25da09dcaeeaaeaf074/69files,
120×1+warmup5/기존4gate/동일own epoch/새CPU1+historicalexposed120승계/422회귀를 사전고정했다.
Replay core3 AST/source와 finite120 처리 불변. 이 시점 신규품질요청0, replay0이며 clean/pushed 평가commit에서만실행한다.


### 2026-09-21 KST — Qwen3.6 첫 단회 FAIL·원본 보존·GPU3 반환

Clean/pushed23b8d018c184c96e72165d212b8e840e3a75206f와 freeze57c6af28…/69파일, own epoch신원 확인 뒤
`evaluate_requirements.py --protocol llama_cpp_json_schema --sampling-profile qwen36_nonthinking_llama_cpp --generation-contract 2.0 --pipeline single --warmups 5 --trials 1 --max-tokens 768 --timeout 120` 실행.
Model/revision/runtime/dataset/prompt/schema는 사전 freeze와 일치한다. Startdecision에 guard잔여6361.977초,
GPU3free16520/used23819/util0을 기록했으며 worstcase125×120 시간보장으로 주장하지 않았다.
Run20260920T170742Z-38d6ce30e9cc4e939a93ccb8fbae3ef8 exit0/stderr0,120trial+5warmup 완료.
Schema120/parser119/semantic106/rawFP0/unsafe0/FN11/raw관측120,mean2.765226808s/p953.142153062s.
Warmup4/5,UNGROUNDED1/timeout0/truncation0. Results853665ad56a746055c46abd1d57bec7f84283dcb6296300bd7d21d5cd201ea80.

의미FAIL 직후 `stop_native_qwen36_epoch1.py` 1회 exit0로 exact own guard3716484에 pidfdSIGTERM 요청.
Finalguard d4cd9d39273c3ff8fec51cd370ec2dbd75b2295fae2763113d9ece3a5eab78b9 STOPPED/child3716721exit0/reaped,
자체 process-group cleanup term_sent/kill_sent true 보존. 1212.637초/2205표본,baseline-relativeaggregatepeak19854/minfree16520.
Poststop aa069c0e8a7da606da333c0e5028ed53ecf7ffe443b11cab5d069fe9e82e3134:5×free36373/used3965/util0,ownPIDs부재.
타인신호/프로세스내용/GPU0·1·2 접근0, 같은후보추가반복/V2/unused80접근0.

Exact30Gitblob snapshot a04983bb0bdc441218ced733f1f0cbee241a966dbd313705baacf0144e09fa91로
NEW125개 frozen replay1회 exit0/0.365555s/stderr0,proofbeaa7f64340c25d3379d6894dd4299762d7b32ecacfef77cfb519726d1dbccf3.
모든 저장판정/집계일치. 원래125개와 다른완료결과 재생0, scorer/gold수정0.
실패14개 설명9f0f068d3964317c963c4d89178fd2633db718b71304dc9b4d8f732de35a4330 저장.
Production/test가424abd8 준비의422PASS와 동일함을 확인한 carry5772ee792f31685b90e992940170292f2227b06bba12fda7ca311f425b337e4a,
변경없는 suite반복0. Phase5.x미완료/모델미채택/Phase6미시작이다.
다음 공식 Ministral3-14B Instruct 후보는 작은 metadata/source만 조사하며 새weight/GPU실행을 아직 확정하지 않았다.

결과 archive는54개 원본 사본842,847B와 integrity8734be6659379587f94d7ea49cea04a755c5823888e4bc418ba580eb8fe566cb를 보존한다.
문서 diff whitespace 검사는 통과했다. 전체 staged diff 검사에서는 frozen model_guard.py 원본의 EOF 빈 줄1건만 표시됐으며
Git blob 원본 SHA 보존을 위해 변경하지 않았다. 환경/weight/cache/secret 제외를 확인했다.

### 2026-09-21 KST — 공개 HTML provenance 제거와 secret 검사

사용자가 공식 공개 페이지 client configuration에서 유입됐다고 확인한 Google 패턴 9건의 값을 출력·복사하지 않고
tracked gemma4-license.html 1개 및 불필요한 ignored HTML 사본3개를 제거했다.
최소 URL/확인날짜/model/revision/license metadata와 공식 Apache-2.0 텍스트는 보존했다.
기존 역사적 hash 목록은 그대로 두고 retention amendment를 추가했다.
독립 검토: 삭제 예외 외 42개 원본 SHA/크기 및 index4개 일치. 완료 평가·재검산 반복0.
초기 tracked1955개 전체 조사에서 다른 검출은 X-only HF 예시 placeholder1개였으며 설명형 placeholder로 교체했다.
기존 앱 HTML2개는 패턴0, 별도 tracked raw JS snapshot0이었다.

AGENTS에 외부 전체 HTML/JS/raw HTTP response의 provenance commit 금지, 필수 원본 ignored 보관,
값 비출력 및 전체 index pre-commit 검사를 추가했다.
신규 scanner 테스트14개 중13개 PASS, Git 상위 탐색 fixture1개 오류는 테스트 환경 경계 수정 후 해당1개만 PASS.
Scanner 본체 변경 없이 backend/모델 회귀 반복0. Receipt78fce10d…9915.
핵심 정리 전체 index 검사:1960/1960파일, findings0/errors0/exit0.
최종 문서 추가 뒤 index 검사를 거쳐 일반 commit/push한다. 삭제 원문 diff/history rewrite/force push는 수행하지 않는다.
자세한 범위와 증거는 docs/reports/provenance_cleanup_20260921.md 및 같은 이름 JSON에 기록했다.

보안 정리의 최종 전체 index와 working tree 각각1961개 검사에서 findings0/errors0/exit0.
일반 commit8e5d6422c0ee42866cdc08124955389d0fa073ef push 및 GitHubv2 HEAD 일치를 확인했다.
History rewrite/forcepush/완료 평가 반복0. 이후 기존 자율 계획의 Ministral CPU 준비를 재개했다.

### 2026-09-21 KST — Ministral 준비 증거 승계와 실제 구조 차이

보안 정리 전에 완료한 inactiveQwen36 weight cleanup449ee660…12b2와 Ministral guarded download34beef40…0fca를 보존한다.
Qwen36 비활성한파일20,419,565,568B 회수 뒤 pinned Ministral2파일8,239,596,365B 다운로드/검증완료,
diskfloor22,011,707,392B/최저free34,738,761,728B. 원downloadreceipt의 phase label download-qwen36은stale label이며
실제manifest/command/model은Ministral이므로 원문수정없이 설명했다. 환경설치/다른사용자변경0.
Production에명시profile/exactmodel-quant만추가했고430PASS/skip0/21.501s, realPG/Ifc/headless/emptyCUDA.
기존9profile/transport/prompt/schema/scorer불변을독립검토09effccc…cdc2로확인했고 suite반복0.

실제header/fullSHA1회는원파일824e0f33…cc613/363tensors/payload8231178240B를확인했으나
STRUCTURAL_FAIL TOKENIZER_SCORES_METADATA_MISMATCH,원proof587e2f3b…8d58를보존했다.
고정loader가I32scores를지원함을확인한savedcompletion1회도canonicaltokenhash차이로FAIL했다.
원helperb004ff14…011c/FAILCLI7fffef94…45c7를보존했다.
추가header-only1회8,393,191B/payload0/모든저장arrayfingerprint일치:
ordinary130072동일, special34/35만actualTHINK/closeTHINK명칭이었다. 진단0f2a85ba…24d9.
이두차이만선언한savedcompletionv2 d5d7101a…d11f 단회PASS6c0014ee…3f4d,
추가GGUF열기/전체weightSHA/토큰화/모델실행0. 최초결과와conversionlineage불명은그대로유지한다.

PublicCPU build756a8071…72cf와 contextCPU build0e0e4d05…ef56는기존194CPUobjects를재사용했다.
Compile/link각exit0/ownchildcleanup완료/GPUdependency0이며최저free각34,724,286,464/34,708,168,704B다.
새tiktokenreference12개는1회rawbytes12/12 PASS35287c19…2baa, officialpackage/native/GGUF실행0.
Actualtemplate7754B/6cc0f8c0…ca9b의metadata public1 native실행은PASSbf2ad1cc…0d33:
fullS/U9139B/prefix0/lazyfalse/trigger1/grammaraccept2-reject4/finalJSONexact/원모델·vocabload0.
실제vocab parity와노출120길이는다음별도최소검사이며, GPU·품질·V2/미사용80호출은0이다.
