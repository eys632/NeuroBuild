# 사후 채점과 읽기 전용 집계

범위는 원래 5문제의 요청별 실행이다. 동결 후보 재검토와 별도 전이 과제를 섞지 않는다. 운영 승인·저장은 연결하지 않았다. 개발 자료를 이용한 비교이므로 수치는 웹서비스 성공률이나 일반화 성능을 뜻하지 않는다.

## 실행

프로젝트 루트 PowerShell에서 로컬 13 원자료가 있을 때 아래 세 명령으로 이전 점수와 행동 기록을 대조한다. 모델과 VM 호출은 없다.

```powershell
.\.venv\Scripts\python.exe -B -m experiments.minimal14.evaluate --check-archive
.\.venv\Scripts\python.exe -B -m experiments.minimal14.aggregate --check-archive
.\.venv\Scripts\python.exe -B -m unittest experiments.minimal14.test_evaluation -v
```

14의 동결 문서와 입력이 준비되면 선택적으로 `evaluate --base-only`로 기준 IFC만 측정할 수 있다. 모든 생성·선택을 마친 뒤 아래 순서로 실행한다. 평가기는 기존 VM의 독립 측정에서만 도면을 연다. 집계기는 JSON과 해시만 읽는다.

```powershell
.\.venv\Scripts\python.exe -B -m experiments.minimal14.evaluate --arms ABCD
.\.venv\Scripts\python.exe -B -m experiments.minimal14.aggregate --arms ABCD
```

`runtime/generalization/experiment14/` 아래 `views/<key>-<시도>/`, `evaluation/<key>.json`, `summary/ABCD-60/` 순으로 자료가 남는다. 동결 원본과 판정기 소스, 사용자 요청, 선택 객체, 모델과 설정, 응답·코드, 해당 IFC와 측정 장면, 선택, 남은 기록을 대조한다. 13의 측정기 모듈은 별도로 불러와 결과 경로만 14로 지정한다. 12의 판정식을 변경하지 않고 사후 JSON으로 재계산한다. 해시가 바뀌거나 미검토 후보를 정상 종료로 기록하면 채점이 중단된다. 이미 있는 자료는 같은 내용일 때만 재사용한다.

## 표 해석

