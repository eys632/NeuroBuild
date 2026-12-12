# 05 · 2개 층에서 66개 객체 조사와 마지막 객체 수정 대조

2026년 12월 12일 14:47:11~14:47:22 KST · [실행 기록](../../../runtime/generalization/paging-df0e6c9b8c834713a54f68a2d1425a04/report.json) · [재현 도구](../../../scripts/agent/verify_paging.py)

**실제 Hyper-V에서 개발용 고정 프로그램 8개 작업을 실행했다. 모델 호출은 0회다.** 앞쪽 48개에 없는 객체도 조회·선택·검사할 수 있는지 확인했다. 이 기록은 도구의 동작 범위를 확인한 자료다. LLM의 대규모 설계 성공률, 웹 미리보기 및 사용자 승인 통계에서 제외한다.

## 시험 조건

- 33개씩 두 층에 배치한 합성 IFC4를 새로 만들었다. 길이 단위는 mm, 모델 단위당 0.001m다. 두 층의 배치 Z와 표고는 각각 0m, 3.6m다. 층마다 11열 3행으로 폭 0.6m, 깊이 0.3m, 높이 0.7m인 `IfcFurniture`를 놓고 마지막 객체는 Z축으로 90° 회전했다. 기존 사용자 도면은 읽거나 변경하지 않았다.
- GlobalId 순 마지막 객체 `3zEquGgdXI8ecVBu5RLENP`가 조사 요약에 남는지 확인했다. 독립 검사의 목표는 해당 객체만 월드 +X 방향으로 40cm 옮기는 것이다. 고정 의도와 수치 계획을 [open_intent.compile_rule](../../../backend/open_intent.py)에 넣어 이동 전 대상과 판정 기준을 정했다. 원문 해석·계획을 모델이 수행한 실험은 아니다.
- [open_survey.survey](../../../backend/open_survey.py)와 `investigate`를 그대로 호출했다. 조사 코드의 출처만 개발자가 작성한 고정 입력으로 지정했다. 모든 프로그램은 기존 브로커와 실행기를 통했다. 호스트는 IFC 바이트와 해시, 게스트의 구조화된 결과를 대조했다. 작업마다 기존 30초, 1,024MiB, CPU 1코어 100%, 작업 공간 64MiB 제한을 유지했다.

## 실측

| 단계 | 결과 | 실행기 기록 시간 |
| --- | --- | ---: |
| [합성 IFC 생성](../../../runtime/sandbox/runs/d6e4cf9d-b2d8-438d-8127-15f36dae5f8b/result.json) | 51,838바이트, 메시 66개 | 674ms |
| [페이지 1](../../../runtime/sandbox/runs/c07038e6-a115-4039-87c5-ff1f07628afa/result.json) | E0~E31, 32개 | 635ms |
| [페이지 2](../../../runtime/sandbox/runs/cf3714e2-1844-4bc3-a18e-fd2410f35fcb/result.json) | E32~E63, 32개 | 662ms |
| [페이지 3](../../../runtime/sandbox/runs/02cbc244-2cc5-42d2-82dc-16eb6e6fb15d/result.json) | E64~E65, 2개 | 576ms |
| [별도 읽기 전용 조사](../../../runtime/sandbox/runs/0b0083af-036f-481a-b9b7-15728848868a/result.json) | E65 배치 행렬, 경계, 실제 속성·함수 인자 | 562ms |
| [별도 수정](../../../runtime/sandbox/runs/54a46a84-bf2b-42c0-8b7b-aa391183b4e0/result.json) | 같은 GUID 한 개만 위치 변경 | 613ms |
| [기준본 실측](../../../runtime/sandbox/runs/554e89e9-2c6f-45df-b89f-d695233348c5/result.json) | 보호 대상 그래프와 원래 배치·정점 기록 | 595ms |
| [후보 실측](../../../runtime/sandbox/runs/19b50240-f0f9-4598-9b5d-410a7ad9feed/result.json) | 11개 필수 판정 통과, 미검증 항목 0개 | 639ms |

