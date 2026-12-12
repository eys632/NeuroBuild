# 기존 LLM의 전체 배치 오수락 방지 실험

2026년 12월 12일 · [검토용 변경안](legacy-guard.patch) · **별도 사본 검증 완료, 운영 미적용**

[원래 오류](../../runtime/generalization/experiment11/legacy-note.md)에서 사용자는 기존 요소의 보존을 요구했다. 모델이 전체 배치인 `create_layout`을 고른 뒤 폭·깊이만 확인해 완료로 표시했다. 이 경로에서 기존 객체 9개의 ID를 바꾸는 제안이 나왔으며 실제 승인이나 저장은 없었다.

실험 12의 일반 Agent와 이 호환 경로를 분리했다. 고정된 general-3, 8083 작업실과 실행 중인 서버의 동작은 그대로다. 따라서 현재 8083의 기존 LLM에는 여전히 이 오수락 위험이 있다. 다음 내용은 [격리된 소스 사본](../../runtime/generalization/experiment12/dev-legacy/)에서만 동작을 확인했다.

## 변경 범위

- 실행 모드에 ‘제한 LLM’을 표시한다. 대화 기록과 일반 전송 안내에서 가구 한 개 이동 및 외벽당 기본 창문 한 개라는 범위를 표시한다. 요청을 다른 Agent로 자동 전송하지 않는다.
- 일반 전송을 모델이 전체 배치 생성으로 분류하면 설계 모델을 호출하기 전에 중단한다. 사용자가 별도의 ‘단층 전체 배치 요청’을 선택하고 확인해야만 `layout_only=true`를 요청에 담는다. 이 옵션은 기존 live 모드에만 적용된다. 사용자가 해당 동작을 선택했으나 모델이 다른 작업으로 해석해도 차단한다. 문장 속 특정 단어나 객체를 검사해 분기하지 않는다.
- 승인과 별개인 전체 배치 제안 요청을 해당 작업의 사용자 이벤트로 보존한다. 모델의 출력으로 동의가 생기지 않는다. 서버는 제안 게시 시에도 사용자가 지정한 범위와 명령을 대조한다. 이전 live 전체 배치 중 동의 기록이 없는 작업의 명령은 작업 목록과 상세 조회에서 숨기고 ‘과거 제안 · 교체 동의 없음’으로 표시한다. 원래 협업 이벤트를 삭제하거나 과거 DB의 상태를 바꾸지 않는다.
- 기존 LLM의 `completed`는 처리 종료라는 호환용 값으로 유지한다. 화면에는 ‘명령 제안 · 요구사항 미검증’으로 표시한다. 검토 모델의 승인이나 명령 형식 검사만으로 원문 충족을 인정하지 않는다.
- 사용자가 기존 도면을 새로 교체하는 Revision 저장을 누르면 다시 별도 확인을 받는다. 서버는 이미 객체가 있거나 가져온 네이티브 IFC인 경우 `replace_existing_layout=true`가 없는 배치 저장을 HTTP 422로 차단한다. 기존 Revision 일치 검사를 유지한다. 새 동의 정보는 엄격한 불리언이다. 빈 프로젝트의 최초 배치에는 전체 교체 동의를 요구하지 않는다.

## 검증

사본의 기준은 로컬 Git `fca2c68`이고 운영 관련 파일은 `5ce2b7a`와 동일하다. 기존 프로젝트의 Python 환경과 복사한 Node 패키지를 사용했다. 신규 설치 및 모델 호출은 없었다.

1. 최초 [백엔드 실행](../../runtime/generalization/experiment12/dev-legacy/unittest.log)에서 사본의 임시 runtime 디렉터리와 VM 준비 증거가 없어 오류 15건과 실패 2건이 났다. 임시 폴더를 준비하고 기존 개발망 철거 기록과 VM ID를 대조해 복사했다. 기존 테스트의 VM 연결이나 검사를 우회하지 않았다.
2. [사본의 백엔드 재시험](../../runtime/generalization/experiment12/dev-legacy/unittest2.log)은 142개 통과했다. 두 개를 추가해 분류와 요청 범위의 양방향 불일치, 과거 동의 없는 명령의 비노출 및 원 이벤트 보존을 확인했다. 기존 배치 저장 시험에서 동의 없는 요청의 차단과 승인 후 저장을 확인했다. [TypeScript와 Vite 빌드](../../runtime/generalization/experiment12/dev-legacy/build.log)도 통과했다.
3. 별도 테스트 DB와 127.0.0.1 임시 포트를 사용했다. [Chrome 기록](../../runtime/generalization/experiment12/dev-legacy/browser.json)에서 모델의 잘못된 전체 배치 분류를 고정 응답으로 재현했다. [일반 요청 차단](../../runtime/generalization/experiment12/dev-legacy/blocked.png), 전체 배치 요청 취소, [명시적으로 요청한 9×7m 배치 미리보기](../../runtime/generalization/experiment12/dev-legacy/proposal.png), 저장 취소 후 Revision 1 유지, 명시적 교체 승인 후 [Revision 2 재열기](../../runtime/generalization/experiment12/dev-legacy/reopened.png)를 실제 웹 UI와 FastAPI로 확인했다. [서버 시험기](../../runtime/generalization/experiment12/dev-legacy/browser.py)와 [브라우저 시험기](../../runtime/generalization/experiment12/dev-legacy/browser.mjs)는 Ollama를 호출하지 않는다. 브라우저 예외 및 외부 요청은 0건이다. 이 결과는 모델의 자연어 해석 능력 지표에 포함하지 않는다.
4. 루트에서 `git apply --check --whitespace=error-all experiments/legacy12/legacy-guard.patch`가 통과했다. 또 다른 별도 사본에 패치를 적용했을 때 변경된 파일 6개의 내용이 시험 사본과 바이트 단위로 일치했다.

## 적용 전 한계와 판단

- 전체 배치 요청과 기존 도면 교체 확인은 서로 다른 의사표시다. 서버는 요청 플래그와 작업 이벤트를 확인한다. 외부 프로그램이 플래그를 직접 제출한 경우 사용자가 실제로 화면을 읽었는지 증명할 수는 없다. 기존 소유권·Revision 검사를 유지하며 새 인증 체계를 추가하지 않았다.
- 기존 앱에서 직접 편집·DEMO·기존 LLM은 같은 배치 저장 API를 사용한다. 교체 저장 조건은 세 경로에 모두 적용되므로 별도 API 클라이언트도 동의 플래그를 보내야 한다. 새 서버와 UI를 함께 적용할 때만 확인 흐름이 온전히 동작한다. 이번에는 사본에서만 시험했다.
- 가구 이동과 기본 창문 사이의 오분류, 잘못된 수치, 복합 요청 누락 등은 여전히 가능하다. 모든 요구를 해결했다는 오해를 줄이려고 제안을 미검증으로 표시했다. 이 패치를 건축 적합성 검증이나 범용 해결 능력 개선의 증거로 사용하지 않는다.
