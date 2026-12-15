# 연구 10 · 예비 요청 중단 기록의 오프라인 검산

[한국어 결과 보고서](../../docs/foundations/10_pilot_stop.md) · [동결 규약](../foundation10/protocol.md)

이 폴더는 최초 탐색 실패와 첫 복구 창의 전송 후 중단을 구분한다. 실험 재개·생성·장치 질의·CAD 실행·원장 해소 명령은 제공하지 않는다. 수신되지 않은 예비 응답과 미시도 본시험 배정을 결과로 채우지 않는다.

## 공개 자료로 하는 시험

Linux에서 구현 소스 루트를 작업 디렉터리로 쓴다. 표준 라이브러리와 같은 커밋의 연구 모듈을 사용한다. 모의 파일은 전용 임시 폴더에만 쓴다.

```sh
set -eu
umask 077
N=experiments/foundation10_results
/usr/bin/python3 -I -B -m unittest discover -s "$N" -p 'test_*.py' -v
```

장치 표본과 계보 단서, 누락·재사용·교차 점유, 예약과 영수증, 분모·결측, 수기 대조, HTML의 교정 전용 표시, 압축본의 변조·덮어쓰기 방지를 검사한다. 이 시험은 실제 장치나 모델의 성능을 측정하지 않는다.

## 비공개 자료에서 다시 산출하기

기존 구현 장비에 보존한 실행 폴더와 해당 버전의 호스트 어댑터가 필요하다. `RID`는 비공개 인수인계에 있는 원래 실행 ID다. 아래에서는 결과 폴더 이름에만 현재 시각을 사용한다. 동결된 폴더에는 쓰지 않는다.

```sh
set -eu
umask 077
N=experiments/foundation10_results
R="$PWD/runtime/foundations/10/$RID"
D="$R/analysis-$(TZ=Asia/Seoul date +%Y%m%d-%H%M%S)"
mkdir -m 700 "$D"
/usr/bin/python3 -I -B "$N/pilot_stop.py" --run "$R" --out "$D/tables"
/usr/bin/python3 -I -B "$N/devices10.py" --root "$R/phase2" --out "$D/device"
/usr/bin/python3 -I -B "$N/view_controls.py" --out "$D/controls"
```

- `pilot_stop.py`는 최초 증거와 첫 복구 종료 기록을 인증하고 보류 키가 예비인지 검사한다. 원래 읽기 함수로 요청 지문·독립 원장 체인·예약과 영수증을 대조한다. `tables/audit.json`에 클라이언트의 전송과 수신 상태, `assignments.csv`에 96개 배정, `groups.csv`에 군별 분모, `comparisons.csv`에 의도별·두 의도별·종류 제외·진단 비교 단위를 보존한다. `hand_controls.csv`는 모델을 호출하지 않고 수기표에 대조한 20개 상태다.
- `devices10.py`는 각 서비스와 창의 시각·소유권·감시·반환을 맞춘다. `devices.json`, `device_requests.csv`와 `device_samples.csv`를 출력한다. 첫 시도의 전송 전 행은 실제 호출에 포함하지 않는다. 두 번째 시도의 원시 표본 중 17개는 같은 연속 표본에 대응하므로 중복 합산하지 않는다.
- `view_controls.py`는 지문으로 확인한 기존 교정 HTML에서 저장 형상과 실측값을 유지하며 기준 대비 결함 보기와 중단 표시를 추가한다. `controls/calibration_only.html`은 로컬 파일로 열 수 있다. 본시험 응답·성적이 섞이거나 형상 근거가 빠지면 생성을 거부한다.
- 별도 보존된 `experiments/foundation10_report/calibration10.py`가 있는 환경에서는 `--root "$R/phase2" --out "$D/calibration"`으로 교정 저장 증거를 검산한다. 기존 실험 파일을 다시 생성하지 않는다.

## 비공개 증거 묶음

`ORIGINAL_ANALYSIS`는 앞에서 만든 재검산 폴더가 아닌, 인수인계에 기록된 실제 분석 폴더의 절대 경로를 가리킨다. 원본 실행 자료 및 보고서·코드를 생성 당시 버전으로 유지한 상태에서 다음 명령으로 검증한다.

```sh
/usr/bin/python3 -I -B "$N/evidence_zip.py" --analysis "$ORIGINAL_ANALYSIS"
(cd "$ORIGINAL_ANALYSIS" && sha256sum --check --strict study10-pilot-stop.zip.sha256)
```

새 묶음이 처음 필요할 때만 `--create`를 붙인다. 이미 존재하는 ZIP이나 지문을 덮어쓰지 않는다. 검산은 압축을 풀지 않고 모든 구성원의 이름·개수·CRC·SHA-256과 원본 바이트를 대조한다. 압축본에는 동결 입력, 교정 BREP와 검증 기록, 원장·서비스·창 증거, 중단 분석, 격리 브라우저 검증 결과와 선별된 회귀 기록이 들어 있다. 서비스 홈·비밀키·캐시·모델·브라우저 프로필·기존 ZIP은 제외한다. 압축본·CSV·화면과 검사 출력은 비공개로 유지한다.
