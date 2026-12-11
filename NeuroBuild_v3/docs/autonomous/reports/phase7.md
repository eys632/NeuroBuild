# Phase 7 · 기록 재사용과 운영 · pass

187건의 과거 기록을 이용한 검색, 취소·저장 장애·동시 승인·재기동과 DB 복원, [실행기](../../../scripts/agent/studio.cmd) 정상 기동·종료·재기동을 확인했다. [운영 안내](../OPERATIONS.md) · [최종 대조](final_integration.md). VM 전체 복원은 시험하지 않았다.

[검색 도구](../../../scripts/agent/cases.py)가 종료된 합성 개발 배치의 원본·코드·후보·검증 증거를 다시 대조한다. 한 건이라도 불일치하는 배치는 색인 생성을 중단한다. 운영·웹 프로젝트 및 비공개 평가, 미완료 배치는 색인에서 제외한다. 작업 요약과 실패 검사명, 실행 시간, 결과·모델·도구·연산 SHA-256을 색인에 저장하며 결과 해시가 달라지면 새 색인 파일을 만든다. 파일명 해시는 변조를 발견하는 대조값이다. 별도 전자서명은 없다.

기록에서 비슷한 요청의 성공과 실패를 나누어 보고 [기본 연산 문서](../../../backend/operation_guide.py)도 검색한다. 이 문서는 실제 수정 요청에도 사용된다. 과거 코드는 실행 도구에 자동 등록하지 않는다. 도구 승격에는 다른 입력과 보안·회귀 검증 후 관리자 승인이 필요하다. 웹과 모델에는 로컬 사례 검색·관리 권한이 없다.

49건 재검사와 색인 생성 156.54ms, 같은 '지붕 이동' 검색 1.20ms 및 0.70ms. 두 검색에서 같은 성공·실패 작업과 월드 이동 시 회전 보존 설명을 얻었다. [측정](../../../runtime/autonomous/casebook-5fdfbc95e23e4e47a743acce84712289.json)

```powershell
.\.venv\Scripts\python.exe -B scripts/agent/cases.py '지붕 이동' --refresh
.\.venv\Scripts\python.exe -B scripts/agent/cases.py '지붕 이동'
```

[실제 격리 재시험](../../../runtime/sandbox/phase1-smoke-20261211-202221-6773cbee.json)은 기존 업로드 처리 경로도 VM으로 옮긴 뒤 통과했다. [운영 절차](../OPERATIONS.md) · [백엔드 시험](web_backend.md)

[데이터 보존 대조](../../../runtime/autonomous/preservation-6ef31b9966f7488eb36e070fa4425d51.json)에서 Phase 2 백업 전 파일 873건과 기존 실행 증거 785건, 운영 DB 전체 논리 해시 및 IFC 바이트를 다시 확인했다. `.venv\Scripts\python.exe -B scripts/agent/verify_baseline.py`로 재현한다. 운영 서비스에 사용자 저장이 일어났을 경우 정상 변경도 차이로 보고한다. 손상으로 단정하거나 자동 복원하지 않는다. [회귀 66건](../../../runtime/autonomous/tests-20261212-052556.log) · [빌드](../../../runtime/autonomous/build-20261212-052556.log)

[첫 13개 종료 배치 대조](../../../runtime/autonomous/comparison-8eb3ca45f743407c9f0a052517965fff.md)에서 종료 건수와 감사 불일치 0건을 확인했다. 4B 단독 자유 형식은 평균 23.15초에 2/15 통과, 구조화 제출 101 선별군은 6.23초에 0/5다. 4B 기본 연산+수정은 12.58초에 2/5, 검토까지 추가하면 14.55초에 2/5다. 처리 시간이 짧아진 원인에는 짧은 실패 응답도 포함된다. 조회 정보를 작업 내부에서 캐시하고, 검토가 필요한 경우 최초 기획을 객체 요약 직후로 배치해 설계 모델의 조회·코드 생성 사이에 모델을 교체하지 않는다. 결과와 부정 대조는 따로 기록한다. 첫 측정 시 자동 실험 폴더 236,918,469바이트, 게스트 실행 증거 5,882,944바이트다. 근거 파일은 지우지 않았다.

[설정 실패와 복귀](../../../runtime/autonomous/recovery-7f0b03f40b7d410eabfd29c28a6fdc9e.json)는 실제 작업실 상태 명령을 서로 다른 자식 프로세스에서 실행했다. 허가되지 않은 VM ID는 연결 전 차단(종료 코드 1), 요청 프로세스만 비수신 루프백 포트에 연결한 경우 모델 사용 불가(1), 정상 설정으로 복귀 후 두 모델 및 VM 준비(0)를 확인했다. 재현 명령은 `.venv\Scripts\python.exe -B scripts/agent/check_recovery.py`다. Windows 전역 환경변수와 VM, GPU 서버를 바꾸지 않았다. 실제 VM 전원 장애, GPU 강제 메모리 소진, 전체 VHDX 복원은 수행하지 않았다.

