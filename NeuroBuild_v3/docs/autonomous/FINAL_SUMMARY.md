# NeuroBuild_v3 · 로컬 BIM 작업실 최종 보고

> 2026-12-12 08:07 KST 재검토. 아래 평가는 기존 합성 시험 기준의 이력이다. [실제 사용자 요청 4건](reports/web_incident.md)의 실패로 웹서비스 전체 완료 판정을 철회했다. [현재 진행 상태](STATUS.md)를 참조한다.

2026-12-12 KST · 구현 기준 `3237383` · [최종 통합 검증](reports/final_integration.md) · [운영 안내](OPERATIONS.md) · [현재 상태](STATUS.md)

**마스터에서 정한 개인 PC용 로컬 MVP의 여섯 가지 완료 기준을 충족했다.** 권장 구성은 qwen3-coder:30b 한 모델을 기획·검토와 설계·코딩 두 역할에 순차 배정한 것이다. 이 구성은 기준 15건을 모두 통과했고 별도로 동결한 신규 20건 중 18건을 해결했다. 두 개의 서로 다른 모델도 실제로 함께 작동했지만 신규 15건을 통과해 그 구성의 품질은 목표 미달이다. 일반 사용자의 모든 건축 요구를 자동 판정할 수 있는 범위는 제한적이다.

## 지금 확인하기

