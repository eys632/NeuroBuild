# 기초 연구 9 준비 및 재검산

[사전 규약](protocol.md) · [연구 8 요청 호환성](compatibility.md) · [준비 결과](../../docs/foundations/09_autonomous_decomposition.md)

소스 루트에서 실행한다. 이 문서의 명령은 본시험 요청을 보내지 않는다. 모든 실행 자료는
`runtime/foundations/09/`에 둔다. 작업 폴더를 새로 복제하거나 과거 실행 폴더를 대입하지 않는다.

## 공개 소스만으로 가능한 검산

Python 3.10 이상, Linux x86-64에서 다음을 실행한다. 최적화 모드에서는 검사를 실행하지 않는다.

```bash
export PYTHONDONTWRITEBYTECODE=1
export LAB="$PWD/runtime/foundations/09"
export TMPDIR="$LAB/tmp" XDG_CACHE_HOME="$LAB/cache"
mkdir -p "$TMPDIR" "$XDG_CACHE_HOME"
/usr/bin/python3 -B experiments/foundation09/audit08.py --save
/usr/bin/python3 -B experiments/foundation09/oracle09.py
NB09_FULL_TIMEOUT_TEST=1 /usr/bin/python3 -B -m unittest discover -s experiments/foundation09 -p 'test_*.py' -v
```

Linux 격리 시험에는 Landlock ABI 3 이상과 libseccomp가 필요하다. 실제 시간 제한 시험은 25초를 기다린다.
위 시험은 모델에 연결하지 않는다. 모의 전송 실패와 비정상 응답으로 재개 분기를 검사한다.
연구 8 시험 24개가 전체 개수에 포함된다.

- `compat09.py`는 허용한 역사적 소스만 별도 이름 공간에 로드한다. 실제 예전 송신과 파일 수집 경로는 차단한다.
- `contract09.py`와 `plan09.py`가 원문을 투영하고, B의 정의를 검사하고, C·D가 같은 R 응답을 바라보도록 연결한다.
- `tasks09.py`와 `reader9.py`를 먼저 기록했다. `aids09.py`와 `oracle09.py`가 연구자 제공 문장 및 기준 설계를 분리한다.
- `linux09.py`와 `worker09.py`는 작업별 프로세스·리소스·입출력을 제한한다. `grader09.py`는 저장한 설계와 재개방 결과의 근거를 검산한다.
- `collector09.py`는 원자적 체크포인트와 단일 작성자 잠금을 사용한다. 전송 예약 뒤 수신 증거가 없으면 재시도하지 않는다.
- `session09.py`에는 단독 시간이 확인된 후에만 호출할 수집, 최초 채점, 재현 함수가 있다. `summary09.py`는 288행과 396개 계획 슬롯의 완전성을 검사한다.

## 로컬 설치와 기준 대조

설치가 필요한 다른 장비에서는 먼저 승인과 디스크 여유를 확인한다. 이 연구에서 사용한 배포본은
[FreeCAD 26.3 Linux x86-64](https://github.com/FreeCAD/FreeCAD/releases/tag/26.3),
[Ollama 0.40.21 Linux amd64](https://github.com/ollama/ollama/releases/tag/v0.40.21),
[qwen3.5:27b](https://ollama.com/library/qwen3.5:27b) Q4_K_M이다.
FreeCAD AppImage SHA-256은 `e2028091b1e4168ce75f62f49e9a6694932f7865911a712efed1368ee96c39b2`,
Ollama 아카이브는 `cd138f8e33433ad7d5c227859e7dc04f6333e69fb1ad1729da5d972602064d7b`이다.
압축 해제 경로는 각각 `$LAB/tools/freecad/usr`, `$LAB/tools/ollama` 기준이다. 모델 매니페스트와 각 계층의
지문을 검증해 `$LAB/models`에 둔다. 모델 태그만으로 동일성을 판단하지 않는다.

실제 측정이 허용된 시간에만 CAD를 실행한다. 새 독립 검산은 기존 자료와 다른 라벨을 사용한다.
아래 예에서 `ref03`은 로컬 보존본이고 verify와 contrast는 보존한 증거를 읽는다.

```bash
/usr/bin/python3 -B experiments/foundation09/calibrate09.py verify ref03
/usr/bin/python3 -B experiments/foundation09/contrast09.py ref03
```

신규 장비의 첫 검산은 `calibrate09.py calibrate <새라벨>`로 먼저 진행한다. `contrast09.py`는
실제 독립 관측의 최초·편집 차이를 CSV로 저장한다. 동일 환경에서 기준 설계끼리만 초기 일치를 보조 확인한다.
모델 채점은 실제 위치·면·관통과 유효성으로 판단한다.

## 재개 확인

```bash
/usr/bin/python3 -B experiments/foundation09/session09.py status
/usr/bin/python3 -B experiments/foundation09/seal09.py verify
```

첫 명령은 동결된 ID에 연결된 기존 수집기의 상태를 조회한다. 작성 중이면 잠금 경합을 보고하고 추가 수집기를 만들지 않는다.
두 번째 명령은 보존한 CAD 작업과 예비 증거, 모델 파일, 장치 및 프로그램 지문을 다시 계산한다.
이 명령은 로컬 준비 증거가 필요하다. 원격 저장소만으로 성공을 주장할 수 없다.

장치는 Git 밖의 `device.json`에 승인된 물리 UUID 하나를 저장하고 별도 `device.sha256`과 동결 환경에 대조한다.
연구 전용 설치의 GPU 플러그인은 CUDA만 허용한다. Vulkan 라이브러리가 플러그인 검색 경로에 있거나 기동 로그에 다른 장치가 있으면 중단한다.
`live09.py inventory`는 서비스 상태를 변경할 수 있으므로 실행 권한과 일정이 있을 때만 사용한다.
`smoke`는 별도 예비 호출 한 건으로 기록된다. 일반 상태 확인에는 둘 다 필요 없다.

실행 창은 사용자와 조율한 시간대가 명시된 시작·종료 시각, 동결 ID, 단독 실행 확인을 사용한다.
새 실행에만 create를 설정한다. 원응답을 바꾸지 않고 별도 primary와 replay 폴더에서 순차 실측한다.
두 회차의 지문이 다르면 기존 결과를 유지하고 조사한다. 비공개 경로와 실행별 조작은 로컬 HANDOFF에 기록한다.

## 제품 회귀의 한계

`/usr/bin/python3 -I -B experiments/foundation09/regression09.py`는 Linux 전용 격리 사본에서 백엔드 시험을 실행한다.
사용자 환경에 이미 있던 패키지를 읽고 원본을 수정하지 않는다. Python 3.10에서 없는 unittest 기능은 별도 호환 회차에서만 보완한다.
IFC 가져오기 검증은 원래 Windows 호스트에서 브로커와 Hyper-V 게스트의 준비 상태를 확인한 뒤
`tests/test_bim.py`의 두 실패 사례, `tests/verify_contract_guest.py`와 게스트 의존 회귀를 별도로 확인해야 한다.
이동식 Node 22.21.1, npm 10.9.4와 원본 잠금 파일의 사본으로 프런트엔드를 격리 빌드했다.
브라우저 정적 확인과 실제 운영 승인 흐름은 별개다.
