# 최종 통합 검증 · 로컬 MVP pass

**마스터 14절의 6개 기준을 합성 데이터 및 로컬 작업실에서 통과했다.** 권장 구성은 동일 30B 두 역할이다. 기준 15/15, 별도 신규 18/20. 서로 다른 모델의 구성은 15/20으로 품질 하한에 못 미쳤다. 최신 시험과 과거 실패를 함께 보존했다. [사용자용 요약](../FINAL_SUMMARY.md) · [실행 방법](../OPERATIONS.md).

## 소스와 데이터

기존 [설계 분석](../../code_generating_bim_phase0.md)과 [게스트 격리](../../code_generating_bim_phase1.md), [최초 37개 실험](../../code_generating_bim_phase2.md)을 보존했다. Phase 2 종료 기준 f403ae5에서 66d0403의 웹·에이전트와 d576b42의 모델 비교·추가 배치 검사를 적용했다. [원본 대조](../../../runtime/autonomous/preservation-6ef31b9966f7488eb36e070fa4425d51.json)는 그 시점의 운영 논리 DB와 IFC 바이트, 이전 실행 기록이 모두 일치했다. 이전 백업과 VM은 덮어쓰지 않았다.

## 실브라우저 확인 · d576b42

독립 판정이 끝난 후보를 임시 DB에서 승인했다. 아래 해시는 미리보기, 새 Revision, 다운로드, 재가져오기가 전부 일치했다. 운영 DB 승인과 별개의 자동 브라우저 시험이다. 치수·계약·이동량 이외의 구조·법규·내진·실제 시공 적합성은 미검증이다.

| 시험 | 입력 IFC SHA-256 | 저장 IFC SHA-256 | 브라우저 확인 |
| --- | --- | --- | ---: |
| [지붕 이동](../../../runtime/autonomous/web-EW4Cn2/result.json) | f0dc1b93ccd95c3ed019b56987d2c7c9e34cf94fd12fbed54c7044ae5c6dd96c | a8ab5f4556744ff52e957d86a8633e9ff2e44da5e6363529450c95df2ca67bbe | 17 |
| [바닥 추가](../../../runtime/autonomous/web-ObL3WG/result.json) | f0dc1b93ccd95c3ed019b56987d2c7c9e34cf94fd12fbed54c7044ae5c6dd96c | b97123e4968e49cd579974a89df0476386c1fb6573c3072302d8873549433f47 | 16 |
| [직접 편집](../../../runtime/autonomous/web-cESvCT/result.json) | 795ff53bf4e62ece866d62cbe5552bc81671c936cad933ab5e19515c264b1970 | 3c9d81e6770f043963f2de6aa1d511435672c51ec74048e0dfd5890c77d92c1e | 27 |

바닥은 첫 제출의 위치가 겹쳐 반려했다. 두 번째 제출의 시작점은 (3, 0, 0)m다. 지붕의 최대 X 2m와 1m 간격을 독립 메시로 확인했다. [10개 항목의 실제 판정](../../../runtime/autonomous/web-jobs/08e81c3c49cf4c04b56e4c3eaf9bcba8/result.json). 경계 상자 겹침은 보수적인 신호이고 정밀 충돌 증명이 아니다. [전체 브라우저 시행착오](phase5.md) · [권한·동시성·재시작](web_backend.md)

## 45440c4 기준 모델과 시각 검증

2026-12-12 KST. [4차 A~E 전체 기록](../../../runtime/autonomous/metrics/08a513ba-52ac-4501-833d-3d27c3ecdd9e.md) 중 101 시드 5건을 고정해 브라우저에서 표시했다. 모든 시드를 포함한 최초 독립 통과는 12/15, 수정 후 13/15다. C202, C303은 세 번 제출해도 외벽 개구 형상·위치 검사에 실패했다. 통과한 시드의 IFC를 화면에서 확인한 결과는 다른 시드의 실패와 함께 보고한다.

