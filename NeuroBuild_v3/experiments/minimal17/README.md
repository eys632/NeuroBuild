# 연구 17 재현과 검산

2026-12-13 KST. Git의 이 디렉터리는 소스와 문서만 보관한다. 운영 서비스, 승인 및 Revision 기록에 쓰는 연결은 없다. 모든 원문은 연구용 공개 회귀 사례 또는 별도로 고정한 합성 대조다. 모델 호출, 원본·후보 IFC, 장면, 독립 실측은 같은 PC의 `runtime/generalization/experiment17` 아래에만 있다. 모델 추론은 로컬 Ollama, 조사·설계·IFC·기하 실측은 연구 16과 같은 Hyper-V 소켓 실행기다.

## 버전과 경계

연구 16 결과 4f831f9, 연구 17 정책 e6c7bbe, 대조 실행계약 cade95d, 전이 평가 6f95ae2다. `policy.json`은 원본 해석과 판정의 코드·계보·상한을 고정한다. 전이 원본은 그 뒤 제작했다. `frozen.json`은 70건 배정과 코드, 대조 봉인, 모델 및 상한을 고정한다. `sealed.json`은 모든 실응답·후보·선택·실측·3D 장면 저장 후의 SHA-256이다. 동결·봉인·점수는 별도다. 기존 연구의 보안 증명 만료는 그대로 보존한다. 연구 전용 격리 시험과 운영 배포 검증은 독립이다.

- qwen3-coder:30b Q4_K_M 06c1097efce0431c2045fe7b2e5108366e43bee1b4603a7aded8f21689e90bca, Ollama 0.40.21. 실행 시 num_ctx 16384, temperature 0.2, top_p 0.9. 설치 조회 기본값과 실제 호출 옵션을 구별한다.
- IfcOpenShell 0.8.4, NumPy 2.2.6, Shapely 2.1.2. 한 VM 실행 한도 30초·1,024 MiB·CPU 100%·작업공간 64 MiB. 파일·네트워크·제한·정리 검사는 `phase1.json`에 남는다.
- 설계는 16의 12회 호출·설계 3회·조사 4회·조회 32회·생성 18,000·입출력 합 80,000토큰·420초 상한을 유지한다. 모델이 제안을 재확인할 때 쓴 토큰도 합산한다. 실제 유료 서비스는 호출하지 않는다. 설계 후 14의 협업과 13의 후보 선택, 16의 VM 실측과 최종 전달 게이트를 공유한다. 대상과 사용자 결정을 처리하는 별도 대화 정책, 수정용 오차 증분은 본시험에 넣지 않는다.

## 읽기 전용 검산

최소 검토 ZIP을 푼 뒤 `review/index.html`을 열고, `python -B review/recount.py`로 표준 라이브러리 재집계를 실행한다. 재집계는 매니페스트 확인과 행 단위 집계다. IFC 개방이나 모델·설계 재실행이 필요 없다. 전체 ZIP은 별도 SHA-256과 내부 파일별 매니페스트를 확인한다. 원본·후보 자료의 바깥 반출과 운영 도면 혼용을 금한다.

기존 로컬 증거와 패키지가 모두 있는 경우 다음 검사를 할 수 있다. 프로젝트 루트 PowerShell 기준이다.

```powershell
$py = '.\.venv\Scripts\python.exe'
& $py -B -m experiments.minimal17.study check
& $py -B -m experiments.minimal17.compare check
& $py -B -m experiments.minimal17.transfer check
& $py -B -m experiments.minimal17.repair verify
& $py -B -m experiments.minimal17.dialogue summarize
& $py -B -m experiments.minimal17.regression new
& $py -B -m experiments.minimal17.regression sixteen
& $py -B -m experiments.minimal17.regression old
& $py -B -m experiments.minimal17.regression supplemental
& $py -B experiments/minimal17/viewer/model17.py check
```

study check와 supplemental은 로컬 VM 준비 상태도 확인한다. 과거 연구 12~14를 포함하는 `regression prior`는 별도 시험용 경로에 새로운 API 진단 증거를 생성한다. 데이터·버전·정식 격리 증거를 임의 변경하지 않는다. 별도 실행을 재현할 경우 기존 실행 폴더 및 기준점을 덮어쓰지 않는다.

## 원실험의 순서

1. `preserve before`와 `preserve isolate`로 원자료·사용자 파일·DB·Git 매니페스트를 확인하고 연구용 게스트만 검사했다. `forensic`이 당시 발송 본문과 실제 응답을 다시 연결한다. `fixtures`, `observations`에서 대조 자료와 실측을 고정하고 `test_control`로 부정 시험을 수행했다. [과거 판정 분석](forensic.md)
2. [사전 규약](criteria.md)에 따라 `policy`로 동결한 뒤 `replay`에서 기존 응답의 기계적 민감도를 비교했다. [전이](transfer.md)의 prepare, freeze, check로 새 6건을 별도로 확정했다. [수정](repair.md), [질문](dialogue.md)은 별도 동결 및 평가 경로다. 첫 질문 계측 오류는 원시 응답을 남기고 `dialogue_clock.py`의 복구 이력과 함께 집계했다.
3. `compare freeze`, `compare interpret`, `compare review`, `pair_score` 순으로 해석·검토를 분리했다. `comparison/jobs/<군>-<키>`에서 첫 해석, `comparison/reviews/<군>-<키>-<후보번호>`에서 독립 검토를 확인한다. `pairs/truth.json`은 평가 전용이다.
4. `study freeze`, `evaluate --base-only`, `study run`을 순서대로 수행한다. 70건 봉인 전에는 진실표와 후보 결과를 연결하지 않는다. [독립 판정](evaluation.md)은 `evaluate`, `aggregate`, `authority` 순서다. 각 결과는 `summary/jobs.json`의 job_id로 `jobs/<job_id>/result.json`, `call-N.json`, `code-N.py`, `executed-N.py`, `selection.json`과 연결한다. 후보는 `views/<키>-<시도>/candidate.ifc`, `scene.json`으로 확인한다. `trace.csv`와 `review_facts.csv`는 조건별 근거, `authority.csv`와 `deliveries.json`은 권한과 전달 감사다.
5. 별도 검산에서 P5·8의 저장된 합성 3D 장면 삼각형으로 호스트에서 수치를 재계산한 절차 이탈이 있었다. 이 값은 판정에서 제외했다. `supplement`가 주 시험 봉인 이후 별도 게스트 8개 작업으로 두 원본과 양성·음성 4개 조합을 다시 열어 VM 저장 실측과 대조한다. `preserve after`, `originals`로 기존 자료를 대조한다. [읽기 전용 화면](viewer/README.md)은 보고서가 확정된 뒤 build 및 check로 검증한다. `package prepare`와 `package pack`은 기존 경로를 덮어쓰지 않고 로컬 검토 자료 및 전체 ZIP을 검산한다.

운영 UI를 교체하지 않았다. 이 연구의 정상 전달은 실제 연구 실행기에서 검토 가능한 후보가 선택됐다는 뜻이다. 사용자의 승인, 운영 저장 또는 건축 적합성을 뜻하지 않는다.
