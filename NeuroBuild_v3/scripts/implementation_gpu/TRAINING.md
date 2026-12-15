# 독립 GPU 학습 점검

소스 루트에서 전용 실행기 `gpu.py`를 사용한다. `train.py`는 부모가 GPU 잠금을 확보한 뒤에만 호출하는 자식이다. 전용 환경과 비공개 설정은 상위 [실행 안내](README.md)를 따른다. 기존 Ollama 추론 저장소와 연구별 고정 자료는 학습 입력으로 사용하지 않는다.

## 실행 구분

| 명령 | 수행 범위 | 성공 시 증거 |
|---|---|---|
| `train-check` | 전용 가상환경, CUDA 장치와 텐서 점검 | 장치 1개, 논리 0의 물리 UUID, 텐서 합과 할당 기록 |
| `synthetic` | 난수 토큰만 사용한 소형 모델 학습 | 유한 손실·기울기, 가중치 변화, 저장·재개방 후 재갱신 |
| `train-preflight` | 로컬 학습 입력의 구조와 예상 메모리 검사 | 모델 계열, 가중치 형식과 텐서 스키마, 토큰화, 추정치 |
| `finetune` | 승인한 로컬 데이터로 저랭크 행렬 학습 | 실제 갱신 횟수, 어댑터 저장과 재개방 |

```bash
G=scripts/implementation_gpu/gpu.py
/usr/bin/python3 -I -B "$G" train-check
/usr/bin/python3 -I -B "$G" synthetic
```

자식 환경에 보이는 UUID를 CUDA 드라이버에 직접 대조하고, PyTorch의 가시 장치 수와 현재 논리 번호를 확인한다. PyTorch가 물리 UUID를 노출하면 그 값도 비교한다. 분산 실행 변수, CPU 및 다른 GPU의 파라미터·버퍼, 잠금·가상환경 불일치는 실패로 처리한다. 부모의 장치 점유·자식 PID·자원 반환 검증을 함께 확인해야 단독 성공으로 해석할 수 있다.

각 실행의 비공개 결과는 `runtime/implementation_gpu/runs/<실행번호>/train-result.json`이다. 이 파일은 자식 측 연산 증거다. 예외 시 `ok`, `error_code`와 실제 끝난 연산 구간을 남긴다. 부모의 중단이나 강제적인 시스템 오류로 파일이 없으면 성공으로 처리할 수 없다. 모델과 데이터를 바꾸거나 CPU로 자동 재시도하지 않는다.

## 합성 학습과 복원

2층 인과 Transformer의 어휘 수는 257, 은닉 차원은 128, 헤드는 4개다. 배치 8에 길이 96의 난수 토큰 시퀀스로 다음 토큰을 예측한다. 첫 번째 SGD 업데이트 후 현재 실행 디렉터리의 `synthetic-step1.pt`에 모델과 모멘텀을 저장한다. 이 작업에서 직접 저장한 파일만 `weights_only=True`로 새 모델과 옵티마이저에 읽는다. 파일 지문·파라미터·버퍼·모멘텀 일치를 확인한 뒤 같은 CUDA 장치에서 새 토큰으로 다시 갱신한다. 각 스텝마다 모든 학습 기울기의 유한성, 손실, 출력층의 실제 변화를 검사한다. 외부 체크포인트 경로는 받지 않는다.

일반 합성 점검은 1,024스텝이다. 예약된 [병행 점검](PAIR.md)은 구간별 종료 0.5초 전부터 새 스텝을 막고, 최대 50,000스텝까지 실행한다. 정해진 구간을 넘어간 작업은 성공으로 계산하지 않는다. 첫 스텝과 복원 이후 연산을 분리해 각 구간 앞뒤로 CUDA를 동기화하고 호스트 시각과 단조 시계를 함께 남긴다. 기록한 구간은 학습 스텝의 호스트 측 수행 구간이며, 개별 CUDA 커널별 실행 시각을 측정하지 않는다. 단순 대기·초기화·체크포인트 입출력은 연산 시간에서 제외한다.

## 로컬 어댑터 사전 검사

학습을 위해서는 별도로 허가된 로컬 모델과 데이터가 필요하다. 모델 검색이나 자동 다운로드는 하지 않는다. 하위 경로의 예시 이름은 실제 준비한 이름으로 설정한다.

```bash
G=scripts/implementation_gpu/gpu.py
U="$PWD/runtime/implementation_gpu/training"
MODEL="$U/models/<모델명>"
DATA="$U/data/<자료명>.jsonl"
/usr/bin/python3 -I -B "$G" train-preflight --model "$MODEL" --data "$DATA" --method lora
/usr/bin/python3 -I -B "$G" train-preflight --model "$MODEL" --data "$DATA" --method qlora
```

