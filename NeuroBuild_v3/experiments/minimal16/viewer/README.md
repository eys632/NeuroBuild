# 연구 화면과 대조 방법

기존 실험 13의 로컬 메시 검증기와 동기식 Three.js 카메라, 프로젝트 안의 Node와 esbuild를 사용한다. 실행 중인 작업실, 데이터베이스, 모델, Hyper-V를 호출하지 않는다. IFC는 파일 SHA-256 검사에만 사용한다. 브라우저는 네트워크를 차단한 임시 Chrome 프로필에서 자체 포함 HTML을 연다.

프로젝트 루트에서 실험 16 원자료와 채점·집계가 준비되면 다음 순서로 실행한다.

```powershell
.\.venv\Scripts\python.exe -B -m experiments.minimal16.viewer.model16 build
.\.venv\Scripts\python.exe -B -m experiments.minimal16.viewer.model16 check
```

- 입력은 실험 16의 동결과 봉인, jobs, views, transfer, summary, evaluation, pairs, rules, comparison이다. 비교쌍마다 원본 해석과 독립 후보 검토를 원래 인덱스와 연결하고 지문, 권한 해석, 사전상태, 검토 조건, 전달 여부를 대조한다.
- runtime/generalization/experiment16/viewer/index.html은 오프라인 열람용이다. manifest.json에는 원본 파일과 화면 해시를 기록한다. 기존 파일을 다른 바이트로 덮어쓰지 않는다. check는 원자료로 재구성한 HTML 및 매니페스트의 해시를 검증한 뒤 모든 행의 원문·선택·상태·검토·장면 해시와 상세 내용을 브라우저 DOM에서 대조한다. 첫 대조쌍의 두 캔버스에 실제 색 차가 있는지도 검사한다. 렌더링 전수의 사람 육안 확인이나 설계 성능 평가는 별도다.
- 대조쌍 탭은 적합·미달 후보 또는 원본과 한 후보를 같은 카메라로 본다. 실험용 독립 기준과 각 경로의 판정을 분리했다. 설계 실행 탭은 원본·시도 좌표계를 유지하고, 선택하지 못한 시도도 볼 수 있다. 메시가 같은 개명도 IFC 해시와 원자료로 구분한다. 영상 색은 메시 변화를 나타내며 편집 권한의 증거로 사용하지 않는다.
- 개발 확인용 `archive-test`는 실험 15의 61건과 실험 16의 실측 대조쌍·규칙 결과만 사용한다. 임시 HTML을 닫고 archive-check-*.json에 결과를 남긴다. 초기 archive-check.json은 규칙 판정 연결 전의 화면 확인용이다. 이 수치는 실험 16의 실제 검토 및 생성 성과에서 제외한다.
