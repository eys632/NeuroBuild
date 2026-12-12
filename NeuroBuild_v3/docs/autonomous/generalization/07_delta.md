# 7단계 · 기준 IFC와 후보의 독립 변경 대조

2026-12-12 14:39 KST · [실행 명세와 17건 원본](../../../runtime/generalization/open-delta/d08d1457-90bc-4ac5-9b02-4a865ed7de6c/report.json) · [호스트 검사](../../../backend/open_delta.py) · [격리 게스트 측정](../../../backend/quality_probes/open_delta.py) · [시험 코드](../../../tests/test_open_delta.py)

## 판정 요약

**실제 Hyper-V에서 정상 후보 2건을 통과시키고 잘못된 후보와 조건 조합 14건을 차단했다. 나머지 1건은 상세 형상이 미검증인 초안으로만 분류했다.** 총 17건이 사전에 설정한 동작과 일치했다. 독립 검사기의 정상·오류 구분을 확인하는 개발용 대조 시험이다. 합성 IFC와 개발자가 작성한 제어용 프로그램을 사용했다. 모델 호출, 사용자 데이터 변경, 자연어 요청 해석, 화면 게시, 승인이나 저장은 이 시험에 포함되지 않는다. 이 결과는 건축 작업 성공률 집계에서 제외한다.

실제 측정 범위는 길이 단위가 mm인 [합성 2층 기준본](../../../runtime/sandbox/runs/37e3d0a2-13b9-4fee-85e4-a54633e76d4e/candidate.ifc)과 후보 5개다. L0의 원점은 세계 좌표 (10, −1, 0)m, 회전은 +90°다. L1의 높이는 4m다. 생성 6회와 검증 34회 모두 기존 비권한 VM 작업으로 실행했다. 비교 한 건당 두 실행의 합계 중앙값은 982ms였다. 실행 시 각 작업의 제한은 30초, 1,024MiB, CPU 1코어 100%, 작업 공간 64MiB다. 이번 시험의 검사기 식별자는 `bdb08cd820c97bbf4b788083793cdfbcc46dce8b1ce63fcae25333fabf31fa07`이다.

## 설계 결정

- 원본에서 검사 계약의 대상과 유지해야 할 범위를 확정한다. 후보에서 같은 절차를 다시 수행한다. 각각 별개의 격리 작업으로 실행하고 Phase 1 검증기도 각 작업의 입력과 같은 IFC 바이트를 다시 검사한다. Windows에서는 IFC 해시와 제한된 JSON만 대조한다.
- 기존 방식에서 전체 원본 파일을 64KiB 검사 프로그램에 같이 넣던 용량 제약을 줄였다. 원본 작업은 IFC 전체 대신 기존 객체 식별자, 정규화한 보호 범위의 해시와 변경 대상의 월드 배치·정점 지문을 전달한다. 후보 작업은 이전 측정 기록의 해시도 함께 반환한다.
- 원문·선택·입력 IFC·계약·검사기·후보 해시를 대조한다. 이전 IfcRoot 속성 트리와 관계를 재귀 비교하며, 직접 요청한 이름과 배치, 정확한 삭제 대상과 추가·삭제에 필요한 공간 소속 관계만 비교에서 제외한다. 스타일·레이어·좌표 변환 등 일부 역방향 자원도 별도 대조한다. 삭제는 기존 식별자가 다른 종류의 루트 객체로 남아 있어도 실패다.
- 추가 객체는 STEP 행 순서와 무관하게 명세에 일대일로 대응해야 한다. 실제 클래스·이름·층 GlobalId와 메시의 폐합, 세계 좌표, 부피, 단면, 무게중심, 접촉 및 피복 요구를 확인한다. 이동·회전은 이전 월드 배치와 새 월드 배치를 비교하고 강체 이동을 제거한 정점 집합도 대조한다. 변경 대상과 무관한 속성이 바뀌면 보호 범위 검사가 실패한다.
- 최종 의미 검토에 사용할 실측치로 XY 투영 영역과 단순화한 외곽 정점 수, 투영을 관통하는 구멍 수, 최저·최고 위치의 수평 면적, 외접상자 대비 실체 체적 비율, 단순 수직 압출 여부를 기록한다. 회전은 배치 원점과 실제 상대 Z축 회전각을 함께 제공한다. 객체 이름만으로 역할을 판정하지 않는다.
- `evidence_valid`는 검사 ID로 게스트 원본 기록과 해시를 다시 읽고 필수 항목을 확인한다. 대조 시험은 정상·초안 결과의 기재 체적만 바꾼 경우와 미검증 결과를 통과로 꾸민 경우도 재대조에서 거절되는지 확인했다.

## 사례별 판정

