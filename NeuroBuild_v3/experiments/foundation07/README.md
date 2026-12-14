# 기초 연구 7 · 피드백과 한 번의 수정

[결과와 판단](../../docs/foundations/07_feedback.md) · [이전 원자료 재검산](../../docs/foundations/07_prior.md) · [사전 규약](protocol.md)

Windows의 원래 프로젝트 루트 기준이다. 연구 전용 파일은 `runtime/foundations/07`에 쓴다. 의존 실행기와 모델은 기존 환경을 사용한다. 백엔드, 작업실과 운영 모델을 변경할 필요가 없다. 모든 검산은 Python 최적화를 끄고 실행한다. 각 명령의 종료 코드가 0인지 확인한다.

## 증거에서 재현

ZIP은 로컬에서만 사용한다. 확인된 복사본을 별도 작업 트리에 경로 그대로 복원한다. 개발 환경은 프로젝트의 기존 Python 가상환경, FreeCAD 26.3 포터블, Node와 프런트엔드 의존성을 사용한다. 소스 동결 해시는 줄바꿈까지 검사한다. ZIP에 호스트 설치와 모델은 없다. GitHub 모노레포에서는 NeuroBuild_v3 하위에서 실행한다.

```powershell
$p = '.\.venv\Scripts\python.exe'
$n = '.\.tools\node-v22.21.1-win-x64\node.exe'
$d = 'experiments\foundation07'
$l = 'runtime\foundations\07'
$tag = 'recheck-' + [guid]::NewGuid().ToString('N').Substring(0,8)
& $p -X utf8 -B "$d\evidence.py" verify "$l\output\NeuroBuild_foundation07.zip"
& $p -X utf8 -B -m unittest discover -s $d -p "test*.py" -v
& $p -X utf8 -B "$d\prior.py"
& $p -X utf8 -B "$d\disclosure.py"
& $p -X utf8 -B "$d\collect7.py" offline
& $p -X utf8 -B "$d\relations7.py"
& $p -X utf8 -B "$d\grade7.py" offline $tag 5
& $p -X utf8 -B "$d\grade7.py" compare primary $tag
& $p -X utf8 -B "$d\tables7.py" $tag
& $p -X utf8 -B "$d\cost7.py" $tag
& $p -X utf8 -B "$d\proof7.py" primary $tag
& $p -X utf8 -B "$d\view_data7.py" $tag
```

이 경로는 Ollama에 요청하지 않는다. G 실측을 위한 별도 작업, 실제 채택 문서와 편집의 CAD 실행·재개방, 독립 실측과 집계를 수행한다. 고정 입력·출력·작업 파일과 채점·표시 메시를 대조한다. 실행 시간, PID 및 생성되는 작업 디렉터리 이름은 회차마다 다르다. 시간표에서 응답 시간은 원자료이며 CAD와 추가 시험은 새 측정이다. `tables7.py`와 `cost7.py`는 회차별 새 폴더가 필요하다. `proof7.py`는 시간 의존 표 2개를 제외한 표 8개와 전달 내용을 비교한다. 별도 기준 검산은 `calibrate7.py $tag-cal`처럼 새 이름을 사용한다.

실험 당시에는 수집이 완료된 블록부터 `grade7.py watch primary 5`와 `grade7.py follow replay 5`를 별도 프로세스로 진행했다. watch는 전송 당시의 별도 실측을 사용하고 follow는 이 실측까지 재실행한다. 두 경로 모두 원응답과 요청을 다시 읽고 최종 CAD 작업을 별도로 실행한다. 오프라인 명령은 follow와 같은 계산을 하되 수집을 기다리지 않는다. 실제 시험에서 보존한 결과와 오류를 덮어쓰지 않는다.

## 별도 수집을 할 경우

저장 응답 재현에는 이 절을 건너뛴다. 이 연구의 고정 배정에서만 사용하며 새 수집에는 동일 소스의 독립 작업 트리, `06` 원자료와 빈 `07` 경로가 필요하다. 같은 시드도 같은 응답을 보장하지 않는다. 새 수집에 기존 응답을 섞지 않는다.

