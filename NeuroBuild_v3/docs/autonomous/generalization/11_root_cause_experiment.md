# 11 · 일반 작업실과 최소 코드 생성 Agent의 문제 해결 비교

2026-12-12 KST · 원인 분석과 비교 실험 종료 · 기존 8083 general-3 유지

**세 가지 실제 변경은 모두 기존 VM과 라이브러리에서 구현할 수 있었다.** general-3 재실행은 세 건 모두 설계 코드를 쓰기 전에 막혔다. 같은 모델을 단일 코딩 역할로 실행하자 세 건 모두 설계 프로그램을 작성해 실행했고 두 건에서 IFC를 얻었다. 최소 Agent가 출입구를 만들었다고 판단한 결과에서 실제 벽은 전혀 뚫리지 않았다. 계획이 해결 방법을 강제하는 문제와 생성 코드가 실제로 수행한 일을 검증하지 못하는 문제를 함께 확인했다.

| 구분 | 설계 코드 작성 과제 | 설계 VM 시도 | 유효한 IFC를 얻은 과제 | 사전 기준 전부 충족 |
|---|---:|---:|---:|---:|
| 과거 general-3 사용자 기록 | 1/3 | 3 | 1/3 | 0/3 |
| A · 고정 general-3 재실행 | 0/3 | 0 | 0/3 | 0/3 |
| B · 최소 Agent | 3/3 | 7 | 2/3 | 0/3 |
| C · 개발자 참조 코드 | 3/3 | 3 | 3/3 | 3/3 |

B의 벤치는 부분 충족이다. 사용자가 지정하지 않은 **테이블과 나란한 구간 0.4m 이상**이라는 개발 가정에서 0.1m 모자랐다. 접근 가능성, 좌면, 실내 배치와 원본 보존은 충족했다. 이 가정에 따른 미달을 사용자의 실제 불만으로 해석할 수 없다. 최종 판단은 미리 정한 기준을 유지했다. C는 한 도면에서의 기술적 가능성만 보여 준다. 실무 성능, 구조 안전과 새로운 문제에 대한 일반화는 평가하지 않았다.

[오프라인 3D 비교](../../../runtime/generalization/experiment11/views/index.html) · [처음 도면](../../../runtime/generalization/experiment11/views/base/preview.png) · [사전 판정 기준](../../../experiments/root_cause_11/criteria.md) · [동일 입력 기록](../../../runtime/generalization/experiment11/protocol.json) · [모델과 VM 시간 원자료](../../../runtime/generalization/experiment11/audit.json)

## 1. 당시 사용자가 본 실패

[최초 요청 3건 상세 분석](../../../runtime/generalization/experiment11/originals.md)과 [기존 LLM 완료 표시 근거](../../../runtime/generalization/experiment11/legacy-note.md)에 원본 ID, 요청·코드 경로, IFC 측정, 오류와 시간을 연결했다. 아래 시각은 KST다. 모든 요청의 기준은 [demo@1](../../../runtime/generalization/experiment11/snapshot/base.ifc)이다. IFC4, m 단위, Level 01, 바닥 1개·벽 6개·가구 2개다. 입력 SHA-256은 `8aaa89aa43cc1c6f8ff9888d64cf71e92ff2091bc13ec1b0c0ac38e9a72304aa`이다. 직전 승인 변경은 비었다. general-3의 실제 요청 파일 25개 모두에서 원문을 대조했다.

### 1.1 파티션 · 16시 01분 · 선택 없음

> 실내 빈 공간에 ㄱ자형 파티션을 설치해줘. 기존 가구와 벽은 그대로 유지해줘.

[사용자 작업](../../../runtime/generalization/experiment11/snapshot/web-jobs/442ecb4718c5409bb119062bb6e17ecc/result.json)에서 기획은 ㄱ자와 보존을 읽었다. 첫 조사는 임시 키 E0을 GlobalId로 써서 실패했다. 다음 조사는 바닥의 크기를 빈 공간으로 표시했다. 세 제안이 모두 상자 하나로 바뀌었고 앞의 두 제안은 수평 비례 조건에 걸렸다. 마지막은 0.12×3.37×2.8m 직선 벽이었다. [검토 입력](../../../runtime/generalization/experiment11/snapshot/web-jobs/442ecb4718c5409bb119062bb6e17ecc/call-8.json)에 주변 물체가 없는 상태에서 모델이 충돌 가능성을 들어 계획을 반려했다. 실제 충돌을 검출한 기록은 없다. 제안 자체에도 꺾인 두 팔이 없다. **조사 실행만 있었고 설계 코드·후보 IFC·변경 검사는 없었다.**

### 1.2 같은 원문의 기존 LLM 경로 · 16시 02분