[복합 변경](../../../runtime/sandbox/runs/a6757d9c-d02d-4c8c-ad09-899c1719ed0f/candidate.ifc)은 기존 물체 이름 변경, X −1m 이동, Z축 +90° 회전, 별도 객체 삭제와 지지면 위 물체 추가를 같은 작업에서 수행했다. 추가체의 체적은 0.0288㎥, 수평 접촉은 0.16㎡, 높이 차는 0m였다. [2층 추가](../../../runtime/sandbox/runs/aca00ab0-83b7-48df-898b-740547a4ee3b/candidate.ifc)의 삼각기둥과 원기둥은 실측 단면 외곽 정점이 각각 3개와 67개였다. 원기둥의 값은 테셀레이션된 메시 기준이다.

[속이 빈 단면](../../../runtime/sandbox/runs/25dee46f-c5a0-4eb2-9576-c225d4154be5/candidate.ifc)은 복합 변경 사례의 추가체와 같은 이름, 클래스 및 외접 치수였다. 그러나 실측 결과 관통공 1개, 체적 0.0126㎥, 외접 체적 비율 43.75%, 접촉 0.07㎡로 분명히 구분됐다. 상세 형상을 확인하는 정량 명세가 없는 `open` 조건을 적용했다. 다른 필수 측정은 일치해도 통과 상태로 바꾸지 않았다.

| 검사 사례 | 판정 | 결정 근거 | 검사 합계 ms | 원본 기록 |
| --- | --- | --- | ---: | --- |
| 복합 변경 | 통과 | 필수 검사 24건 충족 | 998 | [기준](../../../runtime/sandbox/runs/e2603f1a-8da9-4084-afff-bc39c3a7708f/result.json) · [후보](../../../runtime/sandbox/runs/6e300e98-35ed-4177-86b9-0c94e228e8de/result.json) |
| 관통공이 있는 형상 | 초안 | 상세 형상 미검증 | 988 | [기준](../../../runtime/sandbox/runs/3dd18dfe-2e80-4e58-995f-de219c6be69e/result.json) · [후보](../../../runtime/sandbox/runs/be2151bc-391c-4446-8bac-7da8ca5ee508/result.json) |
| 다른 층 | 차단 | `one_to_one_additions` · `item_0_storey` | 989 | [기준](../../../runtime/sandbox/runs/f3b4708a-1ffa-4a12-a50b-60f271eee37d/result.json) · [후보](../../../runtime/sandbox/runs/062573db-6d2a-48df-9290-8bac76cfdeab/result.json) |
| 다른 분류 | 차단 | `one_to_one_additions` · `item_0_class` | 991 | [기준](../../../runtime/sandbox/runs/3f11791d-f0aa-4c10-a874-41aa3a8c12f8/result.json) · [후보](../../../runtime/sandbox/runs/1e2467b9-d29a-4e71-b6f7-9b403fbdd63e/result.json) |
| 반대 회전 | 차단 | `item_1_orientation` | 991 | [기준](../../../runtime/sandbox/runs/b13528dc-3311-47f2-83cc-e0539b480ffb/result.json) · [후보](../../../runtime/sandbox/runs/0681905c-53fd-4456-aae9-60cd745e6a79/result.json) |
| 다른 이동량 | 차단 | `item_1_translation` | 972 | [기준](../../../runtime/sandbox/runs/66e823c0-bd95-44c5-8baa-33341e947108/result.json) · [후보](../../../runtime/sandbox/runs/6928ed54-5eb5-49b0-9ded-c264db09991c/result.json) |
| 다른 이름 | 차단 | `item_1_name` | 967 | [기준](../../../runtime/sandbox/runs/5cac922f-df3a-4f65-a7e1-70750e8c1df1/result.json) · [후보](../../../runtime/sandbox/runs/0df4f7c7-fee1-4f26-a1cd-70e04e2f4d72/result.json) |
| 잘못된 지지면 | 차단 | `one_to_one_additions` · `item_0_support` | 955 | [기준](../../../runtime/sandbox/runs/89863aa8-10d6-4aea-afd8-ca38ee01f23b/result.json) · [후보](../../../runtime/sandbox/runs/703d5ef6-cfe3-4e37-9cc7-2011b507a982/result.json) |
| 다른 피복 대상 | 차단 | `one_to_one_additions` · `item_0_cover` | 969 | [기준](../../../runtime/sandbox/runs/47f4f0d4-4f46-41ac-a342-38d5b939d339/result.json) · [후보](../../../runtime/sandbox/runs/b85eca48-f973-48c5-8acc-4f4e7915f52d/result.json) |
| 무단 삭제 | 차단 | `protected_graph` | 951 | [기준](../../../runtime/sandbox/runs/1519e738-4d83-4b72-8ed2-1163be5e5090/result.json) · [후보](../../../runtime/sandbox/runs/bd6112b4-f2c5-4aa1-abf0-e134625ec68f/result.json) |
| 무단 편집 | 차단 | `protected_graph` | 986 | [기준](../../../runtime/sandbox/runs/84a9de08-23cf-4cb5-9176-19c785a4181b/result.json) · [후보](../../../runtime/sandbox/runs/1e84c6b0-9223-4525-88a6-88404629b341/result.json) |
| 무단 생성 | 차단 | `exact_new_element_count` | 964 | [기준](../../../runtime/sandbox/runs/9415b527-dc3f-4f33-ab11-8efd6cc03aa5/result.json) · [후보](../../../runtime/sandbox/runs/8add2240-1e3c-4955-8ab3-ef8a4f12f960/result.json) |
| 무변경 반환 | 차단 | `item_1_translation` · `item_1_orientation` · `item_1_name` | 968 | [기준](../../../runtime/sandbox/runs/cacdf3e4-b85d-4373-86a6-54989ed2e12d/result.json) · [후보](../../../runtime/sandbox/runs/d18937c0-5b00-40b1-b93e-1bfac753a112/result.json) |
| 무관한 속성 수정 | 차단 | `protected_graph` | 969 | [기준](../../../runtime/sandbox/runs/7c73071b-276d-4fe3-9892-268c25b1cf4c/result.json) · [후보](../../../runtime/sandbox/runs/20636de8-dc53-42d8-8294-4c489330c608/result.json) |
| 기존 실체와 겹침 | 차단 | `free_placement_has_clear_world_bounds` | 1033 | [기준](../../../runtime/sandbox/runs/4a146183-97fc-478e-901e-c3a8e8d4d02a/result.json) · [후보](../../../runtime/sandbox/runs/9f3ebacf-2e96-4f2f-b72e-d23553dc5bf7/result.json) |
| 2층 복수 객체 | 통과 | 필수 검사 23건 충족 | 1033 | [기준](../../../runtime/sandbox/runs/8f88f841-798e-4b1b-8ea1-aa8d2959ede9/result.json) · [후보](../../../runtime/sandbox/runs/44db69fa-2aa8-41a4-8e94-e72e6dcdc836/result.json) |
| 단면 반전 | 차단 | `one_to_one_additions` · `item_0_centroid` · `item_0_prism` | 982 | [기준](../../../runtime/sandbox/runs/76eae94a-3a10-4196-9e34-f3858429e2ce/result.json) · [후보](../../../runtime/sandbox/runs/3c1bb647-a4ec-44ea-95ee-8e25945604e7/result.json) |

