# 설계 의도 재생 실험

[사전 조건](protocol.md) · [전이와 대조](transfer.md) · [독립 실측](metrology.md) · [최초 실측 오류](recheck.md) · [연구 보고서](../../docs/foundations/03_design_intent.md)

### 재현

기존 Windows 프로젝트 루트에서 PowerShell로 실행한다. 준비된 `.venv`, `.tools/FreeCAD-26.3/FreeCAD_26.3-Windows-x86_64/bin/python.exe`, 화면용 기존 Node와 `frontend/node_modules`, Chrome 계열 브라우저를 쓴다. 새 설치, 서버, 모델은 필요 없다. 테스트용 합성 명세만 입력한다. 프로그램 실행기는 신뢰된 연구 코드이며 외부 입력 서비스나 보안 샌드박스가 아니다.

~~~powershell
$py = '.\.venv\Scripts\python.exe'
$node = '.\.tools\node-v22.21.1-win-x64\node.exe'
$d = 'experiments/foundation03'
$l = 'runtime/foundations/03'
& $py -B "$d/test_contract.py" -v
& $py -B "$d/run.py" --jobs 6
~~~

첫 출력의 `trial-…` 경로를 `$a`로 쓴다. 무작위 작업 경로, PID, 시간은 실행마다 바뀐다. `$a`는 조별 최초 실행, `$b`는 같은 파일 재실측, `$c`는 생성부터 다시 수행한 실행의 디렉터리다. 아래 명령마다 첫 줄에 새 경로가 출력된다.

~~~powershell
& $py -B "$d/remeter.py" $a
# 위 출력 경로가 $b
& $py -B "$d/run.py" --jobs 6
# 위 출력 경로가 $c
$out = Join-Path $l ('analysis-' + [Guid]::NewGuid().ToString('N'))
New-Item -ItemType Directory $out
& $py -B "$d/summary.py" compare $a $b $c "$out/tables"
& $py -B "$d/postcheck.py" $a $c "$out/postcheck"
& $py -B "$d/summary.py" view $a $b "$out/view.json"
& $node "$d/viewer.mjs" "$out/view.json"
& $node "$d/view_check.mjs" "$out/view.json"
~~~

현재 코드로 새로 실행하면 처음부터 수정된 계측기를 쓴다. 최초 장애를 포함한 **기존 자료의 재집계**는 위 `$out` 설정부터 실행하며, 이 PC에서 쓸 원래 경로는 다음과 같다.

~~~powershell
$a = "$l/trial-20261214-225727-393828"
$b = "$l/remeter-20261214-225848-344553"
$c = "$l/trial-20261214-225914-582145"
~~~

최초 계측기 코드는 로컬 `c9af01a` 또는 최초 실행의 `workers/<측정 ID>/observe.py`에 남아 있다. 원본 증거 없이 GitHub 코드만 내려받으면 기존 실측을 읽는 대신 새 시험을 생성한다. 기존 경로를 덮어쓰지 않는다.

### 읽는 순서

- `author.py`는 사람의 조건을 최초 저장물로 바꾼다. A의 정적 실체는 별도 준비 과정에서 C를 한 번 실행해 얻는다. 저장 후 편집 작업에는 작성기와 평가기를 넣지 않는다.
- `run.py`가 임시 경로와 프로세스를 분리한다. `engine.py`는 작업별 입력만 읽는다. `observe.py`는 별도 폴더에서 결과만 다시 연다. `controls.py`는 반례를 만들고 `postcheck.py`가 최초 유효본 및 부적절하게 생성된 출력도 추적한다.
- `tables/states.csv`의 `id`는 실험·설계와 군·단계 조합이다. `initial`은 최초, `second`는 같은 파일 재검산, `replay`는 새로 만든 결과의 판정이다. `first_issue=measurement`는 최초 계측 실패를 가리킨다. `initial=False`만으로 설계 실패를 판정하지 않는다. `same_state`는 저장 데이터, `same_shapes`는 출력별 형상 해시, `same_measures`는 PID를 제외한 실측 기록 전체 일치다. 결과 실체가 없는 경우 빈 칸이다.
- `generation`과 `readback`은 `$a/workers/`, `recheck`는 `$b/workers/`, `recreated`는 `$c/workers/`의 디렉터리명이다. 최초 실측 예외는 최초 결과 JSON의 `error`에서 경로를 찾는다. `access.json`은 Python 접근 기록, `audit.json`은 파일 목록·해시·시간, `engine-log.json`은 순서·의존성, `observation.json`은 실제 수치·단면과 표시용 메시다.
- `metrics.csv`는 재실측의 목표·실제·단위·허용오차와 판정이다. `invalid.csv`는 별도 거부 시험이다. `summary.json`의 `edits`에는 원복이 포함되고 `noninitial`은 초기값과 다른 상태만 센다. `original_issues`는 본시험과 변형·삽입 대조를 합친 행 통계다. `review/index.html`은 독립 재실측 결과를 내장한다.
- `manifest.json`은 각 실험 디렉터리 기준의 증거 해시다. `summary.py compare`와 `remeter.py`가 원자료를 확인한다. 민감한 운영 자료, 고객 도면, DB, 모델 기록, 증거와 ZIP은 커밋하지 않는다.
