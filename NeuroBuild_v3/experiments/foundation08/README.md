# 기초 연구 8 · 관계식과 형상 명령의 위임 범위

[결과](../../docs/foundations/08_compilation.md) · [이전 응답 대조](../../docs/foundations/08_prior.md) · [규약](protocol.md) · [등식](equations.md) · [산식과 중첩](shapes.md) · [순서 검산](schedule.md)

## 로컬 원자료로 재현

Windows의 NeuroBuild_v3 루트에서 수행한다. GitHub에는 연구 코드와 문서만 있다. 원응답·도면·작업 폴더와 비교 화면은 로컬 증거에 있다. 로컬 증거를 검증하고 새 별도 복사본에 폴더 구조를 유지해 복원한다. 원본 경로의 파일을 덮어쓰지 않는다. 연구 3~8 코드의 줄바꿈은 해시 대상이다. 프로젝트의 기존 Python 가상환경, 포터블 FreeCAD 26.3, 프런트엔드 의존성과 Node를 사용한다. ZIP에 설치 도구와 모델은 넣지 않는다. 아래 재현은 모델에 요청하지 않는다.

```powershell
$p = '.\.venv\Scripts\python.exe'
$n = '.\.tools\node-v22.21.1-win-x64\node.exe'
$d = 'experiments/foundation08'
$l = 'runtime/foundations/08'
$id = [guid]::NewGuid().ToString('N').Substring(0,6)
$old = "retro-$id"
$tag = "verify-$id"
& $p -B -X utf8 "$d/evidence.py" verify "$l/output/NeuroBuild_foundation08.zip"
& $p -B -X utf8 "$d/prior.py"
& $p -B -X utf8 "$d/disclosure8.py" verify
& $p -B -X utf8 "$d/sampling.py" offline
& $p -B -X utf8 "$d/evaluate8.py" prior $old 5
& $p -B -X utf8 "$d/evaluate8.py" compare retro $old
& $p -B -X utf8 "$d/evaluate8.py" offline $tag 5
& $p -B -X utf8 "$d/evaluate8.py" compare primary $tag
& $p -B -X utf8 "$d/tables8.py" primary $tag
& $p -B -X utf8 "$d/proof8.py" primary $tag
& $p -B -X utf8 "$d/findings.py" $tag
& $p -B -X utf8 "$d/view_data8.py" $tag
```

각 명령의 종료 코드 0을 확인한다. Python 최적화를 켜지 않는다. 비교 축의 첫 번째는 보존한 실행이고 두 번째는 새로 만든 다른 폴더다. 계산 비용에는 재실행에서 측정한 시간이 들어간다. 저장한 빈도표와 판정, 도면·메시 및 수치 지문 대조는 PID, 벽시계와 임시 폴더 이름을 제외한다. 배정별 추정 CAD 비용을 포함하는 per_design.csv와 그 파생 비용 통계는 시간까지 같을 필요가 없다.

화면은 서빙 없이 `runtime/foundations/08/review/index.html`을 브라우저로 연다. 새 복사본의 화면 출력 경로를 비워 둔 상태에서만 아래 명령으로 HTML을 다시 생성한다. 별도 브라우저 점검 결과는 viewer-check-숫자 폴더에 생긴다. 표시 항목 전체에서 해당 단계의 실제 측정값과 메시 결합을 대조하고 대표 사례에서는 화면 캡처까지 검사한다.

```powershell
& $n "$d/viewer.mjs"
& $n "$d/view_check.mjs"
foreach ($k in '04','05','06','07','08') {
    & $p -B -X utf8 -m unittest discover -s "experiments/foundation$k" -p 'test*.py' -v
    if ($LASTEXITCODE) { throw "Tests failed in $k" }
}
```

## 새 실험과 저장 원문 재현의 차이

새 수집은 예전 결과를 재생하는 기능과 분리한다. 로컬 모델과 동일한 도구가 있는 별도 작업 트리를 사용하고 연구 6과 7의 원자료를 확보한 뒤 연구 8 출력은 빈 상태에서 시작한다. 재현성 검증에서 원응답을 새 답으로 덮어쓰지 않는다. 본시험의 수집 순서와 요청 지문은 disclosure8.py에 고정되어 있다.