## 한계와 반복 확인

- 기존 표시 한도인 300개와 VM 파일·메시·실행시간 제한은 유지한다. 원본의 색인과 검사 계약만으로도 코드 한도를 넘거나 측정할 수 없는 경우에는 검증을 중단한다. 한 계약에서 변경을 16개까지 대조한다. 기존 문장 파싱용 분류표나 개발 시험 정답 코드는 대조에 사용하지 않는다.
- 이번 검사에서 정밀 확인하는 형상은 직육면체, 수직 원기둥, 삼각형·다각형 단면의 수직 압출이다. 임의 형상은 실제 폐합·양의 체적·경계와 요청된 접촉 조건 등을 검사하되 세부 형상과 기능은 미검증이다. 아래위 수평 면적과 전체 XY 투영은 내부 공간이나 기계적 기능을 모두 증명하지 않는다. 단순화한 외곽 정점 수도 표현 방식에 따라 달라질 수 있다.
- 크기·최소점·무게중심의 허용치는 축당 1mm와 해당 크기의 1% 중 작은 값이다. 일반 압출의 체적 오차는 0.3%, 원형은 1.5%까지 허용한다. 지지면 한 곳과의 수평 접촉 및 하나의 기준 윤곽 피복은 각각 0.1mm 기준이다. 기존 세계 좌표 외접상자 충돌 검사를 유지한다. 세 축 모두 0.1mm를 초과해 겹치면 보수적으로 차단하므로 실제로 충돌하지 않는 속 빈 형상이나 오목 형상에는 오거절이 가능하다.
- 기존 객체의 편집은 이름 및 배치 원점 기준의 강체 이동과 Z축 회전을 확인한다. 기존 속성 묶음과 별도 관계까지 제거해야 하는 삭제, 직접 속성 외 임의 속성 집합 변경, 복합 관계 추가는 보호 범위에 걸릴 수 있다. 전체 IFC 역방향 자원 또는 실제 시공 안전·법규·구조 안전성을 일반적으로 인증하지 않는다.
- [최초 복합 대조 1건](../../../runtime/generalization/open-delta/8893e163-2e1f-4e47-95eb-ab3830558289/report.json), [실측 항목 확장 전 대조 17건](../../../runtime/generalization/open-delta/c543d426-9b57-4f71-8757-38d659a9c0b0/report.json)을 보존했다. 이전 배치의 초안은 직육면체를 미검증 방식으로 검사했다. 이번에는 실제 관통공이 있는 형상으로 바꿔 차이를 확인했다. 중복 시험을 합산하지 않았다.
- 별도 호스트 경계 시험 4건도 통과했다. 비정상 명세, 요청·선택·해시 대체와 불일치한 게스트 증거가 차단되는지 시험한다. 호스트 시험의 모의 응답은 VM 결과에 포함하지 않았다.

```powershell
Set-Location D:\NeuroBuild_v3
.\.venv\Scripts\python.exe -B -m unittest discover -s tests -p test_open_delta.py -v
.\.venv\Scripts\python.exe -B tests/test_open_delta.py --guest
```