[작업실 열기](http://127.0.0.1:8081/) · [실제 지붕 후보](../../runtime/autonomous/web-ZPHB1G/preview.png) · [실제 바닥 후보](../../runtime/autonomous/web-sIm86y/preview.png) · [설계 코드와 검토](../../runtime/autonomous/web-sIm86y/collaboration.png)

07:09 KST에 [재시작 및 상태](../../runtime/autonomous/health-20261211-220911.json)를 확인했다. PID 23544가 루프백에서 요청을 받았다. 기존 프로젝트용 Ollama와 VM을 사용한다. Windows 자동 시작에 등록하지 않았다. 작업 세션 종료 후 주소가 열리지 않으면 아래 명령으로 다시 시작한다.

```powershell
Set-Location D:\NeuroBuild_v3
.\scripts\agent\studio.cmd
```

종료는 두 번째 PowerShell에서 같은 폴더로 들어가 `.\scripts\agent\studio.cmd --stop`을 실행한다. 실행 전 상태만 볼 때는 `--check`를 사용한다. 격리 검사 증거는 24시간 유효하다. 만료된 경우 작업을 종료한 후 `.\scripts\agent\studio.cmd --isolation`을 실행한다. VM, Ollama 및 프런트엔드 준비와 백업은 [운영 절차](OPERATIONS.md)에 있다.

1. 별도 테스트 프로젝트에서 **설계 작업실 → IFC 불러오기**로 [합성 지붕 파일](../../runtime/autonomous/69eb7681-dc95-400f-a184-f3dabed2b82c/B.ifc)을 가져온다. 가져오기는 검사를 거쳐 바로 Revision을 추가한다.
2. 3D에서 지붕을 선택한 후 ‘선택한 지붕을 X축 방향으로 2m 이동해줘.’를 입력한다. AI 협업 관제실에서 계획, 도구, 실제 제출 코드와 독립 검사를 확인한다.
3. 미리보기에서 X 이동량 2m와 변경 대상, 검사 결과를 확인한다. **후보 승인 및 저장**은 검증된 바이트 그대로 새 이력에 반영한다. 거절하면 기준 이력이 유지된다.
4. 다른 테스트 프로젝트에 같은 원본을 가져와 ‘가로 5m, 세로 4m, 두께 20cm의 바닥을 생성해줘.’를 입력할 수도 있다. 웹 시험에서는 기존 지붕 영역을 피한 체적 4㎥의 바닥이 생성됐다. 실행마다 배치와 성공 여부는 달라질 수 있다.

## 구현과 추적

사용자가 프로젝트와 Revision, 객체를 지정하면 [작업 큐](../../backend/workflows.py)가 요청과 권한을 확인한다. [에이전트](../../backend/autonomous_agent.py)의 Job은 모델의 공개 계획과 원 요청을 SQLite에서 전달하고, 기준 IFC의 층·단위·객체와 [실제 게스트 API](../../backend/bim_knowledge.py)를 조회한다. 설계 모델이 작성한 새 Python과 [공통 연산](../../backend/agent_probes/bimkit.py)을 결합해 [기존 Hyper-V Runner](../../backend/sandbox_runner.py)로 보낸다. 호스트에서 실행하지 않는다.

별도 계정이 구조와 형상을 검증한다. [요구사항 검사](../../backend/semantic_checks.py)와 [자유 배치 검사](../../backend/placement_guard.py)에서 후보와 원본을 대조한다. 기획 모델의 수락은 독립 실패를 무효화하지 못한다. 최대 제출 3회이며 매번 같은 원본에서 시작한다. 모델 호출 최대 12회, 420초, 조회 32회, 생성 18,000토큰과 입출력 합계 80,000토큰을 적용한다. [후보 게시·승인](../../backend/autonomous_web.py)은 동일 소유 브라우저, Head·후보·검증·화면 해시, 만료 및 이전 처리 여부를 대조해 원자적으로 저장한다. 복원도 새 Revision을 만든다.

실행 DB는 `runtime/autonomous/studio/neurobuild.sqlite3`다. 기존 jobs·agent_events와 ifc_jobs·ifc_candidates·ifc_revisions·local_job_owners를 연결한다. 실패한 작업은 `runtime/autonomous/web-jobs/<작업 ID>/result.json`에서 호출과 첫 실패를 확인하고, 코드·검증 작업 번호로 `runtime/sandbox/runs/<실행 UUID>`를 조회한다. [유지보수와 검색](OPERATIONS.md) 및 [434건의 배치 기록](../../runtime/autonomous/comparison-66cd261c851b413b8412bb01cfdd4582.md)을 참조한다. 과거 스크립트는 자동 승격하거나 호스트에서 재실행하지 않는다.

## 모델과 측정

Windows RTX 4090, Ollama 0.40.21, Q4_K_M, 컨텍스트 16,384, temperature 0.2, top_p 0.9. 두 역할을 순차 호출했다. 30B는 thinking 기능이 없는 코딩 모델, 4B에는 think=false를 요청했다. [설치 메타데이터](../../runtime/autonomous/installed.json) · [모델 비교](reports/phase2b.md)

| 로컬 태그 | 역할 | digest |
| --- | --- | --- |
| qwen3-coder:30b | 설계, 권장 구성에서 기획·검토도 담당 | `06c1097efce0431c2045fe7b2e5108366e43bee1b4603a7aded8f21689e90bca` |
| qwen3:4b | 초기 비교, 혼합 구성의 기획·검토 | `359d7dd4bcdab3d86b87d73ac27966f4dbb9f5efdfcc75d34a8764a09474fae7` |

기존 모델을 보존하고 [공식 30B](https://ollama.com/library/qwen3-coder:30b)만 추가했다. 18,556,700,761바이트이며 설치 후 남은 D 공간은 약 3.45TB다. 추가 모델은 목표 충족에 필요하지 않았다. 혼합은 [Python 실행기](../../scripts/agent/workbench.py)의 기본 설정으로 별도 확인할 수 있다.

## 기준과 신규 과제

기준은 동일한 A~E, 시드 101·202·303, 기존 IFC·검사기·오차다. 원래 Phase 2와 개선 버전은 조회·토큰 예산도 다르다. 아래 수치만으로 모델 자체의 인과 효과를 단정하지 않는다.

| 단계 | 결과와 증거 |
| --- | --- |
| [0](../code_generating_bim_phase0.md) | 고정 명령 구조와 원본 보존 분석을 유지했다. |
| [1](../code_generating_bim_phase1.md) | 실 VM 검증을 재사용하고 [격리 회귀](../../runtime/sandbox/phase1-smoke-20261211-220609-6205390e.json)를 통과했다. |
| [2](../code_generating_bim_phase2.md) | 과거 37회 보존. 최종 기준 4B 1/15. |
| [2B](reports/phase2b.md) | 조회 개선 4B 2/15, 30B 최초 8/15. 당시 품질 partial. |
| [2C](reports/phase2c.md) | API·연산 보강 뒤 30B 최초 12/15. 별도 변형 3/3. |
| [3](reports/phase3.md) | 자연 실패와 과거 실패를 실제로 수정했다. 최종 비교의 단독 A~E는 최초 12/15 → 13/15. |
| [4](reports/phase4.md) | 서로 다른 모델과 동일 모델 역할을 모두 시험했다. [같은 30B 두 역할](../../runtime/autonomous/metrics/46ce9798-2498-4216-93bb-bb8bb0f7516a.md)은 최초 12/15 → 15/15. 외벽 창문 3건은 모두 수정이 필요했다. |
| [5](reports/phase5.md) | 두 설정에서 실제 모델 지붕 이동·바닥 생성, 승인과 새로고침, 재가져오기 성공. 직접 편집·기존 모드 회귀 통과. |
| [6](reports/phase6.md) | 4차 동결 표본 20개 중 권장 구성 18개, 목표 16개. [부정 시험](reports/negative_checks.md)에서 최종 잘못된 성공·저장 0건. |
| [7](reports/phase7.md) | 개발 사례 187건 재검색, 취소·복원·오류 복구·실행기 재기동 통과. |

| 신규 4차 구성 | 최초 → 최종 | 실패 회복 | 요청당 초 | 설계 토큰/초 | 최대 모델 VRAM |
| --- | ---: | ---: | ---: | ---: | ---: |
| 30B 단독 | 14 → 16/20 | 2/6 | 9.31 | 200.66 | 18.71 GiB |
| 30B 두 역할 | 15 → 18/20 | 3/5 | 10.55 | 199.28 | 18.71 GiB |
| 30B 설계·4B 검토 | 15 → 15/20 | 2/5 | 21.23 | 193.87 | 18.71 GiB |

1·2·3차 단독 최종은 14·15·13건, 혼합은 15·12·10건으로 모두 16건에 미달했다. 실패를 분석한 세트는 개발용으로 전환하고 새 표본을 동결했다. 4차는 시험 전에 등록한 세 가지 구성을 각각 20건씩 실행했다. 문제 난이도가 같다고 가정하거나 구성별 성공 사례를 합치지 않았다. [4차 등록과 대조 시험](reports/blind_v4.md) · [비교 및 SHA-256 검증](../../runtime/autonomous/model-comparison-93098ae13d424c498b919143991849b8.json)

권장 구성은 저장조 간격과 삼각 판재를 수정하고, 부재와 그룹 생성 및 기존 팬 회전에 성공했다. 급기구의 상대 회전과 원기둥·판 결합은 실패했다. 혼합 구성의 검토자는 독립 통과 2건을 잘못 반려했다. 독립 실패를 수락한 2건은 차단됐다. 측정 뒤 보강한 웹 전용 배치 조건과 이동 확인은 별도 시험했다. 해당 경로의 점수를 기존 동결 비교에 합산하지 않았다.

## 보호 범위와 후속 출시 조건

- Hyper-V 소켓과 비특권 작업 계정, Ubuntu 24.04.5, Python 3.12.3, IfcOpenShell 0.8.4, NumPy 2.2.6, Shapely 2.1.2를 유지했다. 기본 실행 한도는 30초, 1,024MiB, CPU 1코어, 작업 공간 64MiB, IFC 16MiB, 코드 64KiB다. NIC·SSH 회수 기록, 브로커와 실제 파일·소켓·자원 검사를 대조했다. 관리자 권한으로 Hyper-V 구성을 새로 열람하거나 VM 전체를 복구하지 않았다.
- [80개 테스트](../../runtime/autonomous/full-20261212-070559.log)와 [프런트 빌드](../../runtime/autonomous/build-last-20261212-065919.log), [브라우저와 해시 검증](reports/final_integration.md)을 통과했다. 운영 DB는 변경하지 않았다. [백업 대조](../../runtime/autonomous/preservation-0f539b5042a64932bceb48dc1663ff90.json)에서 `D:\NeuroBuild_backups\phase2_baseline`의 873개 파일, 이전 실행 증거 785개와 운영 DB 및 IFC를 확인했다. 로컬 Git 최초 기준은 f403ae5이며 원격 업로드는 없었다.
- 웹의 자유 입력에서 승인 가능한 범위는 요청 전체를 독립 검사할 수 있는 일부 치수 기반 직육면체·원기둥과 선택 객체의 단일 축 이동이다. 다른 작업은 코드를 생성할 수 있어도 검사 근거가 부족하면 승인을 막는다. 직접 편집은 독립 가구의 평면 이동 등을 지원한다. 합성 평가와 웹 자동 판정의 지원 범위가 다르다.
- 다음 출시 전에는 복합 회전·곡면과 IFC 버전별 검증, 정밀 간섭·부지 검토, 실제 사용자 인증, 운영 데이터 이관과 복구 훈련이 필요하다. 현재 결과는 건축 법규, 구조 안전 또는 실제 시공 가능성을 보증하지 않는다.
