# RTX5090 runtime — 내부 브라우저 흐름 실측

2026-09-28~29의 실제 RTX5090 GPU1에서 Qwen3-4B-Instruct-2507을 사용했다. 초기14B-AWQ 계획을 이번 구현에 적용하지 않았다. Application은 A100과 같은 source를 유지하지만 이번 A100 실행은 없다.

| 항목 | 고정·관측값 |
|---|---|
| 모델 | Qwen/Qwen3-4B-Instruct-2507 |
| revision | cdbee75f17c01a7cc42f958dc650907174af0554 |
| weight | 기존 manifest12개 size/SHA256 일치 |
| 환경 | `.conda-vllm`, Python3.12.14, vLLM0.29.0+cu129, Torch2.13.0+cu129 |
| 장치 | physical GPU1 → logical cuda:0, TP1; GPU0 조회·사용·fallback 없음 |
| 실행 | BF16, context4096, seq1, eager, utilization0.45, xgrammar structured_outputs |
| 네트워크 | API8003와 관측한 EngineCore listener 모두127.0.0.1, uni FileStore |
| driver/VRAM | 580.65.06, total32607MiB |

시작 직전 GPU1에서5회 fresh 측정 후 전체 예상 peak16000MiB와 margin을 검사한다. 첫 startup의 margin은6419MiB였고 실제 guard가 관측한 baseline 대비 aggregate peak 증가15068MiB, 최소 여유17027MiB였다. 이 값은 당시 관측이며 현재 여유나 모델 단독 peak 상한을 보장하지 않는다. 실행 중에도 budget guard가 자신의 child group만 관리한다.

실제 오류와 수정:

- Torch가 system libstdc++를 먼저 로드하면서 Conda SQLite/ICU의 `CXXABI_1.3.15` 요구에 실패했다. model child의 `LD_LIBRARY_PATH`만 project Conda lib로 지정했다.
- FlashInfer sampler가 SM120에서 startup 실패했다. 공식 `VLLM_USE_FLASHINFER_SAMPLER=0` 경로로 PyTorch/Triton sampler를 사용한다. 모델·프롬프트·semantic parser는 바꾸지 않았다.
- 최초 client50초 timeout은 실패로 보존한다. 이후 실제 browser 흐름 통과 및 model 재시작 후 첫 Requirement READY(2.322초)를 관측했다. 최초 timeout 원인을 JIT라고 확정하지 않는다.
- bounded log 통합 중 guard dispatch의 GPU mask 누락은 `CUDA_MASK_MISMATCH`로 실행 전 차단됐다. GPU1 mask를 명시하고 재발 테스트를 추가했다.

`python-linux-64.conda.lock`과 `model-runtime.lock`은 실제 설치 package의 explicit/hash 재현 정의다. 실행은 [runbook](../../docs/internal_mvp_runbook.md)의 `scripts/internal.py start model`을 사용한다. 동일 registry/guard lock과 occupied endpoint 검사가 중복 model 시작을 거절한다. API/Worker는 CUDA를 숨긴 backend 환경에서 실행한다.

[Phase11 결과](../../docs/reports/phase11_report.md)는 synthetic fixture의 실제 통합 검증이며 모델 품질의 사람 검수나 광범위한 의미 정확도 PASS가 아니다. 과거 실패와 auto-gold 표시는 유지한다. 향후 driver/runtime/model 변경 시 관련 호환성 검증이 다시 필요하다.