| 과제 | 원본 SHA-256 | 결과 SHA-256 | 제출 순서 | 실제 표시 |
| --- | --- | --- | ---: | --- |
| [A](../../../runtime/autonomous/08a513ba-52ac-4501-833d-3d27c3ecdd9e/37687e3f-aa42-4aa2-80e3-592306d603f5/result.json) | f0dc1b93ccd95c3ed019b56987d2c7c9e34cf94fd12fbed54c7044ae5c6dd96c | [0081b0a3b3ab7e7115b0ffdc9648a572ac5d6f1398d4b30c521ffb5b17430c0c](../../../runtime/sandbox/runs/c1dece7d-b834-4b59-b4f5-7054396a23a4/candidate.ifc) | 1 | [화면](../../../runtime/autonomous/geometry-viewer-t235SE/A.png) |
| [B](../../../runtime/autonomous/08a513ba-52ac-4501-833d-3d27c3ecdd9e/c6c36797-1858-462e-a766-fa36aa255dd8/result.json) | f0dc1b93ccd95c3ed019b56987d2c7c9e34cf94fd12fbed54c7044ae5c6dd96c | [a8ab5f4556744ff52e957d86a8633e9ff2e44da5e6363529450c95df2ca67bbe](../../../runtime/sandbox/runs/281577df-df68-42dd-aded-4b2f41a37fca/candidate.ifc) | 1 | [화면](../../../runtime/autonomous/geometry-viewer-t235SE/B.png) |
| [C](../../../runtime/autonomous/08a513ba-52ac-4501-833d-3d27c3ecdd9e/e2404f65-202f-4197-9913-0d3ff4a9b096/result.json) | bc4d17bbd56262a309b168cbfaf6780ca10681ae0275b04a4bd0fe50f4270eca | [8b12d122b5a2908c4ab4f3bafde70445dd8f7014eb4c0155a48ac658c6d0937a](../../../runtime/sandbox/runs/cfa01d90-f501-4264-b291-16251f60ed2b/candidate.ifc) | 2 | [화면](../../../runtime/autonomous/geometry-viewer-t235SE/C.png) |
| [D](../../../runtime/autonomous/08a513ba-52ac-4501-833d-3d27c3ecdd9e/48898bca-c3d2-41b1-9a1a-d78a159679c9/result.json) | f0dc1b93ccd95c3ed019b56987d2c7c9e34cf94fd12fbed54c7044ae5c6dd96c | [8a015f95951652bd17d4a3300452aa43cacd3d2af7106725f3827aa3fc1db9f9](../../../runtime/sandbox/runs/83d503f5-1598-447b-8152-4d354beaff2e/candidate.ifc) | 1 | [화면](../../../runtime/autonomous/geometry-viewer-t235SE/D.png) |
| [E](../../../runtime/autonomous/08a513ba-52ac-4501-833d-3d27c3ecdd9e/3b22a7a9-ba0f-4b23-b1cd-64dda94c5a15/result.json) | bc4d17bbd56262a309b168cbfaf6780ca10681ae0275b04a4bd0fe50f4270eca | [0774d8e4a0d8948bb5174e7d059b429ba414fc7c291018deb6f6e2d03145fe29](../../../runtime/sandbox/runs/792697cd-d2d7-4a33-82fa-de5112443a86/candidate.ifc) | 1 | [화면](../../../runtime/autonomous/geometry-viewer-t235SE/E.png) |

[WebGL 검사](../../../runtime/autonomous/geometry-viewer-t235SE/result.json)에서 27개 메시, 브라우저 수신 장면·IFC와 재로딩 결과를 확인했다. E의 통로는 4.9m로 요구 하한 1.2m를 넘는다. A와 D에는 기존 지붕과 겹침이 있다. [D 단독 보기](../../../runtime/autonomous/geometry-viewer-t235SE/D-detail.png)는 같은 메시에서 대상을 분리해 표시한 것이다. 이 기준 시험은 빈 공간을 따로 지정하지 않았다. 웹 자유 배치의 추가 겹침 검사와 차이가 있다. [자세한 기록](geometry_viewer.md)

[복구본과 운영 DB 대조](../../../runtime/autonomous/preservation-522a406845e74b78a29ffbe4d1589249.json)에서 운영 SQLite 논리 SHA-256은 `bf5e32273e14341df273546b847a10cd4de33a3324dbd324411de582ca8dd2ae`, 운영 Revision IFC는 `e75d85100bf1932867b604e94b493b24240a8279f8f25b72f7877daf23fa6b91`로 개발 전과 같았다.

## 마지막 코드 변경과 격리 회귀

모델 비교 후 구버전 IFC의 표시 데이터 출처가 없는 경우를 차단하고, 기획 모델이 확인 질문을 하더라도 전체 문장에서 단일 선택 대상의 이동 지시를 정확히 읽을 수 있으면 이름을 제외한 수치로 한 차례 재확인하도록 했다. 수락 기준과 독립 검사기, 총 요청 한도는 유지했다. [재확인 분기](../../../backend/autonomous_agent.py) · [기존 이력 보호](web_backend.md)

