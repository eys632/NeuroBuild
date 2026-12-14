# 기초 연구 5 · 한 명령씩 설계하기

[연구 결과](../../docs/foundations/05_step_composition.md)와 [공통 실험 조건](contract.md), [판정과 순서](protocol.md), [신규 실측 규약](metrology.md), [읽기 진단](reading.md)을 함께 본다. 이 코드는 서비스에서 불러오지 않는다.

## 저장 응답 재처리

프로젝트 루트의 Windows PowerShell을 사용한다. 기존 가상환경, FreeCAD 포터블 26.3, Node 및 프런트엔드 의존성이 필요하다. 모델을 호출할 필요가 없다. 원응답과 CAD 실측 자료는 로컬 전용이다. 깨끗한 별도 작업 복사본에서 복구할 때는 검증한 증거 ZIP의 `runtime/foundations/05` 아래 자료를 같은 위치에 놓는다. 새 실행의 디렉터리는 비어 있어야 한다. 각 명령 종료 코드가 0인지 확인한다. 검사를 끄는 Python 최적화 옵션은 사용하지 않는다.

```powershell
$p = '.\.venv\Scripts\python.exe'
$n = '.\.tools\node-v22.21.1-win-x64\node.exe'
$d = 'experiments\foundation05'
$l = 'runtime\foundations\05'
$b = Join-Path $l 'batch'
$r = Join-Path $l ('repeat-' + [guid]::NewGuid().ToString('N'))
& $p -B -X utf8 "$d\test_study.py" -v
& $p -B -X utf8 "$d\assess.py" run $b $r
& $p -B -X utf8 "$d\summarize.py" $b $r "$r\tables"
& $p -B -X utf8 "$d\assess.py" compare "$l\primary" $r
& $p -B -X utf8 "$d\audit_results.py" $b "$l\primary" $r "$r\audit.json"
& $p -B -X utf8 "$d\view_data.py" $b $r $r
& $n "$d\viewer.mjs" "$r\view.json"
& $n "$d\view_check.mjs" "$r\view.json"
```

`assess.py`가 동결 소스와 호출별 요청·응답의 해시를 확인한다. 원응답에서 단계별 채택 이력과 다음 요청을 다시 만들어 바이트를 대조한다. 종료되지 않았거나 검사를 통과하지 못한 문서는 실행하지 않는다. 통과 문서만 연구 4의 신뢰된 고정 워커에 전달한다. 프로세스는 25초, 2560 MiB, 자식 프로세스 금지, 사전 지정 파일과 감사 기록을 사용한다. 출력은 별도 프로세스에서 다시 연다. 연구 4의 Python 감사 훅은 모든 네이티브 파일 접근을 관찰하지 못하며, 승인된 코드에서 고정 경로와 파일 해시를 별도로 확인한다. 외부 임의 코드나 원본 도면을 위탁하는 용도가 아니다.

## 기준 자료와 별도의 새로운 호출

이 절은 이전 답 재처리와 다르다. 연구 4의 로컬 `batch`, `primary`, `replay`, `tables`, `cal01` 자료, 승인된 모델 및 기존 로컬 Ollama가 있어야 원래 비교를 그대로 할 수 있다. 연구 4 응답을 자동 재생해 A의 모델 답으로 사용하지 않는다. 노출 검사에 이전 연구의 요청 바이트를 이용한다.

```powershell
$new = 'fresh-' + [guid]::NewGuid().ToString('N')
$root = Join-Path $l $new
& $p -B -X utf8 "$d\baseline.py" "$l\baseline\$new"
powershell.exe -NoProfile -ExecutionPolicy RemoteSigned -File "$d\serve.ps1"
& $p -B -X utf8 "$d\probes.py" "$new\schema"
& $p -B -X utf8 "$d\collect.py" pilot "$new\pilot"
& $p -B -X utf8 "$d\controls.py" "$root\cal" "$root\schema"
& $p -B -X utf8 "$d\seal.py" "$root\batch" "$root\cal"
& $p -B -X utf8 "$d\collect.py" run "$root\batch"
```

마지막 명령은 재개 시 이미 기록된 전송을 읽어 원래 요청과 대조하고 완료한 답을 재사용한다. 기존 회차에 종료 메타데이터가 없으면 중단한다. 반환된 응답 품질에 따른 재시도는 없다. 새 실험의 경우 첫 절의 `$b`를 `$root\batch`로 지정하고 서로 다른 두 경로에 run과 summarize를 수행한 후 두 결과를 compare와 audit_results로 대조한다.

서버 정리는 이번에 시작한 프로세스에만 적용한다. 장비의 다른 Ollama 서비스나 환경 변수를 변경하지 않는다.

```powershell
$started = [int](Read-Host 'serve.ps1이 출력한 PID')
$c = Get-NetTCPConnection -LocalPort 11505 -State Listen
$s = Get-CimInstance Win32_Process -Filter "ProcessId=$started"
if ($c.LocalAddress -ne '127.0.0.1' -or $c.OwningProcess -ne $started -or
    $s.ExecutablePath -ne (Resolve-Path '.tools/ollama-v0.40.21/ollama.exe').Path -or
    $s.CommandLine.Trim() -notmatch 'serve$') { throw '연구용 서버 식별 실패' }
$unload = Invoke-RestMethod 'http://127.0.0.1:11505/api/generate' -Method Post -ContentType 'application/json' -Body '{"model":"qwen3-coder:30b","keep_alive":0,"stream":false}'
if ($unload.done -and -not (Invoke-RestMethod 'http://127.0.0.1:11505/api/ps').models) {
    Stop-Process -Id $started
}
```

## 결과 읽기

- `batch/frozen.json`에 배정 순서와 소스 해시, `checks.json`에 초기 요청 대조와 독해 사전 확인, `calls/과제-시드-군/record.json`에 채택 이력·중단 단계·비용이 있다. 그 아래 호출 순번과 전송 회차별로 request, response, meta를 보관한다.
- `primary/rows/키` 아래 result의 각 상태가 가리키는 work 폴더에서 실제 BREP과 독립 관측 자료를 찾는다. stable에는 재현용 비교 값이 있다. 원 파일과 입력, 관측, 판정은 비교하고 무작위 폴더명·PID·새 실행 소요시간은 제외한다.
- `primary/tables` 아래 attempts는 배정과 최초 실패, calls는 호출별 비용과 반복, paired는 짝별 비교, scenarios는 과제별 결과다. states와 measurements는 편집과 실측, invalid는 적용 대상 무효 상태 전체, reading은 별도 진단이다. links는 입력별 연결 요약이며 행별 `links.json`에 중간 계산과 실측 변화가 있다. totals의 conditional은 단계별 직전 통과 수가 분모다.
- ZIP 검증은 `& $p -B "$d\evidence.py" verify "$l\output\NeuroBuild_foundation05.zip"`으로 한다. ZIP과 외부 해시 파일은 같은 위치에 둔다. 테스트 전용 원자료, 로컬 화면, 모델 원문과 증거 파일은 Git에 추가하지 않는다.
