# 실험 13 사후 분석 보조 도구

[실험 본체](../minimal13/README.md)와 독립된 경로다. 신규 설계 실행을 모두 닫은 뒤 원자료를 검산하는 용도다. 평가기와 선택기, 원점수를 수정하지 않는다. 프로젝트 루트에서 실행한다.

```powershell
$py = '.\.venv\Scripts\python.exe'
& $py -B experiments/analysis13/supplement.py primary
& $py -B experiments/analysis13/supplement.py secondary
& $py -B experiments/analysis13/audit.py
```

* supplement는 같은 봉인된 궤적의 후보를 마지막 제출로 제한한 경우와 이전 제출까지 포함한 경우를 대조한다. 첫 제출 요청 본문과 응답의 일치, 실측 후 소요, 유사 형상, 경로와 조사 행동도 기록한다.
* audit는 마지막 유효 IFC와 마지막 제출, 실제 후속 호출과 모델의 검토 행동, 실측 실패시 누락된 VM 시간과 호출 건수를 대조한다. 같은 오류의 반복은 동일한 이력 분류와 오류 상태에서 확인한다. 후보 수집 시각 이후에도 필요한 측정이 있으므로 이후 경과가 곧 낭비는 아니다.
* diagnostic은 직렬화가 실패한 건의 진단 전용이다. 동일 증거가 이미 존재하면 덮어쓰지 않는다. 별도 복제본과 격리 확인이 준비된 경우에만 `diagnostic.py <실행 키> <직전 동일 원본 실측 VM UUID>`로 수행한다. 게스트에서 동일 측정의 비유한 필드 위치를 기록한다. 수치나 판정을 고쳐 성공으로 바꾸지 않는다. 실제 재현 프로그램과 로그는 로컬 diagnostic 폴더에 있다.

실험 시점의 증거 폴더에는 해당 위치를 기준으로 경로를 계산한 동일 스크립트 사본이 있다. 실행에 쓰인 SQLite, IFC, 공개 모델 응답과 화면은 로컬 전용이다.
