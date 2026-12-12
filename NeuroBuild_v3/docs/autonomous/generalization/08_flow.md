# 08 · 추가 연속 시험과 기존 기능 회귀

[고정 입력 및 기대치](../../../runtime/generalization/flow.json)는 mm 단위와 회전된 층을 가진 IFC 가져오기 사본을 쓴다. 실제 로컬 Ollama, 브로커, Chrome 작업실에서 실행했다. 기본 12개 문항의 선행 실패를 지우거나 그 분모에 더하지 않는다. 모든 승인은 시험 자동화가 개발 DB에서 수행했다.

## 연속 요청 결과

| 단계 | 입력과 기대 조건 | K | L · 최종 고정 소스 |
|---|---|---|---|
| R1 | 처음에만 수납장을 선택하고 이름을 Box17로 변경 | 저장 | [2→3 저장](../../../runtime/generalization/trial-flow2/R1/reopened.png) |
| R2 | 방금 이름을 바꾼 객체를 Y축으로 25cm 이동 | 저장 | [3→4 저장](../../../runtime/generalization/trial-flow2/R2/reopened.png) |
| R3 | 방금 이동한 객체 삭제 | 미리보기만 가능 | [4→5 저장](../../../runtime/generalization/trial-flow2/R3/reopened.png) |
| R4 | 다른 층에 70×60×90cm 수납장을 배치하고 나머지 보존 | 미승인 삭제를 반영하지 않은 4에서 시작해 저장 | [5→6 저장](../../../runtime/generalization/trial-flow2/R4/reopened.png) |

- [K의 전체 이력](../../../runtime/generalization/trial-flow/trial.json)은 3/4 저장이다. R3은 삭제 대상과 실측은 맞았으나 “이동한”을 현재 지시로도 간주해 증거 부족이 됐다. [당시 교차 대조](../../../runtime/generalization/trial-flow/cross-check.json)에서 삭제가 기존 승인본에 섞이지 않은 것을 확인했다.
- [L의 전체 이력](../../../runtime/generalization/trial-flow2/trial.json)은 4/4 저장이다. [변경 전후 메시와 GUID 대조](../../../runtime/generalization/trial-flow2/cross-check.json)에서 모든 단계의 기준 SHA-256이 직전 저장본과 같고 다운로드한 IFC가 미리보기와 일치했다. R1은 `2JwwgOkW1VgOHXXT7CWE45` 한 개의 이름만, R2는 바로 그 GUID의 Y만 0.25m 달랐다. R3에서는 해당 객체만 사라졌다. R4의 추가 한 개는 바닥 Z=4m이고 표시 메시 외곽은 0.7×0.6×0.9m였다. 다른 객체의 표시용 JSON은 같았다. 정점만으로 확인할 수 없는 속성·관계는 별도 게스트 보호 지문을 함께 보았다.
- L의 R1~R4는 모두 실제 모델의 첫 제출로 검증과 저장을 통과했다. R2와 R3에는 새 객체 선택이 없다. 여러 변경이 섞인 직전 승인에서 사용자의 지칭이 모호하면 같은 성공을 보장하지 못한다.

## 기존 기능과 분리된 결과

| 시험 | L의 관측 결과 |
|---|---|
| [기존 가져오기](../../../runtime/autonomous/web-wZnkCe/result.json) | 9개 확인 항목 통과. 잘못된 IFC 차단, 원본 유지, 승인과 재열기 및 내려받은 파일 재가져오기 포함 |
| [직접 편집](../../../runtime/autonomous/web-UeqlxZ/result.json) | 27개 확인 항목 통과. 편집기 전환, 참조 선택, 미리보기, 충돌 표시, 승인, 이력과 복귀, 오래된 요청의 거절, 세션·취소·관제 포함 |
| [선택한 지붕 2m 이동](../../../runtime/autonomous/web-pZDMy1/result.json) | 두 역할의 실모델 호출, 설계 코드, 동일 객체와 실제 웹 승인 흐름 통과 |
| [바닥 생성](../../../runtime/autonomous/web-VBknN2/result.json) | **실패**. 5×4×0.2m 입체가 실측과 맞았는데 모델이 치수 불일치로 반려했다. 수정 코드의 들여쓰기 오류 후 재계획·생성·검토까지 수행할 호출 예산이 남지 않았다. 승인본과 운영 파일 보존 |
| [백엔드](../../../runtime/generalization/tests-l.log) | unittest discover 140개 통과. 고의 실패·차단을 검증하는 단위 시험도 포함한다. 설계 업무 성공률에 더하지 않는다. |
| 프런트엔드 | TypeScript 검사와 Vite 프로덕션 빌드 통과. 시험 서버는 별도 ui-v2 빌드를 사용한다. 기존 포트의 빌드 파일을 덮어쓰지 않았다. |

K의 별도 회귀에서도 [기존 가져오기](../../../runtime/autonomous/web-DijZGG/result.json), [직접 편집](../../../runtime/autonomous/web-lpisSF/result.json), [선택 이동](../../../runtime/autonomous/web-FBTlZr/result.json)은 통과했다. [당시 바닥 생성](../../../runtime/autonomous/web-uyKXS9/result.json)은 기존 요소와 충돌하는 계획을 반복해 실행 전에 차단했다. 주 시험 및 회귀 산출물은 로컬 runtime 폴더에 보관했다. 운영 서비스에서 해당 자료를 자동으로 열지 않는다.