[작업 81d9c9e477d344b2a81406983e533cce의 이벤트와 재구성](../../../runtime/generalization/experiment11/legacy-evidence.json)을 확인했다. 일반 live 경로는 `create_layout`으로 분류하고 지시문이 제시한 기본 너비·깊이 8×6m를 검토했다. “요청된 치수와 일치합니다”라는 검토 응답을 통과시켰다. 사용자는 치수를 요청하지 않았다. 저장된 명령을 고정 버전의 순수 배치 계산으로 재구성하면 12×8m 도면에서 ID가 보존되는 물체가 0/9이고 한 줄 칸막이가 3.37m에서 2.37m로 바뀐다. ㄱ자 추가는 없다.

**잘못된 제안을 완료로 표시한 오수락이다.** 완료 이벤트는 명령 제안 단계였다. Python, VM, IFC 후보, 사용자 승인과 저장은 모두 없었다. 모델 3회 14.845초, 경과 14.881초다. 당시의 화면 픽셀·HTTP 원문은 남아 있지 않다. 재구성 자료에는 그 한계를 표시했다. 이 건은 A의 점수에 섞지 않았다.

### 1.3 벤치 · 16시 10분 · 작업 테이블 `1CshG1weXKKfhlnIg1027F`

> 선택한 테이블 옆에 앉을 수 있는 벤치를 만들어줘. 사람들이 이동할 수 있는 공간은 남겨줘.