- `jobs`의 `first_outcome`, `first_valid_outcome`, `ever_met`, `verdict`, `last_valid_outcome`, `selected_verdict`, `draft`, `normal`, `normal_met`는 차례로 첫 제출, 첫 유효 IFC, 한 번 이상 충족, 마지막 제출, 마지막 유효 IFC, 선택, 미확인 초안, 검토용 정상 종료, 독립 충족 정상 종료다. 유효 IFC는 게스트의 무결성 검증과 결과 파일 대조를 거쳤다는 의미다. 마지막 답이 중복·오류로 실행되지 않은 경우도 제출 실패로 센다. 제출 자체가 없으면 시도 번호는 비우고 13과 같이 요청 실패로 남긴다.
- `rates.csv`의 `normal_met/jobs`, `false_normal_per_job/jobs`, `false_normal/normal` 세 비율을 함께 본다. 0분모는 JSON null, CSV 빈칸이다. 사후 판정이 불가능한 정상 종료는 `normal_unverified`에 남는다. `partial`, `failed`가 미달이다. `incidents`에는 미달 종료와 미검증 종료를 모두 넣는다.
- `incidents.failure_type`은 원점수를 바꾸지 않는 검토용 태그다. `threshold_only`는 사전 가정 또는 거리 문턱만 미달한 경우다. `conflict`는 보존·지지·지정 변위나 치수의 위반, 분리된 단면, 관통 면적 0 등 물리적 불일치 근거가 있는 경우다. 나머지 `semantic_or_scope_proxy`는 개별 해석이 필요하다. 손상 정도, 구조 안전과 실제 사용자 수용 여부는 자동 판정하지 않는다. `facts`, `unmet`과 해당 IFC를 개별 대조한다.
- `attempts`는 시도 단위다. 후보별 첫 유효 순서는 `valid_index`, 검토 호출 유무는 `review_attempted`, 해석 가능한 판단 유무는 `reviewed`다. 검토율 분자는 후자다. `missed_good`은 판단이 없던 충족 후보 수다. 질문이나 보류의 필요성은 사후 충족 여부와 함께 본다. 충족 후보가 있었다는 이유만으로 당시 불확실성이 해소됐다고 보지 않는다.
- `review_chain`은 유효 판단별 원래 행동, 시스템 적용, 다음 실제 호출과 VM 작업을 잇는다. `control_actual`은 실행 중 기록이고 `actual`은 다음 호출과 실행 기록으로 재구성한 값이다. 예산 부족이나 중복으로 실행되지 않은 수정·조사는 실행 건수에서 빠진다. `remaining`은 당시 제어 기록, `computed_remaining`은 호출 직후 누계로 계산한 잔량이다. 독립 실측 추가 작업은 `measured_jobs`와 `extra_ms`에 기록하며 전체 VM 시간에도 이미 들어 있다.
- 검토 직후 `measure` 호출은 `remeasure_calls`로 센다. 질의가 무효이거나 재사용되어 VM 작업이 없으면 `measurement_not_executed`다. 실행한 추가 실측은 `trusted_rechecks`, 성공한 실측은 `successful_rechecks`, 새 실측이 다음 독립 근거에 나타난 건수는 `trusted_updates`에 포함한다. `investigating_scripts`는 모델 작성 조사 코드의 실행 횟수다. `fresh_untrusted`와 `same_untrusted`는 조사 코드 출력 문자열의 신규·중복 건수다.
- 조사 요청의 중복은 같은 후보·행동·질의가 다시 나온 경우로 질의가 명시된 요청만 분모로 쓴다. `repeated_input_inspect`는 이전에 본 동일 독립 근거로 재조사한 수, `unchanged_evidence`는 실행 전후 독립 근거가 동일한 수다. `new_observation`은 같은 범위·해시에서 이전과 다른 성공한 비어 있지 않은 조사 문자열 또는 새 실측이 후속 근거에 반영된 수다. 문자열은 공백만 정규화하므로 사실의 추가를 보증하지 않는다. `same_observation`은 반복된 성공 관측이다. 실패와 공백은 새 정보로 세지 않는다. `inspect_changed`는 동일 후보의 다음 검토가 있는 조사 중 적용 행동의 변화이고 `inspect_changed_all`은 전체 실행 조사 대비 변화다. 이후 검토가 없으면 판단 변화는 미확인이다.
- 마지막 유효 IFC를 그대로 유지하는 대조는 같은 실행에서 관측한 후보만 사용한다. `mixed_chose_good`과 `mixed_last_good`은 충족과 미달이 섞인 요청에서 두 방식이 충족 후보를 남긴 횟수다. `bad_pair_worse`는 두 방식이 서로 다른 미달 후보를 남겼고 마지막 IFC가 부분 충족인데 선택은 실패인 경우다. `bad_to_worse_steps`는 연속 유효 IFC 사이의 부분 충족→실패 횟수다.
- `metrics.json`의 `distinct`는 후보 수, IFC 바이트, 원문·선택·기준·후보 해시 묶음, 메시를 따로 센다. 메시 비교는 독립 측정의 월드 좌표 삼각형 해시 다중집합 기준이다. 서로 다른 삼각분할을 같은 형상으로 간주하지 않는다. `paired`의 차이는 동일 과제·시드에서 뒤 조건에서 앞 조건을 뺀 값이다. 예를 들어 AD는 D−A다. 반복 실행이 과제 수를 늘리지는 않는다.
- `costs.csv`는 건수와 평균·중앙값·최소·최대·합계다. 온라인 총 지연 `elapsed_ms`에는 모델과 VM 시간이 포함된다. 사후 측정 `adjudicator_ms`는 별도다. 첫 충족 후보 시점은 독립 판정 후 처음으로 충족한 후보의 생성 시점으로 소급한다. 이후 지연에는 필수 검토도 포함되므로 전부 절약 가능한 시간으로 해석하지 않는다. 첫 충족이 없는 경우 해당 시간은 비워 둔다.
