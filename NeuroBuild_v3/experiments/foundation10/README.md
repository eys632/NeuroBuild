# 연구 10 준비 · 한 축의 위치 계산

[결과와 한계](../../docs/foundations/10_axis_placement.md) · [과제 작성 전 사전 규약](protocol.md)

표준 라이브러리만 쓰는 Linux 오프라인 검산이다. 실제 평가 과제, 모델 클라이언트, 실행 서비스, CAD 작업과 운영 연동은 들어 있지 않다. 준비 단계의 생성 및 장치 확인 예산은 0회다. 명령은 구현 소스 루트에서 실행한다.

## 공개 자료만으로 검증하기

```sh
set -eu
umask 077
F=experiments/foundation10
mkdir -p runtime/foundations/10
RUN=$(mktemp -d -p "$PWD/runtime/foundations/10" verify.XXXXXXXX)
mkdir "$RUN/tmp"
export TMPDIR="$RUN/tmp" PYTHONDONTWRITEBYTECODE=1
/usr/bin/python3 -B -m unittest discover -s "$F" -p 'test_*10.py' -v
/usr/bin/python3 -B "$F/prepare10.py" mocks > "$RUN/mocks.json"
/usr/bin/python3 -B "$F/prepare10.py" seal > "$RUN/prepared.json"
sha256sum "$RUN/mocks.json" "$RUN/prepared.json"
```

기존 원장이나 실행 결과를 덮어쓰지 않도록 새 검산 디렉터리를 쓴다. 잠금 시험은 지정한 구조의 임시 디렉터리가 필요하다. 생략된 시험이 없는지 확인한다. 연구 9의 순수 자료 언어와 요청 생성기만 기존 호환 계층에서 불러온다. 과거 수집·실행 명령을 호출하지 않는다.

|검산 대상|SHA-256|
|---|---|
|형식 전용 모의 입력 묶음|`aa272fd8ecdadafd021c824c8a29d5e79d92bfaa7fa1ade4dcb1dfecea02d5d2`|
|슬롯 순서와 모의 입력 연결|`aa776f37cf09c806fc5ff32e38ceb479b288309fe6b5e1c29bcb92f01cdb6a88`|
|준비 동결본 `prepared.json`|`abac4a888a5326ba95bc917b7ff68bfcb96860dbdc48f3b3ea318bb7f1efb286`|

준비 동결본은 UTF-8, 개행 없는 압축 JSON이다. 연산·언어·메시지·순서·원장·검사·규약과 의존 파일 26개의 경로별 SHA-256, 모델 설정과 모의 본문 지문을 포함한다. 입력 예시와 규약을 바꾸면 지문이 달라진다. 보고서·이 안내와 과거 자료 감사 프로그램은 연구 10의 생성 조건과 독립적이어서 별도 파일 지문으로 관리한다. 실제 과제 동결은 추후 이 준비 지문을 부모로 삼아 별도로 수행한다.

`mocks.json`에는 입력 형식 확인을 위해 같은 자리표시자를 반복한 12개 템플릿과 96개의 빈 배정이 있다. 동일한 바이트가 반복되므로 이 파일을 실제 전송 원장에 넣지 않는다. 실제 실행을 시작하는 명령은 없다.

## 모듈과 검증 경계

|파일|역할|
|---|---|
|`axis10.py`|`compile_axis(text, inputs, outputs, trace)`가 기존 F2 명령을 반환한다. `inspect_edit(rows, trace, inputs)`가 각 상태의 정의역·산술·비교와 확인 가능한 명령 크기를 검사한다.|
|`forms10.py`|자연어·계산 진단의 허용 입력, 고정 메시지, 모의 본문, 공통 수치 대입과 수기 역산 검사|
|`design10.py`|순서가 고정된 `schedule()`, 누락·중복·엉뚱한 판정을 거부하는 `summarize(rows)`와 비교별 `summarize_study`|
|`ledger10.py`|로그 순서, 예약 시 소진, 영수증, 디렉터리 잠금과 체인 지문을 검증하는 로컬 시제품|
|`prepare10.py`|모의 본문 또는 준비 지문 자료를 표준 출력으로만 제공|
|`history10.py`, `examples10.py`|기존 비공개 기록이 있는 환경에서만 키·근거·관측을 사후 검산한다. 과제별 분기는 이 검산 전용이다.|

산식에 대한 새 연산은 고정 명세 외의 정보를 받지 않는다. `trace`와 해당 F2를 짝으로 유지한다. `trace.map`의 `path`는 원 입력, `f2`와 `uses`는 펼친 명령과 소비 경로다. `placements`의 `connection`은 출력 연결·비교 전용·미사용·해석 불가다. 크기 대조 결과 `spans`가 비어 있거나 `size_match`가 null이면 비교할 수 없는 경우다. 명령에서 크기가 맞아도 실제 입체가 맞는다는 보장은 없다.

진단에서는 `probe`에 동일한 축과 공개 입력을 넣는다. `compare_probe`가 독립 수기표와 비교한다. `Problem.stage == "relation"`은 다른 축으로 옮긴 명시적 전사 오류다. 첫 실패와 모든 상태별 근거를 보존하고 의도까지 판별할 수 없을 때는 미확정으로 둔다.

## 기존 보존본이 있을 때만 하는 대조

위 환경의 새 `RUN` 폴더에서 다음을 수행한다. 비공개 자료가 없으면 이 절차는 실행할 수 없으며 공개 합성 시험으로 과거 수치를 재현했다고 주장할 수 없다.

```sh
/usr/bin/python3 -B "$F/history10.py" "$RUN/history"
PYTHONPATH="$F" /usr/bin/python3 -B -c 'import json, examples10; print(json.dumps(examples10.check(), ensure_ascii=False, indent=2))' > "$RUN/examples.json"
```

`original_initial.csv`는 원 연구 62행의 오류 표지·원장 연결·관측 근거, `shared_D.csv`는 두 의도가 공유하는 D의 형상 응답, `new_A_B_prime.csv`는 72행의 최초 단계·실패 이유·관측 가능성과 응답 출처다. `aligned.csv`와 `paired.csv`는 개별·짝 비교, `summary.json`은 집계, `inputs.csv`는 읽은 과거 자료 지문이다. `examples10.check()`는 별도의 여덟 사례에서 최초와 연속 편집을 대조한다. 저장 결과물에는 사적인 근거가 있으므로 공개하지 않는다.
