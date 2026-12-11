# Phase 2B · 기술 pass, 품질 partial

4B 조회 한도 중단 6/15 → 0/15. 같은 15건의 실제 요구사항 통과는 기존 4B 1건, 개선 4B 2건, 코딩 30B 8건이다. 30B를 채택했다. [전체 감사](../../../runtime/autonomous/metrics/index.md) · [후속 연산 실험](phase2c.md)

기존 4B 모델은 마지막 15회 중 6회가 조회 단계에서 끝났다. 9회가 VM에 도착했고 1회만 요구사항을 통과했다. [37회 실행 분류](../../../runtime/autonomous/phase2-audit.json)

가설은 조회 응답을 짧고 타입이 있는 선택지로 제한하면 실제 코드 제출률이 개선된다는 것이다. 합성 원본·판정기·시드를 유지해 기존 4B와 코딩 모델의 최초 제출을 비교한다.

[공식 qwen3-coder:30b](https://ollama.com/library/qwen3-coder:30b)의 30.5B Q4_K_M, Apache 2.0, Ollama 로컬 실행 지원을 확인했다. [레지스트리 응답](../../../runtime/autonomous/qwen3-coder-30b-manifest.json)의 SHA-256은 `06c1097efce0431c2045fe7b2e5108366e43bee1b4603a7aded8f21689e90bca`, 계층과 설정 원문 합계는 18,556,700,761바이트다. 2.5 Coder 14B의 [매니페스트](../../../runtime/autonomous/qwen2.5-coder-14b-manifest.json)도 조회했다. 우선 3.3B 활성 파라미터의 MoE 모델로 추론시간과 도구 연동을 시험한다. 전송 시작 시 D 드라이브 여유 3,465,896,017,920바이트.

동일 원본·시드 101, 202, 303, 각 A~E 1회, 16,384 컨텍스트, 조회 출력 128토큰과 불완전 응답 재조회 256토큰, 제출 4,096토큰, 보정 0회다. 원본 복사본과 모델별 요청, 프로그램, 측정 기록, 독립 검증 결과를 [4B 배치](../../../runtime/autonomous/ba89b726-94c7-4990-b032-d20996f9438a/batch.json)에 연결한다. 각 폴더의 events.sqlite3는 도구와 실행 기록을 작업별 순번으로 저장한다.

## 4B 개선 배치 종료 · 05:11 KST

15개 모두 조회 요청을 마쳤다. 기존 조회 한도 중단은 6/15에서 0/15로 감소했고 최종 요구사항 통과는 1/15에서 2/15가 됐다. B101, B303에서 기존 지붕의 동일성·기하와 세계 X축 2m 이동을 확인했다. 나머지 13회는 4,096토큰 이내에 완성된 제출을 받지 못했다. 초기 구현의 상태명 format_error와 Ollama의 실제 done_reason=length를 구분한다. 과거 16,384와 제출 상한도 달라 직접적인 인과 추정에는 한계가 있다. [원문 및 결과](../../../runtime/autonomous/ba89b726-94c7-4990-b032-d20996f9438a/batch.json)

짧은 구조화 제출의 영향을 먼저 살피기 위해 [시드 101 선별 실험](../../../runtime/autonomous/9e2edf7e-2d73-4029-aec9-fc955c47ef95/batch.json)을 시작했다. 제한값과 모델은 같다. 코드 공개 형식만 JSON의 code 필드로 제한한다.

## 코딩 모델 시험 · 05:30 KST

[전체 전송 상태](../../../runtime/autonomous/pull-30b.jsonl) 마지막에 SHA-256 대조 및 success. [설치 기록](../../../runtime/autonomous/installed.json)의 설치 digest가 매니페스트와 일치한다. 모델 추가 1종 18,556,700,761바이트, 설치 후 D 여유 3,447,065,260,032바이트. 두 모델은 Q4_K_M, Ollama 0.40.21이다. 4B는 thinking 기능을 광고하며 think=false와 /no_think를 지정했다. 30B에는 thinking 기능이 없고 기본값 false라 이 옵션을 생략했다. 두 모델 모두 도구 선택은 제공된 JSON 스키마를 사용한다.

[30B 첫 제출 15건](../../../runtime/autonomous/9fdfd1fa-28a0-41cf-972a-dcfc1b028221/batch.json)은 `.venv\Scripts\python.exe -B scripts/agent/autonomous.py --model qwen3-coder:30b --label 2B-30b`로 시작했다. 기존 모델을 반환한 뒤 처음 호출했을 때 Ollama 적재 시간 23.176초, 전체 호출 31.187초였다. A101은 코드 429토큰, 생성 217.6토큰/초로 첫 시도에 통과했다. Ollama GPU 상주 보고 20,091,177,532바이트 및 16,384 컨텍스트를 확인했다. 이 값은 실제 GPU 전체 사용량이나 모델 파일 크기와 다르다.

## 2B 판정 · 기술 pass, 첫 제출 품질 partial

| 모델·조건 | 코드 제출 | VM 실행 | 후보 반환 | 구조 통과 | 요구 통과 | 전체 시간 | 생성 속도 | GPU 상주 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| [4B 개선](../../../runtime/autonomous/metrics/ba89b726-94c7-4990-b032-d20996f9438a.md) | 2 | 2 | 2 | 2 | 2/15 | 347.232초 | 213.94 t/s | 4.75 GiB |
| [30B 개선](../../../runtime/autonomous/metrics/9fdfd1fa-28a0-41cf-972a-dcfc1b028221.md) | 15 | 15 | 12 | 12 | 8/15 | 142.267초 | 196.57 t/s | 18.71 GiB |

같은 15건에서 A·B 각각 3/3, E 2/3, C·D 0/3. D는 가구 분류 오류, C101은 개구부 형상·위치 실패, C202는 문법, C303은 존재하지 않는 함수, E202는 메시 목록 차원 오류다. 한 번도 모델 응답을 개발자가 고쳐 실행하지 않았다. 4B와 30B의 입력/출력 합계는 각각 28,018/59,985 및 28,704/7,984 토큰이었다. 호출 후 시스템 RAM 최대 관측값은 각각 31,579,250,688 및 24,194,080,768바이트다. 측정한 호출에서 Ollama 상주 크기가 VRAM 보고 크기를 넘은 건은 0회다. CPU 오프로딩이 전혀 없다는 하드웨어 추적은 하지 않았다.

기준 1/15에서 8/15로 개선해 코딩 모델로 30B를 채택했다. 목표 제출 14/15를 넘었지만 요구사항 10/15와 5종 전부에는 못 미쳤다. 합성 기하 API와 형식·단위·배치 실측 오류를 활용하는 [2C](phase2c.md)와 [수정 시험](phase3.md)에서 같은 입력을 추적한다. 추가 다운로드는 아직 필요하지 않다.

재현 시 4B와 30B, 후속 공통 연산 배치에서 seeds, options, knowledge와 fixtures 값 전체의 일치를 대조했다. A·B·D 원본 SHA-256은 `f0dc1b93ccd95c3ed019b56987d2c7c9e34cf94fd12fbed54c7044ae5c6dd96c`, C·E는 `bc4d17bbd56262a309b168cbfaf6780ca10681ae0275b04a4bd0fe50f4270eca`다. Phase 2 최초 기록은 [기존 보고서](../../code_generating_bim_phase2.md)에 보존했다.
