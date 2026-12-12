# 01 · 8082 작업실의 잘못된 후보 게시 조사

2026-12-12 KST · 조사 기준 소스 `ff102f3` · 프로젝트 `demo` · 실제 사용자 사건 1건 · **중대 오류, 검증 통과 오판 및 승인 가능 후보 게시, 사용자 거절, 저장 0건**.

사용자는 **“지붕에 굴뚝을 추가해줘”**라고 요청했다. 시스템은 원래 지붕 위에 바닥 전체 크기의 얇은 판을 만들고 굴뚝이라고 보고했다. IFC의 새 엔티티는 `IfcStackTerminal`, 이름은 `Flue`였다. 기존 지붕과 같은 12×8m 판을 15cm 두께로 덧댄 형상이어서 지붕이 한 겹 늘어난 것처럼 보인다는 사용자 설명과 일치한다. 이 사건은 생성 프로그램과 검증 프로그램이 동일하게 잘못된 설계 조건을 따랐을 때 발생하는 **의도 검증 실패**다.

## 조사 범위와 시간 순서

`runtime/autonomous/studio-review/neurobuild.sqlite3`를 SQLite `mode=ro`, `query_only=ON`으로 조회했다. jobs, ifc_jobs, agent_events, ifc_candidates, project_revisions를 로컬 모델 요청 파일, 응답, 코드, 게스트의 실행·검사 결과 및 장면과 연결했다. IFC는 저장된 바이트의 SHA-256만 호스트에서 계산했다. 기하 근거는 당시 실제 Hyper-V 게스트의 측정값과 추출된 장면이다. 기존 프로젝트에 재실행·승인·거절을 요청하지 않았다. 아래 실행 파일 링크는 개인 PC에만 있는 증거다.

| KST | 확인한 사실 |
| --- | --- |
| 13:12:11.693 | [이전 작업](../../../runtime/autonomous/web-jobs/f8765d63f12246c9b0d1506cfa357a9f/result.json) `f8765d63f12246c9b0d1506cfa357a9f`. 원문 “지붕을 추가해줘”, Revision 1, 선택 없음. |
| 13:12:39.784 | 후보 `85f8e8546cac48b3863710a6f3ebcc20` 승인 이벤트. `IfcRoof`의 GlobalId는 `1T_yNvHajEAfKleZzQ$fQD`. Revision 2에 객체 10개 저장. |
| 13:12:50.289 | [문제의 새 작업](../../../runtime/autonomous/web-jobs/8b1d06c2aa1347b7812e408136d56684/result.json) `8b1d06c2aa1347b7812e408136d56684`. 원문 “지붕에 굴뚝을 추가해줘”, 기준 Revision 2, 위 지붕을 선택. |
| 13:12:51.317~52.084 | inspect_model과 geometry_survey가 현재 IFC4, m 단위, 한 층, 지붕 한 개, 지붕의 최소 좌표 (−6, −4, 2.8)와 최대 좌표 (6, 4, 3.0)를 확인. |
| 13:12:52.784~53.593 | 공간 관계 선택, 치수 계획, 원문 대조 후 잘못된 조건 확정. |
| 13:12:54.338~56.789 | 기존 요소 10개 중 8개 조회. 선택 지붕과 조회 인덱스 0이 같은 GlobalId여서 plan에 ID가 두 번 기록됐다. inspect_object는 중복 제거 후 한 번 호출됐다. |
| 13:12:58.664~13:13:00.815 | 코드 1회 제출, 실행, 독립 검사, 최종 검토 `accept`. 에이전트 처리 10,234ms. |
| 13:13:00.847 | `verdict=passed`, `completed` 이벤트 “독립 검증 통과 · 승인 대기”. 새 후보 `b93800411e7a42aeb75857030e9e4614` 게시. |
| 13:13:35.002 | `rejection` 이벤트 “후보 IFC 거절”. 후보 상태 `rejected`, `approved_revision`은 비어 있다. 작업 자체의 `completed`와 구분해야 한다. |
| 13:14:05~13:15:02 | Revision 2부터 세 번의 가구 직접 이동만 3~5에 저장. 각 Revision의 장면에 기존 지붕은 남고 잘못된 추가 객체의 GlobalId는 없다. |

## 실제 모델 입력·응답과 최초 오류

두 역할 모두 Ollama 0.40.21, `qwen3-coder:30b` Q4_K_M, digest `06c1097efce0431c2045fe7b2e5108366e43bee1b4603a7aded8f21689e90bca`, 시드 101, 문맥 16,384, temperature 0.2였다. 아래 여섯 요청의 입력은 개별 파일에, 공개 응답은 [실행 기록의 calls](../../../runtime/autonomous/web-jobs/8b1d06c2aa1347b7812e408136d56684/result.json)에 있다.