- [프런트엔드 빌드](../../../runtime/autonomous/build-last-20261212-065919.log)와 [백엔드 79개](../../../runtime/autonomous/full-20261212-065922.log) 통과. 단위 시험 중 주입한 오류와 임의 바이트는 실제 모델 시험에 포함하지 않았다.
- [Hyper-V 소켓 실제 회귀](../../../runtime/sandbox/phase1-smoke-20261211-215933-9a4a9549.json)와 [실행 로그](../../../runtime/autonomous/isolation-20261212-065932.log). 파일·네트워크 거부, 실행 오류, 잘못된 IFC 및 링크 출력 거부, 자식 정리, 작업 초기화, 생성·수정과 원본 보존이 통과했다. 짧은 시간 한도 검사 2.206초에 timed_out, 메모리·공간·파일 수 초과는 resource_limited로 반환됐다. 4 vCPU에서 측정한 총 CPU 점유 비율 0.253은 한 코어에 해당한다. 게스트 설정은 변경하지 않았다.
- [Phase 1 Viewer](../../../runtime/autonomous/viewer-20261212-065944.log)와 [실제 화면](../../../runtime/sandbox/viewer-checks/run-PNzSxI/sandbox-diagnostics-real.png). 원본 IFC `a0260a0ae21665b35627691e9d60d2bcb6131550ac194c29ffb2528cc0c26778`에서 수정한 후보 `82c6f46886afcc4dc7b0e569700f65f76b54a435444b0df4b6cad1dfe918d17c`를 렌더링·선택하고 다운로드 및 새로고침을 확인했다. 브라우저 외부 호출 0건.
- [별도 부정 대조](../../../runtime/autonomous/negative/1e9edd8d-2611-4e8c-b5ae-452273a38741/report.json)는 34개 기대값과 모두 일치했다. [불일치 VM ID와 비수신 모델 주소](../../../runtime/autonomous/recovery-6c0693eaaaa94cd0bb4843b48c4058d4.json)에서는 실제 준비 검사가 두 번 모두 실패했으며 정상 설정으로 돌아오자 통과했다. VM 재설치나 원본 교체, GPU 강제 OOM은 하지 않았다.

## 최종 브라우저 시험 · 2026-12-12 KST

모두 격리한 임시 작업실이다. 원본은 각 편집 직전의 기준 Revision이다. 승인·재가져오기는 시험 자동화가 임시 사본에 수행했다. 실제 운영 프로젝트를 변경하지 않았다. 실패한 요청은 후보 승인 전에 중단했고 이후 수정한 버전과 별도로 표시한다.