개발 기록이 늘어난 뒤 [재검색 시험](../../../runtime/autonomous/casebook-3b34b0f93fe845fa81e74cc179fa9a6a.json)에서 124건 승인·실패 기록 대조 및 색인 생성은 356.02ms, 같은 검색 두 번은 1.79ms 및 1.29ms였다. 신규 과제와 웹 작업은 포함하지 않았다. [추가 대조](../../../runtime/autonomous/preservation-591a75370b144e5e9e8793b9be978354.json)에서 Phase 2 운영 DB와 IFC, 785개 실행 증거의 보존을 다시 확인했다.

## 최종 회귀

[최종 색인](../../../runtime/autonomous/casebook-1d3ffbfb6d224325bd6d8e9633cb79b1.json)은 개발 기록 187건을 541.62ms에 대조했다. 같은 검색 2회는 2.67ms와 1.70ms로 성공·실패·연산 문서 검색 결과가 동일했다. 비공개 평가와 실제 사용자 데이터는 이 경로에 포함되지 않는다. [모델·VM 연동 오류 복구](../../../runtime/autonomous/recovery-6c0693eaaaa94cd0bb4843b48c4058d4.json)에서 두 실패를 의도한 뒤 정상 준비로 복귀했다.

[실제 DB 사본·VM 회귀](../../../runtime/autonomous/web-verification-c18436794f11/result.json)에서 이전 테이블 7개의 덤프 일치, 임시 DB에만 새 테이블 4개, 동시 승인 200·409, 거절·후보 변조·과거 기준·중복 반영 409, 소유권 오류 403, 불량 IFC·임의 코드 필드 422와 용량 초과 413을 확인했다. 작업 중단, 보류 후보 재기동과 저장 장애 후 롤백도 통과했다. 잘못된 IFC를 거절할 때 [로그](../../../runtime/autonomous/webrecovery-20261212-070104.log)에 남은 stderr는 계획한 음성 대조였다.

시험 작업실 DB 백업·복원 논리 SHA-256은 `61ddf9470b50330e702193f4c545bd343f787f3df3031ef37b9457ee15cdb563`로 일치했다. Revision 6개, 외래 키 오류 0개, integrity_check 정상. 복원한 예제 이력 5개를 다시 다운로드해 해시를 대조했다. [운영과 실패 추적](../OPERATIONS.md).

[전체 비용 비교](../../../runtime/autonomous/comparison-66cd261c851b413b8412bb01cfdd4582.md)에서 48개 종료 배치, 434개 기록, 누락·대조 오류 0건을 확인했다. 여기에는 개발·재현·부정·후속 실험이 섞여 있다. 434를 독립 문제 수나 일반화 성공률 분모로 쓰지 않는다. 호출 뒤 부분 GPU 상주가 보고된 건수는 0이다. 당시 실험 디렉터리 약 658MB와 게스트 실행 증거 약 39MB를 관찰했다. [JSON](../../../runtime/autonomous/comparison-66cd261c851b413b8412bb01cfdd4582.json). 설치 모델과 VHDX는 별도다.

`scripts/agent/studio.cmd`는 실제 측정한 30B 한 모델을 두 역할에 지정하고 실행 전 상태를 확인한다. 기동, --check, --stop, --isolation만 제공한다. 원래 작업실 Python 실행기의 30B·4B 기본값은 유지했다. 변경 범위는 이 명령과 자식 프로세스에 한정된다.

[최초 기동](../../../runtime/autonomous/health-20261211-220854.json), [PID 8308의 정상 종료](../../../runtime/autonomous/studio-lifecycle-20261212-070846.log), [재기동 확인](../../../runtime/autonomous/health-20261211-220911.json). 숨김 셸을 통한 백그라운드 시작 명령은 실행 정책에서 거절됐다. 대신 작업 세션에서 검증한 전용 실행기를 직접 기동했다. 07:09 KST 기준 PID 23544이며 `http://127.0.0.1:8081/`과 상태 API 3개의 HTTP 응답은 200, 게스트 ready, 두 역할은 qwen3-coder:30b였다. 세션 종료 이후에는 별도 확인이 필요하다. 영구 서비스 등록은 하지 않았다. 종료는 프로젝트 루트에서 `.\scripts\agent\studio.cmd --stop`이다.
