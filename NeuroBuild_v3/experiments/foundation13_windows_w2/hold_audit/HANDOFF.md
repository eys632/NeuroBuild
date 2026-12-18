# 기초 연구 13 Windows W2 인계

**단일 실전 세션은 기술 중단으로 닫혔다.** 2026-12-18 KST. [보고서](../../../docs/foundations/13_windows_w2.md)와 [규약](../protocol.md)을 함께 확인한다. 이 인계는 새 실전 허가를 포함하지 않는다.

- 소스는 공식 저장소의 `NeuroBuild_v3/`다. 기존 독립 작업 폴더와 W1·기술 검증 폴더를 보존한다. 동결 커밋 `fdef98fe9102b947a030dd2a6c1593caea0c5843`, 세션 SHA-256 `7fa9244d983e934be9251ab9ef359be9357efd7075935947fc015996ef45eb7c`.
- 단일 적재 요청에 송신 기록과 서비스의 취소 기록이 있다. 응답 확정 0건, 적재 미확정 1건, 예비 생성 미전송 1건, 본시험 미전송 288건이다. 새 호출 가능 잔액으로 해석하지 않는다. W1 진입, 허가 재발급, 파일 교체·삭제, 자동 재개와 재송신을 하지 않는다.
- 감시가 System의 CUDA 신호를 전용 연산으로 귀속할 수 없어 중단했다. 자원 반환은 확인했다. 중단 후 실시한 별도 검사는 완료 원장과 구분한다. 장치 기술 검증의 합성 3회와 Ubuntu의 부분 성적은 본시험 밖이다.

## 재검토

원래의 비공개 자료가 보존된 소스 루트에서 다음 명령으로 원장과 관측을 검산한다. 모형 서비스와 GPU를 호출하지 않는다. 첫 생성 이후 기존 출력과 바이트가 다르면 중단한다. 공개 소스만으로는 실제 실행을 재구성할 수 없다.

```powershell
$folder = 'runtime\foundations\13_windows_w2'
.\.venv\Scripts\python.exe -I -B -X utf8 experiments\foundation13_windows_w2\hold_audit\audit.py
Get-FileHash -LiteralPath "$folder\review\index.html" -Algorithm SHA256
Get-FileHash -LiteralPath "$folder\evidence\W2_interrupted.zip" -Algorithm SHA256
Get-Content -LiteralPath "$folder\evidence\W2_interrupted.zip.sha256"
```

검산의 마지막 표 지문은 `c0a7cebeda4ccd024c15a7ca82d37371fb4d1b4867d381d0dae4d933d0403ec2`다. 화면은 `review/index.html`을 로컬에서 열어 확인한다. 중단 전용 화면은 생성 시 기존 파일 덮어쓰기를 금지한다. `hold-tables/`의 빈 판정과 실측값은 응답 부재를 뜻한다. 실전 재채점 결과는 없다.

ZIP에는 실전 원장, 전용 서비스의 관측과 반환, 동결 패킷과 코드, 배경 조사, 선행 기술 증거, 회귀 및 오프라인 검증 기록, 표와 화면을 보관한다. 파일별 목록은 `SHA256SUMS`다. 모델 가중치·설치 환경·캐시·사용자 자료는 포함하지 않는다. ZIP과 원자료를 Git에 추가하지 않는다.

## 이후 검토할 문제

동일 시간축에서 단명 자식의 생성·종료, 엔진 인스턴스 이탈과 GPU 활동을 대조할 수 있는지 조사한다. 외부 연산이나 출처 불명 활동을 허용하지 않는다. 별도 검증과 승인, 전송 불명 이력의 처리 규약과 새 사전 동결이 있기 전까지 추가 실전은 보류한다.
