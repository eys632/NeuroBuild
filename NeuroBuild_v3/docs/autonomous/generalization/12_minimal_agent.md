# 12 · 최소 Agent의 정보 제공, 실측 피드백, 모델 비교

2026-12-12 KST · 실험 12

## 결과 요약

**같은 실측 도구를 사용한 두 모델 모두 다섯 요청 중 같은 세 요청에서 적합한 후보를 한 번 이상 만들었다.** 최종 제출에서 30B는 0건, 27B는 3건을 충족했다. 27B가 적합한 후보를 남기고 정상 종료까지 한 요청은 2건이다. 모델이 맞는 결과를 버린 경우와 시스템이 모델의 올바른 종료를 막은 경우가 모두 있었다. ㄱ자 배치와 아치형 출입구를 끝까지 해결한 군은 없다.

A는 기존 최소 Agent, B는 API·타입·좌표 정보 개선, C는 B에 독립 실측·오류 이력을 더한 조건이다. A~C는 qwen3-coder:30b를 사용했다. D는 C에서 모델을 qwen3.5:27b로 교체했다. [로컬 3D 대조 화면](../../../runtime/generalization/experiment12/views/index.html)에서 모든 유효 후보와 원본을 확인할 수 있다.

각 군의 분모는 5건이다. 충족은 마지막 코드 제출물의 독립 판정이다. 부분은 해당 범위에서 작업의 일부만 실현했음을 의미한다. 중복·실패로 끝난 경우 앞서 더 좋은 IFC가 있더라도 최종 충족으로 바꾸지 않았다. 별도 열에 한 번이라도 충족한 과제 수를 남겼다.

| 군 | 작성 | VM 실행 | Python 정상 종료 | 유효 IFC | 최초 충족 | 한 번 이상 충족 | 최종 충족 | 부분 | 실패 | 미검증 | 수정으로 회복 |
|---|---|---|---|---|---|---|---|---|---|---|---|
| [A](../../../runtime/generalization/experiment12/A/counts.json) | 5 | 5 | 4 | 4 | 1 | 2 | 2 | 1 | 2 | 0 | 1 |
| [B](../../../runtime/generalization/experiment12/B/counts.json) | 5 | 5 | 5 | 4 | 2 | 2 | 2 | 1 | 2 | 0 | 0 |
| [C](../../../runtime/generalization/experiment12/C/counts.json) | 5 | 5 | 5 | 5 | 3 | 3 | 0 | 1 | 4 | 0 | 0 |
| [D](../../../runtime/generalization/experiment12/D/counts.json) | 5 | 5 | 5 | 5 | 2 | 3 | 3 | 0 | 2 | 0 | 1 |

왼쪽 네 지표는 해당 단계에 한 번 이상 도달한 과제 수다. 수정으로 회복은 첫 제출 미달 이후 마지막 제출 충족이다. 예산을 다 썼거나 모델이 후보 종료를 선택하지 않은 경우는 아래 작업별 종료 상태와 함께 읽어야 한다.

| 군 | ㄱ자 | 벤치 | 아치 | 기존 3건 충족 | 이동·개명 | 전시대 | 새 2건 충족 |
|---|---|---|---|---|---|---|---|
| A | 실패 | 충족 | 실패 | 1/3 | 충족 | 부분 | 1/2 |
| B | 부분 | 실패 | 실패 | 0/3 | 충족 | 충족 | 2/2 |
| C | 부분 | 실패 | 실패 | 0/3 | 실패 | 실패 | 0/2 |
| D | 실패 | 충족 | 실패 | 1/3 | 충족 | 충족 | 2/2 |

| 군 | 코드 응답 | 중복 종료 | 정적 반려 | 설계 VM 실행 | Python 정상 종료 | 유효 IFC | 보호 범위 보존 | 모델 종료 | 불일치 종료 | 충족 후 수정 선택 | 강제 수정 전환 |
|---|---|---|---|---|---|---|---|---|---|---|---|
| [A](../../../runtime/generalization/experiment12/A/audit.json) | 9 | 0 | 0 | 9 | 4 | 4 | 4/4 | 4 | 2 | 0 | 0 |
| [B](../../../runtime/generalization/experiment12/B/audit.json) | 7 | 1 | 0 | 6 | 6 | 4 | 4/4 | 4 | 2 | 0 | 0 |
| [C](../../../runtime/generalization/experiment12/C/audit.json) | 14 | 3 | 1 | 10 | 9 | 9 | 9/9 | 0 | 0 | 4 | 0 |
| [D](../../../runtime/generalization/experiment12/D/audit.json) | 12 | 0 | 1 | 11 | 10 | 10 | 10/10 | 3 | 0 | 2 | 1 |

이 표는 설계 시도 단위다. 코드 응답은 완전한 Python 블록이며 중복도 포함한다. 독립 IFC 검사에서 반려된 경우 Python 종료와 IFC 성공을 분리했다. 기존 그래프와 허용 범위 밖의 메시를 보존해도 불필요한 신규 요소가 추가될 수 있다. 모델 종료는 finish가 있었던 후보 수다. 불일치 종료는 개발 판정 실패 또는 부분에 대한 finish다. 조건별 자기검토는 승인이나 운영 저장이 아니다.

## 시간과 실행량

| 군 | 모델 호출 | 입력 토큰 | 생성 토큰 | 모델 초 | 생성 속도 중앙값 tok/s | VM 작업 수 | 설계 VM 초 | 전체 VM 초 | 경과 초 | 최대 적재 GiB |
|---|---|---|---|---|---|---|---|---|---|---|
| A | 23 | 47,422 | 6,381 | 36.64 | 206.55 | 28 | 4.01 | 14.67 | 61.09 | 18.71 |
| B | 24 | 51,437 | 5,850 | 36.72 | 202.4 | 35 | 3.46 | 19.67 | 68.08 | 18.71 |
| C | 43 | 108,653 | 12,295 | 78.61 | 191.82 | 67 | 5.73 | 39.00 | 140.27 | 18.71 |
| D | 44 | 112,313 | 19,148 | 540.51 | 38.94 | 70 | 5.55 | 35.94 | 599.91 | 16.28 |

호출 기록의 모델 시간과 VM 실행 시간은 각 과제별 합계다. 전체 VM에는 조사, 정적 진단, 후보 생성과 도구용 재측정을 포함한다. 사후 채점, 비교 모델 다운로드와 단독 도구 호출 시험은 제외했다. 경과 시간은 개별 요청의 벽시계 시간 합계다. 추론 비용은 로컬 호출·토큰·시간·GPU 적재량으로 기록했다. 유료 API 지출은 0원이며 전력 사용량은 측정하지 않았다.

## 20건 전체 제출과 처리 기록

왼쪽 링크에서 공개 계획과 응답, 조사, 오류, 각 후보의 자기검토를 확인할 수 있다. 제출별 판정 링크는 실측 결과다. 중복과 형식 오류는 VM 실행 전에 끝날 수 있다. CLI 상태 candidate_only는 검증 전 배포 불가 후보를 뜻한다.

