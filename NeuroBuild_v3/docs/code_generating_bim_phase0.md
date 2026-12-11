# NeuroBuild_v3 코드 생성형 BIM 에이전트 Phase 0

2026년 12월 11일 · 기준 작업 폴더 `D:\NeuroBuild_v3`

## 1. 결론과 조사 범위

- 현재 작업실은 FastAPI와 SQLite에서 프로젝트·Revision·작업 이력을 관리하고, Three.js에서 Revision의 JSON 형상을 렌더링한다. IfcOpenShell은 실제 IFC 읽기·생성·위치 수정·개구부와 창문 추가에 쓰인다.
- 최초 창문 요청은 기획·검토 응답의 `objective=unsupported` 때문에 **설계 호출 전에 중단**됐다. 동일 문장의 후속 실모델 호출에서는 현재의 고정 창문 명령이 완료됐고 별도 브라우저 검증에서는 IFC까지 저장됐다. 범용 코드 생성 기능은 미구현이다.
- 새 구조에서는 **검증된 IFC를 Revision의 기준으로 삼고**, 같은 바이트에서 미리보기 메시를 파생한다. 기존 작업실과 운영 화면, SQLite, IFC 다운로드, Revision 이력을 활용한다. 두 LLM의 작업을 Python이 조정하고, 생성 Python은 CPU 전용 폐기형 Linux VM에서 실행한다.
- VS Code 창 제목과 해당 폴더의 워크스페이스 URI, 현재 PowerShell 경로를 대조해 프로젝트 루트가 일치함을 확인했다. Git 저장소는 감지되지 않았다. 조사 시점에 NeuroBuild와 Ollama 리스너가 없어 모델 운용은 보존된 실제 호출·측정 기록에서 확인했다. 최초 실패 당시의 전체 프롬프트 원문과 코드 스냅숏은 확보되지 않았다.
- 조사 근거는 현재 구현과 테스트 소스, 설치 메타데이터, 읽기 전용 OS 조회, 기존 실행·브라우저 산출물이다. 로컬 DB 기록은 활성 서버와 WAL 파일이 없는 상태에서 읽기 전용 URI로 조회했고, 보고서에는 필요한 판정·집계만 실었다. 새 테스트 실행은 임시 DB를 만들고 Vite 빌드는 `dist`를 기록하므로 Phase 0의 파일 변경 범위에 맞춰 기존 테스트 소스와 산출물을 확인했다. 테스트, 빌드, 브라우저 실험의 신규 실행 결과는 없다. [BIM 테스트의 임시 DB](../tests/test_bim.py#L19) · [프런트엔드 빌드 명령](../frontend/package.json#L6)


기존 테스트는 가져오기 원본 보존, 이동 미리보기와 다운로드, 창문·개구부 관계, 동시 저장과 실모델 응답을 모의한 경로를 다룬다. `frontend/dist/index.html`과 자산은 12월 11일 05:08 KST의 기존 빌드 산출물이다. 브라우저 검증 스크립트와 결과는 아래 창문 사례에 근거를 별도로 제시했다. [BIM 회귀 테스트](../tests/test_bim.py#L40) · [IFC 창문 관계 검증](../tests/test_bim.py#L111) · [실제 모드 모의 테스트](../tests/test_operations.py#L225)

## 2. 현재 서비스 구조와 기능 상태

| 영역 | 상태 | 구현과 근거 |
| --- | --- | --- |
| 프런트엔드 | 실제 구현 | React·TypeScript·Vite의 작업실, 프로젝트, 협업, 모니터링, 운영 화면. 선택한 프로젝트와 작업 이력을 조회하고 모드와 실패 상태를 표시한다. [App](../frontend/src/App.tsx#L10) · [Studio](../frontend/src/Studio.tsx#L139) · [Projects](../frontend/src/Projects.tsx#L16) · [Admin](../frontend/src/Admin.tsx#L68) |
| API·백엔드 | 실제 구현 | FastAPI 시작 시 BIM DB, 작업 큐, 모니터를 초기화한다. 빌드된 UI와 REST API를 제공하며 로컬 실행 스크립트는 `127.0.0.1:8000`에 바인딩한다. Host와 쓰기 요청의 Origin 점검이 있다. [FastAPI 진입점](../backend/main.py#L14) · [실행 스크립트](../scripts/start.cmd#L26) |
| BIM 명령·IFC·Geometry | 실제 구현, 범위 제한 | `move`, `create_layout`, `add_exterior_windows`만 입력 계약으로 받는다. IFC 읽기·쓰기·형상 추출, 기본 배치·특정 창문 추가·특정 가구 이동을 제공한다. [명령 모델](../backend/bim.py#L37) · [IFC 구현](../backend/ifc.py#L37) |
| 3D·2D Viewer | 실제 구현 | Three.js 0.180.0. JSON 박스와 삼각형 메시, 카메라, 선택, 가구 이동, 임시 미리보기, 2D 직교 투영을 제공한다. [의존성](../frontend/package.json#L11) · [Viewer](../frontend/src/Viewer.tsx#L8) |
| DB·프로젝트·Revision | 실제 구현 | SQLite에 Project Head, Revision의 화면 스냅숏과 IFC BLOB, 작업·이벤트를 둔다. 새 프로젝트, 직접 가져오기, 이력·다운로드, 낙관적 Revision 검사를 제공한다. [DB 연결](../backend/store.py#L12) · [프로젝트 스키마](../backend/bim.py#L120) · [저장](../backend/bim.py#L286) |
| LLM 호출·프롬프트·구조화 결과 | 실제 구현 | Ollama 스트리밍 호출에 Pydantic JSON Schema를 전달한다. 요구사항·명령 제안·검토 결과를 파싱하며 각 역할의 프롬프트가 코드에 정의돼 있다. 과거 실모델 호출 기록이 확인된다. [Gateway](../backend/model_gateway.py#L110) · [스키마](../backend/workflows.py#L74) · [프롬프트](../backend/workflows.py#L636) |
| 오케스트레이션·협업 | 실제 구현 | 단일 FIFO 작업 처리기에서 요구사항 정리, 설계와 검토를 순차 실행한다. 최초 설계 뒤 최대 두 번 재설계하며, 결과와 실제 호출 횟수를 이벤트로 표시한다. [Worker](../backend/workflows.py#L362) · [반복 처리](../backend/workflows.py#L543) · [타임라인](../frontend/src/Admin.tsx#L68) |
| DEMO | 고정 시나리오 | 8 × 6 m 단층 배치, 선택 가구 X축 +1 m 중 하나를 실행한다. 첫 반려와 재설계도 미리 정해진 결과이며 모델 호출은 0회다. 실제 모드 실패는 해당 작업의 실패 상태로 남는다. [DEMO 분기](../backend/workflows.py#L469) · [고정 제안](../backend/workflows.py#L622) · [실패 회귀 테스트 소스](../tests/test_operations.py#L116) |
| 서버·모델 관제 | 구현 확인, 이번 라이브 동작 미확인 | psutil, `nvidia-smi`로 약 3초 간격에 최대 80개 표본을 관리한다. 실패한 계측은 빈 값으로 전달한다. Ollama `/api/tags`와 `/api/ps`에서 설치·상주를, 호출 기록에서 상태·지연·처리량을 읽는다. [계측](../backend/monitoring.py#L20) · [모델 인벤토리](../backend/model_gateway.py#L76) · [관제 화면](../frontend/src/Admin.tsx#L151) |
| 사용자·운영 | 일부 구현 | 브라우저 세션은 12초 하트비트와 45초 관측 창으로 집계한다. 신규 요청 일시 중지, 대기·실행 중 취소 및 이력을 제공한다. 일시 중지는 새 제출에 적용되며 기존 큐는 처리될 수 있다. 현재 취소는 작업 상태와 스트림 확인 지점에 의존한다. 계정, 인증, 권한 분리, OS 실행 격리는 미구현이다. [하트비트](../frontend/src/App.tsx#L44) · [운영 API](../backend/workflows.py#L299) |

## 3. 외벽 창문 요청의 최초 실패와 현재 흐름

### 확인된 사건

| 한국 시간 | 기존 기록에서 확인한 결과 |
| --- | --- |
| 12월 11일 05:02:26–05:02:28 | `창문을 외벽에 하나씩 만들어줘.`가 기준 Revision 1에서 실패했다. 큐 등록 → 실행 → 기획·검토 `qwen3:4b` 1회 → `objective=unsupported` 요구사항 저장 → 실패 순서다. 사용자에게 제시된 ‘단층 개념 배치와 가구 한 개의 X/Y 이동’ 오류와 일치한다. 설계 이벤트와 실행할 명령이 없다. |
| 05:09:39–05:09:47 | 별도 기존 브라우저 검증 기록에서 같은 문장이 기획·설계·검토 순서로 실제 모델 3회를 거쳐 `add_exterior_windows`를 반환했다. 같은 검증의 기준 Revision 1에는 창문 0개, 승인된 Revision 2에는 5개가 있다. 저장·새로고침·다운로드 확인 로직과 기존 IFC 산출물이 남아 있다. [브라우저 검증 기록](../runtime/window-check/browser.mjs#L69) |
| 05:10:38–05:10:46 | 기본 운영 DB에서도 같은 문장으로 모델 3회 호출 후 `add_exterior_windows` 제안이 완료됐다. 해당 작업의 완료 기록은 제안과 검증까지이며 해당 프로젝트의 승인 Revision은 관찰되지 않았다. |

DB 근거는 `runtime/neurobuild.sqlite3`와 `runtime/window-check/db/neurobuild.sqlite3`의 작업·이벤트 및 Revision 집계다. 실행 기록에는 오류가 발생하기 전 요구사항 객체가 저장돼 있다. 따라서 직접 원인은 **`unsupported` 분류를 작업 오류로 바꾸는 분기**다. 현재 대응 위치는 `run_job`의 `backend/workflows.py:511–516`이다. `process_queue`와 `finish_job`이 실패 상태를 저장한다. Git이나 당시 소스 사본이 없어 최초 실행 파일의 정확한 줄 번호와 그때 전달된 프롬프트·스키마 전문은 확인할 수 없다. [현재 차단 분기](../backend/workflows.py#L511) · [실패 상태 저장](../backend/workflows.py#L374)

### 현재 소스에서의 경로

1. 작업실의 실제 LLM 모드가 프롬프트, 프로젝트 ID, 기준 Revision, 선택 객체를 모아 `POST /api/jobs`로 전송한다. API는 일시 중지, Head와 선택을 확인한 뒤 작업을 큐에 넣는다. [사용자 입력과 제출](../frontend/src/Studio.tsx#L139) · [브라우저 API](../frontend/src/api.ts#L116) · [작업 접수](../backend/workflows.py#L263)
2. `run_job`이 기준 상태를 읽고 `call_role`로 기획·검토 모델을 호출한다. `ModelGateway.generate`가 `/api/chat`에 지시문과 JSON Schema를 보낸 뒤 구조화 결과를 Pydantic으로 파싱한다. 현재 `Requirements.objective`와 지시문은 외벽당 기본 창 하나를 `add_exterior_windows`로 표현한다. `unsupported`이면 여기서 중단한다. [모델 호출 및 요구사항 처리](../backend/workflows.py#L439) · [Gateway](../backend/model_gateway.py#L110) · [현재 분류 프롬프트](../backend/workflows.py#L636)
3. 창문 분기가 생성형 배치의 호스트 목록과 고정 사양을 설계·검토에 제공한다. `ExteriorWindowsProposal`의 명령 인자는 `type`뿐이다. `validate_plan`은 BIM 미리보기를 호출해 명령을 점검한다. 외벽 객체당 중앙에 폭 1.2 m, 높이 1.0 m, 창 하단 0.9 m를 적용한다. 예제의 남쪽 외벽이 출입구 양옆으로 나뉘어 총 5개다. 빈 프로젝트, 가져온 IFC 배치, 이미 창문이 적용된 배치 등은 현재의 BIM 조건에 따라 거부된다. [창문 분기](../backend/workflows.py#L519) · [검증 호출](../backend/workflows.py#L607) · [BIM 호스트와 창문 사양](../backend/bim.py#L204)
4. Python이 IfcOpenShell에서 벽 개구부·창문을 만들고 호스트와 창문 메시를 산출한다. 작업 완료 응답은 명령을 제공한다. 사용자가 결과를 열면 `/preview`, 승인하면 `/commit`을 호출한다. 새 Revision의 IFC는 저장된 BLOB을 내려준다. [IFC 실행](../backend/ifc.py#L187) · [결과 열기와 승인](../frontend/src/Studio.tsx#L91) · [미리보기·저장·다운로드](../backend/bim.py#L280)

| 원인 후보 | 판정 |
| --- | --- |
| 모델의 의미 이해 | 의도 해석 자체가 틀렸는지는 미확인이다. 최초 모델 응답은 요구사항 스키마를 통과한 `unsupported`였다. |
| System Prompt | 사용자에게 보인 오류와 최초 분류는 당시의 좁은 제품 범위와 일치한다. 당시 프롬프트 전문은 미확인이다. 현재 프롬프트는 이 입력 패턴을 명시적으로 지원한다. |
| Output Schema | 최초 이벤트는 파싱 실패가 아니다. 당시의 열거형 전체는 미확인이다. 현재 명령 스키마는 고정 창문 명령을 표현하며 수량·치수·호스트·Python 코드는 전달하지 않는다. |
| 코드의 지원 기능 판정 | 직접 차단 원인이다. `unsupported`를 `ModelError`로 변환하므로 설계와 BIM 작업 전에 종료됐다. |
| BIM 함수·객체 구조 | 최초 실행에서는 이 단계에 도달하지 않았으며 당시 함수의 존재 여부는 미확인이다. 현재는 모델별 고정 호스트 판정과 IFC 창문 구현이 있고, 가져온 모델의 외벽 식별이나 자유 치수 편집은 지원 범위 밖이다. |
| Viewer·기타 | 최초 실패 전 Viewer는 실행 경로에 없었다. 현재 Viewer에 실제 절개 벽과 창문을 표시한 기존 기록이 있다. 새 환경에서 추론을 재현하거나 당시 프롬프트를 역추적한 증거는 없다. |

분류 조건만 없애도 새로운 BIM 문제를 실행할 설계 표현과 코드 실행 계약이 생기지 않는다. 후속 단계의 창문 검증은 기존 `add_exterior_windows` 호출에 의존하지 않는 별도 코드 생성 경로에서 수행해야 한다.

## 4. 데이터 기준과 BIM 구현

**현재 분류는 C, 혼합 구조**다. SQLite `projects.revision`이 Head를 가리키며 `project_revisions` 행마다 `objects`와 `warnings` JSON, `ifc` BLOB이 함께 남는다. 새·개념 배치는 JSON의 바닥·벽·가구 배치에서 IFC를 생성하는 A에 가깝다. 가져오기는 원본 IFC를 그대로 보존하고 표시용 JSON을 추출하는 B에 가깝다. 가구 X/Y 이동은 JSON의 위치를 계산하고 이전 IFC BLOB의 해당 배치를 별도로 수정한다. 창문 명령은 기존 IFC를 메모리에서 수정하고 관련 벽·창문 메시만 갱신한다. [Revision 스키마와 조회](../backend/bim.py#L94) · [개념 배치](../backend/bim.py#L66) · [변경 계획과 저장](../backend/bim.py#L254) · [가져오기](../backend/bim.py#L338)

| 항목 | 현재 처리 |
| --- | --- |
| 객체와 관계 | JSON은 `id`, `kind`, 이름, 위치·치수, 회전, 이동 허용 여부와 선택적인 메시를 갖는다. IFC4에서 Project–Site–Building–Storey를 집계 관계로, 객체를 층의 공간 포함 관계로 기록한다. 예제 출입구는 두 벽 사이의 틈이다. 창문은 IFC 개구부의 Void 관계와 창문의 Fill 관계로 표현된다. 가져온 객체의 전체 속성·관계는 IFC BLOB에 남는다. [객체 형태](../frontend/src/Viewer.tsx#L8) · [IFC 생성](../backend/ifc.py#L37) · [개구부 구현](../backend/ifc.py#L187) |
| ID·좌표·단위 | 요소 ID는 IFC `GlobalId`와 연결한다. 자체 생성 요소 ID는 프로젝트·배치 기준 Revision·객체 키에서 결정한다. 새 배치로 교체하면 새 ID가 생긴다. 공간 계층 ID까지 같은 방식으로 보장하지 않는다. Viewer는 m, Z-up을 쓰며 가져온 메시의 X/Y는 바운딩 박스 중심, Z는 최저점이다. 자체 회전은 라디안이고 가져온 객체의 방향은 추출 메시 좌표에 들어 있다. 이동 입력의 m 단위는 IFC의 프로젝트 단위로 변환한다. [ID 생성](../backend/bim.py#L66) · [좌표와 이동](../backend/ifc.py#L109) · [Viewer 좌표계](../frontend/src/Viewer.tsx#L105) |
| 이동·승인 | 마우스 이동 축·방향키·X/Y 입력은 같은 Move 명령으로 연결된다. 미리보기는 저장 없이 계산하고, 승인은 기준 Revision을 다시 검사해 새 행을 추가한다. 현재 승인은 명령을 재계산하므로 미리보기와 동일한 후보 바이트에 대한 승인 증명은 없다. 가져오기는 별도의 경로에서 바로 새 Revision을 추가한다. [직접 편집](../frontend/src/Studio.tsx#L52) · [Revision 경쟁 검사](../backend/bim.py#L286) · [승인](../backend/bim.py#L314) |
| 다운로드·불일치 | 다운로드는 요청 Revision에 저장된 IFC 바이트를 바로 반환한다. IFC 파일을 밖에서 수정해도 Viewer는 자동 반영하지 않으며 가져오기가 필요하다. 추출 생략, 형상 한도, 증분 갱신이나 별도 저장 경로의 차이로 저장 IFC와 화면 표시 범위가 다를 수 있다. [다운로드와 재가져오기](../backend/bim.py#L329) · [추출 한도](../backend/ifc.py#L118) |

| BIM/Geometry 작업 | 확인 상태 |
| --- | --- |
| IFC 읽기와 저장 | 실제 구현. STEP 입력을 파싱해 프로젝트가 있는지 확인한다. 가져오기 상한은 16 MiB다. 가져온 원본을 그대로 저장하며 생성·수정 결과는 STEP으로 직렬화한다. [파싱](../backend/ifc.py#L71) · [가져오기](../backend/bim.py#L349) |
| 생성·수정·삭제 | 바닥·벽·예제 가구와 생성 배치의 창문·개구부는 실제 생성한다. 특정 가구 위치와 외벽 형상을 수정한다. 문 생성, 일반 객체 삭제·회전 편집, 자유 형상 저작은 미구현이다. 자체 배치의 고정 회전은 생성에 적용된다. [생성](../backend/ifc.py#L37) · [이동](../backend/ifc.py#L160) · [창문](../backend/ifc.py#L187) |
| 관계 관리·형상 추출 | 공간 계층·포함과 창문 Void/Fill 관계를 생성한다. 가져온 객체 중 표현이 있고 테셀레이션 가능한 요소는 월드 좌표 메시로 추출한다. 전반적인 IFC 관계 수정 API는 미구현이다. [형상 추출](../backend/ifc.py#L109) · [관계 구현](../backend/ifc.py#L207) |
| 충돌·IFC 검증 | STEP/프로젝트 확인, 이동 가능 객체·대상 호스트·형상 추출 검사와 명령 조건이 있다. 독립 IFC Schema/EXPRESS 검사, 변경 전후 비교, 일반 충돌 검사, 구조 안전·법규 검증은 앱에 연결돼 있지 않다. [IFC 파싱](../backend/ifc.py#L71) · [BIM 명령 검사](../backend/bim.py#L199) |

로컬 `.venv`의 IfcOpenShell 0.8.4 설치 메타데이터와 실제 앱의 `ifcopenshell.api` 및 `ifcopenshell.geom` 사용이 일치한다. NumPy는 배치 행렬과 형상 처리를 지원한다. Phase 1에서는 고정 라이브러리를 가진 게스트에서 합성 IFC에 대해 표준 API를 호출하는 사람이 작성한 코드를 먼저 검증한다. 현재 공개 문서와 로컬 고정 버전이 다르므로 사용할 API와 Linux wheel은 실행 이미지에서 확인한다. [고정 의존성](../backend/requirements.txt#L1) · [IfcOpenShell 기하 처리](https://docs.ifcopenshell.org/ifcopenshell-python/geometry_processing.html) · [IfcOpenShell 개구부 API](https://docs.ifcopenshell.org/autoapi/ifcopenshell/api/feature/index.html)

## 5. Viewer와 IFC 기준 전환

Viewer는 `BimObject.mesh`의 정점·인덱스를 Three.js `BufferGeometry`로 표시하고, 메시 필드가 없으면 박스 표면을 그린다. IFC나 GLB를 직접 파싱하는 경로는 없다. 가져오기 추출기는 표현이 있는 `IfcElement`에서 가상 요소와 Feature 요소 등을 제외하고 최대 300개, 좌표값 450,000개, 인덱스 300,000개를 허용한다. 실패한 요소는 안내에 포함된다. 코드가 새로운 클래스나 복잡한 형상을 생성해도 테셀레이션과 한도를 만족하면 기존 메시 렌더러에 표시할 수 있다. 클래스별 전문 속성, 원 IFC 재질, 공간·Feature 전반의 시각화는 제한된다. [메시 구성](../frontend/src/Viewer.tsx#L51) · [추출 정책](../backend/ifc.py#L118)

객체 목록 또는 레이캐스트로 `GlobalId`를 선택하고, 속성 패널에서 이름·유형·위치·치수 등을 본다. 가져온 IFC의 표시 좌표는 원시 배치 원점과 다를 수 있다. 2D는 같은 장면의 직교 투영이다. 미리보기는 일시 스냅숏을 사용하며 승인·가져오기·충돌 후 재조회·새로고침 때 Head 장면이 갱신된다. 프로젝트 이력에서는 과거 IFC를 내려받을 수 있고 과거 Revision을 직접 여는 Viewer는 없다. [선택과 장면 갱신](../frontend/src/Viewer.tsx#L327) · [속성 및 편집](../frontend/src/Studio.tsx#L246) · [과거 이력](../frontend/src/Projects.tsx#L70)

IFC는 임의의 요소·관계·형상을 보존하고 다른 BIM 도구와 교환할 수 있으므로 장기 기준으로 적합하다. 형상 처리 비용과 IFC 버전·단위·지리좌표 차이는 변환 계층에서 관리한다.

1. 기존 Revision의 IFC 원본과 JSON을 그대로 둔다. 새 Revision의 IFC를 먼저 검증하고 같은 IFC에서 메시·속성 데이터를 만든다. 프로젝트·Revision 또는 후보·IFC 해시·변환기 버전과 설정으로 파생 캐시를 식별한다. 이전 JSON은 호환 경로로 쓰고 변환 생략과 오류를 표시한다.
2. 초기에는 기존 Three.js의 카메라·선택·가구 이동·박스/삼각형 메시 입력을 유지한다. 요소 참조를 `(project_id, revision, GlobalId)`로 해석하고, IFC 클래스와 화면 분류를 별개 필드로 둔다. 변환기는 월드 배치와 m 단위를 명시하며 정밀도 개선용 화면 원점 이동을 IFC 좌표와 분리한다. 기존 생성 배치 출처는 명시적 메타데이터로 남겨 현재 ‘바닥에 메시가 있는지’에 기대는 창문 정책을 대체한다.
3. JSON 전송·메모리 비용이 측정되면 GLB와 GlobalId·속성 매핑을 검토한다. Z-up Viewer와 glTF Y-up 사이의 변환, 재질, 요소별 선택, 좌표 왕복과 성능을 비교한다. Viewer 교체는 이 전환의 선행 조건이 아니다. [IfcOpenShell 메시 및 GLB 출력](https://docs.ifcopenshell.org/ifcopenshell-python/geometry_processing.html#geometry-serialisation) · [glTF 좌표와 단위](https://registry.khronos.org/glTF/specs/2.0/glTF-2.0.html#coordinate-system-and-units) · [Three.js GLTFLoader](https://threejs.org/docs/pages/GLTFLoader.html)

## 6. 실제 모델과 PC 환경

| 항목 | 확인 결과 |
| --- | --- |
| Windows와 가상화 | Windows 11 Pro 10.0.26300. 펌웨어 가상화 및 하이퍼바이저 감지 값은 참이다. Hyper-V 역할, VirtualMachinePlatform, WSL 및 Windows Sandbox 선택 기능은 `InstallState=2`(비활성)다. `wsl.exe` 런처는 있으나 활성 WSL2와 등록 배포는 확인되지 않았다. Hyper-V 게스트 기동 가능 여부는 별도 실증이 필요하다. [Windows 기능 상태 정의](https://learn.microsoft.com/en-us/windows/win32/cimwin32prov/win32-optionalfeature) |
| CPU·RAM | AMD Ryzen 7 9800X3D. CIM 보고는 8코어, 논리 프로세서 8개다. 32 GiB 모듈 2개로 64 GiB가 설치됐고 OS는 시스템 RAM 61.61 GiB를 보고했다. |
| GPU·드라이버 | `nvidia-smi`가 RTX 4090 및 Driver 621.47을 인식했다. 단일 시점에서 VRAM 982 / 24,564 MiB, GPU 4%, 32.28 °C, 27.36 W였다. 모델별 현재 VRAM은 관측할 실행 모델이 없었다. |
| 드라이브 | 프로젝트가 있는 D 드라이브에 약 3,249.84 GiB 여유가 있었다. |
| Python·가상환경 | 프로젝트 `.venv`는 Python 3.11.9이며 시스템 site-packages를 사용하지 않는다. 베이스 Python은 기존 D 드라이브의 별도 위치에 의존한다. PATH의 `python`은 Store 실행 별칭이었다. [가상환경 구성 설명](../README.md#L19) |
| Node.js·npm·Git | 프로젝트 휴대용 Node.js 22.21.1과 npm 10.9.4가 있다. Git은 2.56.1.windows.2로 실행되며 현재 루트는 저장소로 인식되지 않았다. |
| BIM·API 설치 | 로컬 패키지 메타데이터에서 IfcOpenShell 0.8.4, FastAPI 0.121.3, Pydantic 2.14.4, Uvicorn 0.38.0, psutil 7.2.2를 확인했다. |
| Ollama·Docker | 프로젝트 휴대용 Ollama 바이너리가 있고 과거 버전 응답은 0.40.21이다. Docker 명령, 표준 Desktop 설치 경로와 서비스는 감지되지 않았다. 별도 위치의 설치까지 확인한 것은 아니다. |
| 현재 서비스·포트 | `8000`, `8001`, `5173`, `11434`의 대상 TCP 리스너와 Ollama 프로세스는 조사 시점에 관측되지 않았다. NeuroBuild 기본 `127.0.0.1:8000`, Vite 개발 설정 `127.0.0.1:5173`, Ollama 기본 `127.0.0.1:11434`는 구성값이다. [Vite](../frontend/vite.config.ts) · [로컬 실행](../scripts/start.cmd#L26) · [Ollama 설정](../scripts/ollama-local.py#L28) |

로컬 모델 매니페스트는 `qwen3:4b` 한 태그를 가리킨다. GGUF 메타데이터는 4.0B, `Q4_K_M`이고 가중치 레이어는 2,497,280,480 B(약 2.33 GiB)다. 실제 창문 작업 기록에서는 **기획·검토와 건축설계 두 역할이 동일 모델 태그를 순차 사용**했다. 조사 시점 상주 모델은 관측되지 않았다. 역할별 환경 설정이 별도지만 이 기록에서 사용된 모델은 하나다. [환경 설정](../.env.example) · [역할과 모델 설정](../backend/model_gateway.py#L19) · [Ollama 상주 모델 API](https://docs.ollama.com/api/ps)

프로젝트 런처는 context 4,096, 병렬 요청 1개, 상주 모델 최대 1개, 루프백·로컬 모드로 구성한다. Gateway는 `/api/chat` 스트림의 `format`에 JSON Schema를 보내고 결과를 Pydantic으로 검사한다. `think=false`, 온도 0, 생성 상한 2,048 토큰, 기본 타임아웃 설정 120초, `keep_alive=0`이다. 요청 이벤트의 모델 호출 수는 실제 전송을 시도한 횟수이며 성공은 구조화 결과 이벤트로 확인한다. [Gateway 호출](../backend/model_gateway.py#L110) · [카운트 기록](../backend/workflows.py#L439) · [로컬 런처](../scripts/ollama-local.py#L28) · [Ollama 구조화 출력](https://docs.ollama.com/capabilities/structured-outputs)

기존 `runtime/llm-eval/benchmark.json`의 12월 11일 04:40–04:41 KST 시험에서 4,096 컨텍스트 모델의 Ollama `size_vram`은 3,180,247,121 B(약 2.96 GiB)였다. 전체 카드 VRAM은 기준 717 MiB에서 최대 4,150 MiB로 관측됐다. 짧은 시험 4회에서 cold 응답은 약 47.72초였고 warm 3회는 약 0.49–0.50초였다. 이 표본은 코드 생성 작업의 지연이나 장문 성공률을 대표하지 않는다.

**RTX 4090 운영안**은 기존 모델 한 태그로 두 역할을 순차 실험하는 것이다. 4,096 컨텍스트에서 시작해 긴 IFC 조사·코드에 대한 입력 절단, 출력 잘림, 품질을 측정한다. 호스트 Ollama에만 GPU를 쓰고 게스트는 CPU로 제한한다. 승인된 측정 단계에서 유휴 상주 시간과 무상주를 비교하고 시작 지연, 요청 p50/p95, 생성 속도, 컨텍스트·동시성별 VRAM 상한을 기록한다. 품질이 기준에 미달할 때 두 번째 태그 후보, 예상 가중치 크기, 추가 VRAM을 제시해 별도 승인을 받는다. 그 경우도 역할을 우선 순차 전환하며 동시 상주는 측정 뒤 결정한다. [Ollama 동시 요청과 메모리](https://docs.ollama.com/faq)

## 7. 코드 실행 환경 선택

| 방식 | 비교와 판단 |
| --- | --- |
| 별도 Linux VM | **권장.** Hyper-V 기능 활성화와 실제 게스트 부팅을 승인받아 검증한다. 네트워크 어댑터·GPU·공유 폴더 없이 고정 이미지와 작업별 폐기 가능한 디스크를 사용한다. 권한이 낮은 작업 프로세스와 자원 제한을 두며 게스트 내 OCI 컨테이너는 필요할 때 재현성과 추가 제한을 위해 사용한다. [Hyper-V 요구사항](https://learn.microsoft.com/en-us/windows-server/virtualization/hyper-v/get-started/install-hyper-v#check-requirements-for-windows) |
| Docker Desktop의 Linux 컨테이너 | 이미지와 자원·네트워크·읽기 전용 입력 구성이 간편하다. WSL2 백엔드에서는 커널 공유 및 Windows 통합 설정을 고려해야 한다. ECI 등 추가 보호는 버전·라이선스·백엔드 조건이 있다. 별도 VM을 선택할 수 없는 경우에만 합성 데이터와 별도 승인 범위로 비교한다. [Docker WSL2 보안](https://docs.docker.com/desktop/features/wsl/#wsl-2-security-in-docker-desktop) · [ECI 제약](https://docs.docker.com/desktop/enterprise/hardened-desktop/enhanced-container-isolation/limitations/) |
| WSL2와 추가 격리 | Linux 의존성 확인에는 편리하다. 배포만 실행하면 호스트 드라이브·Windows 실행 파일·네트워크 연동이 존재할 수 있다. 자동 마운트·interop·네트워크와 다른 배포의 영향까지 검증해야 하며 이 PC의 기본 실행 경계로 채택하지 않는다. [WSL 설정 범위](https://learn.microsoft.com/en-us/windows/wsl/wsl-config) |
| Windows Sandbox·Python venv | Windows Sandbox는 폐기형 시험 후보지만 네트워크·GPU·클립보드·매핑 설정과 자동 반복 배치 방식을 별도 검증해야 한다. Python venv나 폴더는 패키지 정리에 쓰며 접근 권한을 격리하지 않는다. [Windows Sandbox 설정](https://learn.microsoft.com/en-us/windows/security/application-security/application-isolation/windows-sandbox/windows-sandbox-configure-using-wsb-file) |

### Phase 1에서 검증할 작업 계약

- 호스트는 입력 IFC의 해시를 기록하고 읽기 전용 복제본, 스크립트, 버전이 있는 작업 입력 명세만 제공한다. 작업마다 깨끗한 쓰기 공간을 쓰고 원래 IFC, 서비스 소스, 개인 파일, SQLite, 환경변수와 Secret, 호스트 제어 소켓은 제공하지 않는다. 입력은 읽기 전용 미디어나 호스트가 시작하는 제한된 Hyper-V 소켓을 검증한다. 출력은 정해진 타입의 제한된 바이트만 수신하며 호스트에서 게스트 제어 파일시스템을 직접 마운트하지 않는다. [Hyper-V 통합 서비스와 소켓](https://learn.microsoft.com/en-us/windows-server/virtualization/hyper-v/make-integration-service)
- 작업 환경은 네트워크·GPU 없이 낮은 권한으로 실행하고 Python·IfcOpenShell·필수 기하 의존성을 버전 및 이미지 해시로 고정한다. 패키지 설치·사용자 명령 셸·호스트 폴더 연결 기능은 작업 계약에 두지 않는다. OCI를 쓰면 읽기 전용 기본 파일시스템, 비권한 사용자와 별도 자원·네트워크 제한을 설정한다. [Docker 자원 제한](https://docs.docker.com/engine/containers/resource_constraints/) · [네트워크 none](https://docs.docker.com/engine/network/drivers/none/) · [읽기 전용 입력](https://docs.docker.com/engine/storage/bind-mounts/)
- 합성 도면의 초기 실험값은 2 vCPU, 4 GiB RAM, 실행 60초, 프로세스 32개, 임시 쓰기 64 MiB·256개, 후보 IFC 하나 최대 16 MiB, stdout/stderr 합계 256 KiB다. VM 부팅·검증에도 별도 제한과 작업 전체 기한을 둔다. 이 수치는 기능과 실패 경계를 검증하기 위한 제안이다. 일반 프로젝트의 IFC 상한은 실제 데이터로 조정한다.
- 시간 초과·사용자 취소·한도 위반이면 외부 관리자가 프로세스 트리 또는 해당 게스트를 종료하고 폐기한다. 서버 재시작 때 중단 작업과 폐기 공간을 정리한다. 종료 코드·소요시간·제한 위반·잘린 로그를 시도별로 기록한다. 개인·DB·시크릿을 대신하는 합성 테스트 파일과 연결 검사로 접근 차단을 증명한다.
- VM 기능의 활성화나 다운로드는 별도 승인 대상이다. 최소 Linux 설치 미디어와 런타임에 대해 다운로드 약 1–3 GiB, 로컬 VM·테스트용 초기 여유 공간 약 8–20 GiB를 검토값으로 둔다. 실제 이미지·wheel 크기와 설치 영향, 재부팅 여부는 설치 전 확인한다. VM 데이터와 실행 이미지, 테스트 작업물은 프로젝트 폴더 안에 둔다.

## 8. 새 아키텍처와 협업 기록

`사용자 자연어 → LLM 02 기획 → 요구사항·수락 조건 → LLM 01 설계 및 IFC/API 조회 → Python 작업 코드 → CPU 격리 실행 → 종료 정보·후보 IFC → 독립 검증 → LLM 02 검토 → 같은 후보의 3D 미리보기 → 사용자 승인 → 새 IFC Revision`

실행·검증 실패와 검토 반려는 통제된 진단을 LLM 01에 돌려준다. Python 오케스트레이터가 기준 상태 고정, 역할 입력 조회, 단계 전이, 실행 취소, 저장과 승인 권한을 갖는다. 최초 코드 뒤 전체 작업에서 최대 두 번 수정하며 실행 오류, 독립 검사 실패, 검토 반려가 같은 한도를 공유한다. 동일 코드·진단 반복, 전체 기한, 한도 위반, 취소, 기준 Head 변경 등으로 중단한다. IFC 결과가 갖춰져도 확정할 수 없는 요구사항은 미검증으로 남겨 검토자와 사용자에게 보인다.

| 제안 모듈 | 책임과 연결 |
| --- | --- |
| `backend/workflows.py`와 `model_gateway.py` 확장 | LLM 02는 요구사항·대상·제약·수락 조건을 구조화하고 검증 결과에 대한 검토 의견을 낸다. LLM 01은 작업 계획·조회 요청·Python 문자열·예상 변경을 반환하고 수정을 담당한다. 열거형 BIM 명령 경로는 직접 편집과 기존 DEMO의 호환 경로로 남긴다. 두 역할의 입력·출력을 검증하고 별도 총괄 LLM 없이 Python이 작업을 관리한다. |
| 신규 `backend/ifc_facts.py` 또는 동등 모듈 | 고정 Revision의 IFC에서 schema·단위·층·GlobalId·객체 속성·관계·형상 요약을 제한된 조회로 반환한다. 오케스트레이터가 버전이 고정된 IfcOpenShell API 발췌본을 제공한다. IFC 레이블·속성, 도구 반환값과 로그는 데이터로 처리하고 모델이나 게스트에 인터넷 권한을 부여하지 않는다. |
| 신규 `backend/sandbox_runner.py`와 게스트 작업 이미지 | 기준 IFC 복제본·코드·작업 명세를 전달하고 격리 실행한다. 게스트는 고정 IfcOpenShell 및 기하 라이브러리를 직접 사용할 수 있다. 추가 기하 라이브러리는 필요한 기능과 배포 규모를 검토해 이미지 명세에 고정한다. 결과 계약은 제한된 로그와 IFC 후보 바이트다. 모델은 SQL·서비스 코드·IFC 원문을 직접 작성하거나 원본·DB에 접근할 권한을 받지 않는다. IFC는 IfcOpenShell이 직렬화한다. |
| 신규 `backend/ifc_verifier.py`와 `backend/ifc_projection.py` | 코드 실행과 별도의 프로세스·격리 구역에서 IFC 파싱·검증·의미 차이 계산을 수행한다. 검증된 후보 해시에서 Viewer 메시·속성·차이 요약을 파생한다. 형상 처리 프로그램도 오염 가능성을 고려해 시간·메모리 제한을 둔다. |
| `backend/bim.py`와 `store.py` 확장 | 개정 보존, 기준 Head 검사, 기존 다운로드를 재사용한다. 후보 등록, 해시 연결, 만료·중복 승인 처리와 원자적 Revision 저장을 추가한다. SQLite는 그대로 사용한다. |
| `frontend/src/Studio.tsx`, `api.ts`, `Admin.tsx` 확장 | 동일한 후보를 직접 편집과 자연어 작업에서 미리보고 승인한다. Viewer 카메라·선택·가구 제스처를 유지한다. 작업 상태, 검증 한계, 수정 이력·요약, 변경 전후 표시를 제공한다. |

### 공통 DB와 전달 범위

기존 `jobs`에는 작업 ID·프로젝트·기준 Revision·프롬프트·상태·선택·명령이 있고, `agent_events`에는 시퀀스 ID·시각·역할·수신자·버전·검증된 JSON 결과·모델 호출 지표가 있다. `saved_payload`가 저장 데이터를 다시 읽어 다음 호출을 구성하는 패턴을 재사용한다. 현재 프로세스 재시작에서 실행 중 작업은 실패로 정리한다. [작업과 이벤트 스키마](../backend/workflows.py#L109) · [역할별 결과 조회](../backend/workflows.py#L428) · [설계·검토 이어가기](../backend/workflows.py#L543)

- 작업과 이벤트를 그대로 두고 `job_attempts`에 시도 번호, 역할별 계획·조건 버전, 코드와 해시 또는 권한 제한 참조, 기준 Revision, 실행 이미지와 의존성 버전, 소요시간, 종료 코드·오류·로그 참조, 검증·검토 및 수정 요청을 저장한다. `candidate_artifacts`에는 후보 ID, 생성 시도, 기준·후보 해시, IFC·Viewer 파생 참조, 검증기 버전·상태, 만료·승인 관계를 둔다.
- 상태는 접수 → 기획 → 설계 → 실행 → 검증 → 검토 → 미리보기 준비 → 승인/저장으로 진행한다. 실패·취소·만료·기준 변경 상태를 별도로 둔다. 작업 상태와 이벤트는 서버 트랜잭션으로 일치시킨다. UI와 재처리는 시도 번호·이벤트 순서·UTC 기록 시각으로 이력을 읽는다.
- LLM 01에는 확정 요구사항과 필요한 IFC 사실, 한정된 실행 오류와 검토 의견을 준다. LLM 02에는 변경 요약·검증 결과·요구사항 추적을 준다. Python이 조회 범위·JSON 스키마·저장을 관리하며, 로그와 코드 원문은 필요한 내부 조회에 한정하고 UI에는 구조화 결과와 짧은 검토를 표시한다. 역할 모델 태그와 프롬프트·실행 환경 버전도 결과에 연결한다.

## 9. 독립 검증, 미리보기, Revision 승인

1. **후보 수신.** 허용된 단일 IFC 일반 파일만 받아 링크·경로·형식·크기·한도를 확인한다. 백엔드 소유 격리 저장소에 복제하고 SHA-256을 고정한다. 생성 코드와 IFC 해석 모두 신뢰 경계를 통과하므로 파서에서 외부 참조를 따라가지 않으며 실패한 출력은 Head 후보가 되지 않는다.
2. **독립 검증.** 코드 실행기와 별도로 후보 IFC를 재열고, 파싱 진단과 `ifcopenshell.validate`의 스키마·속성·관계 검사 및 필요한 EXPRESS 규칙을 실행한다. IFC 버전, GlobalId 중복·유지, 관계·공간 포함, 객체 수·속성, 단위·좌표계, 월드 배치와 유한 좌표, 메시·기하 허용오차를 검증한다. 원본과 후보를 GlobalId·의미 기준으로 비교해 변경한 대상과 전후값을 기록하고, 사용자 요구사항과 허용 변경 목록 바깥의 변경을 거부한다. 기존 원본의 스키마 경고와 후보에서 새로 생긴 오류를 구분한다. 구조 안전·건축 법규·전 프로젝트 충돌 보증은 검증 가능한 규칙을 갖출 때까지 미검증이다. [IfcOpenShell 검증 범위](https://docs.ifcopenshell.org/autoapi/ifcopenshell/validate/index.html)
3. **창문 검증 예.** 합성 모델에 명시한 `Pset_WallCommon.IsExternal` 또는 확인된 대상 목록으로 외벽을 정한다. 벽 객체마다 신규 `IfcWindow` 하나가 `IfcRelFillsElement` → `IfcOpeningElement` → `IfcRelVoidsElement`를 통해 적절한 벽에 연결되고 실제 벽체가 절개됐는지 검사한다. 분할 벽·기존 개구부·내벽·가구를 비교한다. 대상 외벽 여부·요구 치수가 불확실하면 확인할 사항으로 남긴다. 기대 ID와 수량은 합성 모델의 입력에서 독립 도출하며 기존 5개 ID를 사용하지 않는다. [IFC4 외벽 속성](https://standards.buildingsmart.org/IFC/RELEASE/IFC4/FINAL/HTML/schema/ifcsharedbldgelements/pset/pset_wallcommon.htm) · [IFC4 개구부 관계](https://standards.buildingsmart.org/IFC/RELEASE/IFC4/FINAL/HTML/schema/ifcproductextension/lexical/ifcrelvoidselement.htm) · [IFC4 채움 관계](https://standards.buildingsmart.org/IFC/RELEASE/IFC4/FINAL/HTML/schema/ifcproductextension/lexical/ifcrelfillselement.htm)
4. **읽기 전용 미리보기.** 코드 작업의 준비 단계에서 검증 후보를 등록한다. 마우스·키보드·좌표 직접 편집과 기존 명령은 동일한 후보 계약을 구현하는 경량 경로에서 검증 후보를 준비한다. 기존 직접 편집 미리보기의 임시 동작은 짧은 수명의 서버 메모리 후보로 보존할 수 있다. 미리보기 조회는 프로젝트와 Revision을 변경하지 않는다. Viewer는 후보의 정확한 바이트에서 나온 장면과 검증 요약을 보여준다.
5. **승인·저장.** 프로젝트, 기준 Revision과 기준 IFC SHA-256, 후보 ID·SHA-256, 검증 결과와 파생 버전을 바인딩한다. 사용자는 후보 ID와 중복 승인 키로 정확히 그 결과를 승인한다. Python이 후보 바이트를 재사용하고 짧은 `BEGIN IMMEDIATE` 트랜잭션에서 Head·기준 해시·유효 검증 상태·취소·만료·승인 키를 다시 점검한다. 성공 시 같은 IFC BLOB으로 새 Revision을 삽입하고 Head와 후보 사용 상태·이벤트를 원자적으로 갱신한다. 동일 승인 재전송은 기존 Revision을 반환하고 다른 후보가 먼저 저장됐다면 `409`를 반환한다. 충돌 결과는 새 Head로 다시 계획·검증한다. 기존 Revision과 가져온 원본 BLOB은 보존된다. [재사용할 트랜잭션](../backend/bim.py#L286) · [SQLite 트랜잭션](https://www.sqlite.org/lang_transaction.html)

## 10. 기존 코드 보존과 복구

| 분류 | 대상과 이유 |
| --- | --- |
| A. 유지 | `backend/main.py`의 로컬 서비스 골격과 라우터, `monitoring.py`의 실측 표시, 프로젝트 목록·이력·저장 IFC 다운로드, `Viewer.tsx`의 카메라·이동 제스처·선택, DEMO 예제를 유지한다. 검증하지 못한 지표를 빈 값으로 전달하는 동작을 보존한다. |
| B. 확장 | `bim.py`의 Project/Revision 트랜잭션·직접 명령 어댑터, `store.py`의 DB 연결과 기존 테이블, `ifc.py`의 형상 추출, `model_gateway.py`의 루프백 구조화 호출, `workflows.py`의 큐·재시도 정책, `Studio.tsx`·`api.ts`·`Admin.tsx`의 승인/협업 계약을 확장한다. |
| C. 교체 | 새 실제 LLM 흐름의 고정 기능 열거형에 한정된 설계 경로는 작업 코드와 검증 계약으로 바꾼다. 새 후보 승인 경로는 명령을 다시 계산하는 방식에서 검증 바이트를 고정하는 방식으로 바꾼다. 수동 명령과 예제의 기존 실행기는 호환 어댑터에 남긴다. |
| D. 신규 | CPU 실행 격리, IFC 사실·API 자료 조회, 실행 결과 검역·독립 검증, IFC 장면 파생, 후보 식별·해시·시도 저장과 중단 후 정리가 필요하다. |

현재 폴더에는 `.git`이 없고 `git status`와 `git rev-parse`가 저장소를 발견하지 못했다. 따라서 Git으로 복구 가능한 기준이나 사용자 변경 상태를 확인할 수 없다. Phase 1 전에 독립된 프로젝트의 소스·의존성 잠금 파일·테스트를 먼저 보존하고, 사용자가 원하면 정확한 루트를 다시 확인한 뒤 로컬 소스 전용 Git 기준점을 만든다. `.gitignore`와 실제 포함 목록을 대조해 `runtime`, DB·IFC, Secret, 모델, 캐시, 가상환경을 제외한다. DB·원본 IFC는 별도로 승인된 저장 위치에 접근 제한 백업을 둔다. 서비스가 켜진 경우 SQLite Online Backup API 등 일관된 스냅숏을 사용하고 복제본에서 DB 열기·Revision 수·원본 IFC 해시·다운로드를 확인한다. 복구는 복제본에서 검증한다. [제외 설정](../.gitignore) · [SQLite 온라인 백업](https://www.sqlite.org/backup.html)

## 11. Phase 1–7 구현과 통과 기준

목표 파일명은 경계를 설명하기 위한 제안이다. Phase 1의 기록부터 실제 실행과 DEMO 결과를 구분한다.

### Phase 1 · 사람이 작성한 IFC 코드의 격리 실행

- **목표와 범위** · 격리 경계를 먼저 검증한다. 사람이 작성한 코드로 빈 IFC에서 기본 요소를 만들고, 별도 합성 IFC의 기존 객체 위치를 수정한다.
- **재사용과 대상** · `backend/ifc.py`의 IFC API 이용 패턴, `backend/requirements.txt`의 패키지 버전, `tests/test_bim.py`의 원본 보존·위치 검사 방식을 활용한다. 새 `sandbox_runner.py`, 게스트 이미지 명세, 입력·출력·로그 계약과 합성 테스트를 만든다.
- **의존성과 검증** · 승인한 Linux 게스트·Hyper-V, 고정 Python·IfcOpenShell·NumPy를 사용한다. IFC를 다시 열어 생성·수정과 IFC 해시 보존을 확인하고, 짧은 반복 작업으로 격리 재현성을 점검한다. 합성 파일과 제어된 입력으로 개인·서비스·DB·시크릿 경로, 통신, 설치 차단을 확인한다. 시간·프로세스·파일·RAM 한도, 강제 종료, 작업 취소, 서비스 중단 복구와 로그 제한도 확인한다.
- **완료 및 다음 단계 조건** · 생성·수정과 원본 보존, 격리·한도·정리의 합격 증거를 모두 남긴다. 생성 코드의 격리 내 사용 범위를 사용자에게 승인받기 전 실제 모델 출력은 실행하지 않는다.

### Phase 2 · 두 역할 연결과 실모델 외벽 창문

- **목표와 범위** · LLM 02가 요구조건을 정리하고 LLM 01이 필요한 IFC/API 자료를 받은 다음 처음부터 작성한 Python으로 외벽 창문을 생성한다.
- **재사용과 대상** · `model_gateway.py`, Pydantic, `workflows.py`의 역할·호출 기록과 Phase 1 Runner를 재사용한다. 요구조건·IFC 조회·코드 응답 스키마와 `ifc_facts.py`를 만든다. 기존 `qwen3:4b`와 루프백 Ollama부터 실험한다.
- **검증** · 서로 다른 벽 배치·외벽 수·GlobalId를 가진 합성 모델 두 개 이상에서 같은 자연어를 입력한다. 생성 스크립트·출력과 호출 기록을 확인하고, 실행기 밖의 테스트가 IFC를 재열어 알려진 외벽마다 하나씩 올바른 창문·개구부 관계와 기하를 검사한다. 기존 `add_exterior_windows` 헬퍼, 과제 전용 코드 예제, 하드코딩 ID를 실행·프롬프트에 쓰지 않는다. 프로덕션 Head와 UI에 결과를 연결하기 전의 독립 실험이다.
- **완료 및 다음 단계 조건** · 실모델 코드를 실제 격리 환경에서 실행해 서로 다른 도면에서 요구사항을 충족한다. IFC 결과 재현 절차와 보존된 입력, 실패 사례, 모델·실행 환경 버전을 확인한다.

### Phase 3 · 자동 수정과 독립 검증

- **목표와 범위** · 실행 오류·독립 검증 실패·재검토 의견을 전달해 전체 최대 두 번 수정한다. 동일 오류나 코드 반복, 기한·한도, 취소에서는 종료한다.
- **재사용과 대상** · `workflows.py`의 재설계 한도와 Runner·스키마를 재사용한다. `ifc_verifier.py`에 IFC 재열기, 스키마·관계·형상·요구조건·의미 차이 검증과 구조화한 진단을 추가한다. 고정 IfcOpenShell 버전과 기하 허용오차를 기록한다.
- **검증** · 실모델이 오류를 수정해 통과하는 실행을 기록한다. 손상 IFC, 다른 객체 변경, 잘못된 단위나 배치, 누락·중복·미부착 창문, 시간 초과와 검토 반복을 부정 사례로 검증한다.
- **완료 및 다음 단계 조건** · 정상 후보만 검증 성공 상태로 가며 부정 사례는 명시적인 실패 사유로 중단한다. 세 번째 수정이 발생하지 않고 후보 IFC·검증 보고서를 재확인할 수 있어야 한다.

### Phase 4 · 두 LLM의 공통 DB 협업

- **목표와 범위** · 단계·시도·코드·결과·검토의 순서와 출처를 SQLite에서 추적한다.
- **재사용과 대상** · `store.py`, `workflows.py`의 `jobs`·`agent_events`·`saved_payload`를 활용한다. `job_attempts`와 `candidate_artifacts`를 추가하고 역할 조회 범위, 보존·취소·재시작 정책을 연결한다.
- **검증** · 복제 DB에 이전 데이터를 이관하고 읽기를 확인한다. 여러 요청의 시퀀스, 중복 이벤트·승인 키, 취소·중단 뒤 DB와 후보 상태, 백업 복구를 검증한다. 역할 입력은 정해진 백엔드 스키마를 통해 가져온다.
- **완료 및 다음 단계 조건** · 각 후보를 프로젝트·기준 Revision·모델 역할·코드 해시·결과·검토까지 추적할 수 있다. 재시작과 경쟁에도 완료 이력과 표시 상태가 일치하며 UI 연동 계약이 안정돼야 한다.

### Phase 5 · 기존 웹 UI와 Revision 연동

- **목표와 범위** · 같은 후보 IFC에서 2D·3D 변경 미리보기와 승인·다운로드를 제공한다. 직접 편집과 AI 제안에 같은 승인 계약을 적용한다.
- **재사용과 대상** · `Studio.tsx`·`Viewer.tsx`·`Projects.tsx`·`Admin.tsx`·`api.ts`와 `bim.py`의 Revision 보호를 활용한다. `ifc_projection.py`, 후보 채택 API, 검증 상태·변경 사항·충돌·만료 표시를 추가한다. React·TypeScript·Three.js와 SQLite를 유지한다.
- **검증** · 백엔드 테스트·프런트엔드 빌드를 실행한다. 브라우저에서 실제 LLM과 직접 편집의 미리보기, 승인·취소, 새로고침, IFC 다운로드를 확인한다. 두 탭의 기준 충돌, 승인 재전송, 최신·이전 원본 해시와 미리보기 후보 바이트 일치를 검사한다.
- **완료 및 다음 단계 조건** · 정상 승인 하나에 Revision 하나가 추가되고 이전 바이트가 보존된다. 가져오기·기존 수동 편집·DEMO와 협업·관제의 회귀 검증이 통과해야 한다.

### Phase 6 · 사전에 구현하지 않은 건축 과제

- **목표와 범위** · 창문 이외의 새 요구사항에서 코드 생성 구조의 일반화를 검증한다. 예를 들어 경사진 캐노피와 서로 다른 IFC 객체 조합의 배치 변경을 후보로 삼는다.
- **재사용과 대상** · IFC·API 조회, Runner, 독립 검사, Viewer와 승인 경로를 재사용한다. 프로젝트 API나 설계 실행기에 과제 전용 헬퍼를 추가하지 않는다. 비공개 합성 검증 도면, 수락조건과 판정 기록을 준비한다.
- **검증** · 요구사항과 입력을 일반화된 도구 경로로 제공하고 미리 정한 조건으로 새 형상·관계·좌표·비의도 변경을 판정한다. 결과가 모호하거나 지원 근거가 부족하면 실패와 Head 불변을 확인한다.
- **완료 및 다음 단계 조건** · 사전에 고정하지 않은 복수 유형에서 코드 생성·실행·검증·미리보기까지 통과하며 실패율과 실패 원인을 정리한다. 대상별 수용 기준과 표본 수를 평가 전에 정한다.

### Phase 7 · 운영 최적화와 검증 코드 재사용

- **목표와 범위** · 실제 모델 품질·성능과 격리 비용을 비교하고 승인된 코드의 출처·재사용 조건을 관리한다.
- **재사용과 대상** · `monitoring.py`, `model_gateway.py`의 지표와 작업 시도·아티팩트 기록을 활용한다. 컨텍스트·상주·부팅·변환 비용을 계측하고, 검증·승인된 코드에 한정한 해시·버전·적용 조건 레지스트리를 추가한다.
- **검증** · 합성 벤치마크에서 첫 호출과 반복 호출, VRAM 최고점, 응답시간 p50/p95, 성공률, 복구·보존 정책을 비교한다. 재사용 코드도 새 기준 IFC의 격리 실행과 독립 검증·사용자 승인을 거친다. 기존 이력과 원본 보존을 재확인한다.
- **완료 및 운영 조건** · 사전 합의한 성능·품질·보존 기준을 실제 측정으로 충족한다. 실패 경보, 복구·재시도 절차, 재사용 조건 및 검증 경계가 확인돼야 한다.

## 12. 주요 위험과 결정 사항

| 위험 또는 미확인 사항 | 해결 방향 |
| --- | --- |
| 최초 실행 시점 코드와 전체 프롬프트가 없음 | 동일 사용자 문장, `unsupported` 이벤트, 오류와 설계 미호출은 보존된 DB를 근거로 사용한다. 옛 문구와 분류 이유의 세부 내용은 미확인으로 둔다. |
| 현재 모델과 서비스가 정지 상태 | 실제 과거 기록과 현재 설치 설정을 따로 해석한다. Phase 2에서 승인된 루프백 환경과 실제 추론으로 다시 확인한다. |
| 생성 코드와 IFC 파서·형상 엔진 | 네트워크와 호스트 경로 없는 VM, 고정 의존성, 제한된 산출물과 별도 격리 검증을 단계 관문으로 둔다. 구조화 출력은 형식 검사이며 프로그램 실행 권한을 결정하지 않는다. |
| IFC 의미·외벽 분류·형상 정밀도 | 대상과 허용 변경·허용오차를 먼저 정한다. 외벽 속성이 없거나 모호하면 확인을 요청한다. IFC 스키마와 구조·법규·충돌 상태를 항목별로 표시한다. |
| IFC와 화면 불일치·동시 승인 | 같은 후보 해시에서 메시를 파생하고 승인에 고정한다. Head 검사, 짧은 트랜잭션, 중복 승인 키와 이전 원본 보존을 검증한다. |
| GPU 메모리·컨텍스트·성공률 | 고정된 지원 범위의 합성 도면으로 메시지 크기·코드 잘림·실행 정합성을 먼저 재고 기하 검증과 연결한다. 데이터에 근거해 모델·컨텍스트·상주 결정을 한다. |
| Git 체크포인트 없음·의존성 경로 | 소스와 데이터 백업을 따로 만들고 복구를 검증한다. Phase 1 실행기는 프로젝트 밖 Python 환경 수정 없이 고정 게스트 환경으로 재현한다. |

**Phase 1 시작 전에 사용자와 확정할 사항**

1. 권장 Hyper-V Linux VM 방식 또는 승인할 대안, Windows 기능 활성화와 필요할 수 있는 재부팅, 이미지 다운로드·프로젝트 내 디스크 예산 및 IFC 입출력 채널을 확정한다.
2. 소스 전용 로컬 Git 기준점 또는 별도 소스 백업, DB·IFC 백업 위치와 복구 확인 방법을 확정한다. 기존 NeuroBuild 원격과 독립을 유지한다.
3. 사람이 작성한 코드와 합성 IFC만 사용하는 Phase 1 범위, 초기 실행·산출물 제한, 격리 통과 기준을 확정한다. Phase 2에 들어가기 전에는 `AGENTS.md`의 모델 코드 위임 제한을 확인하고, 승인된 격리 BIM 작업으로 허용 범위를 좁혀 명시할지 별도로 결정한다. 모델 다운로드나 역할별 두 번째 모델 선택은 Phase 1의 선행 조건이 아니다.

**Phase 0 판정 · 조건부 완료.** 설계 문서와 읽기 전용 분석을 마쳤다. 과거 실패 단계와 현재 구현, 후속 저장 결과는 확인했다. 최초 실패 당시의 프롬프트·스키마 전문과 현 시점의 라이브 재현은 미확인이다. Hyper-V 기동과 격리 검증은 Phase 1의 실행 조건으로 남아 있다. 사용자 검토와 승인 뒤에만 Phase 1을 시작한다.
