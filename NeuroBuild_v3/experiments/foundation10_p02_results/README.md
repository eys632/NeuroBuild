# 연구 10 p02 저장 결과 검산과 오프라인 검토

[최종 보고서](../../docs/foundations/10_results.md) · [사전 규약](../foundation10/protocol.md) · [실행 규약](../foundation10_p02/protocol.md)

여기 있는 도구는 완료된 p02 결과만 다룬다. 모델 서비스, 추론 또는 CAD 작업을 시작하지 않는다. 실험 원장, 원문·원응답, 도면과 장치 자료는 비공개다. 공개 소스만 있는 환경에서는 합성 시험을 실행할 수 있다. 실제 자료 검산에는 기존 로컬 증거와 실행 시점의 소스가 필요하다. 모든 예는 소스 루트 기준이다.

## 검토 화면 열기

전달받은 `review10.html`을 브라우저로 직접 연다. 한 파일에 화면 코드, 글과 저장 형상의 표시 자료를 포함했다. 서버·외부 네트워크·GPU가 필요 없다. 원응답이 포함된 파일이라 공개 게시하지 않는다.

- 왼쪽 설계 목록에서 종류·시드와 회복·손실을 고른다. 회복은 같은 요청에서 연산 제공만 통과한 경우다. 이번 자연어 비교에는 회복이 없고 손실이 4건이다.
- 두 방식, 최초와 편집, 직전과 편집, 두 의도를 전환한다. 드래그로 회전하고 휠로 확대한다. 두 창의 시점과 배율을 함께 바꿀 수 있다. 기대 형상 윤곽을 켜고 좌표·실측 오차와 판정 근거를 대조한다.
- 첫 화면의 차음판 b·101에서 최초와 첫 변수 변경을 오가며 기준점 누락을 확인한다. 배수로 b·101 직접 작성의 측면에서는 절삭 방향을 확인한다. 원문에 있는 연산 표기와 규약에 맞는 선택 판정은 별도로 표시한다.
- 계산 진단은 상단에서 연다. 12쌍의 지정 관계와 수치 응답, 다섯 상태의 기대값·계산값·편차를 비교한다. 진단은 형상을 생성하지 않았다.

실측이 있는 474상태는 저장된 BREP의 지문과 독립 관측 결과를 확인한 뒤 평면 직교 면의 경계를 삼각형으로 나눠 표시한다. 저장 자료가 없는 606상태는 실패·거부·미도달에 따른 설명을 표시한다. 기대 형상이나 비교 화면의 삼각형을 채점에 사용하지 않는다. 생성 과정은 지문을 확인한 기존 비공개 `foundation10_report` 읽기 모듈 두 개와 연구 9의 캔버스 렌더러를 사용한다. 완성된 HTML은 별도 모듈을 요구하지 않는다.

## 검산 명령

```sh
umask 077
D=experiments/foundation10_p02_results
O=runtime/foundations/10/s10-20261216-p02/operations
/usr/bin/python3 -I -B -m unittest discover -s "$D" -p 'test_*.py'
/usr/bin/python3 -I -B "$D/verify_p02.py"
/usr/bin/python3 -I -B "$D/relations.py" | cmp - "$O/relations.json"
/usr/bin/python3 -I -B "$D/resource_audit.py" | cmp - "$O/resources.json"
/usr/bin/python3 -I -B "$D/view_p02.py"
```

- `verify_p02.py`가 영수증과 지문을 대조하고 두 채점의 근거에서 지표를 다시 구성한다. `operations/tables/`의 CSV는 UTF-8 BOM 형식이다. 기존 파일이 있으면 바이트가 일치해야 한다.
- `requests.csv`는 96건의 판정, `states.csv`는 자연어 1,080상태, `comparison.csv`와 `matched.csv`는 지표와 짝별 결과다. `costs.csv`, `boundaries.csv`, `failures.csv`, `diagnostic.csv`, `place.csv`는 비용·거부·실패·진단·연산별 근거다. 이번 자연어에서는 유효한 연산이 없어 마지막 표에 자료 행이 없다. `verification.json`에 표별 행 수와 지문을 남겼다.
- `relations.py`는 위치 구간, 원문 표기와 공식 선택의 차이, 직접식의 숫자 고정 여부 및 편집별 역산 근거를 별도로 집계한다. 식을 실행하거나 판정을 바꾸지 않는다.
- `resource_audit.py`는 저장된 단조 시각, 장치·PID 종료 증거, CAD 작업별 입출력과 보조 호스트 표본을 읽는다. 개별 POST 대기 구간의 양의 표본 수와 예비 통과 조건을 구분한다.
- `view_p02_browser.py`는 기존 격리 도구와 로컬 Chromium 계열 브라우저가 있는 환경에서만 별도로 실행한다. 네트워크와 GPU를 차단하고 크기별 표시, 조작, 필터 및 상태를 확인한다. 브라우저 검사는 렌더링과 연결된 자료의 검증에 한정한다.

## 증거 ZIP 대조

기존 비공개 자료가 모두 있는 환경에서 아래 명령이 ZIP의 항목별 내용·목록·교정 지문·외부 SHA-256을 검증한다. 최초 생성 시에만 `--create`를 추가했다. 기존 ZIP과 지문 파일을 덮어쓰지 않는다. 생성 시점 이후 코드가 바뀌었다면 당시 소스와 대조해야 한다.

```sh
/usr/bin/python3 -I -B "$D/pack.py" --report docs/foundations/10_results.md \
  --extra review10.html --extra resources.json --extra relations.json \
  --extra after.json --extra final-inspect.json --extra result-tests.log \
  --extra viewer-evidence/result.json --extra viewer-evidence/1440.png \
  --extra viewer-evidence/390.png --extra viewer-evidence/expected.png \
  --extra viewer-evidence/diagnostics.png
(cd "$O" && sha256sum --check study10-p02.zip.sha256)
```

ZIP은 원자료를 포함한 비공개 보관본이다. 내부 `SHA256SUMS`에 항목별 지문을 기록한다. 서비스 홈·캐시·임시 폴더, 모델 파일, 비공개 설정과 브라우저 프로필은 포함하지 않는다. ZIP 외부 지문은 별도 파일로 보존한다.