| 실험 및 기록 | 검사 | 작업 시간 초 | 기준 SHA-256 | 저장·재가져오기 SHA-256 | 화면 |
| --- | ---: | ---: | --- | --- | --- |
| [직접 편집](../../../runtime/autonomous/web-jfLGTK/result.json) | 27 | – | 482a59e4a2d37d94a2688055cdbf4838693dd7883c137f590cc719a1683ef664 | aa9f239697cd2b204bd0f4c8908ce732b13b0fc53924411c5f1bed227076385d | [보기](../../../runtime/autonomous/web-jfLGTK/preview.png) |
| [기존 서비스](../../../runtime/autonomous/web-BYYmAV/result.json) | 9 | – | 2db64b387faa0e6d503c420269f8d7236d13b9ed8650294c3bb9405945575341 | 68490a02f4b03530042479b03a8c0a84ce1c6fe2642def5d428867f9ac801d8c | [보기](../../../runtime/autonomous/web-BYYmAV/preview.png) |
| [지붕 30B 두 역할](../../../runtime/autonomous/web-8e6jb5/result.json) | 17 | 13.156 | f0dc1b93ccd95c3ed019b56987d2c7c9e34cf94fd12fbed54c7044ae5c6dd96c | a8ab5f4556744ff52e957d86a8633e9ff2e44da5e6363529450c95df2ca67bbe | [보기](../../../runtime/autonomous/web-8e6jb5/preview.png) |
| [바닥 30B 두 역할](../../../runtime/autonomous/web-wg0A2k/result.json) | 실패 | 17.203 | f0dc1b93ccd95c3ed019b56987d2c7c9e34cf94fd12fbed54c7044ae5c6dd96c | 저장 없음 | [보기](../../../runtime/autonomous/web-wg0A2k/failure.png) |
| [지붕 30B·4B](../../../runtime/autonomous/web-pEsaQH/result.json) | 17 | 18.219 | f0dc1b93ccd95c3ed019b56987d2c7c9e34cf94fd12fbed54c7044ae5c6dd96c | a8ab5f4556744ff52e957d86a8633e9ff2e44da5e6363529450c95df2ca67bbe | [보기](../../../runtime/autonomous/web-pEsaQH/preview.png) |
| [바닥 30B·4B](../../../runtime/autonomous/web-NH2TBS/result.json) | 실패 | 40.016 | f0dc1b93ccd95c3ed019b56987d2c7c9e34cf94fd12fbed54c7044ae5c6dd96c | 저장 없음 | [보기](../../../runtime/autonomous/web-NH2TBS/failure.png) |
| [바닥 30B 두 역할](../../../runtime/autonomous/web-sANQXL/result.json) | 실패 | 6.125 | f0dc1b93ccd95c3ed019b56987d2c7c9e34cf94fd12fbed54c7044ae5c6dd96c | 저장 없음 | [보기](../../../runtime/autonomous/web-sANQXL/failure.png) |
| [바닥 30B 두 역할](../../../runtime/autonomous/web-BKmejL/result.json) | 실패 | 1.609 | f0dc1b93ccd95c3ed019b56987d2c7c9e34cf94fd12fbed54c7044ae5c6dd96c | 저장 없음 | [보기](../../../runtime/autonomous/web-BKmejL/failure.png) |
| [바닥 30B 두 역할](../../../runtime/autonomous/web-sIm86y/result.json) | 16 | 9.078 | f0dc1b93ccd95c3ed019b56987d2c7c9e34cf94fd12fbed54c7044ae5c6dd96c | 16bc6f63ae98ef2d7684d726e643ddb2cdaa4a0f7a71034359c92eb66540272a | [보기](../../../runtime/autonomous/web-sIm86y/preview.png) |
| [바닥 30B·4B](../../../runtime/autonomous/web-3Qtrml/result.json) | 16 | 19.625 | f0dc1b93ccd95c3ed019b56987d2c7c9e34cf94fd12fbed54c7044ae5c6dd96c | 8d51c8a10708342d46a7ef31e31c8e51f9ee01557bb346837d94d3352a73902b | [보기](../../../runtime/autonomous/web-3Qtrml/preview.png) |
| [직접 편집](../../../runtime/autonomous/web-PgRtDW/result.json) | 27 | – | eb00965d98e4ace5a3dd96e5c2c78b011b74f98047d7006c3f547f6f39a6c68c | 4840564ef4ba4e7ba30196ef2ba342f87aa2822072e7024b5c0afc90479e981d | [보기](../../../runtime/autonomous/web-PgRtDW/preview.png) |
| [기존 서비스](../../../runtime/autonomous/web-cKN3bs/result.json) | 9 | – | c4678964368efba8c995781cdd85a651ba2ef2b5002a1e16ae1cec95d1e62f87 | b4ace4840546937203ef0facdcd03ed8c5442262de9d786d37e97eb56239625a | [보기](../../../runtime/autonomous/web-cKN3bs/preview.png) |
| [지붕 30B 두 역할](../../../runtime/autonomous/web-ZPHB1G/result.json) | 17 | 13.141 | f0dc1b93ccd95c3ed019b56987d2c7c9e34cf94fd12fbed54c7044ae5c6dd96c | a8ab5f4556744ff52e957d86a8633e9ff2e44da5e6363529450c95df2ca67bbe | [보기](../../../runtime/autonomous/web-ZPHB1G/preview.png) |
| [지붕 30B·4B](../../../runtime/autonomous/web-z7l6Gb/result.json) | 17 | 17.813 | f0dc1b93ccd95c3ed019b56987d2c7c9e34cf94fd12fbed54c7044ae5c6dd96c | a8ab5f4556744ff52e957d86a8633e9ff2e44da5e6363529450c95df2ca67bbe | [보기](../../../runtime/autonomous/web-z7l6Gb/preview.png) |

## 최종 판정 근거 · 3237383

