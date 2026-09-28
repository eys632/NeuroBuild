# NeuroBuild Internal Technical MVP — 최종 결과

2026-09-29 KST. **RTX5090 GPU1에서 지정된 내부 브라우저 기술 MVP를 실제 검증했다.** Product MVP·고객 Pilot·상용 준비 완료 또는 모델 품질의 사람 검수 완료를 선언하지 않는다.

## 1. 완료 범위

실제 checkout의 기존 Domain/IFC/Workflow/Persistence를 재사용해 누락된 durable Job/Review 경계를 연결하고 Phase8 API, Phase9 Web/3D Viewer, Phase10 최소 운영·서비스 실행, Phase11 실제 통합을 완료했다. PostgreSQL migration002, 단일 Worker, 승인/Job 원자성, immutable Revision/artifact protocol, 단일 운영자 인증·CSRF·Host/Origin을 포함한다. 서버마다 Application을 복제하거나 Agent/queue framework를 새로 도입하지 않았다.

이전 대화의 Phase7/443개 보고가 현재 checkout에 없었던 차이와 보완은 STATUS/EXECUTION_LOG에 기록했다. 당시 결과를 이번 성공으로 간주하지 않았다.

## 2. 실행·접속

현재 서버 project는 `/home/eys632/NeuroBuild/NeuroBuild_v2`다. 저장소 파일은 이 절대경로에 의존하지 않는다. 해당 project에서:

```sh
.conda/bin/python -B scripts/internal.py init
.conda/bin/python -B scripts/internal.py start model worker api
.conda/bin/python -B scripts/internal.py status
```

VS Code Remote SSH에서8000을 비공개 로컬 포워딩하고 `http://127.0.0.1:8000`으로 접속한다. 비밀번호는 `var/private/operator-login.txt`를 개인적으로 확인한다. 값은 보고서/콘솔/Git에 남기지 않았다. SSH 터널·재현·재시작은 [실행 안내](internal_mvp_runbook.md)를 따른다. startup 동안 운영 화면의 model 상태를 확인한다.

## 3. 확인한 브라우저 흐름

Project 생성/선택 → IFC upload → V0 → 한국어 자연어 → 실제 local4B → 실제 inventory 후보 → **사용자 대상 확인** → Proposal → **별도 사용자 승인** → polling Worker Apply → IFC 재열기/validation → V1/head commit → V0/V1 GLB Viewer → 각 IFC download.

기본 및90도 Storey/mm fixture에서 대상 world +X1m, 원본 byte/checksum, 비대상 transform/rotation/GlobalId 보존을 확인했다. Viewer 클릭·강조, Target reject, Modify 후 새 요청, Proposal reject도 검증했다. 정상 흐름에서 Job마다 서버 터미널 명령은 필요하지 않다.

## 4. 검증·증거

| 종류 | 결과 | 증거 |
|---|---|---|
| Unit/실제 PostgreSQL·IFC integration | 468 PASS,0skip,17.560초 | `var/final-regression-v2.log` |
| Frontend | TypeScript/Vite build PASS | Phase9/EXECUTION_LOG |
| 실제 headless browser/4B 전체 suite | 12/12 PASS, script error0 | `var/browser-final.log` 및 run92daccdcb3cd4c11affcb51df133ae0b |
| dependency | backend/model pip check PASS, npm audit0 | EXECUTION_LOG와 committed locks |
| Architecture/security/cross-server review | 불변 조건·인증 경계 확인, A100 미실행 구분 | [Phase11](reports/phase11_report.md) |

[기계 판독 증거](../evaluations/browser_mvp/final_verification.json)에 synthetic 결과, 실행 시 source89개/로그/스크린샷 SHA256을 보존했다. 스크린샷·실제 IFC·DB는 ignored local var에 있고 Git으로 전송하지 않는다. stale/중복·승인 분리·대기 재시작·model unavailable 제한 retry·Worker interrupted·invalid IFC·artifact 보호를 포함한다. Crash live injection은 ANALYZE, Apply DB 단절/늦은 결과 차단은 실제 DB/IFC integration으로 검증했다.

