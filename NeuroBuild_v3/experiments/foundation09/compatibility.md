# 연구 8 공개 입력 호환성

소스 루트에서 다음 명령을 실행한다. 저장 옵션은 동일한 근거 파일을 재확인할 수 있으며 다른 내용으로 교체하지 않는다.

```sh
python3 -B experiments/foundation09/audit08.py --save
python3 -B experiments/foundation09/test_audit08.py -v
```

## 검산한 범위

기준 커밋 `43a81c40ca497053efd29204907b237ef4865c0f`의 연구 8 `sampling.blocks`와
`sampling.payload`에 공개 과제를 넣어 54블록을 순서대로 구성했다.
`disclosure8.user_text`가 별도로 구성한 사용자 발화와 `request`의 옵션을 붙여
각 본문을 `disclosure8.encode`로 직렬화했다. 양쪽 바이트, 5가지 시스템 메시지 지문,
각 집단의 순서 빈도, 요청 상한과 전체 지문이 일치했다.

|지표|결과|
|---|---|
|고유 본문|378개. R0 108, R1 108, G0·G1·G2 각 54|
|PLAN|`b153a905dd22f3cf393a1deb2794fceec430e435e987b398d533c5d57fb60fa5`|
|PACKETS|`79d108e2d40a8fc33f3c33c79fe285ba5469406e318b7c28d853e21512e0724e`|
|연구 9 기존군 D|두 원문에서 각각 생성한 D 본문이 같고 6쌍 × 3시드 모두 연구 8 G2와 동일|
|모델 전송 및 과거 응답 재현|각 0회|

`runtime/foundations/09/audit08/verified.json`에 위 지문과 D의 개별 요청 지문을 남긴다.
이 대조는 계획 본문 기준이다. 본시험 뒤에는 실제 전송한 기존군 D 본문 18개를
`{(group, seed): bytes}`로 모아 `audit08.check_d`로 다시 대조한다.

[연구 8 공개 보고서](../../docs/foundations/08_compilation.md)의 집단별 분포로 재집계했다.
원본 CSV는 이 서버에 없었다. R0G0 → R0G2의 두 의도 동시 성공은 기존 6에서 6→10, 기존 7에서
0→3, 신규 8에서 3→8로 합계 9→21/54이다. 한 번 이상 성공한 종류는 3→8/18이다.
신규 개별 실패 15건 중 기준식만·기준 형상만·어느 하나라도·둘 다 교체해야 회복한 수는
R0G2에서 5·9·0·1, R1G2에서 5·6·0·4다.

## 실행 의존성의 분리

- 연구 4 `process.py`는 FreeCAD 전용 python.exe와 DLL 디렉터리, kernel32 Job Object,
  SystemRoot와 CREATE_NO_WINDOW, NTFS 재분석 지점 검사를 이용한다.
  연구 9는 이 모듈을 가져오지 않는다. `fresh_bench()`가 만든 연구 4 상태 전이기는
  연구 9의 Linux 작업 함수를 지정하기 전까지 CAD 실행을 차단한다.
- 연구 5 `core.py`는 연구 4의 기존 클라이언트 주소를 변경한다.
  연구 7 `common7.py`와 연구 8 `base8.py`는 모듈 검색 경로와 작업 폴더를 바꾼다.
  `compat09.py`는 별도 이름 공간에서 허용한 의존성만 연결한다. 과거 클라이언트와
  실행 경로 설정을 가져오지 않고 원래의 R0, G2, F2 코드를 사용한다.
- 연구 6 `transport.call`은 연결 거부를 다시 시도할 수 있다. 연구 9 어댑터는
  이 함수와 과거 송수신 함수를 차단하고 본문 구성·직렬화·응답 파싱만 남긴다.
  `sampling.freeze`와 `disclosure8.audit_requests` 역시 차단한다.
- 연구 6·7의 동결 JSON과 8의 실제 수신 기록·독립 재개방 결과·증거 ZIP은 과거 수집 상태와
  응답별 판정을 재현하려는 경우에 필요하다. 연구 9의 입력 검산에는 사용하지 않았다.