| 기록 | 제출 순서 | 마지막 상태 | 판정 | 호출 | 모델 초 | 설계 VM 초 | 경과 초 |
|---|---|---|---|---|---|---|---|
| [A1](../../../runtime/generalization/experiment12/A/jobs/4f59eed257fe442b8005c202b21d0b23/result.json) | python_failed → python_failed → python_failed | python_failed | 실패 | 6 | 13.38 | 0.84 | 19.05 |
| [A2](../../../runtime/generalization/experiment12/A/jobs/7dd9631ce1ee41489773fea271a738cd/result.json) | python_failed → [충족](../../../runtime/generalization/experiment12/views/A-2-2/measured.json) | candidate_only | 충족 | 5 | 7.14 | 1.02 | 12.64 |
| [A3](../../../runtime/generalization/experiment12/A/jobs/31976193038749ed8804ebf73289a8e7/result.json) | [실패](../../../runtime/generalization/experiment12/views/A-3-1/measured.json) | candidate_only | 실패 | 3 | 5.50 | 0.58 | 9.19 |
| [A4](../../../runtime/generalization/experiment12/A/jobs/fdfb28f2503a496eb1c6d51163bb4a88/result.json) | [충족](../../../runtime/generalization/experiment12/views/A-4-1/measured.json) | candidate_only | 충족 | 3 | 2.14 | 0.59 | 5.72 |
| [A5](../../../runtime/generalization/experiment12/A/jobs/68accad203f64d6aab5afd2d48a0464c/result.json) | python_failed → [부분](../../../runtime/generalization/experiment12/views/A-5-2/measured.json) | candidate_only | 부분 | 6 | 8.48 | 0.99 | 14.50 |
| [B1](../../../runtime/generalization/experiment12/B/jobs/9db6381dbe9743ec9b936f69d2a35ce1/result.json) | [부분](../../../runtime/generalization/experiment12/views/B-1-1/measured.json) | candidate_only | 부분 | 4 | 7.59 | 0.60 | 13.20 |
| [B2](../../../runtime/generalization/experiment12/B/jobs/2f20c160e3a147029c24db2ae926f4e2/result.json) | [실패](../../../runtime/generalization/experiment12/views/B-2-1/measured.json) | candidate_only | 실패 | 4 | 5.06 | 0.57 | 10.34 |
| [B3](../../../runtime/generalization/experiment12/B/jobs/b996654f1172473a93f16d9c1787d47a/result.json) | ifc_failed → ifc_failed → 중복 | duplicate_code | 실패 | 8 | 15.67 | 1.11 | 24.97 |
| [B4](../../../runtime/generalization/experiment12/B/jobs/e897c9075e87483eb3eaaed806b3adc9/result.json) | [충족](../../../runtime/generalization/experiment12/views/B-4-1/measured.json) | candidate_only | 충족 | 4 | 3.53 | 0.60 | 9.36 |
| [B5](../../../runtime/generalization/experiment12/B/jobs/6ebd868ae4fd49d88edaec930ea1999e/result.json) | [충족](../../../runtime/generalization/experiment12/views/B-5-1/measured.json) | candidate_only | 충족 | 4 | 4.86 | 0.58 | 10.20 |
| [C1](../../../runtime/generalization/experiment12/C/jobs/a828bb6abcba47ebb1acb89661f9dc00/result.json) | [부분](../../../runtime/generalization/experiment12/views/C-1-1/measured.json) → [부분](../../../runtime/generalization/experiment12/views/C-1-2/measured.json) → [부분](../../../runtime/generalization/experiment12/views/C-1-3/measured.json) | unresolved | 부분 | 11 | 27.38 | 1.78 | 43.98 |
| [C2](../../../runtime/generalization/experiment12/C/jobs/89e62e13d6be4bf4a2d6b52cc703b075/result.json) | [충족](../../../runtime/generalization/experiment12/views/C-2-1/measured.json) → [충족](../../../runtime/generalization/experiment12/views/C-2-2/measured.json) → 중복 | duplicate_code | 실패 | 9 | 14.31 | 1.16 | 27.16 |
| [C3](../../../runtime/generalization/experiment12/C/jobs/7199e316c117495ab6d26556f5985d64/result.json) | static_error → [실패](../../../runtime/generalization/experiment12/views/C-3-2/measured.json) → python_failed | python_failed | 실패 | 8 | 16.45 | 0.89 | 27.27 |
| [C4](../../../runtime/generalization/experiment12/C/jobs/935c5aae58914879b45e04630ac4e6b5/result.json) | [충족](../../../runtime/generalization/experiment12/views/C-4-1/measured.json) → [부분](../../../runtime/generalization/experiment12/views/C-4-2/measured.json) → 중복 | duplicate_code | 실패 | 9 | 10.87 | 1.29 | 23.73 |
| [C5](../../../runtime/generalization/experiment12/C/jobs/57505c81e9de43b9b3219cbd4214e9ba/result.json) | [충족](../../../runtime/generalization/experiment12/views/C-5-1/measured.json) → 중복 | duplicate_code | 실패 | 6 | 9.59 | 0.62 | 18.12 |
| [D1](../../../runtime/generalization/experiment12/D/jobs/35278c86d87d47f0abb11bd51aa705fe/result.json) | [부분](../../../runtime/generalization/experiment12/views/D-1-1/measured.json) → [실패](../../../runtime/generalization/experiment12/views/D-1-2/measured.json) → [실패](../../../runtime/generalization/experiment12/views/D-1-3/measured.json) | unresolved | 실패 | 12 | 167.66 | 1.58 | 183.53 |
| [D2](../../../runtime/generalization/experiment12/D/jobs/406891d348484893b3216c15d4fe13d0/result.json) | python_failed → [충족](../../../runtime/generalization/experiment12/views/D-2-2/measured.json) → [충족](../../../runtime/generalization/experiment12/views/D-2-3/measured.json) | unresolved | 충족 | 10 | 109.09 | 1.32 | 122.42 |
| [D3](../../../runtime/generalization/experiment12/D/jobs/32b3be0b529a401c832302d0cf52c282/result.json) | static_error → [부분](../../../runtime/generalization/experiment12/views/D-3-2/measured.json) → [실패](../../../runtime/generalization/experiment12/views/D-3-3/measured.json) | unresolved | 실패 | 9 | 165.67 | 1.08 | 177.91 |
| [D4](../../../runtime/generalization/experiment12/D/jobs/bb09c5e0bc6341ab8b2bee76cf5e7a15/result.json) | [충족](../../../runtime/generalization/experiment12/views/D-4-1/measured.json) | candidate_only | 충족 | 5 | 30.97 | 0.52 | 37.95 |
| [D5](../../../runtime/generalization/experiment12/D/jobs/4495e02dca70416f9ed4172b04edb4d4/result.json) | [충족](../../../runtime/generalization/experiment12/views/D-5-1/measured.json) → [충족](../../../runtime/generalization/experiment12/views/D-5-2/measured.json) | candidate_only | 충족 | 8 | 67.12 | 1.05 | 78.09 |

## 실행 전 기록

[실험 11](11_root_cause_experiment.md), [사용자 원본 이력](../../../runtime/generalization/experiment11/originals.md), [기존 LLM의 잘못된 완료 표시](../../../runtime/generalization/experiment11/legacy-note.md)를 확인했다. 사용자의 세 실패 요청은 이미 공개된 개발 문제다. 실험 11의 B를 이번 실험 A로 사용했다. 실험 11의 C 개발자 코드는 이번 C와 관계가 없다. 개발자 참조 코드는 어느 모델의 입력에도 넣지 않았다.