1. 위의 prior.py로 원기록을 검사한다. `powershell.exe -NoProfile -ExecutionPolicy RemoteSigned -File "$d/serve.ps1"`로 빈 127.0.0.1:11506에 프로젝트 Ollama를 실행하고 PID와 작업 디렉터리를 기록한다. 기존 서버를 중지하거나 포트를 재배정하지 않는다.
2. 이후 Python 명령은 모두 위의 `& $p -B -X utf8` 뒤에 이어서 실행한다. `"$d/sampling.py" smoke`로 해당 로컬 모델과 실제 문맥을 검사한다. 예비 1회는 본시험에 넣지 않는다.
3. `"$d/evaluate8.py" prior retro 6`과 `"$d/evaluate8.py" prior retro2 5`로 동일 원문 교차조합을 두 경로에서 평가한다. compare, tables8.py, proof8.py에는 두 이름을 순서대로 준다. `"$d/controls.py" primary`로 수기 대조, `"$d/calibrate.py" calibration 6`으로 독립 기준을 실측한다. 후자의 출력에는 기준별 첫 형상과 편집 후 BREP의 해시, 센서 응답과 유효·무효 상태가 있다.
4. `"$d/sampling.py" seal`로 입력, 실행 순서, 프로그램과 측정 근거를 잠근다. `"$d/disclosure8.py" preflight`로 패킷을 대조할 수 있다. 이어 `"$d/sampling.py" collect`를 한 프로세스에서 한 번만 실행한다. 전송 이미 시작 후 메타데이터가 사라진 불확실한 요청은 다시 뽑지 않는다. 정상적으로 기록한 요청은 재개하면 원래 결과를 사용한다.
5. 본시험에서는 두 별도 프로세스에서 `"$d/evaluate8.py" watch primary 5`, `"$d/evaluate8.py" watch replay 5`가 저장 완료된 블록만 읽어 각자 처음부터 계산했다. 수집을 끝내고 실행하면 watch 대신 offline도 가능하다. 모델을 호출하지 않는다. 같은 배치에서 동일한 사례·문서·수치 거부 상태에만 실행을 공유한다. 두 경로 간에 작업 폴더, 실행 결과나 메시를 공유하지 않는다.
6. 수집 후에 disclosure8.py verify, sampling.py offline을 실행한다. 서버 종료 전에 리스너와 실행 파일 경로를 확인해 이번에 만든 PID만 종료한다. 두 실행 경로에는 위 대조 명령에서 primary와 replay를 준다. `"$d/findings.py" primary replay`가 요약을 만들고 `"$d/findings.py" markdown`은 공개 보고서용 표를 표준 출력에 쓴다. `"$d/view_data8.py" primary`와 `"$d/view_data8.py" replay`는 화면 입력 파일 하나를 만들고 바이트를 대조한다.
7. 백엔드 회귀는 기존 격리 검사 증명이 유효하고 브로커와 권한 회수가 확인될 때만 연구 폴더로 분리한 합성 테스트에서 수행했다. 당시 프로세스 단위 어댑터와 명령은 로컬 증거의 regression에 있다. 증명 파일·원격 접속 키·DB는 배포하지 않는다. 프런트엔드는 frontend에서 프로젝트 Node로 `node_modules/typescript/bin/tsc --noEmit`, `node_modules/vite/bin/vite.js build --outDir <새 연구 전용 경로>`를 쓴다.
8. 로컬 근거 보관은 소스 커밋 후 `"$d/evidence.py" viewer-check-실행번호`로 새 ZIP과 SHA-256을 생성한다. 체크아웃과 실제 실행 폴더가 함께 필요하며 이미 만든 ZIP과 서명은 덮어쓰지 않는다.

## 근거 추적

- batch/frozen.json에는 실제 계획과 입력이 있고 batch/calls/그룹-시드/역할/1 아래에 전송 본문·수신 원문·메타데이터가 있다. R0a·R0b·R1a·R1b는 앞뒤 원문별 별도 호출이고 G0·G1·G2는 두 의도 공유다. R* 또는 G*는 연구자 기준이다.
- primary/summary.json은 설계 1,296행의 원자료다. rows에서 rid·gid로 relations와 geometry에 연결한다. join.prefix와 aliases, geometry.trace.map의 출력 경로가 합쳐진 문서는 docs/문서키/submission.json에 있다. result.json은 각 편집의 worker·observer 폴더를 가리킨다. work 아래의 next.json·BREP·observation.json이 작업 문서와 형상, 독립 실측 근거다. sensors는 치수별 별도 실측이다.
- tables/primary의 calls.csv는 전송별 추적, states.csv·relations.csv는 등식과 실제 수치, geometry.csv·source_map.csv는 형상 명령의 펼침과 참조, probes.csv는 독립 입력 변화다. individual.csv의 token으로 edits.csv의 치수, 이전 파일 및 결과 지문을 본다. boundaries.csv는 무효 요청 하나씩, guards.csv는 종류별 경계 통계다.
- pairs.csv와 totals.csv는 양쪽 의도 통과 여부와 3개 집단 통계다. contrasts.csv는 전환별 유지·회복·손실·공동 실패, swaps.csv는 기준 모듈 교체로 원인을 구분한다. costs는 counts.json의 실제 공용 작업 시간과 per_design.csv의 개별 호출 가정 비용을 분리한다. 과거 재해석은 retro와 retro2에 따로 있다.