1. `powershell.exe -NoProfile -ExecutionPolicy RemoteSigned -File "$d\serve.ps1"`은 자식 프로세스에서만 설정하고 `127.0.0.1:11506`이 비어 있을 때만 기존 Ollama를 시작한다. 출력된 경로와 PID를 기록한다. 설치나 내려받기를 하지 않는다.
2. `& $p -X utf8 -B "$d\smoke7.py"`로 27B 하나만 확인한다. `& $p -X utf8 -B "$d\calibrate7.py" calibration`으로 기준 24개와 센서·반례를 검사한다.
3. `collect7.py seal`로 선행 자료, 계약, 버전, 시드, 순서와 최초 요청을 고정한 뒤 `collect7.py collect`로 수집한다. 이 두 명령에도 위와 같은 Python과 경로를 사용한다. 중단 시 동일 경로로 collect를 다시 실행한다. 완성된 표본은 해시와 바이트가 맞을 때만 재사용한다. 응답 여부를 확인할 수 없는 전송은 중단한다. 모델 답을 보고 새 답을 뽑지 않는다. 이 저장소의 `disclosure.py`는 이번 수집의 실제 동결 SHA를 고정했으므로 다른 배치에는 그 배치의 별도 사전 기록이 필요하다.
4. 서버 종료는 `Get-NetTCPConnection`의 포트·소유 PID와 `Get-Process` 실행 경로가 방금 시작한 연구 프로세스와 같은지 확인한 뒤 해당 PID만 대상으로 한다.

## 자료와 화면

- `batch/frozen.json`은 최초 입력, `batch/calls`는 실제 전송과 원응답이다. `batch/done`에 각 블록의 출처와 채택 응답이 있다. 기존 블록의 최초 R·G는 `06/batch`가 출처다. `batch/probes`에는 최초 G 별도 실측의 입력, 출력, 원자료와 메시지가 있다. `public.json`에는 공통 요청, 최초 형상 문서, 중간 치수와 별도 실측만 둔다. 전송 조립기는 읽기를 차단한 별도 Python 프로세스에서 이 패킷을 처리한다.
- `primary/summary.json`은 사례·시드·군·R 출처·의도별 판정과 문서 키다. `primary/docs/<키>/result.json`의 worker·observer가 `work`의 작업 폴더를 가리킨다. 최초 G가 같아도 사례가 다르면 다시 실행한다. `edits.csv`의 안정적인 관측 해시는 PID를 뺀 측정 JSON에서 만든다. `replay`는 대응하는 재현 경로다.
- `tables/primary`의 `actual.csv`는 원호출, `revisions.csv`는 출발점과 회신·선택, `per_design.csv`는 공유하지 않고 한 문제를 처리할 때의 비용 추정, `individual.csv`는 설계별 오류와 판정, `edits.csv`는 유효 상태별 측정값과 입력, `boundaries.csv`는 미도달을 포함한 경계 시험, `pairs.csv`는 두 의도의 동시 통과다. `counts.json`과 `invalid.json`에서 교체 효과와 거부 동작을 확인한다. `visible_defect`는 기준 R 조합의 최초 형상 미달을 기준으로 추가한 탐색용 구분이며 주 비교 표본은 `observed`다.
- 화면 재생성은 `view.json`을 새 폴더에 복사해 그 파일을 인자로 `viewer.mjs`, `view_check.mjs`를 차례로 Node로 실행한다. 검사는 설치된 브라우저를 쓰며 파일 자체는 외부 리소스를 요청하지 않는다. 원본은 `review/index.html`이다.
- `evidence.py check viewer-check-실행번호`로 추적 소스와 로컬 허용 경로를 확인한다. `evidence.py viewer-check-실행번호`가 기존 출력이 없는 작업 트리에서 로컬 ZIP과 외부 해시를 만든다. 모델 원문·도면·로그와 ZIP은 Git에서 제외한다.
