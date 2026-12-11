# NeuroBuild_v3

로컬에서 건축 개념 배치를 편집하고 IFC Revision과 AI 협업 이력을 관리하는 초기 BIM 작업공간입니다. React·TypeScript·Three.js로 작업 화면을 구성하고, FastAPI·SQLite·IfcOpenShell로 명령 검증과 IFC 저장을 처리합니다.

## 실행

`D:\NeuroBuild_v3`의 PowerShell에서 실행합니다.

```powershell
.\scripts\start.cmd
```

브라우저에서 **http://127.0.0.1:8000**을 엽니다. 중지하려면 서버를 실행한 터미널에서 Ctrl+C를 누릅니다. 프런트엔드 소스를 수정했다면 `.\scripts\start.cmd --build`로 다시 빌드합니다. 기본 포트가 사용 중이면 `.\.venv\Scripts\python.exe -B -m uvicorn backend.main:app --host 127.0.0.1 --port 8001`로 시작할 수 있습니다.

### 새 작업 폴더의 초기 환경 구성

Python 3.11 이상과 Node.js 22.12 이상이 필요합니다. 현재 작업 폴더는 `D:\vae_codex\.python311\python.exe`를 기반으로 만든 전용 `.venv`와 `.tools`의 휴대용 Node.js 22.21.1을 사용합니다. 새 환경에서는 사용할 Python 실행 파일 경로를 지정합니다. 휴대용 Node.js를 쓰려면 Windows x64 ZIP을 받아 `.tools`에 풉니다. [Node.js 공식 배포 페이지](https://nodejs.org/en/download/archive/v22.21.1)

```powershell
& 'D:\vae_codex\.python311\python.exe' -m venv .venv
.\.venv\Scripts\python.exe -m pip install --no-cache-dir -r .\backend\requirements.txt
$nodeDir = (Resolve-Path '.\.tools\node-v22.21.1-win-x64').Path
$env:Path = "$nodeDir;$env:Path"
Push-Location .\frontend
npm.cmd ci --cache '..\.tools\npm-cache' --no-audit --no-fund
Pop-Location
.\scripts\start.cmd --build
```

Node.js가 이미 PATH에 있다면 `$nodeDir`과 PATH 설정 두 줄을 생략할 수 있습니다. 패키지 설치에는 PyPI와 npm 레지스트리 접근이 필요합니다. DEMO를 시작할 때 Ollama와 모델 가중치는 필요하지 않습니다.

## 다섯 화면 사용법

| 화면 | 사용법 |
| --- | --- |
| 설계 작업실 | 예제 프로젝트에서 가구를 클릭하거나 객체 목록에서 선택합니다. 왼쪽 드래그로 카메라를 회전하고, 오른쪽 드래그로 이동하고, 휠로 확대합니다. 이동 축을 드래그하거나 뷰어에 초점을 두고 방향키로 0.1 m씩 이동합니다. Shift를 눌러 0.5 m씩 움직이거나 우측 X/Y 좌표를 입력해 미리볼 수 있습니다. 2D 평면에서 동일한 객체를 선택하고 이동할 수 있습니다. 우측에서 취소하거나 **승인 및 저장**을 눌러 새 Revision을 만듭니다. 상단에서 IFC를 불러오거나 현재 저장된 IFC를 받을 수 있습니다. |
| 프로젝트 관리 | **새 프로젝트**로 빈 IFC 프로젝트를 만들거나, **열기**로 기존 프로젝트를 불러옵니다. 빈 작업실에서 너비와 깊이를 입력해 단층 개념 배치를 미리볼 수 있습니다. 프로젝트 이름을 누르면 생성·변경 시각과 Revision 이력을 확인하고 각 IFC를 내려받을 수 있습니다. |
| AI 협업 관제실 | 작업실에서 설계 요청을 보낸 뒤 관제실의 작업 선택 메뉴를 사용합니다. 역할별 모델, 작업 상태, 시각과 실제 호출 수를 보거나 타임라인의 구조화된 결과를 펼칠 수 있습니다. |
| 서버 및 모델 관제실 | CPU, GPU, VRAM, GPU 온도와 소비전력, RAM, 프로젝트 드라이브와 가동 상태를 확인합니다. 최근 CPU·GPU·RAM 사용률은 3초 간격으로 수집합니다. 설정된 모델의 설치, 메모리 상주, 관측된 추론, 응답시간, 토큰 처리량 및 오류를 봅니다. |
| 서비스 운영 관리 | 활성 로컬 브라우저 세션과 요청 이력을 봅니다. 신규 요청을 일시 중지하거나 재개하고, 실행 또는 대기 중인 작업을 취소할 수 있습니다. 인증 기능은 준비 중입니다. 브라우저가 보낸 하트비트의 45초 관측 창으로 세션을 표시합니다. |

DEMO에서는 **8 × 6 m 단층 배치 예제**와 **선택 가구 X축 +1 m 이동 예제** 중 하나를 버튼으로 실행합니다. 요구사항 정리, 설계, 검토와 재설계 기록이 생성되며 모델 호출 수는 0회입니다. 문장으로 요청하려면 **실제 LLM**을 선택합니다. 단층 개념 배치, 가구 한 개의 X/Y 이동, 생성한 배치의 외벽 창문 추가를 요청할 수 있습니다. 완료된 요청의 **설계안 미리보기**를 연 뒤 승인하면 결과가 저장됩니다.

**창문을 외벽에 하나씩 만들어줘**라고 요청하면 외벽 객체마다 중앙에 창문 하나를 배치합니다. 폭은 1.2 m, 높이는 1.0 m이고 창 하단은 바닥에서 0.9 m입니다. 예제 도면의 남측 외벽은 출입구를 기준으로 두 객체로 나뉘어 있어 전체 창문은 5개입니다. 승인한 IFC에는 외벽 개구부와 창문 객체가 함께 저장됩니다.

미리보기는 현재 브라우저의 임시 상태입니다. 저장한 좌표와 Revision은 `runtime\neurobuild.sqlite3`에 유지됩니다. 다른 탭에서 같은 기준 Revision을 이미 변경했다면 새로 불러온 상태에서 변경을 다시 계획합니다.

## 실제 LLM 연결

프로젝트에 휴대용 Ollama가 준비되어 있다면 별도 PowerShell에서 실행합니다. 이 런처는 Ollama의 모델과 실행 데이터를 `runtime\ollama` 아래에 두고, `127.0.0.1:11434`에서 한 번에 한 요청과 한 상주 모델을 허용합니다.

```powershell
.\.venv\Scripts\python.exe -B .\scripts\ollama-local.py serve
```

이미 설치한 `qwen3:4b` 하나를 두 역할에 공용하려면 NeuroBuild를 시작할 PowerShell에서 다음과 같이 설정합니다. 기존 NeuroBuild 서버가 포트 8000을 사용 중이면 해당 실행을 먼저 종료합니다.

```powershell
$env:NEUROBUILD_REVIEW_MODEL = 'qwen3:4b'
$env:NEUROBUILD_DESIGN_MODEL = 'qwen3:4b'
.\scripts\start.cmd
```

작업실에서 **실제 LLM**을 선택하면 이 설정을 사용합니다. 역할마다 다른 모델을 평가할 때는 `.env.example`을 참고해 각 역할에 설치된 모델 태그를 지정합니다. Ollama 주소는 루프백만 지원합니다.

Python 오케스트레이터는 모델을 순차 호출하고 JSON 업무 결과와 BIM 명령을 검증합니다. 최초 설계 뒤 재설계는 최대 두 번이며, 마지막에도 반려되거나 모델 호출에 실패하면 작업을 실패 처리합니다. 모델의 업무 결과와 짧은 근거·검토 의견을 기록합니다.

## 검증과 초기 지원 범위

```powershell
.\.venv\Scripts\python.exe -B -m unittest discover -s tests -v
.\scripts\start.cmd --build
```

- 개념 배치는 단층 직사각형, 바닥, 벽체와 예제 가구를 지원합니다. 초기 편집은 가구 하나의 X/Y 이동, 새 개념 배치 적용, 생성한 배치의 외벽당 기본 창문 하나를 지원합니다.
- IFC 가져오기는 16 MiB까지 지원합니다. 형상은 지원되는 객체 중 최대 300개를 표시합니다. 안전하게 위치 편집이 가능한 가져온 가구를 이동할 수 있으며, 표시할 수 없는 형상은 작업실의 안내에서 확인할 수 있습니다.
- 문 생성, 가져온 IFC의 외벽 창문 편집, 창문 개수·치수 변경, 구조 안전·법규·충돌 검증은 준비 중입니다. 외부 도구가 생성한 다양한 IFC와의 호환성 및 실제 모델 추론 성능은 추가 검증이 필요합니다.
- VRAM과 응답시간은 설치할 모델을 평가한 후 측정합니다. 하드웨어 지표와 모델 상태는 확인한 수치만 표시합니다.

## 폴더 안내

| 경로 | 용도 |
| --- | --- |
| `frontend/` | 다섯 화면, Three.js 뷰어, 프런트엔드 빌드 설정 |
| `backend/` | FastAPI API, BIM·IFC, SQLite, 작업 오케스트레이션, ModelGateway, 모니터링 |
| `scripts/` | 로컬 실행 스크립트 |
| `tests/` | BIM, Revision, DEMO·실제 LLM 경로와 운영 동작 테스트 |
| `runtime/` | 로컬 SQLite와 실행 중 생성되는 데이터 |
| `.venv/`, `.tools/` | 프로젝트 전용 가상환경과 휴대용 도구 |