- 지원 대상은 텍스트 전용 내장 `LlamaForCausalLM`, `Qwen2ForCausalLM`, `Qwen3ForCausalLM`이다. Qwen3.5 멀티모달·혼합 아키텍처, Ollama GGUF, 원격 사용자 코드, 사전 양자화 가중치는 이 경로에서 지원하지 않는다.
- 모델 폴더에 `config.json`, `tokenizer.json`과 `model.safetensors` 또는 표준 인덱스·분할 safetensors 파일이 필요하다. 로컬 일반 파일만 허용한다. 외부 링크·다중 링크·코드 파일·기존 어댑터·하위 폴더가 섞인 입력은 거부한다.
- F16·BF16·F32 가중치 헤더의 텐서명·크기·자료형·오프셋·파일 길이를 읽고 내장 클래스의 메타 장치 모형과 비교한다. 가중치 전체의 수치 유효성이나 출처에 대한 보증은 별도 검증이 필요하다. 검증 시에는 실제 가중치를 GPU에 적재하지 않는다.
- JSONL은 한 행에 `{"text":"문장"}` 하나씩, 최대 128행·전체 4MiB·행당 64KiB다. 원문을 부호화하고 128토큰에서 자르며 2토큰 이상이어야 한다. 사용자 정의 템플릿이나 코드를 실행하지 않는다. 자료 원문이나 토큰 캐시는 만들지 않는다.
- 전용 환경의 PyTorch·Transformers·Accelerate·Tokenizers·Safetensors와 실제 BF16 지원이 필요하다. QLoRA는 추가로 CUDA 지원 bitsandbytes의 4비트 선형 모듈이 필요하며, 미설치 시 준비 실패로 기록한다. 사전 검사에서 별도 합성 텐서 4,096개 값을 GPU에서 NF4로 변환·복원하고 장치·유한성·평균 절대 오차를 확인한다. 전체 모델의 역전파나 어댑터 학습은 이 검사에 들어가지 않는다.
- 최대 길이와 가중치 수에서 기본 가중치, 저랭크 기울기 및 옵티마이저, 활성값, 적재 여유를 추정한다. 추정 합계가 현재 가용 VRAM의 85%를 초과하면 거부한다. 실제 메모리는 커널과 모델에 따라 달라질 수 있다. 실제 OOM은 별도 오류로 남긴다.

### 합성 입력으로 사전 검사하기

작은 임의 Llama 가중치와 합성 토큰 두 행을 비공개 폴더에 새 이름으로 만든다. 가중치를 생성할 때는 CUDA를 숨기고 CPU를 쓴다. 두 사전 검사는 차례로 같은 GPU 잠금을 사용한다.

```bash
G=scripts/implementation_gpu/gpu.py
U="$PWD/runtime/implementation_gpu"
NAME=$("$U/venv/bin/python" -I -B scripts/implementation_gpu/preflight_fixture.py) &&
MODEL="$U/training/models/$NAME" && DATA="$U/training/data/$NAME.jsonl" &&
/usr/bin/python3 -I -B "$G" train-preflight --model "$MODEL" --data "$DATA" --method lora &&
/usr/bin/python3 -I -B "$G" train-preflight --model "$MODEL" --data "$DATA" --method qlora
```

### 승인 후에만 실행할 명령

실제 학습은 사용자가 구체적으로 허가한 모델과 자료로만 진행한다. 아래 명령은 실행 예시이며 정해진 연구의 준비 검증에 포함하지 않는다.

```bash
/usr/bin/python3 -I -B "$G" finetune --model "$MODEL" --data "$DATA" --method lora --steps 1 --confirm-training
```

`--method qlora`를 사용하면 BF16 연산에 NF4 이중 양자화를 적용한다. 단일 GPU에 배치하고 CPU 오프로딩을 허용하지 않는다. 한 번에 한 문장을 사용하고 승인된 스텝 수가 행 수보다 크면 입력 순서를 순환한다. 허용 범위는 1~128스텝이다. 원래 모델을 동결하고 각 층의 `q_proj`, `v_proj`에 랭크 8, 알파 16의 저랭크 행렬만 추가한다. 초기 B 행렬은 0이다. 학습 후 실제 저랭크 가중치만 실행별 `adapter/delta.safetensors`에 저장한다. 모든 저장 텐서를 재개방하여 일치를 확인한다. `adapter/delta.json`에 구조와 원래 설정의 지문을 보관한다. 적용식은 `base(x) + (alpha / rank) × B(A(x))`이다. 이 프로젝트 전용 `linear-delta-v1` 형식과 PEFT 교환 형식 간 변환은 지원하지 않는다.

## 오프라인 시험

기본 단위시험은 장치·서비스나 외부 모델 없이 사용할 수 있다. 실행 폴더는 전용 로컬 경로만 사용한다.

```bash
umask 077
U="$PWD/runtime/implementation_gpu"
mkdir -p "$U/tmp"
/usr/bin/python3 -I -B scripts/implementation_gpu/test_train.py
```

아래 선택 시험은 전용 가상환경에 설치된 라이브러리를 사용한다. CPU에서 합성한 1층·8토큰용 메타 스키마와 0으로 채운 작은 safetensors 파일로 세 아키텍처의 사전 검사를 수행한다. BF16 가용성과 VRAM 값은 모의 입력이다. 실전 장치 및 모델과 연결하지 않는다.

```bash
H=$(mktemp -d "$U/tmp/train-cpu.XXXXXXXX")
env -i HOME="$H" TMPDIR="$U/tmp" XDG_CACHE_HOME="$H/cache" HF_HOME="$H/hf" \
  HF_HUB_OFFLINE=1 HF_DATASETS_OFFLINE=1 TRANSFORMERS_OFFLINE=1 TOKENIZERS_PARALLELISM=false \
  PATH=/usr/bin:/bin OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 CUDA_VISIBLE_DEVICES='' \
  NB_GPU_CPU_PREFLIGHT=1 "$U/venv/bin/python" -I -B scripts/implementation_gpu/test_train.py
```