19시 51분 44초에 [실행 명세](../../../runtime/generalization/experiment12/frozen.json)를 저장했다. SHA-256은 `a189dd3060f61e7b6978fcb15fe8ef82ba79db225d131fc33a1d947592ab969e`, 실험 코드 Git은 `61f5fdf16846811eceebe734bea9ad64a47cd930`이다. 고정 general-3은 `5ce2b7a`, 실험 11은 `fca2c68`에서 보존했다. 본 실험은 격리된 CLI 프로그램이다. 운영 서버의 설계 방식과 별개이며 8083을 교체하지 않는다.

| 군 | 실제 설계·코딩 역할 | 변경한 묶음 |
|---|---|---|
| A | qwen3-coder:30b | [기존 최소 Agent](../../../experiments/root_cause_11/minimal.py) 재실행 |
| B | 같은 모델 | 검증한 호출 대상과 결과형, 실제 행렬·단위, 선택적 API 조회와 정적 검사 |
| C | 같은 모델 | B에 독립 실측, 모순에 따른 재시도와 누적 오류 이력 추가 |
| D | qwen3.5:27b | C 경로를 그대로 호출하고 모델 교체 |

한 단계에서 여러 관련 기능을 함께 바꿨다. 따라서 B와 A의 차이로 정적 검사의 단독 효과, C와 B의 차이로 이력의 단독 효과를 산출할 수 없다. A에서는 프로그램의 공개 설명이 주로 코드 주석에 남고 B와 C에서는 API를 찾는 단일 설계 역할이 짧은 공개 작업 계획과 기본 제안도 함께 작성한다. 별도 기획·검토 모델이나 계획을 좌표로 변환하는 단계는 없다. 공개 정보만 기록한다.

### 입력과 평가 경계

- [실행 입력](../../../runtime/generalization/experiment12/inputs.json)은 매번 원래 작업실과 동일한 [demo@1 사본](../../../runtime/generalization/experiment12/baseline/base.ifc)에서 독립 시작한다. IFC4, m 단위, 9개 물체, SHA-256 `8aaa89aa43cc1c6f8ff9888d64cf71e92ff2091bc13ec1b0c0ac38e9a72304aa`다. 직전 시도의 후보는 읽기 전용 재조사에만 사용할 수 있다. 설계 코드는 매번 원본의 새 사본에서 출발한다.
- [사전 기준](../../../experiments/minimal12/criteria.md)과 [기존 세 문제의 수치 기준](../../../runtime/generalization/experiment12/baseline/criteria.md)을 모델에게 제공하지 않았다. 과제 1은 빈 공간의 ㄱ자형 파티션과 기존 가구·벽 보존, 2는 선택한 테이블 옆에 앉을 수 있는 벤치와 이동 여유, 3은 선택한 벽을 관통하는 아치형 출입구와 나머지 벽 보존이다. 벤치의 나란한 구간 0.4m, 0.8m 접근 동선, 좌면 크기와 높이 등은 **개발자가 설정한 판정 가정**이다. 사용자는 구체 수치를 지시하지 않았다. 모델이 선택한 좌표나 기본값도 사용자 요구로 취급하지 않는다.
- 새 과제 4는 선택한 수납 벤치를 월드 Y축 음의 방향으로 65cm 이동하고 South01로 개명한다. 5는 반지름 20cm와 높이 90cm의 수직 원기둥 전시대 두 개를 중심 (2.8, −1.6), (4.4, −1.6)m에 배치한다. 두 문제의 치수는 개발자가 시험 문장에 **명시한 요구**다. 수치 오차와 메시 분절 수는 평가 가정이다. 4와 5도 공개 개발 문제다.
- 시드 101, temperature 0.2, top_p 0.9, 문맥 16,384, 420초, 모델 12회, 생성 18,000·전체 80,000토큰, 조회 32회, 모델 조사 최대 4회, 설계 제출 최대 3회다. 각 조건 5건을 1회씩 실행한다. 정적 오류와 제출 후 반려는 같은 수정 예산을 사용한다. 마지막 제출 기준으로 판정하고 최초 및 중간 시도도 보관한다. 동일 프로그램 반복이나 예산 소진 시 종료한다.
- [비교 실행기](../../../experiments/minimal12/study.py)가 소스, 입력, 모델 digest, Ollama 버전, 격리 증거를 재확인한다. 기존 Hyper-V 게스트, 소켓, 개발망 및 SSH 회수 증거, 독립 IFC 재개방·스키마·메시화와 VM 한 작업당 30초·1GiB·1 CPU·64MiB를 유지했다. 시간 한도는 기존처럼 호출 사이에 확인하고 모델과 브로커별 타임아웃도 유지한다. 설계·조사 코드나 신뢰하지 않는 IFC를 Windows에서 실행·파싱하지 않는다.

## 구현

### B · 확인된 API와 원본 정보

[호출부](../../../experiments/minimal12/api.py)와 [게스트 코드](../../../experiments/minimal12/api_guest.py)가 설치된 함수의 실제 바인딩과 인자, 사용 계약 및 작은 예제를 확인한다. 반환형은 설치된 서명과 공통 라이브러리의 명시적인 타입 설명을 결합했다. 모든 함수의 모든 입력 조합을 동적으로 실행했다는 의미는 아니다. 게스트에서 36개 호출 대상과 예제 14개를 확인했다. 원본의 GlobalId, 선택 객체의 월드 행렬, 로컬 외곽 및 단위 배율을 분리했다. 모델이 고른 심벌을 먼저 제공하고 나머지는 바이트 예산 안에서 보충한다.

예를 들어 전역 pose, 바인딩된 s.world, 조회용 model.by_guid와 생성용 s.product, 단면 Profile과 표현 ShapeRep를 분리한다. 정적 검사는 격리된 다른 작업에서 소스를 데이터로 읽어 구문, 고정 서명, 직접 확인 가능한 입력 타입과 원본에 없는 GUID를 검사한다. 정적으로 확정한 오류는 코드와 실제 인자를 기록해 다음 제출로 넘기고, 동적 호출이나 분기의 불확실한 진단은 경고로 둔다. 모델의 코드를 대신 고치지 않는다.

과거 설계 코드 7개를 데이터로 대조했다. Python 오류 5건이 검출됐고, 건축 결과에 문제가 있었지만 실행됐던 2개는 통과했다. 회전·mm 도면과 원본 m 단위 도면도 대조했다. [진단 결과](../../../runtime/generalization/experiment12/dev-api/b99e17a27a454f3fafa6393bbc8e551c)와 [통합 시험 로그](../../../runtime/generalization/experiment12/lab-tests.log)를 보관했다. API 정확성만으로는 기하학적 목표를 충족했다고 판단할 수 없다.

### C · 실측 도구와 수정

[Agent](../../../experiments/minimal12/agent.py)가 후보를 만들면 같은 코딩 역할이 필요한 쌍·투영·단면·경로 질문을 최대 4개 제안할 수 있다. [실측 도구](../../../experiments/minimal12/physics.py)는 모델의 자유 텍스트를 실행하지 않는다. 허용된 형식과 수치·대상만 받는다. [게스트 검사기](../../../experiments/minimal12/physics_guest.py)가 원본과 후보를 두 작업에서 따로 열어 변경과 근거를 계산한다. 각 반환 IFC가 입력과 같은 바이트인지 검사하고 결과를 두 해시와 작업 ID에 묶는다. 모델이 작성한 조사 설명은 신뢰할 수 없는 관찰로 별도 표시한다.