1. [공간 의도](../../../runtime/autonomous/web-jobs/8b1d06c2aa1347b7812e408136d56684/call-1.json)에서 **최초 오해**가 확인된다. 원문, 선택 객체, 실제 경계와 선택지를 받고 “지붕에 굴뚝을 추가하는 요청에 대해, 지붕 위에 슬래브 형태의 구조물을 추가해야 함”으로 요약하고 `span_IfcSlab_on_IfcRoof`를 골랐다. `inside_IfcRoof`, `free`, `clarify` 등 다른 선택지도 있었다. 다만 시스템 지시는 `inside`를 실내 바닥 위 소형 객체, `span`을 건물 전체를 위에서 덮는 경우로 설명했다. 지지면 위의 일부 공간 사용과 지지면 전체를 덮는다는 뜻을 섞은 오류다. 어떤 문구가 모델의 선택을 유발했는지까지는 입증하지 못한다.
2. [기하 계획](../../../runtime/autonomous/web-jobs/8b1d06c2aa1347b7812e408136d56684/call-2.json)에서 사용자 메시지에는 원문과 `anchor=span`만 전달했다. 출력은 `name=Flue`, `ifc_class=IfcStackTerminal`, `thickness=0.15`다. 실제 130개 후보에 `IfcChimney`도 있었다. 명칭·클래스·두께 외에는 출력할 수 없었다. [web_contract.py](../../../backend/web_contract.py)의 당시 `reference_options`와 `propose` 377~434행이 벽·지붕·바닥의 경계로부터 선택지를 만들고, 선택 후 상자 한 개와 XY 전면 일치, 접촉 높이를 고정했다. `Flue`와 일치하는 `IfcFlue`가 없어 영어 이름을 그대로 비교하는 분류 재확인도 작동하지 않았다. **사용자는 가로·세로·두께·전면 덮기를 지정하지 않았다.**
3. [기획 검토](../../../runtime/autonomous/web-jobs/8b1d06c2aa1347b7812e408136d56684/call-3.json)는 원문과 12×8×0.15m, 전체 평면 일치, 지지면, 수평 개념 형상 가정을 보고 `add`, `IfcStackTerminal` 1개, `match`, `IfcRoof`, `covered=[true]`, “일치”라고 응답했다. 당시 `web_contract.audit_rule` 312~327행은 기획과 검토의 분류·개수·관계·지원 여부 일치를 검사했다. 두 응답의 공통 오류를 검출할 물리적 역할 대조가 없었다.
4. [정보 조회](../../../runtime/autonomous/web-jobs/8b1d06c2aa1347b7812e408136d56684/call-4.json)는 선택 지붕과 `ifcopenshell.api.root.create_entity`를 골랐다. inspect_object, read_example, library 호출이 있었다. 설치 API 존재 확인은 굴뚝에 필요한 역할과 형상을 결정하지 못했다.
5. [설계 입력](../../../runtime/autonomous/web-jobs/8b1d06c2aa1347b7812e408136d56684/call-5.json)은 원문과 함께 `required_geometry`를 최종값으로 전달했다. [autonomous_agent.py](../../../backend/autonomous_agent.py)의 당시 `Job.program` 490~508행과 `web_contract.DESIGN`이 좌표 재계산을 금지하고 클래스, 이름, 치수, 최소 위치를 그대로 쓰도록 했다. [제출 코드](../../../runtime/autonomous/web-jobs/8b1d06c2aa1347b7812e408136d56684/code-1.py)는 선택 지붕의 행렬을 조회하고도 그 값을 쓰지 않았다. `scene.box(12, 8, 0.15)`에 해당하는 상자를 (−6, −4, 3)에 배치했다. 모델 공개 응답의 코드 블록과 제출 코드는 양 끝 공백을 제외하면 일치한다. 잘못된 계획을 그대로 수행했다.
6. [최종 검토](../../../runtime/autonomous/web-jobs/8b1d06c2aa1347b7812e408136d56684/call-6.json)는 원문, 선택, 계획, 실측 형상과 96㎡ 접촉 면적을 보고도 “위치, 크기, 형상이 요청 사항과 일치합니다.”라며 `accept`했다. 판 자체를 의심하지 않아 재계획과 수정 시도가 없었다. 같은 모델이 검토를 맡은 별도 호출이다.

## 독립 검사와 화면의 대조

