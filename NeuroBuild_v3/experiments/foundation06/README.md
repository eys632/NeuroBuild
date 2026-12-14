# 기초 연구 6 · 관계와 형상 분리

[최종 보고서](../../docs/foundations/06_relation_geometry.md) · [공통 계약](contract.md) · [본시험 규약](protocol.md) · [이전 기록 재검산](prefixes.md) · [로컬 전송](transport.md)

## 실행 경계

기존 Windows 프로젝트 루트에서 실행한다. Python 최적화는 꺼 둔다. CAD는 기존 FreeCAD 26.3 포터블과 승인된 프로젝트 환경을 사용한다. Phase 1의 임의 Python 실행 기능은 쓰지 않는다. 연구 4의 검증된 F2 데이터 워커와 별도 BREP 실측 프로세스에 정해진 파일만 전달한다. 프로세스별 시간·메모리·자식 실행 제한 및 접근 기록·해시를 유지한다. Python 감사 훅 하나로 모든 네이티브 접근을 관찰할 수는 없다.

실제 자료는 로컬에만 둔다. 검증된 ZIP에서 재현할 때는 별도 작업 복사본에 기존 실행 환경을 준비하고 ZIP 내부 프로젝트 상대 경로대로 복원한다. 동결 파일은 줄바꿈까지 같아야 한다. 작업 디렉터리는 새 이름을 쓴다. 아래 각 명령에서 종료 코드가 0인지 확인한다.

```powershell
$p = '.\.venv\Scripts\python.exe'
$n = '.\.tools\node-v22.21.1-win-x64\node.exe'
$d = 'experiments\foundation06'
$l = 'runtime\foundations\06'
$tag = 'check-' + [guid]::NewGuid().ToString('N')
& $p -X utf8 -B "$d\test_study.py" -v
& $p -X utf8 -B "$d\prefixes.py" run $tag
& $p -X utf8 -B "$d\prefixes.py" compare primary $tag
& $p -X utf8 -B "$d\calibration.py" "$tag-cal"
```

## 저장 원응답을 재처리하는 경로

이 단계에는 Ollama 서버가 필요 없다. `offline`은 요청·원응답·종료 정보·단계별 해시를 대조한다. `grade.py run`은 저장 답변을 다시 해석해 같은 입력을 조합하고 실제 CAD와 독립 관찰을 재실행한다. `compare`가 두 실행에서 정적 거부를 포함한 입력, 각 BREP·실측·메시·판정, 비교식 반전과 원복 파일을 대조한다. 시간, 임의 작업 경로와 PID는 비교에서 제외한다. `tables.py`와 `proof.py`로 집계 파일과 호출 재사용 횟수를 대조한다.

```powershell
& $p -X utf8 -B "$d\schedule.py" offline batch
& $p -X utf8 -B "$d\grade.py" run batch $tag
& $p -X utf8 -B "$d\grade.py" compare primary $tag
& $p -X utf8 -B "$d\tables.py" batch $tag "$tag-tables"
& $p -X utf8 -B "$d\proof.py" batch primary $tag tables/primary "$tag-tables" "$tag-audit.json"
```

실험 당시에는 `grade.py watch batch primary`와 `grade.py watch batch replay`를 각각 별도 프로세스로 실행했다. watch는 새 호출을 만들지 않는다. 다섯 응답이 보존된 쌍부터 검증을 시작하고 전체 수집 뒤 다시 180개를 대조한다. 실제 두 회차는 서로 다른 작업 경로에서 진행했으며 각 회차 안에서만 같은 사례·같은 제출의 CAD를 공유한다. 시도별 답변과 비용은 각 배정에 연결된다. 순차 재현은 위의 run을 사용한다. 표의 원본 디렉터리는 `tables/primary`와 `tables/replay`다.

최초 두 실행은 CAD 작업을 마친 뒤 집계에서 참조 접두사 처리 오류로 멈췄다. 당시 파일은 `primary/grade-first.py`와 `primary/first-export.json`으로 보존했다. 기존 작업 결과를 모두 대조한 뒤 집계를 마쳤고 위 절차의 새 경로 `recheck`에서 원응답부터 전체를 다시 실행했다. 독립 재실행 대조는 `tables/recheck-audit.json`에 있다. 일반 재현에는 별도의 집계 복구가 필요 없다.

## 새 모델 호출

기존 데이터를 재처리할 때는 이 절을 건너뛴다. [서버 시작과 두 연결 시험](transport.md) 후 아래를 실행한다. `seal`은 명령을 전송하기 전에 파일·모델 식별자·배정·요청을 보존한다. 기존 동결 폴더를 다시 만들지 않는다. 수집이 멈췄다면 같은 경로로 collect만 재개한다. 결과가 불명확한 전송은 재추출하지 않는다. 종료 시 연구용 프로세스 ID와 경로를 대조해 해당 프로세스만 종료한다.

```powershell
& $p -X utf8 -B "$d\schedule.py" seal "$tag-batch" "$tag-cal"
& $p -X utf8 -B "$d\schedule.py" collect "$tag-batch"
& $p -X utf8 -B "$d\grade.py" run "$tag-batch" "$tag-run"
& $p -X utf8 -B "$d\tables.py" "$tag-batch" "$tag-run" "$tag-output"
```

다시 모델을 호출해도 같은 응답이 나온다고 가정하지 않는다. 새 자료는 새 자료의 재처리와만 비교한다.

## 로컬 화면과 증거

화면 원본은 `primary/summary.json`과 각 행의 `path/result.json`, 그 결과가 가리키는 `work`의 실측이다. 이전 C군의 시점별 출처는 `prefix/primary`와 연구 5의 `batch`, `primary`다. 원자료가 없으면 임의의 형상으로 채우지 않는다. 다음 명령은 원래 화면을 보존한 채 새 경로에서 확인한다.

```powershell
& $p -X utf8 -B "$d\view_data.py" $l --out "$l\$tag-view"
& $n "$d\viewer.mjs" "$l\$tag-view\view.json"
& $n "$d\view_check.mjs" "$l\$tag-view\view.json"
& $p -X utf8 -B "$d\evidence.py" verify "$l\output\NeuroBuild_foundation06.zip"
```

`calls.csv`는 실제 호출별 표다. `assignments.csv`와 `steps.csv`는 기준선을 포함한 360개 행과 편집별 실측, `invalid.csv`는 미실행을 포함한 무효 입력, `paired.csv`는 양쪽 의도의 동시 성공을 집계한다. `probes.csv`에는 한 쌍에 한 번인 G의 독립 변화만 있다. `interventions.csv`에서 replace_R은 G를 모델로 두고 R만 기준으로 교체한 경우다. `counts.json`에는 전체와 기존·신규 구분, 실비용과 문제 하나당 예상 분리 호출 비용이 있다. 기준선의 반복은 설계 12개의 재사용이다.

증거 ZIP은 로컬 전용이다. 재생성은 모든 결과와 추적 소스, 화면 검사가 준비된 복사본에서 `evidence.py viewer-check-실행번호`로 한다. 서버 작업 폴더와 키, 개인 자료, 기존 서비스 DB·IFC는 보관하지 않는다.