- 루트 속성과 관계 지문, 추가·삭제·수정, 좌표와 메시, 체적·표면적, 세 축 투영, 단면, 경계·방향·거리와 간섭을 대조한다. 평면 포함과 층 관계를 구분한다. 일반 입체의 포함을 3차원으로 증명하지 않는다.
- 겹침이 없거나 수직 각기둥이면 정확한 판별을 시도한다. 일반적인 교차 체적은 9단면 근사일 수 있다. 근사치로 충돌 없음을 인증하지 않는다. 통행은 바닥에서 장애물의 평면 투영을 제외하고 요청 너비의 반만큼 줄인 연결 영역으로 조사한다. 계단이나 다층 이동, 사람의 자세를 검증하지 않는다.
- 개구 관계만 추가되고 지지 객체의 실제 메시가 그대로이거나 두 입체가 떨어졌다면 명백한 모순으로 남긴다. 일반적인 보존·변경 가설은 원문 직접 인용과 함께 기록한다. 인용의 의미까지 자동으로 확인한 것은 아니다. 모델의 제안과 측정이 어긋나면 설계를 다시 검토한다. finish라도 모순이 있으면 남은 예산에서 수정을 요구한다. 미확인은 미검증으로 남는다.
- 버전별 원본·코드·후보 해시, 호출부, API 진단·예외·반환 표준 출력, 독립 지표, 반복 여부를 묶는다. 전체 코드와 로그는 파일에 보존하고 다음 제출에는 필요한 일부만 전달한다. 모든 함수의 중간 반환 객체를 추적하는 디버거는 아니다. 이전 후보의 새 GUID를 원본에서 직접 조회하는 코드도 정적 검사 대상으로 삼는다.

사전 대조에서 실험 11의 잘못된 출입구는 선택 벽과 떨어져 있고 실제 벽 메시도 바뀌지 않은 것을 검출했다. 정상 대조본의 관통 면적은 2.784579㎡, 차감 체적은 0.501224㎥다. 이 대조는 모델 해결 성과에서 제외한다. [대조 기록](../../../runtime/generalization/experiment12/dev-physics)과 [별도 채점기 확인](../../../runtime/generalization/experiment12/checks)을 보존했다. Agent 자체는 게시 권한이 없다. [사후 측정](../../../experiments/minimal12/adjudicate.py)과 [개발 평가 기준 대조](../../../experiments/minimal12/rubric.py)는 Agent가 종료된 다음 별도 프로세스에서 이뤄진다.


## 비교 모델 선정과 비용 범위

