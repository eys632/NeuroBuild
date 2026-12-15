# NeuroBuild 독립 GPU 실행기

**일반 작업은 예약이나 양쪽 시작 시각 조율 없이 실행한다.** 배정 UUID와 현재 장치 번호, 소유권, 전용 잠금과 포트 상태를 확인한 뒤 해당 GPU에서 바로 시작한다. 상대 GPU에서 진행 중인 정상 작업은 허용한다. 한 GPU에는 무거운 작업 하나만 둔다. 교차 적재와 미확인 점유를 계속 감시하고 작업이 끝나면 자원 반환을 확인한다.

같은 시각에 두 연구의 합성 작업을 맞춰야 하는 별도 점검에만 예약 기능을 사용한다. 이 경로는 연구 9·10의 실행기, 모델 입력, 실험 시드, 측정 기준 및 제품 서버에 연결되지 않는다. 처리시간·처리량을 비교하는 시험과 기존 단독 시험은 각 시험의 단독 조건을 따른다.

- [모델 사전 적재와 자식 신원 검증 3회 결과](../../docs/implementation_gpu_preload.md)
- [네 조합의 병행 대조 결과](../../docs/implementation_gpu_pair_final.md)
- [실제 점검 결과와 한계](../../docs/implementation_gpu.md)
- [연구 10 첫 중단과 재개 조건](../../docs/gpu_monitor_incident.md)
- [PyTorch·체크포인트·LoRA·QLoRA](TRAINING.md)
- [두 담당자의 예약과 소형 요약 대조](PAIR.md)

## 이미 준비된 환경

소스 루트에서 실행한다. `status`는 장치를 읽고 잠금을 조회하며 서비스에는 접속하지 않는다. `model`은 이전 전체 검증 시점의 장치·inode·링크 수·크기·수정 시각·상태 변경 시각과 현재 파일을 대조한다. `model --full`은 모든 참조 파일의 내용을 읽으므로 대량 읽기가 가능한 시점에만 사용한다.

```bash
G=scripts/implementation_gpu/gpu.py
/usr/bin/python3 -I -B "$G" model
/usr/bin/python3 -I -B "$G" status
/usr/bin/python3 -I -B "$G" infer
/usr/bin/python3 -I -B "$G" train-check
/usr/bin/python3 -I -B "$G" synthetic
```

`infer`는 무생성 적재, 합성 숫자열 생성 한 건, 정상 종료와 반환 확인까지 수행한다. `train-check`는 텐서 연산으로 장치 매핑을 검사한다. `synthetic`은 새 소형 모델을 학습한다. 각 실행은 종료 코드, `error_code`, `monitor_ok`, `ownership_ok` 및 `returned`를 함께 확인한다. 반환이 성공해도 작업이 실패할 수 있다. 중간 적재 메시지만으로 성공 처리하지 않는다.

### 서비스를 잠시 유지할 때

첫 터미널에서 아래 명령을 사용한다. 합성 생성과 연산 검증을 마친 뒤 `ready=true` 행에 출력한 `run` 값을 사용한다. 전경에서만 실행되며 준비 후 유지 시간은 10~3,300초다. 자동 종료 전에 Ctrl+C를 누르면 취소로 기록하고 소유한 자식을 정리한다.

```bash
/usr/bin/python3 -I -B scripts/implementation_gpu/gpu.py start --ttl 300
```

다른 터미널에서 아래 명령으로 소유권과 상태를 확인한 뒤 정상 종료를 요청한다.

```bash
G=scripts/implementation_gpu/gpu.py
read -r -p '준비된 실행의 run 값 ' RUN
/usr/bin/python3 -I -B "$G" check --run "$RUN"
/usr/bin/python3 -I -B "$G" stop --run "$RUN"
/usr/bin/python3 -I -B "$G" status
```

이 서비스는 로컬 전용이다. 다른 클라이언트에서 동시 호출하거나 새 모델을 적재하지 않는다. 고정 루프백 포트에는 사용자 인증이 없으므로 이 실행기가 같은 호스트의 다른 클라이언트 접근까지 강제로 차단할 수는 없다. 외부 통신 대체 경로나 리디렉션, 모델 다운로드와 모델 출력의 코드 실행 기능은 없다.

## 처음 준비하는 경우

이미 설치된 환경에는 아래 초기화 절차를 반복하지 않는다. 필요한 호스트 기능은 Linux pidfd, 표준 Python 3.10, `ss`, CUDA 드라이버와 NVML이다. 비공개 루트는 프로젝트가 있는 홈 디스크 안에 두고 외부 링크나 공유 캐시를 연결하지 않는다. 기존 저장소 및 바이너리는 각 운영자가 별도로 출처와 지문을 확인한 승인본을 사용한다.

```bash
umask 077
U="$PWD/runtime/implementation_gpu"
mkdir -m 700 "$U" &&
mkdir -m 700 "$U"/{config,runs,pairs,cache,tmp,training,audit} &&
mkdir -m 700 "$U"/training/{models,data,preprocessing,outputs} &&
cp -n scripts/implementation_gpu/local.example.json "$U/config/local.json"
```

[설정 예시](local.example.json)의 자리표시자에 배정 UUID와 대조용 상대 UUID, 별도로 확인한 두 실행 파일의 SHA-256을 입력한다. 장치 번호를 고정하지 않는다. 실제 파일은 소유자 전용으로 유지한다. 태그, 모델 지문, 프로젝트 내 상대 경로, 버전과 루프백 주소는 고정이다. 비공개 설정에 다른 서비스 주소를 지정하면 중단된다.

```bash
/usr/bin/python3 -I -B scripts/implementation_gpu/gpu.py model --full
```

