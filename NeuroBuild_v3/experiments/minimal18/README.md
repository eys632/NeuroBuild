# 연구 18 재현과 검토

운영 작업실과 분리한 단발 연구다. 운영 격리 증명은 만료 상태를 유지한다. 비공개 사용자 자료와 이전 운영 후보를 실험에 사용하지 않는다. 현재 세션은 운영 적용과 다음 연구를 실행하지 않는다.

## 열람 및 재집계

최소 ZIP을 로컬에서 풀고 review/index.html을 직접 연다. 별도 서버나 네트워크가 필요 없다. 장면은 사전에 검증된 합성 후보에서 왔다. 실제 설계 응답과 코드가 포함돼 있으므로 외부 전송을 피한다. 화면에 제시된 참고 장면은 정상 전달이 아닐 수 있다. 시도 번호, 선택·전달 여부와 세부 판정을 함께 확인한다.

~~~powershell
.\.venv\Scripts\python.exe -I -B .\runtime\generalization\experiment18\review\recount.py .\runtime\generalization\experiment18\review\index.html
Get-FileHash -Algorithm SHA256 .\runtime\generalization\experiment18-review.zip
Get-FileHash -Algorithm SHA256 .\runtime\generalization\experiment18-evidence.zip
~~~

ZIP만 받은 경우 Python 3.11 이상에서 같은 폴더의 recount.py와 index.html로 첫 명령을 실행한다. HTML의 records JSON 또는 그 JSON을 따로 저장한 파일을 모두 읽을 수 있다. 표준 라이브러리만 사용하며 HTML 안의 스크립트와 모델 코드를 실행하지 않는다. 출력과 counts.json을 비교한다. 전체 증거 ZIP은 별도 인덱스 evidence-sha256.json의 상대 경로·SHA-256으로 검산한다. 새 실행에서 임의 GUID와 생성 시각까지 같을 것이라고 가정하지 않는다.

## 실행 순서

로컬 PowerShell 루트는 D:\NeuroBuild_v3다. 설치된 Python과 프로젝트 내 Node만 이용한다. 신규 실행은 기존 봉인 폴더에 덧씌우지 않는다. 동일한 분리 환경과 11~17 로컬 증거가 있는 별도 기준 사본을 사용한다. 이전 결과를 재현할 때는 실제 동결본과 재집계를 우선한다. preserve before는 연구 17 공개 트리에 대응하는 828be21 시점에서 시작했다. 이후 코드가 있는 HEAD에서 실행하려면 기존 before.json부터 보존한다. VM에 접근하는 단계는 연구용 사전 검사 통과 후 직렬로 실행한다.

~~~powershell
$py = '.\.venv\Scripts\python.exe'
& $py -B scripts/agent/freeze_general.py --verify docs/autonomous/generalization/release.json
& $py -B -m experiments.minimal18.preserve before
& $py -B -m experiments.minimal18.preserve isolate
& $py -B -m experiments.minimal18.forensic
& $py -B -m experiments.minimal18.space_checks
& $py -B -m experiments.minimal18.test_policy --guest
& $py -B -m experiments.minimal18.evaluate_parity
& $py -B -m experiments.minimal18.policy
& $py -B -m experiments.minimal18.contrast
& $py -B -m experiments.minimal18.transfer prepare
& $py -B -m experiments.minimal18.transfer freeze
& $py -B -m experiments.minimal18.transfer check
& $py -B -m experiments.minimal18.compare freeze
& $py -B -m experiments.minimal18.compare run
& $py -B -m experiments.minimal18.compare_score
& $py -B -m experiments.minimal18.repair precheck
& $py -B -c "from experiments.minimal18.repair_score import check_history; check_history()"
# 합성 입력 네 쌍을 만들고 최초 오차를 확인하는 repair.md 재현 절의 PowerShell 블록 실행
& $py -B -m experiments.minimal18.repair freeze
& $py -B -m experiments.minimal18.resume_repair
& $py -B -m experiments.minimal18.study freeze
& $py -B -m experiments.minimal18.study check
& $py -B -m experiments.minimal18.study run
& $py -B -m experiments.minimal18.evaluate
& $py -B -m experiments.minimal18.authority
& $py -B -m experiments.minimal18.repair score
& $py -B -m experiments.minimal18.repair verify
& $py -B -m experiments.minimal18.wire
& $py -B -m experiments.minimal18.aggregate
~~~

report 모듈은 이번 동결 결과의 표와 해설을 재현하기 위한 도구다. 새로운 모델 실행에 기존 해설을 붙이지 않는다. 사전 정책과 신규 전이의 해시는 transfer.md에 고정했다. 새 사본에서 재생성한 다른 시각의 해시를 과거 해시로 간주하지 않는다. 본시험은 47조, 순서와 모델 옵션은 frozen.json에 있다. study run은 저장된 결과가 이미 있으면 바이트를 대조하고 건너뛴다. 임의의 중단에 대해 자동 재표집을 하지 않는다. B 최초 실행은 repair run이었다. 첫 응답을 유지하고 표시용 원본 조사 색인만 채우는 resume_repair를 이용해 이어 갔다. 새로 재현한다면 처음부터 이 어댑터를 사용한다.

## 보조 검증

~~~powershell
& $py -B -m experiments.minimal18.backend_regression
& $py -B -m experiments.minimal18.regression supplemental
& $py -B -m experiments.minimal18.regression run
& $py -B -m unittest experiments.minimal18.repair_checks experiments.minimal18.test_authority -v
$node = (Resolve-Path .\.tools\node-v22.21.1-win-x64).Path
$env:PATH = $node + ';' + $env:PATH
& "$node\node.exe" "$node\node_modules\npm\bin\npm-cli.js" --prefix frontend run build -- --outDir ../runtime/generalization/experiment18/build
& $py -B -m experiments.minimal18.view preview
& $py -B -m experiments.minimal18.view build
& $py -B -m experiments.minimal18.view check
& $py -B -m experiments.minimal18.preserve after
& $py -B -m experiments.minimal18.originals
& $py -B -m experiments.minimal18.report
& $py -B -m experiments.minimal18.package prepare
& $py -B -m experiments.minimal18.package pack
~~~

backend_regression은 원래 tests를 읽고 시험 프로세스 안에서만 IFC 도메인 함수를 VM으로 전달한다. Windows API 테스트의 두 저장 요청은 동시성을 유지한다. 합성 IFC 작업과 실측은 브로커에서 순차 처리한다. regression run은 저장된 실형상을 호스트에서 계산하는 과거 검사를 전부 실행하지 않는다. 일부 과거 시험에는 실측 대조를 VM으로 이전하는 래퍼가 있다. 실제 선정 목록은 regression.py와 로그를 본다. 공식 배포 검사 실패는 별도 보조 비교로 대체하지 않는다.

[정책](criteria.md) · [17 재대조](history.md) · [권한](intent.md) · [공간 연산](space.md) · [전이](transfer.md) · [독립 권한](authority.md) · [사후 채점](evaluation.md) · [단회 수정](repair.md) · [대조](contrast.md) · [검토 화면](view.md)