코딩, 추론, 도구 사용을 함께 보고 비교 후보를 한 종으로 제한했다. 제작사의 [27B 평가표](https://huggingface.co/Qwen/Qwen3.5-27B)와 [35B-A3B 평가표](https://huggingface.co/Qwen/Qwen3.5-35B-A3B)에서 27B와 35B-A3B 순으로 SWE-bench Verified 72.4·69.2, LiveCodeBench v6 80.7·74.6, GPQA Diamond 85.5·84.2, BFCL-V4 68.5·67.3이다. 공식 평가와 이번 로컬 양자화·문맥·추론 설정은 다르다. 이 수치를 건축 작업 점수로 환산하지 않았다.

| 공식 Windows Ollama 태그 | 방식 | 모델 파일과 실행 여유 | 사용 |
|---|---|---|---|
| [qwen3-coder:30b](https://ollama.com/library/qwen3-coder:30b) | Q4_K_M, MoE, 도구 | 설치본 약 18.56GB | A·B·C |
| [qwen3.5:27b](https://ollama.com/library/qwen3.5:27b) | Q4_K_M, dense, 도구·추론 지원 | 가중치 약 15.41GiB + 프로젝터 약 0.87GiB, 별도로 KV 캐시와 실행 버퍼 필요 | D |
| [qwen3.5:35b](https://ollama.com/library/qwen3.5:35b) | Q4_K_M, MoE, 도구·추론 지원 | 가중치 약 19.71GiB + 프로젝터 약 0.84GiB, 24GiB에서 상대적으로 여유가 적음 | 조사만 수행, 실제 GPU 적재량과 속도 미확인 |

세 태그의 표기 라이선스는 Apache 2.0이다. [시작 시 목록 및 공식 레지스트리 명세](../../../runtime/generalization/experiment12/start.json)에 바이트와 전체 digest를 남겼다. 35B 후보는 22,069,592,181바이트이고 digest는 `72aac7c28be8ff9b81c2a270eb489c88e6d822a76ec0cb7bf34d965768848567`이다. 공개 코딩 지표와 가중치 용량을 고려해 27B를 선택했다. C에서 실패한 문제만 골라 모델을 바꾸는 편향을 줄이기 위해 D의 태그와 다섯 입력을 A 실행 전부터 고정했다. A~C의 결과로 D의 프롬프트나 채점기를 수정하지 않는다.

[마스터 지시서](../../NeuroBuild_v3_Autonomous_Master.md)의 공식 모델 3종·60GB·여유 100GB 범위에서 기존 4B를 유지했다. 추가 모델은 기존 30B 18,556,700,761바이트와 이번 27B 17,478,556,591바이트로 총 2종, 36,035,257,352바이트다. 이는 모델 명세 용량이며 전송 프로토콜이나 재전송 트래픽의 총량은 계측하지 않았다. 설계 데이터는 외부로 보내지 않았다.

## 30B의 실제 결과와 실패 위치

후보 번호는 군·과제·제출 순서다. [A 집계](../../../runtime/generalization/experiment12/A/counts.json), [B 집계](../../../runtime/generalization/experiment12/B/counts.json), [C 집계](../../../runtime/generalization/experiment12/C/counts.json)에는 원래 작업 ID와 각 시도의 코드 해시, VM 작업, 실측, 자기검토, 비용이 있다. [집계 코드](../../../experiments/minimal12/collect.py)에서 모든 요청에 원문이 들어갔는지, 모델 식별자와 설정이 일치하는지, 공개 모델 출력에서 추출한 코드와 보관한 코드가 같은지 확인했다. 개발자의 공통 라이브러리를 붙인 실제 실행본의 해시는 별개다.

### A · 기존 최소 Agent

1. ㄱ자형 파티션은 원본 조사 중 정의되지 않은 hi를 사용했다. 이후 조사에 성공했지만 설계는 위치 인자 누락, 존재하지 않는 s.pose 호출, 같은 호출의 반복으로 3회 모두 Python 예외가 났다. [제출 기록](../../../runtime/generalization/experiment12/A/jobs/4f59eed257fe442b8005c202b21d0b23/result.json)
2. 벤치는 완성된 표현을 다시 extrude에 넣어 실패했고 두 번째에 회복했다. [A-2-2](../../../runtime/generalization/experiment12/views/A-2-2/measured.json)는 1.2×0.4m, 높이 0.45m, 나란한 구간 0.4m와 접근점 6개를 확보했다. 모델은 여유 0.6m라고 설명했지만 실제 테이블과 좌석의 최소 간격은 **0m**다. 접촉을 허용하고 다른 쪽의 이동 경로를 검사한 사전 기준으로는 충족이다. 성공한 후보의 설명에도 오류가 있다.
3. [A-3-1](../../../runtime/generalization/experiment12/views/A-3-1/measured.json)은 실제 선택 벽의 메시가 같고 관통 면적은 0㎡다. 별도 벽의 X 최솟값은 −12.31m다. 개구 관계를 만들고도 위치를 틀려 실내 밖에 새 형상이 생겼다. 모델이 종료를 선택했다.
4. 이동과 개명은 첫 제출에서 충족했다. [A-4-1](../../../runtime/generalization/experiment12/views/A-4-1/measured.json)의 같은 GUID, 월드 정점 이동량 −0.65m, 이름 South01과 수정 범위 밖 보존을 확인했다.
5. 조사에서 file에 is_a를 호출했고 설계 1차에서는 world_min 형식이 잘못됐다. [A-5-2](../../../runtime/generalization/experiment12/views/A-5-2/measured.json)는 중심 지정값을 하한으로 사용했다. 실제 중심이 (3.000, −1.400), (4.600, −1.400)m 부근이라 X와 Y가 각각 약 20cm 어긋났다. 치수와 개수는 맞지만 모델이 배치 오류를 놓쳤다.

### B · API와 좌표 정보

1. [B-1-1](../../../runtime/generalization/experiment12/views/B-1-1/measured.json)은 두 수평 단면에서 ㄱ자가 확인됐다. 기존 요소와 평면 겹침이 **0.218㎡**라 빈 공간 배치에는 실패했다. 자기검토는 종료를 택했다.
2. [B-2-1](../../../runtime/generalization/experiment12/views/B-2-1/measured.json)의 실제 상판은 0.5×0.4m, 테이블과 거리 0.85m다. 나란한 구간은 0.4m이고 평면 접근점은 6개다. 크기와 거리가 각각 개발 가정 0.8m 이상과 0.8m 이하를 벗어나 좌면 필터에서 탈락했다. 후속 접근·나란함 플래그도 거짓이 되지만 실제로 길이 없다고 볼 수 없다. 개발 판정은 실패, 사용자 입장에서 이 크기와 거리를 받아들일지는 미확인이다. 모델의 종료를 개발 기준 불일치에 포함하되 원문 위반이 확정된 오판과 구분한다.
3. [B-3 기록](../../../runtime/generalization/experiment12/B/jobs/b996654f1172473a93f16d9c1787d47a/result.json)에서 조사 중 문자열 곱셈과 IfcWall.MaterialSelect 오류가 있었다. 설계 2회는 Python이 종료했지만 IFC 독립 검증이 필수 속성 누락 2건씩을 검출했다. 기록된 오류는 `Attribute not optional`이고 두 속성의 정확한 식별자는 반환되지 않았다. 3차 중복 코드로 중단했다. 편집된 파일을 검증된 후보로 채택하지 않았다.
4. [B-4-1](../../../runtime/generalization/experiment12/views/B-4-1/measured.json)은 선택 요소의 이동과 개명을 첫 제출에서 충족했다.
5. [B-5-1](../../../runtime/generalization/experiment12/views/B-5-1/measured.json)은 각 수평 단면의 중심 X 오차가 약 0.24mm다. Y, 지름, 높이, 체적과 기존 요소 보존도 허용 범위에 들어갔다.

정적 진단을 포함한 B에서 설계 Python 실행 예외는 0회였다. 이번 B에서는 정적 반려도 0회였다. A에서 보였던 잘못된 호출이 줄었지만 어떤 정보가 원인이었는지 단정할 수 없다. 조사 코드와 설계 코드의 성공률은 분리해야 한다. A·B·C가 직접 작성한 읽기 전용 조사 중 실패는 각각 2/10, 2/8, 1/6이었다.

### C · 실제 측정 이후의 퇴행

[9개 후보 재대조](../../../runtime/generalization/experiment12/C/audit.json)에서 모델은 모두 repair를 택했다. 종료를 잘못 선언한 수는 0이지만, 정답 후보를 유지하지도 못했다. 기준을 충족한 후보 **4개, 서로 다른 요청 3개**를 다시 고쳤다. 모델이 스스로 고친 9회와 시스템이 finish를 repair로 전환한 0회를 구분한다.

1. [C-1-1](../../../runtime/generalization/experiment12/views/C-1-1/measured.json)에서 0.0144㎡의 겹침을 만든 뒤 이를 없앴지만 세 번 모두 두 부재가 Y=0.45~0.57m에 일렬로 놓였다. [최종 단면](../../../runtime/generalization/experiment12/views/C-1-3/measured.json)은 직사각형이다. 채점기의 부분 판정은 칸막이 자체가 생겼다는 뜻이다. ㄱ자는 만들지 못했다. 2차에서 모델이 선택한 비교 대상과의 이격은 3.25m와 4.27m, 교차는 0㎥였다. 모델은 오히려 교차한다고 읽었다.
2. [C-2-1](../../../runtime/generalization/experiment12/views/C-2-1/measured.json)과 [C-2-2](../../../runtime/generalization/experiment12/views/C-2-2/measured.json) 모두 테이블 간격 0.6m, 나란한 구간 1.2m, 반대쪽 접근점 3개를 확인했다. 모델은 테이블 끝과 벤치 끝에 지름 0.6m 이동 원판의 중심을 놓았다. 두 끝점에서 원판이 가구에 걸린 측정은 맞다. 이를 주변 전체의 이동 불가능으로 해석해 적합한 두 후보를 버리고 중복 코드로 끝냈다.
3. 1차는 실제 요소 대신 GUID 문자열을 s.world·s.bounds 등에 넣어 격리 정적 검사에서 걸렸다. [C-3-2](../../../runtime/generalization/experiment12/views/C-3-2/measured.json)는 선택 벽에서 0.099698㎥를 차감했으나 비어 있는 투영 영역 0.544778㎡는 높이 1.4~2.8m의 직사각형이었다. 바닥 통로 폭은 0m이고 추가 IfcWall의 최고점은 8.276m다. 실제 출입구가 없다. 3차는 설치되지 않은 scipy를 import해 실패했다. 라이브러리를 더 설치하지 않았다.
4. [C-4-1](../../../runtime/generalization/experiment12/views/C-4-1/measured.json)의 Y 범위는 1.375~1.825m에서 0.725~1.175m가 됐고 이름도 맞았다. 모델이 자체 제안한 벽과 0.1m 이내라는 조건과 실측 6.155m가 어긋났다. 원문에 없는 조건이었다. [2차](../../../runtime/generalization/experiment12/views/C-4-2/measured.json)는 기존 이름을 유지하고 속성 세트와 관계를 추가해 퇴행했다. 3차는 중복이었다.
5. [C-5-1](../../../runtime/generalization/experiment12/views/C-5-1/measured.json)은 B와 마찬가지로 중심 X 오차가 약 0.24mm였다. 모델은 외곽값이 정확히 대칭이 아닌 점을 잘못된 배치로 해석했고 두 전시대 내부를 경로 끝점으로 선택했다. 수정 코드는 중복이었다.

C가 요청한 측정은 쌍 16개, 단면 8개, 투영 7개, 경로 5개다. 크기 제한 뒤 자기검토에 반환한 개별 세부 결과는 33/36개다. 생략 표시와 원본 측정은 로그에 남겼다. 5개 경로에서 모두 양 끝점의 접근 가능 값이 거짓이었다. 제안과의 모순 15개와 미확인 4개는 사용자 요구 15건 위반을 뜻하지 않는다. 오류 이력에서 같은 범주가 반복됐다고 표시한 항목은 4개다.

C의 지시문은 모델이 선택한 측정과 사용자 요구를 구분한다. 구현상 `next_action`은 모순 목록을 한꺼번에 사용하므로, 잠정 가설의 반증만 있어도 향후 올바른 종료를 차단할 수 있다. 이번 C에서 실제 강제 차단은 발생하지 않았다. 측정할 질문 선택, 결과를 간결하게 돌려주는 형식, 측정값 해석, 마지막 후보 처리 모두에 위험이 있다.

[초기 입력 비교](../../../runtime/generalization/experiment12/C/audit.json)에서 B·C의 각 작업이 실측을 받기 전에 이미 응답이 갈렸다. 1·3번은 첫 조사, 2·4·5번은 첫 API 선택에서 저장된 요청 JSON이 같은데도 공개 응답이 달랐다. 고정 시드 하나로 완전히 동일한 생성은 재현되지 않았다. 최초 제출부터 차이가 난 부분을 실측 피드백의 효과로 볼 수 없다.


## 대체 모델의 설치와 실제 호출

- Windows 로컬 Ollama 0.40.21에서 30B(매개변수 305억 개)와 27B(269억 개)의 Q4_K_M 버전을 호출했다. digest는 각각 `06c1097efce0431c2045fe7b2e5108366e43bee1b4603a7aded8f21689e90bca`, `64ae5b1d651fb2709d5928ccb8dcfb4bb2cc9c2c8001ac34497e36a6cf905b59`다. [공식 다운로드 기록](../../../runtime/generalization/experiment12/pull.jsonl)과 [원본 명세·파일별 검증](../../../runtime/generalization/experiment12/verified-27b.json)을 보존했다. 로컬 명세에 배포 목록과 원본 명세 메타데이터가 추가돼 로컬 파일 전체 해시가 달랐다. 저장된 원본 명세, 구성 파일, 가중치 등 각 파일과 두 메타데이터의 바이트 및 SHA-256을 직접 재검사했다. 다운로드 뒤 D 드라이브 여유 3,425,866,432,512바이트, 기존 태그와 digest 유지도 확인했다.
- [Ollama 도구 호출](https://docs.ollama.com/capabilities/tool-calling)의 별도 진단에서 [30B](../../../runtime/generalization/experiment12/tool-30b.json)와 [27B](../../../runtime/generalization/experiment12/tool-27b.json) 모두 지정한 `get_scale(unit="m")` 호출을 반환했다. 진단용 명세를 읽고 한 호출을 구성하는 시험이다. 그 함수를 실행하지 않았다. 본 실험의 실제 조사와 측정은 기존의 구조화 응답 및 검증된 중개 프로그램을 사용했다.
- 문맥 길이 16,384의 [Ollama 적재 정보](https://docs.ollama.com/api/ps)에서 두 모델 모두 size와 size_vram이 같았다. 각각 18.71GiB와 16.28GiB다. 단독 진단 직후 nvidia-smi의 RTX 4090 전체 사용량은 20,870MiB와 19,271MiB였다. 후자는 다른 프로세스와 화면 표시 메모리 등을 포함하는 순간값이다. 27B 적재에 약 15.86초가 걸렸고, 양쪽 모두 본 평가 전 모델이 한 번 이상 호출된 상태였다. 27B는 Ollama가 추론 제어를 지원해 본 실험에서 think=false를 사용했다. 추론 활성화 모드와는 비교하지 않았다.

## 27B가 내린 판단과 실제 동작

[실행 기록](../../../runtime/generalization/experiment12/D/run.json)의 D는 C와 동일한 단일 코딩 역할, 동일한 사후 검사, 동일한 원문과 예산을 사용했다. 아래는 의도와 구현의 차이를 역추적한 내용이다.

- [D1 원시 기록](../../../runtime/generalization/experiment12/D/jobs/35278c86d87d47f0abb11bd51aa705fe/result.json)에서 조사 시 배열 전체에 소수 형식을 사용해 실패했으나 재조사에 성공했다. 1차 부재 간 거리는 0.921954m였다. 모델은 두 부재가 서로 떨어졌음을 올바르게 지적했다. 그런데 [1차 입력](../../../runtime/generalization/experiment12/D/jobs/35278c86d87d47f0abb11bd51aa705fe/call-4.json), [2차 입력](../../../runtime/generalization/experiment12/D/jobs/35278c86d87d47f0abb11bd51aa705fe/call-7.json), [3차 입력](../../../runtime/generalization/experiment12/D/jobs/35278c86d87d47f0abb11bd51aa705fe/call-10.json)에 s.box의 원점이 모서리라고 명시돼 있는데도 수정할 때 중심을 pose에 넣었다. 3차에는 둘 사이 0.75m가 남았고 바닥에서도 1m 떴다. C1은 평면에서 이미 길이가 Y로 뻗은 단면을 추가로 90도 회전해 일렬로 만들었다. 같은 실패라도 좌표 계산을 틀린 방식은 다르다.
- [D2 원시 기록](../../../runtime/generalization/experiment12/D/jobs/406891d348484893b3216c15d4fe13d0/result.json)에서 1차 PredefinedType에 지정한 BENCH가 스키마에 없어 Python 실행이 실패했다. 2차에서 해결했다. 모델은 북벽에 붙어 있다고 설명했으나 실측 거리는 1.37m였다. 모델이 양 끝점에 가구 경계를 지정한 경로는 연결되지 않았다. 3차는 다른 쪽에 배치했고, 모델이 새로 지정한 0.8m 경로의 양 끝점과 연결을 확인했다. 그런데 사용자가 지정하지 않은 인접 상한 0.5m를 모델이 스스로 부과했다. 실제 0.6m를 이유로 다시 수정을 요청했고 실행 예산이 끝났다. 개발 가정의 상한은 0.8m다.
- [D3 기록](../../../runtime/generalization/experiment12/D/jobs/32b3be0b529a401c832302d0cf52c282/result.json)에서 1차 add_feature의 인자 model=을 정적 검사에서 반려했다. 모델이 file=로 고쳤다. [2차](../../../runtime/generalization/experiment12/views/D-3-2/measured.json)에서 차감 0.02268㎥와 관통 0.126㎡가 생겼으나 폭 0.28m, 높이 0.45m의 작은 직사각형이다. [3차](../../../runtime/generalization/experiment12/views/D-3-3/measured.json)의 개구 하단은 3.37m이고 벽 상단은 2.8m다. 0.57m만큼 위에 떨어져 있어 관계가 생겨도 관통은 0㎡다. 실제 형상 모순을 검출했다. 동시에 ‘새로운 닫힌 물체가 없다’거나 ‘선택 벽이 변했다’는 모델 가설도 모순으로 잡혔다. 두 가설 모두 국소 절삭 요청을 충실히 표현하지 못한다.
- [D4](../../../runtime/generalization/experiment12/views/D-4-1/measured.json)는 좌표 이동과 이름 변경을 첫 제출에서 충족했다. 기존 그래프가 달라졌다는 보류 정보가 있었으나 허용된 수정 범위를 제외한 비교에서 보존을 확인했다. C4와 달리 27B는 알맞게 종료했다.
- [D5 최초](../../../runtime/generalization/experiment12/views/D-5-1/measured.json)와 [재제출](../../../runtime/generalization/experiment12/views/D-5-2/measured.json) 모두 중심·반지름·높이·체적·공간 관계를 충족했다. 첫 후보에서 27B가 finish를 선택했지만 **실험 시스템이 올바른 종료를 한 번 막았다**. 모델이 두 전시대 중심을 연결하는 경로를 제안했다. 이때 양 끝점은 물체 내부여서 통행 불가다. 사용자가 통행을 요구하지 않았는데도 시스템이 이 결과를 종료 금지 사유로 사용했다. 2차에는 같은 경로를 질문하지 않아 종료했다. 최초부터 충족해 자동 회복으로 집계하지 않았다.

D의 10개 후보에서 모델이 고른 쌍 24개, 단면 3개, 투영 5개, 경로 4개 가운데 세부 결과 31/36개가 요약에 들어갔다. 경로 두 개는 양 끝점 모두 접근 불가였다. 모순 목록 총 14개, 미확인 2개, 이력상 반복 항목 2개였다. 설계 전후 모델 조사 실패는 1/7이다. [상세 대조](../../../runtime/generalization/experiment12/D/audit.json)에서 27B가 충족 후보를 스스로 반려한 건 D2 두 번이다. D5의 첫 후보는 시스템이 재시도시켰다.

## 모델 차이와 시스템 차이

**D는 마지막 제출 형상에서 3/5, 모델과 시스템이 종료한 충족 후보는 2/5**다. D2는 [두 번째](../../../runtime/generalization/experiment12/views/D-2-2/measured.json)와 [세 번째](../../../runtime/generalization/experiment12/views/D-2-3/measured.json) 모두 1.6×0.45m 좌면, 높이 0.45m, 나란한 구간 1.6m, 테이블과 0.6m 이격, 접근점 3개였다. 형상은 회복했으나 모델은 미해결로 끝냈다. 이 차이를 감안해 마지막 후보가 개발 기준을 충족하면서 Agent 자체도 후보 단계로 종료한 과제는 A 2/5, B 2/5, C 0/5, D 2/5다. 기존 세 요청만 보면 각각 1/3, 0/3, 0/3, 0/3이다.

| 관찰 | 확인한 영향 | 단정하지 않는 부분 |
|---|---|---|
| A에서 반복된 잘못된 호출과 B의 설계 예외 감소 | 실제 네임스페이스와 반환 타입을 찾을 수 있다. C3와 D3에서 실제 오호출을 실행 전에 잡았다. | B의 최종 충족 수가 A와 같다. 구문·타입 검사로 공간 문제 해결이 보장되지 않는다. |
| C의 통과 후보 4개를 모두 재시도 | 경로 끝점이나 모델 임의 가정을 잘못 선택하고 수치를 거꾸로 읽었다. | 신뢰된 측정과 측정할 질문의 타당성은 별개다. 측정 도구를 제거할 근거가 되지 않는다. |
| D에서 충족 후보 5개 중 자체 반려 2개, 시스템 재시도 1개 | 모델이 제대로 판정한 D5도 모순 목록 처리 때문에 다시 실행했다. | 모델 교체만으로 올바른 종료를 보장할 수 없다. |
| C와 D가 각각 한 번이라도 충족한 요청은 동일한 2·4·5번 | 후보 유지와 종료가 최종 충족 수에 큰 영향을 미쳤다. 두 모델 모두 1·3번을 해결하지 못했다. | 27B가 전반적으로 더 많은 문제를 해결할 수 있다는 결론은 이 표본으로 낼 수 없다. |

D의 모델 시간은 C의 약 6.9배, 다섯 요청의 경과 시간은 약 4.3배였다. 토큰당 속도 및 생성량이 모두 달랐다. 이 차이는 같은 시간 한도의 사용자 경험에도 영향을 준다. 각 요청은 단 한 번 시작했고, 두 모델은 양자화 표기는 같아도 계열, 모델 구조, 토크나이저, 실행 템플릿과 추론 제어 지원이 다르다. C에서 D로 모델 패키지를 바꾼 효과를 관찰했다. 크기나 특정 추론 기능의 독립적인 효과는 확인하지 못했다. 이 결과로 운영 모델을 교체하지 않았다. 종료 후 [기존 30B 적재 상태](../../../runtime/generalization/experiment12/residency.json)를 복원했다.

## 기존 LLM 경로와 운영 보호

실험 11의 [실제 실패 원본](../../../runtime/generalization/experiment11/legacy-note.md)에서 제한된 기존 LLM은 요청을 8×6m 기본 배치로 바꿨다. 기존 9개 ID를 교체하는 제안인데도 명령 폭·깊이 확인을 통과해 화면에 완료로 표시됐다. 실제 저장은 없었다. 범용 실험 경로는 설계 명령 목록이나 기본 배치로 되돌리는 기능을 사용하지 않는다.

- [별도 사본에서 구현한 변경안](../../../experiments/legacy12/legacy-guard.patch)과 [검증 기록](../../../experiments/legacy12/README.md)을 보관했다. 일반 입력이 전체 배치로 분류되면 설계 전에 멈춘다. 별도로 전체 배치를 요청한 경우에만 교체 제안을 허용한다. 기존 화면의 완료 표기를 ‘제한 LLM · 명령 제안 · 요구사항 미검증’으로 구분했다. 이전에 교체 동의 없이 만든 제안은 원 기록을 유지하고 적용 동작을 숨긴다. 실제 저장은 다시 확인하며 서버가 Revision과 명시적 교체 동의를 검사한다.
- 사본의 초기 시험은 임시 폴더와 격리 준비 증거가 없어 실패 2건·오류 15건이 있었다. 사본 전용 준비를 마친 뒤 [백엔드 142건](../../../runtime/generalization/experiment12/dev-legacy/unittest2.log) 및 [빌드](../../../runtime/generalization/experiment12/dev-legacy/build.log)가 통과했다. [Chrome 검증](../../../runtime/generalization/experiment12/dev-legacy/browser.json)은 고정 분류 응답으로 기존 오분류를 재현했다. 별도 시험 DB에서 일반 요청 차단, 9×7m 배치 요청의 확인·취소, 미리보기, 교체 취소 시 Revision 1 유지, 명시적 승인 뒤 Revision 2 재열기를 확인했다. 일반화와 모델 평가 분모에서 제외했다.
- **8083에는 적용하지 않았다.** 따라서 고정된 기존 LLM의 오수락 가능성이 남아 있다. 검토용 변경안은 같은 저장 API를 쓰는 직접 편집과 DEMO의 기존 배치 교체에도 적용된다. 명시적으로 전체 교체를 선택하는 절차와 호환성은 운영 적용 전에 함께 검토해야 한다. 가구와 창문 사이의 오분류나 복합 요청 누락도 이 변경안 하나로 해결되지 않는다.

## 검증과 보관

- 실제 Ollama 호출 134회, 설계 코드 응답 42회 중 중복 4회, 정적 반려 2회로 설계 프로그램 36개가 Hyper-V에서 실행됐다. Python 정상 종료 29회 중 별도 IFC 검증에서 2회 탈락했다. [세 군의 실행](../../../runtime/generalization/experiment12/ABC12.log)과 [비교 모델 실행](../../../runtime/generalization/experiment12/D12.log)에서 조사·검사·측정을 포함한 VM 작업은 200개다. 기록된 자원 제한 위반은 0개다. 이번 실험에서 Phase 1의 모든 격리 공격 대조를 반복하지는 않았다. 실행 환경은 기존 IfcOpenShell 0.8.4, NumPy 2.2.6, Shapely 2.1.2다.
- [사후 재측정 1](../../../runtime/generalization/experiment12/measure-abc.log)과 [사후 재측정 2](../../../runtime/generalization/experiment12/measure-d.log)에서 원본 1개와 유효 후보 27개를 독립 VM 작업으로 다시 열고 해시, IFC 및 장면을 대조했다. 채점기의 허용 범위 밖 보존은 27/27이다. 시험 결과의 8083 게시, 승인과 운영 Revision 저장은 각각 0건이다. 실험 경로에 저장 기능이 없으므로 이 수치로 운영 승인 체계의 오수락률을 추정할 수 없다.
- [기준 도면과 후보를 전환하는 로컬 Three.js 화면](../../../runtime/generalization/experiment12/views/index.html)에서 '군-과제-제출'을 고른다. 원문, 모델 결정, 시스템 개입과 독립 판정을 표시한다. 예를 들어 [C-2-1](../../../runtime/generalization/experiment12/views/C-2-1/preview.png)은 모델 오반려, [D-5-1](../../../runtime/generalization/experiment12/views/D-5-1/preview.png)은 시스템 오반려, [B-1-1](../../../runtime/generalization/experiment12/views/B-1-1/preview.png)은 충돌한 ㄱ자다. [브라우저 실행](../../../runtime/generalization/experiment12/preview.log)에서 28장면의 전환과 표기, 기준 도면 왕복, 화면 캡처를 확인했다. [메시 변경표](../../../runtime/generalization/experiment12/views/mesh-comparison.json)는 원래 삼각망의 순서 변경도 감지한다. 실제 개구는 벽 단독 입면과 실측 수치를 함께 본다.
- 각 군의 `run.json`에서 과제 순번을 job_id에 대조한다. `jobs/<job_id>/call-N.json`은 실제 모델 입력, `result.json`은 공개 응답과 비용·시도 이력, `code-N.py`와 `executed-N.py`는 추출본과 게스트 제출본이다. 중복 응답은 모델 기록에서 확인한다. `views/<군-과제-시도>/`에 candidate.ifc, scene.json, measured.json과 preview.png가 있다. [사후 대조 코드](../../../runtime/generalization/experiment12/reconcile.py)는 저장된 JSON을 읽어 중간 충족, 재시도, 판단 불일치와 초기 요청의 차이를 확인한다. 새 실행이나 재채점을 하지 않는다.
- [실험 검사 19건](../../../runtime/generalization/experiment12/lab-tests.log), [기존 백엔드 140건](../../../runtime/generalization/experiment12/tests.log), [기존 프런트엔드 빌드](../../../runtime/generalization/experiment12/build.log)가 통과했다. general-3의 [고정 명세](release.json)에 있는 소스 144개와 빌드 5개가 일치한다. 실행 뒤 `study.py check`와 고정 명세 검사를 다시 통과했다. 기존 실험 11 증거 ZIP의 SHA-256은 `f73b18d9b0e7cb46509932a54295ab2d1a8951c1e4eaf8275987c985f3747cdf`로 유지됐다.
- 시작 때 [소스와 입력 기준점](../../../runtime/generalization/experiment12/baseline)을 만들고 DB 6개를 SQLite 백업 API로 보존했다. 읽기 전용 무결성 검사와 [이전](../../../runtime/generalization/experiment12/before.json)·[이후](../../../runtime/generalization/experiment12/after.json) 행 내용 해시 비교에서 테이블 38개 중 37개가 동일했다. [유일한 차이](../../../runtime/generalization/experiment12/session-diff.json)는 studio-general의 기존 브라우저 세션 한 행에서 last_seen이 갱신된 것이다. 세션 ID, 프로젝트, 작업, 이력, IFC와 승인 자료는 그대로다. 해당 시각을 되돌리기 위한 DB 쓰기는 하지 않았다.
- [로컬 증거 보관본](../../../runtime/generalization/experiment12-evidence.zip)에는 코드, 시험 명세, 요청 및 공개 응답, 재측정 결과, 비교 화면과 로그를 담았다. 운영 DB 사본은 기준점에 별도 보관하며 ZIP에서 제외했다. [무결성 파일](../../../runtime/generalization/experiment12-evidence.zip.sha256)을 함께 둔다. 증거와 운영 데이터, 모델은 Git에 올리지 않았다.

## 다음 개발 방향과 종료 판단

1. 단일 코딩 역할, 실제 호출 명세와 조회, 원본에서 재시작하는 방식, 격리 검사 및 실측은 유지한다. 실측을 받은 뒤 형상 오류를 제대로 설명하고도 좌표 계산에 반영하지 못한 D1을 고려해 로컬 기준점, 월드 변환 후 좌표, 의도와 실측의 차이를 한 화면에서 대조할 수 있게 하는 것이 유용하다. 단위와 좌표계에 이어 IFC 스키마의 실제 열거형도 선택 조회하는 방향을 권한다.
2. 다음 변경의 우선순위는 **사용자 요구, 모델 가설, 개발 채점 기준의 분리**다. D5에서는 가설 하나가 종료를 막았다. 경로 양 끝점이 물체 안에 있으면 그 경로가 부적절하다고 돌려주고, 건물 전체의 통행 가능성은 미검증으로 유지해야 한다. 임의 거리 조건과 표면 분할 오차도 사용자 지시나 객관적 충돌과 구분한다. IFC 필수 검사와 무결성 차단은 유지한다.
3. 수정 전후에 이미 충족한 제약과 새로 깨진 제약을 비교하고, 중복 프로그램을 내면 남은 미검증 항목과 함께 종료하는 방식을 별도 배치에서 평가할 가치가 있다. 이번 점수는 소급 변경하지 않았다. 범용적인 실측 반환과 후보 선택의 효과는 다음에 각각 분리해 볼 수 있다. 이번 배치 뒤에 새 실험이나 운영 전환을 진행하지 않았다.
4. 기존 세 건은 공개된 실패 재현이다. 새 두 과제도 개발자가 정한 단일 도면 시험이다. 실제 사용자의 숨은 요구, 임의 IFC, 다층 동선, 구조 안전, 법규와 시공 가능성을 판단하지 않았다. **비교 실험을 여기서 종료한다.** ㄱ자형 빈 공간 배치와 실제 아치 관통은 네 군 모두 미해결이다. 사용자와 별도 ChatGPT의 독립 평가 전에는 실무 일반화 성능이나 작업실 완성을 주장하지 않는다.