전체 내용 검증이 성공한 최초 한 번만 `config/store.json`에 파일 정보를 기록한다. 기존 정보와 다르면 자동 갱신하지 않는다. 파일 누락, 링크, 지문 차이가 생기면 원본을 보존하고 출처를 다시 확인한다. 시스템 전체를 검색하거나 다른 저장소를 대신 사용하지 않는다.

학습 환경을 처음 만드는 경우 아래 도구는 현재 Python에서 사용할 수 있는 승인된 배포판과 필수 의존 파일만 전용 가상환경에 복사한다. 외부 패키지 내려받기, 공유 site-packages 활성화, 시작 훅 실행, 기존 가상환경 교체를 하지 않는다. 설치 출처에 RECORD 지문이 있으면 대조한다. 시스템 제공 일부 순수 Python 패키지는 RECORD가 없어 파일별 로컬 지문만 기록한다. 추가 패키지 및 가중치가 필요하면 설치 전에 범위와 출처를 확인한다. bitsandbytes는 선택 의존성이며 이 준비 스크립트가 설치하지 않는다.

```bash
umask 077
U="$PWD/runtime/implementation_gpu"
TMPDIR="$U/tmp" XDG_CACHE_HOME="$U/cache" /usr/bin/python3 -B scripts/implementation_gpu/prepare_env.py
```

## 감시, 반환 및 재개

1. 추론·학습은 전용 `gpu.lock`의 같은 비차단 배타 잠금을 사용한다. 이전 서비스, 점유 포트, 배정 장치의 불명 연산 PID는 중단 사유다. 다른 장치의 독립 연산은 허용한다. 그래픽 점유와 연산을 구별한다.
2. 자식에만 UUID, 물리 번호, 전용 주소, 캐시, 임시 홈을 전달한다. Ollama는 병렬 1, 동시 모델 1, 클라우드·정리·Vulkan 비활성, 빈 Vulkan 드라이버 경로를 사용한다. 전용 설치의 CUDA 디렉터리와 실행 파일 지문을 검사한다. 탐색 로그에서 해당 CUDA 한 대를 확인한 다음에만 적재한다. 모델·문맥·양자화·VRAM은 `/api/ps`에서, 오프로딩과 실제 백엔드는 로그에서 확인한다. 추론 자식의 부모와 실행 파일도 확인한다.
3. NVML 장치 관측 전후에 자신이 시작한 프로세스의 자식 목록과 신원을 확인한다. 80ms 대기 후 다음 표본을 수집하며 간격이 1초를 넘거나 장치 식별에 실패하면 중단한다. 자식 PID의 타 장치 진입 또는 배정 장치의 미확인 연산은 실패다. 주기적 관측은 표본 사이에 시작하고 끝난 작업까지 배제할 수 없다.
4. 탐색·무생성 적재·정리 중에 이미 신원을 확보한 자식의 실행 파일이 사라지면 pidfd로 종료를 최대 250ms 확인한다. 재사용·새 PID·미확인 종료는 허용하지 않는다. 드라이버에서 잔여 항목이 사라지기 전에는 생성하지 않는다. 연산 중에는 이 예외를 적용하지 않는다.
5. 서비스 정리는 PID, 소유자, 시작 틱, 실행 파일과 부모가 일치할 때 직접 만든 자식의 pidfd에만 SIGTERM을 보낸다. 일괄 종료나 외부 프로세스 정리는 하지 않는다. 반환에는 자기 자식 종료, 배정 장치의 연산 목록 해제, 시작 전 VRAM 이하 및 시작했던 서비스 리스너 해제가 필요하다.
6. `runs/<run>/`의 `begin.json`, `child.json`, `observations.jsonl`, `end.json`과 작업별 자료를 함께 보존한다. 연산 구간은 생성 스트림의 첫 내용부터 마지막 내용까지 또는 CUDA 동기화 사이의 학습 연산으로 한정한다. 검증용 구간에는 자기 연산 PID·메모리·양의 사용률을 모두 기록한 완전한 표본이 필요하다. 선언한 시간은 호스트가 관측한 연산 구간이다.
7. 세션이 끊기면 `status`로 잠금과 리스너를 확인하고 보존된 `run`으로 `check`한다. `ready.json`이 없는 중간 상태나 반환 미확인 상태에서는 자동 재시작하지 않는다. 잔존 프로세스가 있으면 신원을 검토하고 정상 종료를 확인할 때까지 다음 작업을 보류한다. 학습 체크포인트와 어댑터는 실행별로 구분한다. 합성 점검은 같은 작업 내에서 직접 만든 체크포인트만 재개방한다.

예약은 [병행 점검 절차](PAIR.md)의 명시적 미래 시각에서만 시작한다. 동일 시각의 예약 파일을 중복 생성하지 않는다. 단독 시각 측정 연구엔 각 연구의 별도 규약을 유지한다. CAD 병행 여부는 프로젝트별 동시 작업 제한, 제한 시간, CPU·RAM·디스크 부하를 따로 검증해야 한다.

## 모의 시험

```bash
umask 077
U="$PWD/runtime/implementation_gpu"
mkdir -p "$U/tmp"
TMPDIR="$U/tmp" /usr/bin/python3 -B -m unittest discover -s scripts/implementation_gpu -p 'test_*.py'
```

장치 교차 점유, 상대 GPU 정상 부하, 프로세스 종료와 PID 재사용, 서비스 충돌, 시간 경계, 자원 부족, 체크포인트 입력 형식과 중단 증거를 검사한다. [추가 CPU 스키마 시험](TRAINING.md)은 전용 라이브러리가 필요하다.
