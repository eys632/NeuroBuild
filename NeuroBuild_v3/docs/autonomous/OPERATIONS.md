# NeuroBuild 로컬 작업실 운영 안내

2026년 12월 12일 KST · [웹 작업실](reports/phase5.md) · [서버·DB 구성과 실측](reports/web_backend.md) · [현재 단계](STATUS.md)

이 안내는 별도 로컬 작업공간과 합성 IFC를 대상으로 한다. 운영 DB 이관, 외부 공개, 시스템 설정 변경, 새 관리자 권한 작업에는 별도 승인이 필요하다. 같은 PC의 신뢰할 수 있는 사용자 한 명을 전제한다. 다른 브라우저에서 프로젝트 이력은 공유되며 요청별 후보에는 소유 브라우저 확인이 적용된다. 구형 진단 서버를 작업실과 함께 실행하지 않는다.

## 실제 사용자 실패 이후 수정판

2026-12-12 재검토에서 기존 8081의 DB·실행 중인 서버·정적 파일을 보존했다. 수정판은 [8082 설계 작업실](http://127.0.0.1:8082/#studio)의 별도 `studio-review` 공간을 사용한다. 이 공간은 새 합성 단층 도면으로 시작한다. 두 서버의 모델과 VM은 공유하므로 동시에 여러 작업을 제출하지 않는다. 후보 승인은 현재 열어 둔 작업공간에만 저장된다. [재검토 결과와 한계](reports/web_reassessment.md)를 확인한다.

```powershell
Set-Location D:\NeuroBuild_v3
.\scripts\agent\studio-review.cmd --check
.\scripts\agent\studio-review.cmd
```

이미 실행 중이면 주소를 열면 된다. 종료는 다른 창에서 `.\scripts\agent\studio-review.cmd --stop`으로 한다. 임시 빌드를 다시 만들 때는 다음 순서로 실행한다. 기존 `frontend/dist`는 그대로 둔다.

```powershell
Set-Location D:\NeuroBuild_v3\frontend
$env:PATH = "$PWD\..\.tools\node-v22.21.1-win-x64;$env:PATH"
& ..\.tools\node-v22.21.1-win-x64\npm.cmd run build -- --outDir ../runtime/web-reassessment/frontend-dist
```

IFC 에이전트를 선택하고 현재 도면 위에서 요청한다. 완료 후보의 설계 조건에서 분류·수량·형상 치수·최소 좌표·기준면·기본 가정을 확인한다. 객체 속성의 X,Y는 표시 범위의 중심이고 검사 명세의 최소 X,Y는 그 범위의 시작점이다. 미리보기와 다운로드만으로는 새 Revision이 생기지 않는다. 추가 질문은 원래 요청 보완하기에서 대상과 빠진 조건을 덧붙인다. 기존 LLM 모드는 이전의 정해진 작업 경로다.

## 검증한 구성으로 실행

PowerShell에서 `D:\NeuroBuild_v3`로 이동한다. 기존 VM과 프로젝트용 Ollama가 실행 중이고 빌드와 격리 증거가 준비돼 있다면 첫 명령으로 충분하다. 이미 실행 중이면 [설계 작업실](http://127.0.0.1:8081/)을 연다. 종료할 때는 다른 창에서 마지막 명령을 사용한다.

```powershell
.\scripts\agent\studio.cmd
.\scripts\agent\studio.cmd --stop
```

이 실행기는 **한 개의 qwen3-coder:30b를 두 역할에 순차 배정**한다. `--check`로 상태만 확인할 수 있다. 격리 증거가 만료됐으면 진행 중인 작업을 끝내고 작업실을 종료한 후 `.\scripts\agent\studio.cmd --isolation`으로 실제 격리 검사를 다시 수행한다. 아래 수동 명령은 두 모델로 비교하거나 개별 서비스를 준비할 때 사용한다.

## 로컬 실행과 모델 변경

`D:\NeuroBuild_v3`의 PowerShell에서 실행한다. [실행기](../../scripts/agent/workbench.py)는 프런트엔드와 FastAPI를 같은 주소에서 제공하고 자체 프로세스에서만 작업실 설정을 바꾼다. 기존 `scripts/start.cmd`는 기존 서비스에 연결한다. 프로젝트를 보호하려면 아래 전용 실행기로 합성 작업공간을 연다.

1. 기존 `NeuroBuild-Sandbox`가 꺼져 있다면 권한이 있는 운영자가 Hyper-V 관리자에서 해당 VM의 **시작**을 선택한다. NIC와 폴더 공유를 추가하지 않는다. 필요한 경우 콘솔에서 `systemctl is-active neurobuild-sandbox.service`를 확인한다. 관리자 작업이 필요하면 먼저 승인받는다. 이번 시험에서는 실행 중인 VM을 그대로 사용했다.
2. 기존 프로젝트용 Ollama가 중지된 경우에만 별도 PowerShell에서 `.\.venv\Scripts\python.exe -B scripts/ollama-local.py serve`를 실행한다. 실행기에서 모델을 자동으로 내려받지 않는다.
3. 프런트엔드 소스 변경 후에는 아래처럼 빌드한다. 이미 빌드된 `frontend/dist`가 있고 소스가 그대로면 생략할 수 있다.

```powershell
$nodeDir = (Resolve-Path '.\.tools\node-v22.21.1-win-x64').Path
$env:Path = "$nodeDir;$env:Path"
npm.cmd --prefix frontend run build
```

4. 아래 첫 명령은 실제 VM 격리 회귀 검사다. 마지막 통과 기록이 24시간 이내이고 보안 관련 변경이 없으면 두 번째 명령부터 실행한다. 다른 VM 작업이 끝난 뒤에 검사한다. 검사 중에는 기존 준비 표시가 무효화되며 다시 통과할 때까지 에이전트의 코드 제출을 차단한다.

```powershell
.\.venv\Scripts\python.exe -B scripts/agent/autonomous.py --isolation
if ($LASTEXITCODE -ne 0) { throw '격리 검사 실패' }
.\.venv\Scripts\python.exe -B scripts/agent/workbench.py --check
if ($LASTEXITCODE -ne 0) { throw '작업실 준비 검사 실패' }
.\.venv\Scripts\python.exe -B scripts/agent/workbench.py --workspace studio --port 8081
```

5. `--check`가 성공하면 [작업실](http://127.0.0.1:8081/)을 연다. 이 명령은 빌드, 두 역할의 로컬 모델 설치, 격리 회귀 기록과 게스트 응답을 확인한다. 모델 추론 품질과 실제 작업 완료는 별도 확인한다. 설정은 `--design`, `--review`가 우선하며 이어서 `NEUROBUILD_DESIGN_MODEL`, `NEUROBUILD_REVIEW_MODEL`을 참조한다. 기본값은 각각 `qwen3-coder:30b`, `qwen3:4b`다. 한 모델을 두 역할에 쓰는 기준 시험은 검사와 기동 명령 모두에 `--design qwen3:4b --review qwen3:4b`를 붙인다. 모델 실패 시 DEMO로 전환하지 않는다.
6. 첫 기동에서는 합성 단층 예제가 제공된다. 중지 전에 요청을 일시 정지했다면 DB 복원이나 재시작 후에도 상태가 유지된다. **서비스 운영 관리 → 신규 요청 재개**를 누른다.
7. 빈 프로젝트에서는 기본 배치를 먼저 만들거나 표시 가능한 IFC를 가져온다. **설계 작업실 → IFC 불러오기**는 검증 후 즉시 새 Revision을 만든다. 테스트 전용 프로젝트를 사용한다. AI와 직접 편집의 후보는 미리보기의 변경량, 검사 결과, 해시와 미검증 항목을 확인한 뒤 승인해야 저장된다. AI 요청은 **AI 설계 대화 → IFC 후보 미리보기 → 승인 및 저장** 순서로 진행한다. **프로젝트 관리 → Revision 이력 → 조회 → Revision N로 복원**은 해당 상태로 새 Revision을 추가한다.

## 상태와 종료

기존 서비스도 외부 IFC 가져오기와 가져온 가구의 직접 이동에 격리 VM이 필요하다. 이 조건은 DEMO 및 기본 JSON 배치만 편집하는 경우에는 적용되지 않는다. VM이 응답하지 않으면 작업을 중지하고 기존 파일을 보존한다.

서버와 모델 관제실에는 CPU, RAM, 디스크, GPU, VRAM, 온도, 전력 및 모델 지표를 제공한다. 측정 불가 값은 미확인으로 표시한다. GPU 사용률은 시스템 전체 값이다. 해당 작업의 추론 여부는 모델 게이트웨이와 협업 이벤트에서 별도로 확인한다.

```powershell
Invoke-RestMethod http://127.0.0.1:8081/api/health
Invoke-RestMethod http://127.0.0.1:8081/api/sandbox/status
Invoke-RestMethod http://127.0.0.1:8081/api/monitoring
Invoke-RestMethod http://127.0.0.1:8081/api/operations
```

종료 전 신규 요청을 일시 정지하고 대기·실행 작업을 완료하거나 취소한다. 아래 명령은 다른 PowerShell에서 실행한다. 해당 작업공간에 새 종료 요청 파일을 남긴다. 이전 기동 때의 요청은 무시한다. 처음 실행한 콘솔에서 `Application shutdown complete`와 종료를 확인한다. 이 기능은 로컬 실행기에만 있으며 HTTP 종료 API는 없다.

```powershell
.\.venv\Scripts\python.exe -B scripts/agent/workbench.py --workspace studio --stop
```

기존 Ollama와 VM은 함께 종료되지 않는다. 직접 기동한 Ollama가 더 필요 없으면 해당 터미널에서 Ctrl+C를 누른다. VM을 종료할 때에는 모든 실행기와 다른 시험이 끝났는지 확인하고 권한이 있는 운영자가 Hyper-V 관리자의 **종료**를 사용한다. 전원 강제 해제나 가상 디스크 삭제를 수행하지 않는다. VM 복구 매체와 게스트 설치 절차는 [Phase 1 기록](../code_generating_bim_phase1.md)에 있다. 이번 시험에 VM 전체 복구·재부팅은 포함하지 않았다.

## 백업과 복원

종료된 작업실의 SQLite를 새 이름으로 백업한다. 복원할 때는 백업을 또 다른 이름으로 복제해 해당 복제본을 기동한다. 원본과 백업을 덮어쓰지 않는다. 기존 대상 이름, 실행 중인 서버, 대기·실행 작업이 남은 DB, 작업실 테이블이 없는 DB는 복사를 거부한다.

```powershell
.\.venv\Scripts\python.exe -B scripts/agent/workbench.py --workspace studio --copy-to studio-backup-01
.\.venv\Scripts\python.exe -B scripts/agent/workbench.py --workspace studio-backup-01 --copy-to studio-restored-01
.\.venv\Scripts\python.exe -B scripts/agent/workbench.py --workspace studio-restored-01 --port 8081
```

SQLite 백업 API로 복제하고 논리 덤프 SHA-256, `integrity_check`, `foreign_key_check`를 확인한 뒤 DB 파일을 확정한다. `pending_rows`는 DB의 미결 행 개수이며 기준이 바뀌었거나 만료된 후보도 포함한다. 저장된 Revision의 IFC와 메시는 DB에 포함된다. 복원 후 이전 Revision을 다시 다운로드해 기준 해시와 대조한다.

이 명령은 DB만 복사한다. 미승인 후보와 협업 원자료까지 보존하려면 `runtime/sandbox/runs/<실행 UUID>`의 생성·독립 검사 작업, `runtime/autonomous/web-jobs`의 작업 파일과 별도 이벤트 DB, 소스·버전 정보 및 회귀 결과도 별도 보존한다. 이 경로는 작업실 간 공용이다. 미승인 후보는 같은 브라우저의 유효한 쿠키와 원래 산출물이 있어야 다시 열 수 있다. 파일 누락이나 다른 버전의 이전 판정 기록은 확인 후 새 후보를 요청한다. 운영 DB를 이 경로로 복사해 서비스를 기동하지 않는다.

## 실패 시 확인 순서

| 상태 | 확인과 복구 |
| --- | --- |
| VM 응답 실패 또는 격리 증거 만료 | 작업을 멈추고 VM 이름·브로커·네트워크 0개와 개발 권한 회수 상태를 확인한다. 통신의 일부 일시 오류만 실행 전 한 번 재확인한다. 다른 작업이 끝난 뒤 실제 격리 회귀와 `--check`를 다시 수행한다. 호스트 실행으로 우회하지 않는다. |
| 모델이 없거나 Ollama 중단 | 설치 목록과 실행기 모델명을 확인하고 기존 로컬 Ollama 상태를 복구한다. 기준 실험으로 같은 모델을 두 역할에 지정했으면 그 사실을 기록한다. 자동 설치나 무단 모델 대체는 없다. |
| 메모리·저장소·시간 초과 | 관제실과 실행 결과에서 호스트와 게스트 원인을 구분한다. 중복 배치를 중단하고 적은 입력으로 재현한다. 실행 한도는 유지한다. 저장 오류는 Head와 후보 상태를 재조회하고 공간·DB 무결성부터 확인한다. 기존 기록을 자동 삭제하지 않는다. |
| 형식 오류·독립 검사 실패·검토 반려 | 상세 이벤트의 시도별 코드와 오류를 확인한다. 필수 조건이나 단위가 부족하면 사용자 요청을 보충한다. 미검증 후보를 성공으로 올리지 않는다. |
| 작업 취소·프로세스 중단 | 취소 응답 후 이미 실행 중인 모델·VM 작업이 한도까지 종료를 기다릴 수 있다. 취소된 결과를 후보로 게시하지 않는다. 재기동 시 중단된 실행은 실패로 기록하고 대기 요청은 큐에 유지한다. 이미 확정된 후보와 이력은 DB에서 재조회한다. |

## 버전과 기록

[백엔드 고정 버전](../../backend/requirements.txt)은 FastAPI 0.121.3, uvicorn 0.38.0, httpx 0.28.1, psutil 7.2.2, IfcOpenShell 0.8.4다. [프런트엔드](../../frontend/package.json)는 React 19.1.1, Three.js 0.180.0, TypeScript 5.9.3, Vite 7.3.1을 사용한다. 실제 모델명과 digest는 [모델 비교 기록](reports/phase2b.md), 개별 작업의 result.json 및 모델 이벤트를 대조한다. 평가 배치 결과와 설계 도면을 외부에 올리지 않는다.

성능 저하나 실패가 반복되면 서버 관제실에서 GPU 메모리, RAM, D 드라이브 잔여 용량과 대기열을 먼저 확인한다. 실행기 기록을 보존한 상태에서 작업 ID, 시작 시간, 오류, 관련 해시를 기록한다. 자동 모델 설치, 실행 한도 완화, 브로커 우회, 원본 삭제로 해결하지 않는다.

## 사용자 확인용 사례와 판정 범위

시험 간 간섭을 막기 위해 배치 평가와 실제 웹 요청은 서로 겹치지 않게 실행한다. CPU·메모리 한도, 일반 인터넷과 SSH 차단은 VM 내부에 계속 적용된다. 작업실이 켜져 있어도 코드나 모델 결과가 자동으로 운영 프로젝트에 반영되지 않는다.

1. 별도 작업실에서 새 테스트 프로젝트를 만든다. 설계 작업실의 IFC 불러오기로 [검증용 합성 지붕](../../runtime/autonomous/69eb7681-dc95-400f-a184-f3dabed2b82c/B.ifc)을 선택한다. 원본 SHA-256은 `f0dc1b93ccd95c3ed019b56987d2c7c9e34cf94fd12fbed54c7044ae5c6dd96c`이다.
2. 3D에서 지붕을 고르고 `선택한 지붕을 X축 방향으로 2m 이동해줘.`를 요청한다. AI 협업 관제실에서 각 역할·시도·오류·코드·독립 검사를 본다. 검증이 끝나기 전에 저장하지 않는다.
3. 후보가 나타나면 이동량과 좌표·배치, 필수 검사, 시각 경고를 확인한다. 거절해도 이전 Revision은 남는다. 승인하면 프로젝트 이력에서 새 Revision과 다운로드 해시를 비교할 수 있다. 후보는 생성 브라우저에서만 승인할 수 있고 유효기간은 1시간이다.
4. 기존 [문장 검사](../../backend/semantic_checks.py)에서 판정할 수 있는 요청은 기존 경로와 강화된 배치 검사를 거친다. 수정판은 다른 요청에 [기준 IFC의 실측 조건과 원문 대조](../../backend/web_contract.py)를 적용한다. [독립 검사기](../../backend/contract_validation.py)는 단일 층에서의 수직 돌출 실체 추가, 측정 가능한 평면 관계와 선택 객체의 평행 이동·회전을 다룬다. 원문 전체의 의미를 기계적으로 보증하지 못하며, 미검증 후보는 승인할 수 없다. 겹침은 월드 경계 상자 기준이어서 실제로 충돌하지 않는 경우도 보수적으로 차단할 수 있다.

운영자용 기록 대조 및 검색은 아래에서 수행한다.

```powershell
.\.venv\Scripts\python.exe -B scripts/agent/verify_baseline.py
.\.venv\Scripts\python.exe -B scripts/agent/summarize_batches.py --all
.\.venv\Scripts\python.exe -B scripts/agent/compare.py
.\.venv\Scripts\python.exe -B scripts/agent/cases.py '지붕 이동' --refresh
```

첫 명령은 개발 시작 시점과 운영 DB를 대조한다. 사용자가 기존 서비스에서 데이터를 추가한 경우에도 차이가 표시된다. 이 경우 자동 덮어쓰기를 하지 말고 승인 이력과 최근 백업을 확인한다.

## 개발자가 실패를 추적하는 순서

1. [설계 작업실](../../frontend/src/Studio.tsx)에서 요청을 제출한 뒤 [협업 관제실](../../frontend/src/Admin.tsx)의 작업 ID와 최초 실패한 시도 번호를 확인한다. 작업실의 `runtime/autonomous/<작업공간>/neurobuild.sqlite3`에 작업, 세션, 이벤트, 후보, 승인한 IFC가 있다. 실험 CLI의 배치마다 `runtime/autonomous/<배치 UUID>/events.sqlite3`가 별도로 있다.
2. [submit_job](../../backend/workflows.py)과 [enqueue](../../backend/autonomous_web.py)가 요청, 선택, 기준 Revision, 소유 세션을 묶는다. 큐에서 꺼낼 때와 게시·저장할 때 Head를 재확인한다. 요청이 대기 중이면 운영 일시정지와 선행 작업부터 확인한다.
3. 웹은 `runtime/autonomous/web-jobs/<작업 ID>`, 배치는 `runtime/autonomous/<배치 UUID>/<작업 ID>`에서 `result.json`을 확인한다. [Job.discover, plan, collaborate, correction](../../backend/autonomous_agent.py)가 공개 요청과 조회, 계획, 검토 및 수정 기록을 남긴다. `call-N.json`은 그때의 모델 입력, `calls[].public_response`는 공개 응답이다. `code-N.py`는 모델이 제출한 원문, `executed-N.py`는 공통 연산을 결합한 실행본이다. 코드 파일은 기록으로만 열람한다. 호스트에서 실행하지 않는다.
4. [Runner](../../backend/sandbox_runner.py)의 작업 ID로 `runtime/sandbox/runs/<실행 UUID>/result.json`을 찾는다. 격리 VM의 오류 출력과 자원 제한을 구분한다. 후보 구조 오류는 [게스트 검증](../../scripts/sandbox/guest/verify_ifc.py), 형상·관계·보존 오류는 [요구사항 검사](../../backend/semantic_checks.py)와 [측정 코드](../../backend/quality_probes/measure.py), 자유 배치 오류는 [추가 검사](../../backend/placement_guard.py)를 대조한다. 검사 작업의 ID와 후보 해시를 생성 작업에 연결한다.
5. 통과한 후보도 [publish 및 approve](../../backend/autonomous_web.py)에서 원본·표시 데이터·판정이 맞아야 한다. 거절이나 만료는 재생성하고 오래된 후보를 현재 Revision에 덮어쓰지 않는다. 저장 후 [프로젝트 이력](../../frontend/src/Projects.tsx)에서 실제로 승인한 파일을 내려받아 `Get-FileHash -Algorithm SHA256` 값과 비교한다. 생성과 검증이 일치하지 않으면 제출을 멈추고 합성 입력에서 재현한다.

새 연산을 도입할 때에는 [문서](../../backend/operation_guide.py), [게스트 API 조회](../../backend/bim_knowledge.py) 및 [공통 연산](../../backend/agent_probes/bimkit.py)의 계약을 먼저 확인한다. 모델이 한 번 성공한 답안을 그대로 함수로 등록하지 않는다. 별도 합성 IFC에서 정상·오류 사례를 시험하고 관리자 승인 후에만 재사용 도구로 승격한다. 평가용 문제를 개발에 썼다면 새로운 독립 세트가 필요하다. 실험용 수락 명세를 일반 웹 요청의 판정으로 사용하지 않는다.
