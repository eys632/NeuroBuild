# 기초 연구 6 로컬 모델 전송

프로젝트의 Ollama 0.40.21을 연구 전용 `127.0.0.1:11506`에서 사용한다. 기존 모델 경로를 읽고 새 프로세스에만 환경 변수를 지정한다. 설치, 서버 설정 변경, 원격 모델 호출과 다운로드는 수행하지 않는다. `serve.ps1`은 포트가 열려 있으면 중단한다. 새 프로세스의 작업 경로와 PID를 출력한다.

```powershell
powershell.exe -NoProfile -ExecutionPolicy RemoteSigned -File .\experiments\foundation06\serve.ps1
.\.venv\Scripts\python.exe -X utf8 -B experiments/foundation06/transport.py smoke
```

예비 연결 시험은 두 모델에 별도 새 대화로 짧은 응답을 한 번씩 요청한다. 본시험 표본에 넣지 않는다. `runtime/foundations/06/transport/smoke-*` 아래의 `identity.json`은 설치 정보, 모델별 `ps.json`은 실제 적재 문맥과 당시 VRAM 보고량이다. 메모리 최대 사용량을 뜻하지 않는다. 장기 실행 중 모델을 한 번에 한 개만 적재하므로 첫 호출과 모델 전환의 비용은 호출 시각에 따라 달라질 수 있다.

## 계약

- `identity()`는 전용 서버의 버전과 설치 목록을 확인해 사전 지정한 digest에 일치하는 모델을 실명으로 돌려준다. `transport.py`가 고정한 두 모델은 `qwen3-coder:30b`와 `qwen3.5:27b`다. 둘 다 Q4_K_M이다.
- `payload(model, messages, seed)`는 temperature 0.2, top_p 0.9, 문맥 16,384, 생성 한도 2,048, 비스트리밍, 메모리 유지 15분을 지정한다. 30B는 연구 5 A에서 사용한 연구 4 직렬화와 필드 순서를 유지한다. 27B는 설치 정보에 별도 추론 기능이 있어, 같은 한도를 공개 답변에 쓰도록 `think=false`를 명시한다. 이는 두 모델의 내부 계산량을 맞췄다는 의미가 아니다.
- `call(folder, body, offline=False)`는 전용 표본 폴더에 `1/request.json`, `1/response.json`, `1/meta.json`을 추가한다. 본문은 `encode(body)`로 고정한다. 응답 원본과 공개 답변의 SHA-256을 구분한다. `text`는 공개 응답만 반환한다. `thinking_present`는 별도 필드의 내용 유무만 기록한다. `output`은 서버의 총 생성 토큰 수로 별도 추론과 공개 답변을 추정 분할하지 않는다. 종료 사유가 `length`이면 `truncated`로 남기고 제출 성공으로 세지 않는다.
- 요청당 통신 제한은 100초, 한 표본의 누적 대기 예산은 180초다. 이 예산은 모델 요청의 대기 시간을 사용하며 설치 목록 확인, 디스크 처리 및 CAD를 제외한다. 연결이 거부되어 모델에 요청이 도달하지 않은 경우만 두 번째 전송을 허용한다. 시간 초과, HTTP 오류, 중간 끊김과 형식 위반은 재추출하지 않는다. 도중 중단 시 완료 기록이 있으면 재사용한다. 기록이 덜 저장되어 전송 결과를 판별할 수 없으면 해당 경로를 표시하고 멈춘다.
- 같은 본문과 경로에 `offline=True`로 호출하면 네트워크·파일 쓰기 없이 요청 바이트, 모델 식별자, 응답 해시와 토큰·종료 정보를 대조하고 같은 공개 답변을 복구한다. 실제 호출 수, 입력·생성 토큰과 대기 시간은 표본당 한 번 합산한다. 동일 G를 두 의도에 연결해도 재호출하지 않는다.

## 종료

실험을 마치면 서버를 띄울 때 출력한 전용 PID, 바인딩과 실행 파일을 확인한 뒤 그 프로세스만 종료한다. 아래 `$serviceId`에는 이번에 기록한 정수를 넣는다.

```powershell
$listener = Get-NetTCPConnection -LocalAddress 127.0.0.1 -LocalPort 11506 -State Listen
$bin = (Resolve-Path -LiteralPath .\.tools\ollama-v0.40.21\ollama.exe).Path
if ($listener.OwningProcess -eq $serviceId -and (Get-Process -Id $serviceId).Path -eq $bin) {
    Stop-Process -Id $serviceId
}
```
