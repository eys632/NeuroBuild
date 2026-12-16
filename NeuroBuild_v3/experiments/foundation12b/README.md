# 기초 연구 12b · 저장 응답의 사후 진단

[사전 규칙](protocol.md) · [결과표](../../docs/foundations/12b_results.md) · [기존 평가](../foundation12/protocol.md)

원래 평가는 보존한다. 이 코드는 기존 응답의 형식과 한 항목 변경의 영향을 조사한다. 모든 명령은 저장소의 소스 루트에서 실행한다. 외부 연결이나 장치가 필요 없다.

## 공개 자료로 할 수 있는 확인

```bash
/usr/bin/python3 -I -B -m unittest discover -s experiments/foundation12b -v
```

시험은 메모리의 합성 원장, 합성 제출, 공개 산식 및 기대값만 사용한다. 원장 연결과 변조, 따옴표 삽입 전후 바이트, 복수 누락, 보완 불가, 구문과 수치 실패의 분리, 대안의 중복과 허용오차 경계를 다룬다. 출력 본문을 실행하지 않는다. 추가 설치나 실전 기록에 대한 쓰기는 없다.

## 비공개 보관본을 가진 운영자의 재검산

연구 12 보관본이 온전하고 12b 규칙 지문이 이미 생성된 작업 공간에서 아래 순서로 확인한다. 공개 저장소만으로 실제 응답을 복구할 수 없다. 최초 규칙 커밋 직후에만 사용한 `seal`을 반복하지 않는다. 이미 생성된 결과물은 기존 바이트와 대조하며 덮어쓰지 않는다.

```bash
set -eu
umask 077
p=experiments/foundation12b
r=runtime/foundations/12b/s12b-20261217-p01
for phase in baseline derive first replay
do
    /usr/bin/python3 -I -B "$p/run12b.py" "$phase"
done
cmp "$r/first-judgments.json" "$r/replay-judgments.json"
cmp "$r/first-summary.json" "$r/replay-summary.json"
/usr/bin/python3 -I -B "$p/review12b.py"
(cd "$r" && sha256sum --check --strict *.sha256)
```

1. [판독기](archive_reader.py)가 파일을 읽기 전용으로 열고 전송 원장과 확정 근거, 동결 문서, 입력·응답·결과의 지문을 대조한다. 예전 실행기의 잠금이나 수집 기능은 호출하지 않는다.
2. [실행 순서](run12b.py)는 기준 커밋, 고정한 규칙 파일과 기존 평가 소스 변경 여부를 확인한다. 원채점 바이트가 일치해야 다음 단계로 간다. 규칙 커밋은 `51097b60e0e099b291b84caf1b1de9faf19b505b`이다. 최초 실행에서 이 커밋의 파일 목록과 각 지문을 별도로 고정했다.
3. [변환기](quote12b.py)는 본문·군·변수명만 입력받는다. 변환 대상 전부와 파생 본문이 고정된 뒤 [재채점과 집계](analysis12b.py)를 실행한다. 파생 판정의 요청·응답 지문은 원래 영수증을 가리키며, 본문 전후 지문은 별도 변환 목록에 있다.
4. [단일 변경 열거](alternatives.py)에서 원래 오답과 새 계산 가능 오답을 분리한다. 정렬 대안의 수치 검산이 양 끝 판정과 다르면 그 근거를 별도 필드에 남긴다. 재현 프로세스는 보완 전 본문에서 변환 목록까지 다시 만든다.
5. [비공개 내보내기](review12b.py)에서 두 결과와 원문 지문을 확인하고 원문을 텍스트로만 표시하는 HTML과 CSV를 만든다. 요청 CSV의 두 본문 열은 줄바꿈과 공백을 보존한 JSON 문자열이다. 삽입 목록은 원문 기준과 파생 본문 기준 모두 UTF-8 바이트의 0 기반 위치다. 상태표에는 공식·따옴표 보완·단일 변경이 별도 행으로 들어 있다.
