# 연구 9 보완 분석 1단계 재현

[사전 규약](protocol.md) · [결과와 한계](../../docs/foundations/09b_vocabulary.md)

저장 기록에 한정한 사후 진단이다. Python 표준 라이브러리로 동작한다. 모델, CAD, 서버, 추가 패키지나 과거 평가 모듈을 구동하지 않는다. Git에는 원자료와 새 요청 본문이 없으므로 합성 시험과 현장 검산을 구분한다.

## 합성 시험

소스 루트 `NeuroBuild_v3`에서 다음을 실행한다. 원 연구의 공개 계약 파일은 연구 9 완료 커밋의 바이트를 사용한다.

```bash
/usr/bin/python3 -B -m unittest discover -s experiments/foundation09b -p 'test_*09b.py'
```

합성 시험은 명사와 표지의 경계, 공백·중복 키·필드·축·단위·길이, 명령·식 차단, 요청과 응답 연결, 어휘 유지, 상한의 양쪽 조건, 키 대조와 측정·경계 해석을 확인한다. 기존 어휘와 축 상수는 지문이 일치하는 `contract09.py`의 리터럴에서만 읽는다.

## 현장 검산

`runtime/foundations/09`의 원 준비 ID는 `s09-20261215-p01`이고, 별도 분석 루트는 `runtime/foundations/09b/s09b-20261215-p01`이다. 두 보존본이 있는 환경에서만 아래 명령을 쓴다. 첫 명령은 분석 자료를 덮어쓰지 않고 분석 루트의 `tmp`에서 42개 파일을 재생성한 뒤 파일별 바이트 지문을 대조한다. 둘째 명령은 소스 루트 기준의 보완 자료 지문을 검사한다.

```bash
/usr/bin/python3 -B experiments/foundation09b/verify09b.py
sha256sum --check runtime/foundations/09b/s09b-20261215-p01/files.sha256
```

`verify09b.py`는 원본 `review/files.sha256`에서 사용하는 10개 표·자료만 대조한다. 원본 동결 자료와 체크포인트, 준비 당시 계획도 검사한다. 원자료가 빠진 경우 종합 검산에 성공했다고 표시하지 않는다. 원본 증거 ZIP과 형상 파일은 필요하지 않다.

|분석 코드|비공개 산출물과 읽는 법|
|---|---|
|`pairs09b.py`|`pairs/details.csv`의 키는 집단, 설계 과제, a/b, 시드로 맞춘 한 쌍이다. `by_bg.csv`와 `by_group.csv`는 전송 상태별·설계별 집계다.|
|`vocabulary09b.py`|`evaluate`는 원문, 공개 입력 이름, 출력 이름, 첫 응답만 받는다. `precommit`에 구현 전 규약과 전체 적용 전 판정기·합성 시험의 사본 및 지문이 있다.|
|`offline09b.py`|`offline/decisions.csv`는 72개 판정, `decisions.json`은 응답·원문 지문, 정의별 위치와 증거다. `start`부터 `stop` 전까지는 명칭, `word_stop` 전까지는 표지 포함 어절이다. `budget.json`과 `packets`는 2단계용 미전송 요청과 지문이다.|
|`initial09b.py`|`initial/cases.csv`는 신규 최초 실측 탈락의 저장 명령·실측·판단 한계다. `errors.csv`의 행 단위는 실패한 측정 항목이다.|
|`boundaries09b.py`|`boundaries/funnel.csv`와 `designs.csv`는 누적 통과, `boundaries.csv`는 경계별 입력·조건, `accepted.csv`는 오수락 편집, `boundary_counts.csv`는 설계 수와 횟수의 대조다.|
|`summary09b.py`|`analysis/paired.csv`는 시드별 양쪽 의도, `groups.csv`는 설계별 실적과 상한, `totals.csv`는 집단별 합계, `summary.json`은 중복 사유와 시간 추정이다.|
|`verify09b.py`|`verification.json`은 검산 당시 입력 및 재생성한 42개 파생 파일의 지문이다.|

원본 수집 파일은 0부터, 표의 `slot`과 후속 본문 파일 번호는 1부터 센다. 따라서 원래 BG가 표에서 슬롯 n이면 그 직전 BR의 원본 파일 번호는 n−2다. 매번 키와 순서, 지문도 대조한다. 원래 BR 사용자 메시지와 검증한 공통 G2 시스템 메시지를 이용한다. 새로 붙이는 부분은 원래 계약의 추가 입력 구분선과 d, e 순서의 정의뿐이다. `expressions`를 전달하지 않는다. 전체 JSON 직렬화는 UTF-8, 한글 유지, 구분자 사이 공백이나 끝 줄바꿈 없이 원래 필드 순서를 유지한다.

이 디렉터리에는 전송 진입점이 없다. `offline/budget.json`은 재개 시 검증할 계획이며 2단계의 전송 원장 역할을 하지 않는다. 실제 실행은 새 단독 일정과 사용자 지시가 모두 있어야 가능하다.
