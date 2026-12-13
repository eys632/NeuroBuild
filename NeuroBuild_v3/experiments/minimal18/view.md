# 독립 검토용 HTML

로컬 연구 전용이다. 본시험 141건의 봉인과 사후 평가, 권한 감사, 단회 수정과 반례 비교 집계 뒤에 작성한다. 라이브 작업실, FastAPI, 운영 DB에 접속하지 않는다. 기존 로컬 Node, esbuild, Three.js, Chrome이 필요하다.

~~~powershell
.\.venv\Scripts\python.exe -B -m experiments.minimal18.view archive-test
.\.venv\Scripts\python.exe -B -m experiments.minimal18.view preview
.\.venv\Scripts\python.exe -B -m experiments.minimal18.view build
.\.venv\Scripts\python.exe -B -m experiments.minimal18.view check
.\.venv\Scripts\python.exe -B -m experiments.minimal18.recount runtime/generalization/experiment18/review/index.html
~~~

- archive-test는 이전 연구 17의 이미 봉인된 공개 개발 기록만 불러와 검토 화면을 점검한다. 18의 실험 성과나 최종 화면 검증으로 세지 않는다.
- preview는 임시 파일에서 실제 18 기록의 연결과 일부 화면을 점검한다. build는 로컬 review/index.html 및 manifest.json을 새로 저장한다. 다른 내용으로 기존 파일을 덮어쓰지 않는다.
- check는 동일 원본에서 다시 생성한 HTML과 파일 해시를 대조한다. 로컬 브라우저에서 각 요청과 각 제출의 실제 장면 ID를 대조하고 데스크톱·모바일 화면과 오류 여부를 저장한다. 브라우저 샌드박스나 네트워크 격리 증명은 이 화면 시험으로 대신하지 않는다.
- JSON에는 본시험, 단회 수정, 반례 원행과 상세 근거, 파일 해시, 원문, 코드, 실제 VM 검증 장면, 검산 방법이 포함된다. 뷰어는 IFC를 열거나 설계 코드를 실행하지 않는다. 자료를 외부로 전송하지 않는다. 기록에는 실제 연구 정보가 있으므로 Git에 추가하지 않는다.

본시험 탭의 각 요청은 기준·W·G·T 4개 장면을 같은 시점으로 표시한다. 후보 드롭다운은 선택된 제출을 우선하고, 선택이 없으면 가장 최근 유효 후보를 먼저 보여 준다. 선택·전달 여부는 별도 표에 표시한다. IFC가 없는 제출은 빈 장면으로 남긴다. 공간 도구 호출 신호는 코드와 작업 표준 출력의 기록이며 독립 측정과 구별한다.

단회 수정 탭은 같은 최초 실패와 두 수정 결과를 나란히 놓는다. 반례 탭은 양성·단일 위반의 차이와 각 검토기 판정을 보존한다. 검산 방법 탭에서 숫자의 분모, 필드 정의와 Python 원문을 볼 수 있다. 로컬의 신뢰된 recount 모듈이 HTML 안의 세 원행 목록과 독립적으로 다시 계산한 집계를 원본 JSON과 대조한다. HTML에서 임의 코드를 가져와 실행하는 동작은 없다.
