# 7단계 추가 대조 · 같은 요청의 판 두 개와 개념 원기둥

2026-12-12 14:49 KST · [실제 사건](01_incident.md) · [개발용 시험 프로그램](../../../scripts/agent/verify_incident_delta.py) · [측정 원본](../../../runtime/generalization/incident-control/fa848c3b-c26f-4eba-851a-69e424a2e36a/report.json)

**8082에서 승인 가능했던 판과 기존 버전 재시험에서 통과했던 판을 모두 걸러냈다.** 동일한 개념 명세로 대조한 원기둥 한 개는 통과했다. 새 모델 호출이나 사용자 프로젝트 저장 없이 보존된 세 후보를 실제 VM에서 재측정한 결과다. 실제 서비스 성공률에는 합산하지 않았다.

## 대조 근거

세 실행 기록 모두 요청은 “지붕에 굴뚝을 추가해줘”, 기준은 `demo@2`, 선택은 `1T_yNvHajEAfKleZzQ$fQD`였다. [시험 기준 IFC](../../../runtime/generalization/inputs/approved2.ifc)와 [trial-b의 브라우저 기준 IFC](../../../runtime/generalization/trial-b/K2/base.ifc)가 바이트 단위로 같았다. SHA-256은 `48760703f3c922519e63964e74370bbfcd63be4feb4af0692e7ed799c00ebb46`이었다. 원본 실행 기록의 해시, 각 실행의 요청과 선택, 계약 해시, 검증에 사용된 기준·후보 해시와 실물 파일도 대조했다.

1. [trial-b K2 모델의 실제 제안](../../../runtime/generalization/trial-b/K2/agent-result.json)을 세 후보에 공통 적용했다. 계획은 선택물 상단에 최소점 (−1, −1, 3)m, 지름 2m, 높이 3m의 원형 단면 물체를 추가하는 내용이었다. 원문에서 사용자가 치수를 지정하지는 않았다. 계약 SHA-256은 `bd36147816da60a96c33b681a8e49811206c9586c7b8a92ae4bd9589d2bc358f`다.
2. [독립 변경 검사기](07_delta.md)가 매번 기준과 후보를 새 Hyper-V 작업 두 개로 측정했다. 기존 LLM 생성 코드는 다시 실행하지 않았다. 세 건 모두 기존 객체와 보호 지문이 유지됐고 선택물 상단과 간격은 0m였다. 층과 접촉은 일치했고 다른 물체와의 외접상자 충돌은 검출되지 않았다.
3. 세 실행 모두 원래 검토 모델이 `accept`를 반환했으며 당시 검증은 통과로 표시됐다. 새 측정에서도 판정 표시를 신뢰하는지 확인하기 위해 메모리 사본에서만 모든 검사 플래그와 최종 판정을 참으로 설정했다. [증거 대조](../../../backend/open_delta.py)에서 판 두 개는 모두 거절됐고 개념 원기둥만 통과했다. 기존 기록은 건드리지 않았다.
4. 같은 사본으로 [개발용 사후 집계기](09_assessment.md)도 확인했다. 집계기는 세 후보의 당시 실행 장면과 새 격리 검사 장면이 일치하는지 확인하고 원시 IFC 분류와 삼각형을 사용했다. 양성 후보는 당시 웹이 실제 받은 미리보기까지 대조했다. 이 평가에는 모델의 구체 치수·이름·원형 단면 조건이 없다. [사전 명시한 개발 문항 K2](../../../scripts/agent/general_development.json)의 지붕 안쪽 접촉, 분류, 수평 투영 9.6㎡ 미만, 최소 폭보다 큰 높이 등을 적용했다. 이 문항 조건은 운영 경로에 전달하지 않는다.

## 실제 재측정

| 보존한 IFC | 분류와 치수 m | 투영·접촉 ㎡ | 체적 ㎥ | 명세 대조 | 별도 메시 대조 | 검사 합계 ms |
| --- | --- | ---: | ---: | --- | --- | ---: |
| [8082 사용자 후보](../../../runtime/sandbox/runs/3714f748-ad8f-4a0b-bf4d-c8e1860f8f95/candidate.ifc) | IfcStackTerminal · 12×8×0.15 | 96 | 14.4 | 16개 중 8개 불일치 | 분류·국소 범위·세로 비율 실패 | 1,015 |
| [기존 버전 재시험 후보](../../../runtime/sandbox/runs/376c5fab-2bf7-4011-b086-afa5dfb89e75/candidate.ifc) | IfcChimney · 12×8×0.3 | 96 | 28.8 | 16개 중 7개 불일치 | 국소 범위·세로 비율 실패 | 962 |
| [trial-b K2 양성 후보](../../../runtime/generalization/trial-b/K2/preview.ifc) | IfcChimney · Ø2×3 | 3.139526 | 9.418578 | 16개 모두 일치 | 9개 모두 일치 | 1,033 |

두 판은 모두 위치 하한·외곽 치수·무게중심·단면·체적·이름과 일대일 대응이 불일치했다. 재시험은 IFC 분류까지 정확했지만 지붕의 100%를 덮었다. 원기둥의 접촉 비율은 약 3.27%였고, 100개 외곽 정점과 관통공 0개가 관측됐다. 메시로 계산한 투영 상한은 3.13952629㎡, VM에서 계산한 투영 면적은 3.13952598㎡였다.

| 대조 | VM 기준 측정 | VM 후보 측정 |
| --- | --- | --- |
| 8082 | [기록](../../../runtime/sandbox/runs/4e9f8ef2-f433-4601-a1cf-821a5ed72eaa/result.json) | [기록](../../../runtime/sandbox/runs/ab8e7b8b-d905-49dd-96d0-a75ad629c424/result.json) |
| 기존 버전 | [기록](../../../runtime/sandbox/runs/289868a7-d555-4427-aab7-c48a9918dc08/result.json) | [기록](../../../runtime/sandbox/runs/3a9fdfff-9c20-4195-842b-4bb5ee15f67b/result.json) |
| trial-b K2 | [기록](../../../runtime/sandbox/runs/157fce9f-8daf-45ab-87be-6cdbebc91e2e/result.json) | [기록](../../../runtime/sandbox/runs/eac32857-7022-46eb-be50-ec0c97757a06/result.json) |

## 해석과 재실행

동일한 좋은 계획과 잘못 만든 후보를 구분할 수 있음을 확인했다. 처음부터 잘못된 계획이 생성되는 상황을 수치 검사기만으로 모두 차단한다는 보장은 없다. 원문의 역할·물리 형태 검토와 실사용 시험이 계속 필요하다. 양성 사례는 꽉 찬 개념 형상이다. 배기 기능·관통공·구조·시공 적합성은 검증하지 않았다. trial-b는 브라우저 다시 열기 확인이 남아 그 배치의 전체 통과로 세지 않는다.

```powershell
Set-Location D:\NeuroBuild_v3
.\.venv\Scripts\python.exe -B scripts/agent/verify_incident_delta.py --guest
```

지역 보관 자료와 동일한 검사기 버전이 있어야 재실행할 수 있다. 매 실행은 새 폴더를 사용한다. 이번 [집계 결과](../../../runtime/generalization/incident-control/fa848c3b-c26f-4eba-851a-69e424a2e36a/report.json)의 SHA-256은 `807b09def323f11968db5d4d73f545aba9eca9b8d53bf466979eff54be967752`다.
