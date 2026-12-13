# 실험 14 실행 안내

로컬 연구 전용이다. 작업실 서버나 배포 경로에서 모듈을 불러오지 않는다. 모델 호출과 자동 생성 Python의 실행에는 기존 로컬 Ollama 및 검증된 무망 Hyper-V 환경이 필요하다. IFC는 게스트에서만 개방한다. 에이전트는 실제 프로젝트나 승인 기능을 받지 않는다. 전체 런타임 자료는 로컬에만 있다.

## 자료와 순서

프로젝트 루트에서 기존 가상환경을 사용한다. 아래 명령은 단계별 진입점이다. 보존된 실행에 새 실험을 덧쓰지 않는다. 원자료가 없는 소스만으로 당시의 생성 결과를 재구성할 수 없다. 재호출 결과가 같은 시드에서도 달라질 수 있다.

```powershell
$python = '.\.venv\Scripts\python.exe'
& $python -B -m experiments.minimal14.forensic --check
& $python -B -m experiments.minimal14.evaluate --check-archive
& $python -B -m experiments.minimal14.aggregate --check-archive
& $python -B -m experiments.minimal14.test_physics
& $python -B -m unittest -v experiments.minimal14.test_control experiments.minimal14.test_forensic experiments.minimal14.test_evaluation experiments.minimal14.test_transfer
```

실험 13의 로컬 동결본, 기준 도면, 런타임 디렉터리, VM 작업 기록, 브라우저 및 프런트엔드 의존성을 보존해야 한다. 14의 `before.json`은 최초 호스트 점검 당시 두 모델의 설치 식별값을 담는다. `inputs.json`과 `base.ifc`는 13에서 바이트 그대로 복사했다. 재현에는 보존된 14 디렉터리와 대응 소스를 사용한다. 최초 생성 순서는 다음과 같다.

```powershell
& $python -B -m experiments.minimal14.forensic
& $python -B -m experiments.minimal14.archive
& $python -B -m experiments.minimal14.historical
& $python -B -m experiments.minimal14.blind
& $python -B -m experiments.minimal14.blind_score
& $python -B -m experiments.minimal14.transfer check
```

- [회고 분석](forensic.py)에서 과거 행동과 실제 다음 호출을 연결한다. 모델에 과거의 사후 판정 자료를 전달하지 않는다.
- [공통 실측](measurements.md)은 측정값이 같은 바이트와 선택 대상에 결속됐는지 확인한다. [판단 비교 규약](paired.md)에 따라 원래 본문 재호출과 표준 입력을 분리한다. `blind_score`는 별도 프로세스에서 두 응답 봉인과 각 실측·요청·응답 해시를 확인하고 13의 판정에 연결한다. `pairs.csv`는 통제 단위마다 네 행, `summary.json`은 짝 비교와 중복 가중치별 집계다.
- [전이](transfer.md)는 폐쇄된 별도 도면과 규약으로 준비했다. 준비 시에만 `transfer prepare`를 사용한다. 보존된 설정은 `transfer check`로 검증한다.
- [새 설계 규약](criteria.md)의 최종 소스와 실행 순서, 상태 점검, 모델, 입력, 측정 및 사후 판정은 `study freeze`로 한 번 고정한다. 재검증은 `study check`다. 동결 작업 트리에서만 실행한다. 스크립트가 중간 파일을 발견하면 원인을 기록하고 해당 배치를 무단 재실행하지 않는다.

```powershell
& $python -B -m experiments.minimal14.study freeze
& $python -B -m experiments.minimal14.study check
& $python -B -m experiments.minimal14.evaluate --base-only
& $python -B -m experiments.minimal14.study primary
& $python -B -m experiments.minimal14.study transfer
& $python -B -m experiments.minimal14.evaluate
& $python -B -m experiments.minimal14.aggregate
& $python -B -m experiments.minimal14.transfer evaluate
.\.tools\node-v22.21.1-win-x64\node.exe experiments/minimal14/viewer/build.mjs
```

[사후 평가와 집계](evaluation.md), [오프라인 화면](viewer/README.md)에는 항목별 정의와 검증 방법이 있다. 명령 사이에 성공 여부를 확인한다. 신규 설계는 최초 실행 결과와 봉인을 보존한다. 기술적 오류로 중단되면 원래 자료를 유지한 채 변경한 실행을 별개로 기록한다. 단순 점수 개선을 위한 재생성은 금지한다. `unittest`에는 위 모듈명을 사용한다. 디렉터리 단독 검색은 상대 import를 해석하지 못한다.