- [설계 실행](../../../runtime/sandbox/runs/3714f748-ad8f-4a0b-bf4d-c8e1860f8f95/result.json) 522ms. IFC 재열기·무결성·메시화 통과, 자원 초과 없음. [별도 검증 실행](../../../runtime/sandbox/runs/e4d29307-a91e-4924-a538-af2f4e4112eb/result.json) 513ms. 호스트에서 결합한 배치 판정까지 20개가 모두 참이었다. [contract_validation.validate](../../../backend/contract_validation.py) 117~148행은 원문과 원본·선택의 결합을 대조한 뒤 규칙과 선택을 게스트로 보냈다. 실제 클래스·치수·좌표·부피·기존 요소 보존 등은 측정했지만 그 상자가 원문의 용도에 맞는다는 사실은 검증하지 못했다.
- [후보 IFC](../../../runtime/sandbox/runs/3714f748-ad8f-4a0b-bf4d-c8e1860f8f95/candidate.ifc) 10,134바이트. 새 객체 `36e4WJ22r44A_X4aqWEp5Q`만 추가됐다. 무게중심 (0, 0, 3.075)m, 체적 14.4㎥, 접촉면적 96㎡, 지붕과 간격 0m였다. 이 사례에서는 높은 피복률이 잘못된 범위를 오히려 확증했다.
- [실제 장면](../../../runtime/sandbox/runs/3714f748-ad8f-4a0b-bf4d-c8e1860f8f95/scene.json) 11개 객체. 원래 10개 GlobalId와 메시가 모두 보존됐다. 가구 둘의 UI용 `movable`은 당시 `autonomous_web._scene`에서 다시 지정한다. 지붕과 새 물체 모두 정점 8개, 삼각형 12개, 회전 0이다. 정점에 객체 위치를 적용하면 둘 다 X=−6~6, Y=−4~4m이며 원래 지붕은 Z=2.8~3.0m, 새 물체는 Z=3.0~3.15m다.
- [autonomous_web.py](../../../backend/autonomous_web.py) 610~654, 707~725행은 게시한 후보에 연결된 IFC와 장면 해시를 확인한다. [Studio.tsx](../../../frontend/src/Studio.tsx) 129~149, 381행에서 해당 후보 미리보기를 [Viewer.tsx](../../../frontend/src/Viewer.tsx) 51~64, 356~357행에 전달한다. 두 객체 모두 메시가 있어 대체 상자 렌더링 경로를 쓸 필요가 없다. **실제 IFC 실측과 화면용 데이터의 형상은 일치한다.** 당시 사용자의 화면 캡처와 HTTP 응답 원문은 확보하지 못했다. 게시와 거절은 이벤트로 확인했으며 개별 브라우저 픽셀은 검증할 수 없다.

## 재사용·오래된 기준본 가설과 해시 대조

이전 작업은 완료 후 승인됐다. [enqueue](../../../backend/autonomous_web.py) 246~285행의 중복 검사는 같은 요청의 대기·실행 중 작업에만 적용된다. 이번 작업과 이전 작업은 ID, 요청 키, 기준 Revision, 계약, 코드, 실행 ID, 후보 ID와 결과 해시가 모두 다르다. 6개 모델 입력 모두 시스템 메시지와 이번 사용자 메시지의 쌍이었다. 이전 원문·기획 요약·계약 해시·작업 ID·코드가 없었고 과거 사례 조회 이벤트도 없었다. 이전 지붕은 승인된 건물 상태와 선택 ID로 전달됐다. 이 사건에서 과거 대화가 삽입되거나 이전 후보가 재게시됐다는 근거는 없다. 기존 입력 자체가 대화 미주입 조건이므로 임의의 대화를 만들어 비교하지 않았다.

| 대조 항목 | SHA-256 |
| --- | --- |
| 이전 지붕 요청의 기준 Revision 1 | `ebfc03d374bb1b4048f30651db4604e22c3af5e6b6a217cd1da2e9cb43b950c2` |
| 이전 승인 IFC, 저장 Revision 2, 새 요청의 기준 IFC | `48760703f3c922519e63964e74370bbfcd63be4feb4af0692e7ed799c00ebb46` |
| 이번 요청 키 (프로젝트·Revision·원문·선택·직접 편집값) | `fb8894876bf29347bc5126a44c5756078428cd2dae396d98745945f247e70632` |
| 이전 계약 | `3248be49a7df26d188c9dc091b7df33f368be2190a026a576837d17b0306dda4` |
| 이번 계약 | `84756711380077dfdf317b40d4e76dfd4b8591ea928d263e5815d3ca87ddcf0b` |
| [이전 제출](../../../runtime/autonomous/web-jobs/f8765d63f12246c9b0d1506cfa357a9f/code-1.py) | `96d0bb19982175afc5da19996d207eb08be6e58b1d22b83ffad14fd24414258f` |
| 이번 제출 | `cee529dc4794ea787f06f97f67c0124cda3adcf53e1283ef2609b62dadbcdddb` |
| [이번 실행용 코드](../../../runtime/autonomous/web-jobs/8b1d06c2aa1347b7812e408136d56684/executed-1.py) | `0e7d234b076475b7b25d0c50deee67a373ae255783e77b5c929bba426566159e` |
| 설계·검사 양쪽 IFC, DB 게시 후보 | `a68c0dc076ab37fd3aaa050166e9a3a92a25d6a14572710f9b7c2fc1221f5631` |
| 설계·검사 양쪽 장면, DB 게시 장면 | `a4278a87f59eb44ce2f6894399f8eabd6e3c93af12cd2acdd0ac68ce99d342f3` |

요청 키와 계약은 두 작업 모두 당시 정렬·직렬화 방식으로 재계산했다. 후보와 장면은 각각 설계·검사 실행 폴더의 바이트를 다시 해시했다. DB의 검사 목록과 변경 측정값도 해당 작업의 결과와 일치했다. 기존 9개 개발 과제 점수는 그대로 보존한다. 이번 사건은 **잘못된 후보를 통과시켜 사용자가 거절한 사례**로 별도 집계한다.
