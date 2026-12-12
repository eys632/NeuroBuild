# 최소 Agent 실험 13 재현

기존 Hyper-V 게스트 및 격리 증명, 로컬 모델 2개, 저장된 실험 11·12 원자료가 필요하다. 저장소 루트의 프로젝트 가상환경에서 수행한다. runtime/generalization/experiment13은 비공개다. 원자료를 덮어쓰지 않는다. 새 실험은 별도 복제본에 동일한 inputs.json, base.ifc, preflight.json을 준비한 뒤 진행한다. 전용 운영 엔드포인트나 배포 기능은 없다.

```powershell
$py = '.\.venv\Scripts\python.exe'
& $py -B experiments/minimal13/forensic.py --check
& $py -B -m experiments.minimal13.remeasure
& $py -B -m experiments.minimal13.replay
& $py -B -m experiments.minimal13.replay_score
& $py -B -m experiments.minimal13.test_safety
& $py -B -m experiments.minimal13.evaluate --check-archive
& $py -B -m experiments.minimal13.study freeze
& $py -B -m experiments.minimal13.evaluate --base-only
& $py -B -m experiments.minimal13.study primary
& $py -B -m experiments.minimal13.evaluate --arms ABCD
& $py -B -m experiments.minimal13.aggregate --arms ABCD
# 30B 결과를 먼저 검토한다.
& $py -B -m experiments.minimal13.study secondary
& $py -B -m experiments.minimal13.evaluate
& $py -B -m experiments.minimal13.aggregate
& $py -B -m experiments.minimal13.study check
```

[사전 규약](criteria.md)과 [오프라인 화면](viewer/README.md)을 참조한다. 원자료 없는 최초 분석은 forensic.py의 --check를 생략한다. 재판단 입력과 채점의 경계를 유지한다. 재판단은 기존 기록과 새 응답을 구분하고, 사후 채점 전에 blind.json을 고정한다. 신규 설계는 모델 설정과 파일 해시가 일치할 때만 진행하며 미완료 상태의 실행은 자동 재시작하지 않는다. study check는 현재 격리 증명도 확인하므로 유효기간 후에는 별도 재확인이 필요하다.
