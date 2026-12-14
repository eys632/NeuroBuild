# NeuroBuild 기초 연구 4

한국어 요구를 세 표기 중 하나로 한 번만 작성한다. 기초 연구 3과 같은 순차 연산기를 사용하고 형상과 편집을 별도로 검사한다. [사전 규약](protocol.md), [기하 검사](metrology.md), [결과 보고서](../../docs/foundations/04_design_notation.md)를 함께 본다. 이 디렉터리는 서비스에서 가져오지 않는다.

## 원응답으로 다시 채점하기

Windows 프로젝트 루트에서 실행한다. 프로젝트 가상환경, 포터블 FreeCAD 26.3과 기존 frontend/node_modules가 있는 환경이다. 모델을 다시 부를 필요가 없다. 원자료는 로컬 전용이다. 처음부터 복구할 때는 검증한 로컬 ZIP 안의 `runtime/foundations/04` 자료를 비어 있는 별도 프로젝트 복사본의 같은 경로에 놓는다. 공개 저장소만으로는 동일 응답이 복구되지 않는다.

```powershell
$p = '.\.venv\Scripts\python.exe'
$n = '.\.tools\node-v22.21.1-win-x64\node.exe'
$d = 'experiments\foundation04'
$b = 'runtime\foundations\04'
$r = Join-Path $b ('repeat-' + [guid]::NewGuid().ToString('N'))
& $p -B -X utf8 "$d\test_contract.py" -v
& $p -B -X utf8 "$d\evaluate.py" run "$b\batch" $r
& $p -B -X utf8 "$d\audit.py" "$b\batch" "$b\primary" $r "$r\audit.json"
& $p -B -X utf8 "$d\tables.py" "$b\batch" $r $r
& $n "$d\viewer.mjs" "$r\view.json"
& $n "$d\view_check.mjs" "$r\view.json"
```

각 명령의 종료 코드가 0일 때 다음 명령을 실행한다. Python 최적화 옵션은 검사문을 끄므로 사용하지 않는다. `batch/frozen.json`에 고정된 소스와 요청 해시, `calls/작업키/회차`의 원본 요청·응답·종료 메타데이터를 대조한다. `primary/rows/작업키/result.json`에서 각 단계의 worker와 observer ID로 같은 행의 `work/ID`를 찾는다. 실측 폴더의 `observation.json`에는 BREP별 해시, 독립 실측값과 화면용 메시가 있다. 시간·PID·무작위 폴더명은 재현 비교에서 뺀다. 해시가 달라지면 원인을 찾기 전까지 동일 재현으로 판정하지 않는다.

## 새로 수집하는 경우

이 절은 별도 표본을 만드는 절차다. 새 이름을 사용하고 기존 180회와 합산하지 않는다. 설치·다운로드를 하지 않는다. `serve.ps1`은 프로젝트에 이미 설치된 실행 파일과 모델을 쓰며 프로세스에 한해 클라우드 연결을 끈다. 기존 리스너가 있으면 시작을 거부한다.

```powershell
powershell.exe -NoProfile -ExecutionPolicy RemoteSigned -File "$d\serve.ps1"
& $p -B -X utf8 "$d\wire.py" smoke
# 바로 위 출력의 smoke 폴더 경로로 지정한다.
$smoke = Read-Host 'smoke 폴더 경로'
$root = Join-Path $b ('new-' + [guid]::NewGuid().ToString('N'))
& $p -B -X utf8 "$d\calibrate.py" "$root\controls" $smoke
& $p -B -X utf8 "$d\freeze.py" "$root\batch"
& $p -B -X utf8 "$d\wire.py" run "$root\batch"
& $p -B -X utf8 "$d\evaluate.py" run "$root\batch" "$root\primary"
& $p -B -X utf8 "$d\evaluate.py" run "$root\batch" "$root\replay"
& $p -B -X utf8 "$d\audit.py" "$root\batch" "$root\primary" "$root\replay" "$root\audit.json"
& $p -B -X utf8 "$d\tables.py" "$root\batch" "$root\primary" $root
& $n "$d\viewer.mjs" "$root\view.json"
& $n "$d\view_check.mjs" "$root\view.json"
```

중단 시 동일한 `wire.py run`을 사용하면 완료 표본을 건너뛴다. 전송 실패 기록은 최대 한 번 재시도한다. 응답 도착 여부를 모르는 미종결 폴더는 자동 재호출을 차단한다. 이후 그 폴더의 전송 기록을 별도로 확인해야 한다. 수집 후 이번에 시작한 서버만 다음처럼 정리한다.

```powershell
$started = [int](Read-Host 'serve.ps1이 시작한 PID')
$conn = Get-NetTCPConnection -LocalPort 11504 -State Listen
$proc = Get-CimInstance Win32_Process -Filter "ProcessId=$started"
if ($conn.LocalAddress -ne '127.0.0.1' -or $conn.OwningProcess -ne $started -or
    $proc.ExecutablePath -ne (Resolve-Path '.tools/ollama-v0.40.21/ollama.exe').Path -or
    $proc.CommandLine.Trim() -notmatch 'serve$') { throw '서버 식별 불일치' }
$res = Invoke-RestMethod 'http://127.0.0.1:11504/api/generate' -Method Post -ContentType 'application/json' -Body '{"model":"qwen3-coder:30b","keep_alive":0,"stream":false}'
if ($res.done -and -not (Invoke-RestMethod 'http://127.0.0.1:11504/api/ps').models) {
    Stop-Process -Id $started
}
```

## 실행 경계와 증거

- `language.py`와 `worker.py`는 모델이 작성한 데이터를 검사한다. Python 코드를 제출하는 인터페이스가 없다. `process.py`는 신뢰한 스크립트만 실행하고 파일 접근과 자원을 점검한다. 연구용 유한 문법의 범위를 벗어나 임의 코드 실행이나 고객 파일 처리에 사용하지 않는다.
- `freeze.py`의 입력 노출 검사와 `reference.py`의 기준 설계는 호출 전 검증용이다. CAD 실행기에 복사하지 않는다. `observe.py`는 별도 프로세스에서 직접 읽은 형상을 채점한다. `criteria.py`에 유효·경계·무효 값과 상태의 분기가 있다.
- `tables`의 attempts는 요청 비용, decisions는 최초 원인과 통과 단계, states는 직전 상태와 처리 결과, measurements는 모든 실측값, invalid는 도달한 비교와 선행 실패로 막힌 상태, paired는 같은 설계·시드 결과의 양방향 차이를 담는다. `read`의 paired는 관계와 수치 동시 적합 기준이다.
- `evidence.py`에 원 실험의 로컬 패키징 범위가 있다. 브라우저 프로필, 임시 홈과 서버 키는 제외한다. 검증 명령은 `& $p -B "$d\evidence.py" verify "$b\output\NeuroBuild_foundation04.zip"`이다. 내부 SHA256.json과 외부 .zip.sha256을 확인한다. 모델 원문이나 ZIP을 Git에 넣지 않는다.
