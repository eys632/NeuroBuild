# 연구 17 오프라인 검토 화면

같은 장면의 회전과 확대를 동기화하는 연구 13의 Three.js 화면, 검증된 삼각형 장면 자료와 연구 16의 봉인 대조 절차를 이어 쓴다. FastAPI와 작업실에 연결하지 않는다. HTML 한 파일에 보고서와 검토 데이터를 내장한다. 실제 IFC 원본이나 생성된 Python을 브라우저에서 실행하지 않는다. 내용은 실험 자료이며 운영 Revision에 반영할 수 없다.

## 실행과 검산

프로젝트 루트에서 다음 명령을 사용한다. 프로젝트에 이미 설치된 Node, esbuild, Three.js 및 로컬 브라우저가 필요하다. 검산에 원자료가 필요하므로 Git만 복제한 환경에서는 실행되지 않는다.

```powershell
.\.venv\Scripts\python.exe -B experiments/minimal17/viewer/model17.py archive-test
.\.venv\Scripts\python.exe -B experiments/minimal17/viewer/model17.py preview
.\.venv\Scripts\python.exe -B experiments/minimal17/viewer/model17.py build
.\.venv\Scripts\python.exe -B experiments/minimal17/viewer/model17.py check
```

- `archive-test`는 연구 16의 보고서·58회 주 실험과 연구 17의 대조 입력·수정·고정 후보를 일시적으로 표시한다. 연구 17의 대조 판정과 대화는 집계가 끝난 경우에만 읽는다. 주 실험 최종 결과에 포함하지 않는다.
- `preview`는 연구 17의 전 실험 봉인과 사후 집계가 끝나야 가능하다. 연구 16 문서로 미리 확인하며 임시 파일만 사용한다.
- `build`는 한국어 최종 보고서를 저장한 후 실행한다. `runtime/generalization/experiment17/viewer/index.html`과 `manifest.json`을 생성한다. 기존 내용과 다른 파일은 덮어쓰지 않는다. 보고서 해시는 화면 생성 후의 manifest에서 확인한다.
- `check`는 같은 입력에서 다시 빌드한 HTML과 저장본 및 manifest를 바이트로 대조한다. 브라우저에서 각 탭을 열고 3D 장면의 SHA-256, 후보 선택 및 검토 내용, 보조 실험·전달 감사와 보고서 원문을 비교한다. 화면 캡처는 `screens/`, 검산 결과는 `check.json`이다.

## 화면 읽기

보고서에는 회귀 29쌍과 새 개발 전이 6쌍을 구분한 비교표와 Markdown 원문이 있다. 설계 실행은 같은 조건의 다른 군으로 이동할 수 있으며 시도별로 원본과 후보, 허용 및 실제 변화, 측정값과 요구, 역할 진단과 반려·해제 근거를 확인한다. 대조쌍은 적합·미달 장면을 각각 원본과 비교한다. 고정 후보 탭은 과거 응답 재판정의 민감도 분석이다.

수정 탭은 별도 한 번 수정 실험이다. 좌우 장면은 수정 전후 후보로, 프로그램은 항상 원본에서 시작했다. 실측 오차는 해당 과제에서 정의한 관측값만 비교한다. D1은 별도 재구성이다. 대화 탭은 최초 입력, 실제 질문·답변·대화 재개 기록, 후보 판정과 미확인 항목을 구분한다. 전달 감사 탭은 주 실험의 모든 정상 전달 요청을 원문과 허용 범위, 독립 판정에 연결한다. 실제 시험에서 검토가 없으면 그대로 표시한다.