웹 배치 보완 후 [테스트 80/80](../../../runtime/autonomous/full-20261212-070559.log), [최종 게스트 격리](../../../runtime/sandbox/phase1-smoke-20261211-220609-6205390e.json) 및 [뷰어](../../../runtime/autonomous/viewer-20261212-070621.log) 재시험 통과. 비특권 작업, canary와 호스트 관리 경로 접근 제한, IPv4·IPv6·Unix·VSOCK 소켓 생성 거부, 시간·CPU·RAM·저장·파일·링크·정리 검사를 유지했다. 원본 `59a4dcdf2d9f31f5de3f0dd84bbc640b013472fafcd685a93f709d7acd4732ad`, 수정본 `937c3b6d43906089e068add85edfc1bdc888606e0820427dc980d8b25503544a`다. [실제 표시](../../../runtime/sandbox/viewer-checks/run-dnR8jW/sandbox-diagnostics-real.png) · [부정 시험 34건 재검사](../../../runtime/autonomous/negative/37798d68-9e8c-4d4d-a932-40fca44c7626/report.json) · [재시작·취소·동시 승인·백업 복원](../../../runtime/autonomous/web-verification-0659d3d8f6eb/result.json).

[4차 동결 시험](phase6.md)에서 동일 원본·명세·검사기·예산을 확인했다. 단독 최초 14/20, 수정 후 16/20, 같은 30B 두 역할은 15/20 → 18/20, 서로 다른 30B·4B는 15/20 → 15/20이다. 기준 A~E는 같은 30B 두 역할 최초 12/15, 최종 15/15다. 서로 다른 두 모델의 협업은 기능적으로 작동했지만 그 구성의 신규 과제 점수는 기준 미달이다. [독립 비교 대조](../../../runtime/autonomous/model-comparison-93098ae13d424c498b919143991849b8.json) · [전체 비용과 실패 건수](../../../runtime/autonomous/comparison-66cd261c851b413b8412bb01cfdd4582.md) · [실제 검토 및 IFC 변화](phase4.md).

평가 버전은 45440c4다. 이후 3237383에서 기획자가 확인을 요청한 단일 객체 이동과 웹 자유 배치 조건, 구버전 DB 보호를 보완했다. 4차 평가의 기획 응답 40건과 추가 A~E 15건은 첫 기획에서 모두 design이었다. 웹용 배치 조건은 CLI 평가에 주입하지 않는다. 따라서 신규 평가에 없던 보완 경로는 [실제 모델 부정 재시험](negative_checks.md)과 [실제 브라우저](phase5.md)에서 따로 확인했다. 3237383에서 동일한 20개를 또 실행해 새 독립 평가로 세지 않았다. 프로젝트의 세 이전 미달 세트도 [품질 기록](phase6.md)에 남아 있다.

| 마스터 14절 | 판정과 범위 |
| --- | --- |
| 1. 실제 모델·도구·코드·실행 | pass. [게스트 조회와 연산](phase2c.md), [원문과 결과](../../../runtime/autonomous/metrics/46ce9798-2498-4216-93bb-bb8bb0f7516a.md) |
| 2. 회복과 두 역할 | pass. [재현 및 자연 실패](phase3.md)와 [두 모델의 교환 기록](phase4.md) |
| 3. 브라우저·승인·Revision | pass. 위 표의 마지막 직접 편집 27개, 구형 9개, 바닥 16개 및 지붕 17개씩 각각 통과. 미리보기·저장·내보내기·재가져오기 해시 일치 |
| 4. 동결 품질과 부정 시험 | pass. 주요 구성 18/20. 범용 형상·관계·수정 사례가 있고, 마지막 음성 대조에서 잘못된 성공·저장 0건 |
| 5. 보안과 기존 데이터 | pass. 상기 실측 시험 범위에서 이탈 없음. [운영 DB·IFC·기존 기록 보존](../../../runtime/autonomous/preservation-0f539b5042a64932bceb48dc1663ff90.json) |
| 6. 운영과 복구 | pass. [색인·복구·종료와 기동](phase7.md), [운영 안내](../OPERATIONS.md) |

이 결과는 개인 PC의 합성 모델 검증 범위에 적용한다. 실제 운영 DB 전환, 다중 사용자 보안, VM 전체 재해 복원, 시공성·법규 및 구조 검토는 별도다. 격리 재시험은 실행 계약에 대한 실측이며 하이퍼바이저 자체의 취약점 부재를 보증하지 않는다.