[조회 결과](../../../runtime/generalization/paging-df0e6c9b8c834713a54f68a2d1425a04/survey.json)의 전체 GUID와 생성 시 장면을 비교하고 66개 각각의 층 소속 및 월드 경계를 독립 산식과 대조했다. 누락·중복이 없었다. 처음 보여 줄 26개 객체를 추린 `open_intent.summary`에 **선택한 E65가 첫 번째 행**으로 포함됐다. 실제 게스트 패키지는 IfcOpenShell 0.8.4, NumPy 2.2.6, Shapely 2.1.2였다.

[조사용 코드](../../../runtime/generalization/paging-df0e6c9b8c834713a54f68a2d1425a04/4aca7d24-3a26-4f47-936c-567251fa5193/investigate-1.py)는 월드 원점 (16, −3, 3.6)m, 회전 후 최소점 (15.7, −3, 3.6)m, 최대점 (16, −2.4, 4.3)m를 반환했다. 해당 IFC 분류에서 `GlobalId`를 포함한 속성 9개와 실제 메서드 명세 `s.place(obj, matrix)`를 확인했다. 3개 페이지와 별도 조사에서 반환한 IFC 바이트는 모두 입력과 정확히 같았다.

[개발용 수정 코드](../../../runtime/generalization/paging-df0e6c9b8c834713a54f68a2d1425a04/edited.py) 실행 후 [open_delta.validate](../../../backend/open_delta.py)가 측정한 대상 원점은 (16.4, −3, 3.6)m, 변위는 (0.4, 0, 0)m, 추가 회전은 0°였다. 선택 객체의 로컬 정점과 기존 회전이 그대로였고, 나머지 65개 장면 객체가 모두 동일했다. 추가 객체·경계 겹침은 없었다. 원본과 후보를 별도로 실행한 검사 작업의 출력도 각각의 입력과 같았다.

| 대조한 자료 | SHA-256 |
| --- | --- |
| [원본 IFC](../../../runtime/sandbox/runs/d6e4cf9d-b2d8-438d-8127-15f36dae5f8b/candidate.ifc) | `c30a52e43a561af15ad8446e96f1c2da7815fb98cf45a23bb2bbe7a756fa00f7` |
| [수정 후보 IFC](../../../runtime/sandbox/runs/54a46a84-bf2b-42c0-8b7b-aa391183b4e0/candidate.ifc) | `f468c8c66762abed85140f709142a05c117c5d86f5544c05f7032ac3273f311e` |
| 이동 허용 범위를 제외한 양쪽 보호 그래프 | `08a0dea5eb749dea3c1daa31600809cd69ef047f39b549f7617bd52a4f8fe7eb` |
| 고정 시험 조건 | `178b882370c52e31e12b337f9414779fc78fb4a9e780b3cc1da7cd0eb43c64e9` |
| 실행 시 독립 검증기 | `bdb08cd820c97bbf4b788083793cdfbcc46dce8b1ce63fcae25333fabf31fa07` |

## 재현과 한계

프로젝트 루트의 PowerShell에서 실행한다. 새 실험마다 별도 디렉터리가 생긴다.

```powershell
.\.venv\Scripts\python.exe -B scripts/agent/verify_paging.py
```

동일한 직육면체 66개와 명시적 선택을 사용했다. 모델이 선택 없이 수많은 객체 중 올바른 대상을 찾는 능력, 서로 다른 속성과 복잡한 외부 도면, 한 층에 64개보다 많은 후손을 둔 공간 전체의 `Scene.bounds`, 게스트 상한인 300개까지의 확장성은 확인하지 않았다. 페이지 수가 늘어날수록 게스트가 IFC를 반복해서 열고 장면을 재검증하는 비용도 늘어난다.