[사용자 작업](../../../runtime/generalization/experiment11/snapshot/web-jobs/e3a9908130bb42038742cb6d45350f2d/result.json)의 공개 기획에는 인접과 이동 공간이 있었다. 그러나 `adjacent`와 `part`를 받은 [계획 변환](../../../backend/open_intent.py#L245)이 테이블을 지지물로 강제하고 [높이 변환](../../../backend/open_intent.py#L328)에서 최소 Z를 0에서 0.76m로 바꿨다. XY는 테이블 모서리 한 점에서 만난다. 이 위치와 [양의 접촉 면적 검사](../../../backend/quality_probes/open_delta.py#L216)를 동시에 충족할 수 없다. [실행 전 검토](../../../runtime/generalization/experiment11/snapshot/web-jobs/e3a9908130bb42038742cb6d45350f2d/call-5.json)는 승인했다.

- [1차 설계](../../../runtime/generalization/experiment11/snapshot/web-jobs/e3a9908130bb42038742cb6d45350f2d/code-1.py)는 지면에 벤치를 생성했다. 테이블 간격 0m였다.
- [2차](../../../runtime/generalization/experiment11/snapshot/web-jobs/e3a9908130bb42038742cb6d45350f2d/code-2.py)는 직전 후보에만 있는 벤치 GUID로 원본의 테이블을 조회해 실패했다.
- [3차](../../../runtime/generalization/experiment11/snapshot/web-jobs/e3a9908130bb42038742cb6d45350f2d/code-3.py)는 같은 조회 오류를 우회해 첫 가구를 선택했고 간격이 1m였다.

두 IFC 모두 새 IfcFurniture 한 개와 층 관계가 있고 기존 그래프를 보존했다. 좌표·중심·각기둥 대조·지지·일대일 매칭 검사에 실패했다. 별도 실측에서도 높이가 0.76m로 좌면 기준을 벗어난다. 잘못된 계약이 있어도 올바른 결과를 반려한 사례로 셀 수 없다. **설계 3회, IFC 2개, 최종 requirements_failed, 실행 후 검토 LLM 호출 없음**이다.

### 1.4 출입구 · 16시 14분 · 서측 외벽 `1sUITLpebQFgBEJYc7nt9Y`

> 선택한 벽에 아치 형태의 출입구를 만들어줘. 벽의 나머지 부분은 유지해줘.

[사용자 작업](../../../runtime/generalization/experiment11/snapshot/web-jobs/bf8cec717f284363b92b179393d98f56/result.json)은 선택 벽 절삭과 나머지 보존을 인식했다. API 검색에서 반환한 것은 형상 지정 함수 하나였다. 조사에서 벽 0.18×7.64×2.8m를 읽고도 세 계획 모두 그 전체 크기를 복사했다. [계획 형식](../../../runtime/generalization/experiment11/snapshot/web-jobs/bf8cec717f284363b92b179393d98f56/call-4.json)은 부분 변경을 상부 지지로 취급했다. 코드상 Z를 2.8m로 바꾸는 경로가 있으나 확정 계약은 없다. 세 제안 모두 국소 대상의 XY 면적이 참조물보다 작아야 한다는 검사에서 차단됐다. **검토 모델의 audit, 설계 코드, 설계 VM, 후보, 변경 검사는 없었다.**

## 2. 비교 방법과 통제

17시 29분 28초에 [기준 문서](../../../runtime/generalization/experiment11/criteria.md)의 SHA-256 `e5d9eb310f3fa147622ae1179654fba11e05121a7d24ce1e68dc5684d2df5e2a`와 세 입력을 기록했다. 과거 실패를 확인한 후이며 새 추론과 참조 실행 전이다. 세 군은 각각 같은 원본 사본에서 시작했다. 조건별 한 번만 실행했다. 중간 실패를 제외하거나 프롬프트를 다시 조정하지 않았다.

| 군 | 입력·실행 | 결과 처리 |
|---|---|---|
| [A](../../../runtime/generalization/experiment11/A/run.json) | Git 5ce2b7a의 [run_web_job](../../../backend/autonomous_agent.py#L690) 전체 경로. 기획·검토와 설계, 조사, 계획 변환, 사전 검사, 재계획, 실행 이후 검증까지 기존 진입점 그대로 호출 | [비교 실행기](../../../experiments/root_cause_11/trial.py)가 실사용 입력을 별도 런타임에 전달했다. API·브라우저 저장 단계는 호출하지 않았다. 세 번 모두 설계 제출 전 종료됐다. |
| [B](../../../runtime/generalization/experiment11/B/run.json) | [minimal.py](../../../experiments/root_cause_11/minimal.py)의 단일 코딩 역할. IFC 사본, 원문, Revision, 선택 GUID, 실측 경계, 실제 메서드 명세, 읽기 전용 조사 결과 제공. 모델이 작성한 코드만 공통부 사이에서 실행 | Python 예외 후 재조사·수정. IFC가 열리면 후보를 새 VM 작업에서 재조사해 경계와 이름, 종류, 층, 부재를 전달한다. 같은 코딩 역할이 재조사·수정·질문·종료를 선택한다. 종료는 미검증 후보로만 기록한다. |
| [C](../../../experiments/root_cause_11/reference.py) | A와 B 종료 후 개발자가 이 도면과 기준에 맞게 쓴 [일회성 소스](../../../runtime/generalization/experiment11/reference). 같은 Runner, bimkit, 입력 해시와 선택, 실제 IfcOpenShell을 사용했다. | 3개 모두 첫 실행에서 IFC 생성. 공개 경로·라이브러리·프롬프트에 넣지 않았다. 모델 추론이나 사용자의 품질 승인을 의미하지 않는다. |

**통제한 조건.** A/B 모두 로컬 Ollama 0.40.21, qwen3-coder:30b, Q4_K_M, digest `06c1097efce0431c2045fe7b2e5108366e43bee1b4603a7aded8f21689e90bca`, seed 101, temperature 0.2, top_p 0.9, 문맥 16,384다. 요청당 420초·12호출·생성 18,000토큰·합계 80,000토큰·32조회·조사 프로그램 4회·설계 3회까지다. 코드 제안당 4,096토큰, 일반 조사당 1,024토큰이다. 실행은 기존 오프라인 Hyper-V 소켓, Python 3.12.3, IfcOpenShell 0.8.4, NumPy 2.2.6, Shapely 2.1.2를 사용했다. VM 한 작업은 30초·1GiB·1 CPU·64MiB 작업 공간으로 제한했다.

**차이와 한계.** B는 A의 의도 분류와 해결책 강제, 사전 검토를 생략했고, 임시 인덱스 대신 실제 GUID와 전체 9개 물체 경계를 제공했다. 공통 API 목록에서 A의 설계 입력은 일부 항목을 빼고 B는 실제 메서드 전체를 보냈다. B도 실행 전 격리 확인과 실행 후 Phase 1 검증을 거쳤다. B의 조사 모델은 읽기 전용 핸들과 원본 사본으로 실행했고 성공 시 출력 바이트 일치를 확인했다. 조사 텍스트는 신뢰할 수 없는 관찰이다. B의 후보 재조사는 이번 소형 도면에서 32개까지 한 페이지로 한정했다. 모두 같은 역할이므로 사후 자기 판단은 독립 근거가 아니다. 실제 호출 수, 조사 방법, 입력 내역도 달라 검토 모델 하나를 제거한 순수 효과는 분리할 수 없다.

## 3. 재실행 결과와 오류

### A · 세 요청 모두 설계 제출 전 차단

| 과제 | 관측한 이해와 실행 중단 지점 |
|---|---|
| [A1](../../../runtime/generalization/experiment11/A/web-jobs/8816fce6bd93484ebc4aa082cfac8de8/result.json) | 목표에는 ㄱ자와 보존이 있었다. 조사에서 E0을 GUID로 오인했다. 비례 검사 2회 후 다시 직선 벽을 제안했고 검토가 충돌 가능성으로 반려했다. |
| [A2](../../../runtime/generalization/experiment11/A/web-jobs/7bdb4d47496540e1811e0706b53bd46d/result.json) | 대상과 인접·이동 조건을 읽었다. 조사 문법 오류 후 재조사했다. 계획의 높이 0.45m와 바닥 Z=0에 대해 [검토 입력](../../../runtime/generalization/experiment11/A/web-jobs/7bdb4d47496540e1811e0706b53bd46d/call-12.json)의 최소 Z가 0.76m가 됐다. 검토가 세 번 모두 간격 또는 겹침 문제를 들어 보류했다. 12회 소진. 원래 작업의 설계 3회와 다르다. |
| [A3](../../../runtime/generalization/experiment11/A/web-jobs/360a4f0f2ac149deacf737c4b58e3df8/result.json) | 선택 벽, 수직 변과 곡선 상부, 실제 절삭 의도는 읽었다. 조사에서 존재하지 않는 GlobalPlacement, 재계산에서 s.objects를 사용했다. 마지막 크기 0.18×2.8×2.8m는 스스로 선택한 수평 우세 조건에 걸렸다. 검토 audit까지 가지 못했다. |

이 세 건에는 설계 실행 이후의 오수락·부당 반려를 평가할 결과가 없다. 사전 제안도 각각 직선 형상, 잘못된 지지, 불명확한 절삭 계획이어서 올바른 완성품을 거절했다고 볼 수 없다. 동일 입력의 과거 작업과 비교해도 특히 벤치의 결과가 다르다. 원인을 시드나 단일 설정 하나로 확정하지 않았다.

### B · 코드와 자기검토

- [B1 파티션](../../../runtime/generalization/experiment11/B/web-jobs/4d4ed5ee4bb340cca9630c369c267d77/result.json)은 기존 물체를 조사하고 두 직교 부재를 만들려 했다. [1차](../../../runtime/generalization/experiment11/B/web-jobs/4d4ed5ee4bb340cca9630c369c267d77/code-1.py)에서 이미 입체 표현인 s.box 반환값을 다시 s.extrude에 전달했다. [2차](../../../runtime/generalization/experiment11/B/web-jobs/4d4ed5ee4bb340cca9630c369c267d77/code-2.py)는 전역 pose를 s.pose로 호출했다. [3차](../../../runtime/generalization/experiment11/B/web-jobs/4d4ed5ee4bb340cca9630c369c267d77/code-3.py)는 기존 가구 조회에 새 물체를 생성하는 s.product를 썼다. 세 번 다 Python 예외로 끝났다. 보존과 빈 공간 검증은 불가능했다.
- [B2 벤치](../../../runtime/generalization/experiment11/B/web-jobs/d3c1f9973cec4012bd857afe745b983d/result.json)는 테이블 GUID와 방향을 사용했다. [1차](../../../runtime/generalization/experiment11/B/web-jobs/d3c1f9973cec4012bd857afe745b983d/code-1.py)는 XY 정점 배열이 필요한 s.prism에 IFC 프로파일을 전달했다. [2차](../../../runtime/generalization/experiment11/B/web-jobs/d3c1f9973cec4012bd857afe745b983d/code-2.py)는 s.pose 오류다. [세 번째 조사](../../../runtime/generalization/experiment11/B/web-jobs/d3c1f9973cec4012bd857afe745b983d/investigate-3.py)가 테이블 좌표 변수를 북측 벽 좌표로 덮어써 테이블 Y 중심을 3.91m로 잘못 보고했다. 실제 중심은 1m다. [3차 설계](../../../runtime/generalization/experiment11/B/web-jobs/d3c1f9973cec4012bd857afe745b983d/code-3.py)는 테이블의 최소 Y를 기준으로 벤치 반폭을 빼서 중심을 0.6m에 놓았다. 모델은 0.3m 간격으로 통행을 확보했다고 종료했다. 실제 접근은 다른 쪽에서 가능했다. 나란한 길이는 부족하다.
- [B3 출입구](../../../runtime/generalization/experiment11/B/web-jobs/ed907246d8794b8ab2b7e2df04e42a65/result.json)는 선택 벽과 개구 관계는 맞췄다. [조사](../../../runtime/generalization/experiment11/B/web-jobs/ed907246d8794b8ab2b7e2df04e42a65/investigate-1.py)는 벽 길이 7.64m를 두께라고 출력했다. [설계](../../../runtime/generalization/experiment11/B/web-jobs/ed907246d8794b8ab2b7e2df04e42a65/code-1.py)는 0.18m를 돌출 길이로 사용했지만 원판을 세우지 않았고 벽 길이 방향 이동을 전역 X에 적용했다. 바닥과 떨어진 수평 원판의 X 최솟값이 −4.472m로 벽의 X 최댓값 −5.82m와도 1.348m 떨어졌다. 남측 벽 쪽에 걸쳐 바닥 외곽 밖으로 1.651㎡가 나갔다. [자기검토 입력](../../../runtime/generalization/experiment11/B/web-jobs/ed907246d8794b8ab2b7e2df04e42a65/call-3.json)에 원본과 새 경계가 모두 있었으나 두 새 객체의 경계가 같다는 이유로 완료를 선택했다.

B2와 B3 모두 자기검토는 finish였으며 독립 채점은 미달이다. B3는 사용자의 물리적 목표가 명백히 빠진 오판이다. B2는 사전 가정에 따른 미달로 구분한다. 둘 다 candidate_only 상태에서 멈췄고 운영 성공 처리·게시·저장은 0건이다.

### C · 기준 사본에서 직접 작성한 참조 프로그램

- [C1 코드](../../../runtime/generalization/experiment11/C/1/code-1.py)는 빈 영역의 꺾인 단면을 수직 돌출해 IfcWall, PARTITIONING 한 개를 만들었다. 외측 2×1.5m, 두께 0.1m, 높이 1.8m다. 바닥 위 0.1m와 1m에서 같은 여섯 꼭짓점의 ㄱ자 단면, 면적 0.34㎡, 체적 0.612㎥다. 기존 물체와 겹침 및 외부 돌출은 0㎡다.
- [C2 코드](../../../runtime/generalization/experiment11/C/2/code-1.py)는 선택한 가구 실측값을 사용해 긴 변 남쪽에 1.4×0.42×0.45m의 막힌 좌대형 벤치를 배치했다. IfcFurniture, 세부 분류 CHAIR, 이름 Bench다. 테이블 간격 0.35m, 나란한 길이 1.4m, 접근 가능하다. 두 추가 물체 모두 원래 층에 포함됐다.
- [C3 코드](../../../runtime/generalization/experiment11/C/3/code-1.py)는 수직면에서 양옆과 반원 32분절을 구성하고 벽 두께 방향으로 관통시켰다. 벽 GUID와 바깥 경계를 유지했고 실제 개구 폭 1.2m, 곡선 시작 높이 1.85m, 중앙 높이 2.45m다. 기존 벽 체적 3.850560㎥가 3.349336㎥로 바뀌었다. 다른 8개 물체의 메시가 유지됐다. 문짝과 별도의 구조 보강은 추가하지 않았다. **구조 안전은 미검증이다.**

## 4. 실측과 3D 증거

[독립 실측 실행기](../../../experiments/root_cause_11/measure.py)는 보존한 IFC를 각각 별도 VM 작업으로 다시 열었다. [게스트 측정 본문](../../../experiments/root_cause_11/geometry.vm.py)에 고정 검사의 Mesh와 protected_graph를 연결했다. [관계 재조회](../../../runtime/generalization/experiment11/relation-probe.vm.py)도 별도 작업이었다. 매번 입력과 반환 IFC의 바이트가 같았고 재추출한 장면은 저장된 장면과 일치했다. 형상의 단면·면적·체적·연결성은 게스트에서 계산했다. 산출된 수치와 공개 코드·화면을 사전 기준에 맞춰 사후 대조했다. 이 과정은 모델에 피드백하지 않았다.

원본 및 변경본 모두 IFC4, m 단위였다. 새 객체와 새 관계, 기존 층 관계에 더한 새 구성원을 제외해 기존 루트 속성·관계 지문을 비교했다. 모든 후보에서 기존 지문이 같고 누락 ID는 0개다. 새 관계의 실제 연결 대상도 확인했다. 모든 기존 삼각형 좌표가 같은지 별도로 검사했다. C3의 지정 벽 한 개에서만 달라졌다. 변경 전후 선택 벽의 두께 방향으로 모든 삼각형을 투영한 뒤 외곽에서 투영 영역을 빼서 완전히 통과하는 빈 부분을 계산했다.

| 실측 | B2 | C2 |
|---|---:|---:|
| 좌면 폭 × 깊이 × 높이 m | 1.20 × 0.60 × 0.45 | 1.40 × 0.42 × 0.45 |
| 테이블 최단 거리 m | 0.30 | 0.35 |
| 마주 보는 측면의 겹치는 길이 m | 0.30 | 1.40 |
| 바닥 밖 면적 및 기존 점유 면 겹침 | 둘 다 0 | 둘 다 0 |
| 남측 입구에서 지름 0.8m 원판으로 접근 | 가능 | 가능 |
| 사전 개발 기준 | 부분 충족 | 충족 |

B2는 테이블 Y 0.6~1.4와 좌석 Y 0.3~0.9가 겹친다. C2는 테이블 X −3.2~−1.6과 좌석 X −3.1~−1.7이 겹친다. 동선은 남측 입구 안쪽 (0, −3.55)에서 장애물을 뺀 바닥 경계로부터 0.4m 물러난 연결 영역으로 판정했다. B2의 (−0.7, −0.11), C2의 (−2.4, −0.58)까지 각각 연결됐다. 테이블과 좌석 **사이**로 0.8m 통행이 된다는 뜻은 아니다. 사용자가 통행 방향을 특정하지 않아 바깥쪽 접근도 허용했다.

| 서측 벽 실측 | B3 | C3 |
|---|---:|---:|
| 선택한 벽에 IfcRelVoidsElement 연결 | 있음 | 있음 |
| 개구부 및 채움 관계 | 개구 1, 문 1, 채움 1 | 개구 1, 채움 0 |
| 선택 벽의 실제 관통 면적 ㎡ | 0 | 2.784579 |
| 체적 차이 ㎥ | 0 | 0.501224 |
| 관통 면적 × 0.18m ㎥ | 0 | 0.501224 |
| 바닥에서 시작하는 아치형 통로 | 없음 | 있음 |

[3D 비교 페이지](../../../runtime/generalization/experiment11/views/index.html)는 로컬 HTML로 열 수 있다. 목록에서 후보를 바꾸고 기준 도면으로 전환하거나 회전·확대할 수 있다. 청록은 추가된 물체, 주황은 메시 변경이다. 개구부 자체는 음의 공간이며 선택한 벽의 결과 메시로 판정했다. 실패해서 IFC가 없는 건에는 대체 형상을 만들지 않았다.

| 결과 | IFC | 실제 장면 | 별도 측정 | 관계 |
|---|---|---|---|---|
| 기준 | [파일](../../../runtime/generalization/experiment11/views/base/candidate.ifc) | [화면](../../../runtime/generalization/experiment11/views/base/preview.png) | [실측](../../../runtime/generalization/experiment11/views/base/measured.json) | [연결](../../../runtime/generalization/experiment11/views/base/relations.json) |
| 과거 벤치 1차 | [파일](../../../runtime/generalization/experiment11/views/history-2-1/candidate.ifc) | [화면](../../../runtime/generalization/experiment11/views/history-2-1/preview.png) | [실측](../../../runtime/generalization/experiment11/views/history-2-1/measured.json) | [연결](../../../runtime/generalization/experiment11/views/history-2-1/relations.json) |
| 과거 벤치 3차 | [파일](../../../runtime/generalization/experiment11/views/history-2-3/candidate.ifc) | [화면](../../../runtime/generalization/experiment11/views/history-2-3/preview.png) | [실측](../../../runtime/generalization/experiment11/views/history-2-3/measured.json) | [연결](../../../runtime/generalization/experiment11/views/history-2-3/relations.json) |
| B 벤치 3차 | [파일](../../../runtime/generalization/experiment11/views/B-2-3/candidate.ifc) | [화면](../../../runtime/generalization/experiment11/views/B-2-3/preview.png) | [실측](../../../runtime/generalization/experiment11/views/B-2-3/measured.json) | [연결](../../../runtime/generalization/experiment11/views/B-2-3/relations.json) |
| B 출입구 1차 | [파일](../../../runtime/generalization/experiment11/views/B-3-1/candidate.ifc) | [화면](../../../runtime/generalization/experiment11/views/B-3-1/preview.png) | [실측](../../../runtime/generalization/experiment11/views/B-3-1/measured.json) | [연결](../../../runtime/generalization/experiment11/views/B-3-1/relations.json) |
| C 파티션 | [파일](../../../runtime/generalization/experiment11/views/C-1-1/candidate.ifc) | [화면](../../../runtime/generalization/experiment11/views/C-1-1/preview.png) | [실측](../../../runtime/generalization/experiment11/views/C-1-1/measured.json) | [연결](../../../runtime/generalization/experiment11/views/C-1-1/relations.json) |
| C 벤치 | [파일](../../../runtime/generalization/experiment11/views/C-2-1/candidate.ifc) | [화면](../../../runtime/generalization/experiment11/views/C-2-1/preview.png) | [실측](../../../runtime/generalization/experiment11/views/C-2-1/measured.json) | [연결](../../../runtime/generalization/experiment11/views/C-2-1/relations.json) |
| C 출입구 | [파일](../../../runtime/generalization/experiment11/views/C-3-1/candidate.ifc) | [화면](../../../runtime/generalization/experiment11/views/C-3-1/preview.png) | [실측](../../../runtime/generalization/experiment11/views/C-3-1/measured.json) | [연결](../../../runtime/generalization/experiment11/views/C-3-1/relations.json) |

## 5. 실행 비용과 블로킹 위치

초 단위다. 조사 열은 모델이 직접 작성한 조사·재계산의 **시도 횟수**다. 설계 열의 괄호는 각 시도 시간이다. VM 합계는 원본 조회, 설치 API 조회, 조사, 설계, 수행한 결과 조회·검사의 게스트 기록을 포함한다. 모델 합계는 로딩과 응답 대기를 포함한 클라이언트 측 호출 시간이며 생성은 Ollama의 eval_duration이다. 경과는 Agent 전체 처리 시간이다. C는 코드 작성 시간을 포함하지 않고 안전 확인과 VM 송수신 시간을 포함한다.

| 군·과제 | 모델 호출 | 모델 합계 | 생성 | 조사 | 설계 횟수와 시간 | VM 합계 | 경과 | 종료 |
|---|---:|---:|---:|---:|---|---:|---:|---|
| 과거 1 | 8 | 16.985 | 7.139 | 3 | 0 | 2.228 | 20.860 | 계획 |
| 과거 2 | 11 | 17.858 | 11.563 | 2 | 3 (합계 1.229) | 5.129 | 26.500 | 요구 검사 |
| 과거 3 | 6 | 5.938 | 4.860 | 2 | 0 | 1.956 | 9.156 | 계획 |
| A1 | 8 | 12.844 | 7.328 | 3 | 0 | 2.377 | 16.766 | 계획 |
| A2 | 12 | 10.811 | 9.484 | 2 | 0 | 1.700 | 14.094 | 계획 |
| A3 | 7 | 7.203 | 6.231 | 3 | 0 | 1.994 | 10.672 | 계획 |
| B1 | 6 | 14.454 | 12.905 | 3 | 3 (0.234, 0.232, 0.279) | 2.796 | 19.062 | Python 오류 |
| B2 | 7 | 9.859 | 8.526 | 3 | 3 (0.241, 0.246, 0.609) | 3.572 | 15.875 | 미검증 후보 |
| B3 | 3 | 4.905 | 4.135 | 1 | 1 (0.517) | 2.027 | 8.187 | 미검증 후보 |
| C1 | 0 | 0 | 0 | 0 | 1 (0.517) | 0.517 | 0.750 | 기준 충족 |
| C2 | 0 | 0 | 0 | 0 | 1 (0.538) | 0.538 | 0.844 | 기준 충족 |
| C3 | 0 | 0 | 0 | 0 | 1 (0.554) | 0.554 | 0.797 | 기준 충족 |

- A는 모델 27회, 모델 호출 30.858초, 생성 23.043초, VM 6.071초, 처리 41.532초다. 입력·생성 토큰은 33,836·4,935개다.
- B는 모델 16회, 모델 호출 29.218초, 생성 25.566초, VM 8.395초 중 설계 2.358초, 처리 43.124초다. 입력·생성 토큰은 34,906·5,293개다. 적은 호출 수가 전체 시간 절약으로 이어지지 않았다.
- A/B의 모델 로딩 합계는 각각 4.349초와 0.027초다. 생성 속도 중앙값은 각각 215.80, 207.47토큰/초, Ollama 보고 모델 VRAM 최대치는 모두 18.71GiB다. A를 먼저 실행한 순서의 영향이 있어 속도 우위를 주장하지 않는다.
- C 설계 실행은 1.609초다. 세 군 종료 후 공통으로 수행한 [IFC별 별도 측정](../../../runtime/generalization/experiment11/measurements.json)과 관계 재조회, 화면 생성은 위 합계에서 제외했다. 이 확인에 사용한 8개 파일은 기준 1개, 과거 2개와 B/C 5개다.

## 6. 무엇이 문제 해결을 막았는가

**실행 환경.** C 세 건이 같은 IFC와 동일 API로 첫 실행부터 성공했다. 특히 선택 벽의 실제 차감이 가능했다. 이 사례에서는 VM, IfcOpenShell의 기본 기능이나 자원 상한이 주된 한계라는 증거가 없다. 다른 IFC·곡면·접합의 가능성으로 확대할 수 없다.

**현재 구조.** 의도에 담긴 인접, 접촉, 관통의 차이를 계획 형식이 잃었다. 기획이 형상과 좌표를 먼저 고정하고, 검토가 제한된 입력에서 가능성을 판단하고, 독립 검사가 같은 잘못된 기하 계약을 검사한다. A의 27회는 설계 제출 전 단계에서 전부 쓰였다. B는 실제 코드 작성과 IFC 생성에서 더 멀리 진행했다. 사전 기하 강제를 줄일 근거다. 양쪽 모두 완전 충족 0건이므로 B가 전체적으로 더 우수하다거나 계획·검토를 모두 폐지해야 한다는 근거는 없다.

**모델과 정보 제공.** B에는 실제 전역 pose와 s.box, s.prism 등의 명세가 있었다. 모델이 이 정보를 조합하면서 함수와 반환형을 혼동했고 오류가 바뀌어도 같은 종류의 실수를 반복했다. 조사 코드가 만든 설명에도 좌표 변수 덮어쓰기와 축 혼동이 있었다. B는 마지막 조사와 직전 실패만 제한적으로 전달하며 전체 오류 이력을 누적하지 않는다. 사후 피드백도 주로 외곽과 속성 차이여서 실제 차감량과 연결 경로가 빠졌다. 이 한계와 모델 자체 능력을 이번 두 조건만으로 완전히 분리할 수 없다. 특히 원판은 외곽만 보더라도 선택 벽과 겹치지 않는데 모델은 성공으로 해석했다.

**오판.** 기존 live는 명백히 잘못된 배치 명령을 통과시켰다. 원래 general-3은 불가능한 벤치 계획에 동의했지만 실제 IFC 두 개는 반려했다. A의 재실행은 완성품을 만들지 못했다. B의 자기검토 두 건은 공통 기준을 충족하지 못했다. 실제 운영에 잘못 반영된 변경 0건, 공통 기준을 통과한 결과가 부당하게 거절됐다고 입증한 사례 0건이다. 미실행 계획의 잠재적 성공 여부는 알 수 없다.

## 7. 후속 판단과 보존

1. **유지**. 기준 Revision과 선택 GUID, 원본 해시, 조사와 설계 실행 분리, VM 보안·자원 제한, 별도 IFC 재검사, 기존 객체 보호, 사용자 승인 및 작업 이력은 필요하다.
2. **변경 검토**. 원문·선택·변경 금지 사항은 고정하되 형상, 비례, 전체 좌표, 지지 방식을 모델의 가설로 취급한다. 인접과 절삭을 자동으로 상부 지지로 변환하는 규칙과 실측 없는 검토의 거부 권한을 재검토한다. 기존 live의 제한된 명령으로 표현할 수 없는 요청은 전체 배치 생성으로 치환하지 않아야 한다.
3. **다음 비교의 근거**. 코딩 전에는 좌표계·실제 인자 및 반환형과 호출 대상을 간결하게 제공하고, 실행 후에는 단면 변화·체적 차이·투영·여유 공간 연결성·목표 객체 불변 조건을 실패 피드백으로 제공하는 방식부터 한 요인씩 분리해 검토할 가치가 있다. 조사 프로그램의 설명도 독립 측정과 대조해야 한다. 정보 제공을 통제한 뒤에야 다른 모델 비교가 의미 있다. 이번에는 대안 모델이나 해당 변경을 도입하지 않았다.
4. **실험 종료**. 세 과제 전용 앱 함수·분기 추가, 서비스 교체, 모델 변경, 운영 반영, 대규모 재설계는 하지 않았다. 이번 비교는 알려진 문제 세 건으로 종료한다.

### 로컬 증거와 회귀 확인

- [고정 환경](release.json)과 [로컬 보존 파일 해시](../../../runtime/generalization/experiment11/snapshot.json), [소스 압축본](../../../runtime/generalization/experiment11/snapshot/rc/source.zip), [원래 작업실 SQLite 사본](../../../runtime/generalization/experiment11/snapshot/autonomous/studio-general/neurobuild.sqlite3)을 유지했다. 시작과 종료 시 5ce2b7a의 144개 소스, 빌드, 프롬프트·모델, 검증기·격리 설정을 대조했다. 새 실험 코드는 기존 앱 경로 밖에만 있다.
- [기존 DB 대조](../../../runtime/generalization/experiment11/db-check.json)에서 6개 파일의 무결성을 확인했다. 38개 테이블 중 37개가 동일하다. 실행 중인 8083의 browser_sessions 한 행은 같은 세션의 last_seen이 17시 27분 35초에서 17시 33분 35초로 갱신됐다. 프로젝트·원본 IFC·승인 이력·작업과 모델 기록은 동일했다.
- [실행 감사 코드](../../../experiments/root_cause_11/audit.py)는 A와 B의 43회 요청에 원문이 있는지, 고정 모델과 옵션, 소스·제출물 해시, B의 실제 모델 응답과 설계 코드, 모든 VM 작업 ID 및 반환 IFC를 대조했다. [테스트 로그](../../../runtime/generalization/experiment11/tests.log)에서 140개 통과, [별도 빌드](../../../runtime/generalization/experiment11/build.log)에서 TypeScript와 Vite 통과 및 5개 빌드 파일 해시 일치를 확인했다. Chrome에서 [비교 화면용 실제 메시 8개](../../../runtime/generalization/experiment11/views/mesh-comparison.json)를 렌더링했다. 이 결과를 건축 과제 성공 수에 더하지 않았다.
- 증거는 해당 PC의 runtime 아래 로컬 자료다. [A 실행 기록](../../../runtime/generalization/experiment11/A/web-jobs), [B 실행 기록](../../../runtime/generalization/experiment11/B/web-jobs), [C 실행 기록](../../../runtime/generalization/experiment11/C), [3D 표시 도구](../../../runtime/generalization/experiment11/preview.mjs)를 포함한다. 원격 업로드는 없었다.

### 보존 위치

[로컬 증거 압축본](../../../runtime/generalization/experiment11-evidence.zip)은 해당 PC에서만 보관한다. 원래 DB와 작업용 IFC 사본, 생성된 조사·설계 프로그램, 실행 결과, 비교 화면과 보고서가 들어 있다. 모델 파일, VM 디스크 및 브라우저 임시 프로필을 포함하지 않는다. 실행 자료를 외부 공유할 용도로 만들지 않았다. 압축본은 빈 별도 폴더에서 원래 상대 경로대로 풀어 열 수 있다. [압축본 체크섬](../../../runtime/generalization/experiment11-evidence.sha256)을 함께 보관한다.

[로컬 감사 프로그램](../../../experiments/root_cause_11/audit.py)과 원자료를 그대로 사용해 모델을 다시 호출하지 않고 실행 수와 시간을 확인할 수 있다. 과거 벤치 설계 3회는 0.495초, 0.228초, 0.506초다. 공통 사후 측정 8회 합계 4.159초, 관계 조회 8회 합계 3.837초다. 비교 화면용 임시 Chrome 프로필은 실험 디렉터리에 남겼다.