초기 runtime ABI/sampler 실패,50초 client timeout, pidfd wrapper 부재, harness 준비 전 click, model mask 누락과 수정을 [실행 기록](EXECUTION_LOG.md)에 보존했다. 최종 결과를 만들기 위해 모델/프롬프트/정답/안전 기준을 바꾸지 않았다.

## 5. 남은 범위

- 모델은 Qwen3-4B-Instruct-2507 pinned revision 유지. Fixture/gold는 **AUTO-GENERATED / NOT HUMAN VERIFIED**이며 광범위한 의미 품질의 과거 FAIL을 PASS로 바꾸지 않는다.
- IFC4/단일 IfcFurniture/같은 Storey/프로젝트 XY 상대 이동만 지원. Z/회전/크기/층/벽/문/창 변경, 구조·법규·충돌 안전 보장은 없다.
- Native hard timeout·RUNNING 취소 없음. 논리 deadline은 결과 공개를 막으며 불확실한 Apply는 자동 replay하지 않는다.
- A100은 이번 runtime/브라우저 실행 **NOT_RUN**. 공통 Application과 별도 runtime config/lock을 유지한 사실만 확인했다.
- 내부 단일 운영자/loopback 용도다. 전역 저장소 quota·자동 orphan/로그 정리·공개 서비스 운영은 구현하지 않았다.16MiB 이후 서비스 로그는 추가 출력을 저장하지 않는다. 단일 Three bundle 크기/TestClient deprecation 경고는 남았다.

## 6. 유지한 서비스와 종료

최종 인증된 운영 API에서 API/DB/model ready, Worker running을 확인했다. API8000/model8003은127.0.0.1, PostgreSQL55432는 project private Unix socket이다. 모든 테스트 fixture API/Worker는 소유 PID/start ticks 확인 후 종료했고 사용자용 서비스만 유지했다. 모델 guard는 최대12시간 후 자신의 model child를 종료하므로 장시간 뒤에는 상태 확인·재시작이 필요하다.

```sh
.conda/bin/python -B scripts/internal.py stop api worker model
.conda/bin/python -B scripts/internal.py status
.conda/bin/python -B scripts/postgres.py stop
```

소유 registry와 pidfd로만 종료한다. Native 작업 중 Worker stop은 완료를 기다릴 수 있으며10초 이후 stopping이면 상태를 다시 확인한다. 기존 IFC/Revision/DB/log/orphan은 자동 삭제하지 않았다.

## 7. Git checkpoint

공통 branch `v2`, 최종 구현·검증 checkpoint **`44baba2a483ed9b1c340c529ee5ab432fcb5b202`**의 normal push와 origin/v2 hash 일치를 확인했다. 이후 완료 기록 commit은 실행 코드를 바꾸지 않는다. 전체 index2042개 secret scanner findings0/errors0, diff check PASS,89개 source/9개 evidence hash 일치다. 최신 전달 HEAD는 `git log -1`과 최종 채팅 보고로 확인한다. `main`, force push, reset/clean, history rewrite, 사용자 변경 삭제는 수행하지 않았다. 환경·weights·DB·secret·사용자 IFC는 commit 범위 밖이다.

## 8. 사용자 확인 절차

1. 8000 비공개 포워딩 후 로그인하고 운영 상태의 model/Worker 준비를 확인한다.
2. 새 project를 만들고 `var/demo/renovation.ifc`를 업로드한다. 없으면 `CUDA_VISIBLE_DEVICES='' .conda/bin/python -B scripts/demo_fixture.py`로 생성한다.
3. `창가 파란 책상을 프로젝트 +X축 방향으로 1m 이동해 줘.`를 입력하고 프로젝트 XY 기준을 확인한다.
4. 실제 객체를 선택해 대상을 확인한다. 이 시점에 Head는 V0이어야 한다.
5. Proposal의 대상/기준 Revision/이동량을 검토하고 별도로 승인한다.
6. 자동 처리 후 V0/V1 Viewer 차이와 IFC 다운로드를 확인한다. 새로고침해도 기록이 복원된다.

이 절차에 대한 최종 사용자 검토를 요청하며, 별도 요청 전 Product MVP/Pilot이나 지원 Operation 확장으로 자동 진행하지 않는다.
