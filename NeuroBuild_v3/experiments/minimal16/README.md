# 연구 16 · 정상 전달 가능성과 반례

작업실에서 사용하지 않는 로컬 연구 코드다. 일반 모델은 기존 사용자 요청, 원본 조사와 독립 실측만 볼 수 있다. 시험용 정답, 자기수정 전후의 사후 점수와 참조 설계는 풀이에 제공하지 않는다. 실설계와 독립 평가를 서로 다른 프로세스에서 실행한다. 요약이나 진단의 재계산으로 새 실험 기록을 덮어쓰지 않는다.

## 열람과 재집계

검토 ZIP을 풀고 review/index.html을 연다. 대응되는 review/ 폴더에서 Python 표준 라이브러리만으로 `python -B recount.py`를 실행하면 파일 지문, 요청별 중복, 분모, 최종 분류와 쌍별 결과를 재검산한다. 미니 집계는 포함된 봉인 자료의 발췌에 의존한다. 게스트나 Ollama를 재실행하지 않는다. 표 전체와 코드 경로는 보고서, forensic.md, criteria.md, fixtures.md, phrasing.md, transfer.md, evaluation.md에 있다. 전체 증거의 research-source에는 해당 실행·재집계 코드가 있다.

전체 프로젝트에는 이전 실험의 코드와 로컬 증거, 러너 원기록이 필요하다. 루트에서 Windows PowerShell로 다음과 같이 실행한다. 새 작업을 생성하지 않는 검산이다. score는 라이브 VM을 부팅하지 않고 로컬 러너 기록까지 확인한다. 과거 봉인과 원본이 없으면 실패 상태를 유지한다.

```powershell
$py = ".\.venv\Scripts\python.exe"
& $py -B -m experiments.minimal16.score
& $py -B -m experiments.minimal16.aggregate
& $py -B -m experiments.minimal16.authority
& $py -B -m experiments.minimal16.regression old
& $py -B -m experiments.minimal16.regression new
```

## 실행 순서와 경계

각 모듈은 위처럼 `-B -m experiments.minimal16.<모듈>`로 호출한다. 다음은 당시 수행 순서다. 원본을 모두 보존하고 새 실행이 필요하면 완전히 분리된 연구 복제본과 신규 LAB에서 시작한다. 보존 감사가 요구하는 기존 매니페스트와 로컬 출판용 Git 사본도 필요하다. 런타임과 호스트가 달라지면 동일한 시드에서도 호출·지문·시간이 같다는 보장은 없다.

1. 운영 검증은 scripts/agent/freeze_general.py --verify docs/autonomous/generalization/release.json 으로 수행한다. 연구 격리는 preserve before, preserve isolate 순이다. 전자는 보존 대조용이며 후자는 전용 LAB/isolation.json을 작성한다. 운영 증명을 대체하지 않는다. 실제 도면 개방·형상 측정·모델 코드는 모두 기존 Hyper-V 게스트에서만 실행한다.
2. forensic freeze와 forensic score로 과거 사전 상태를 먼저 고정하고 사후점수를 결합한다. fixtures prepare, phrasing prepare, transfer prepare와 transfer freeze로 독립 시험과 입력을 확정한다. observations는 20자리의 원본·후보 조합을 별도 측정한다.
3. compare freeze로 두 검토군 소스와 순서·예산·지문을 기록한다. control은 1층 명시 계약, compare interpret는 34개 문구와 20개 원본 해석, compare review는 후보별 별도 검토다. score가 결과 봉인 후에만 정답을 연결한다. 재판정은 실설계로 합산하지 않는다.
4. phrasing inspect로 공개된 계획·질문을 검토해 notes.json에 의미 판독을 보존한다. phrasing eligible은 실제 질문만 대상으로 한다. 이번에는 양쪽 모두 대상이 없어 compare resume은 실행하지 않았다. phrasing score로 집계했다. 보조 실험은 dialogue prepare, dialogue questions로 사전 등록과 실질문을 수행한 후, 실제 공개 질문을 대조해 dialogue resume T5 L2 및 dialogue score로 마쳤다. 이 이름 목록은 이번 실행에서 확인한 대기에 한정된다.
5. study freeze에서 전체 58건의 순서와 검토 경계까지 동결한다. evaluate --base-only로 합성 기준을 확인한 뒤 study run에서 실제 설계, 작업 선택·종료 및 IFC와 메시를 봉인한다. 도중에 중단되면 이미 봉인한 요청은 검산하고 미시작 항목만 진행한다. 봉인 전 중단 파일은 덮어쓰지 않는다. evaluate, aggregate, authority 순으로 독립 판정과 원인표를 만든다. viewer.model16 build와 viewer.model16 check의 구현은 viewer/README.md를 참조한다.
6. 백엔드 시험은 `& $py -B -m unittest discover -s tests -v`로, 프런트엔드는 프로젝트 Node의 npm으로 `npm --prefix frontend run build -- --outDir ../runtime/generalization/experiment16/build`로 분리한다. regression prior는 12~14 시험의 신규 산출물을 LAB/regression으로 돌린다. regression supplemental은 운영 발행본과 실행환경 차이만 대조한다. explanation은 봉인 뒤 V의 공개 설명 오염 시험을 실행한다. 마지막 preserve after가 기존 Git 기준·DB·증거·사용자 파일을 다시 확인한다. originals는 운영 IFC 저장본과 후보 파일을 열람 없이 해시로만 대조한다. package prepare, package pack은 로컬 전용이다.

## 비교의 한계

실행 경계의 추가 검사인 boundary, invariants는 신뢰된 원시 관측을 재확인하고 상충한 지시를 차단한다. compare에 동결된 판단을 바꾸지 않으며 대조 자료에 같은 보호 조건을 사후 확인한다. 16의 본시험과 보조 대화 재개에서는 실시간으로 적용한다. 관측 형식이나 시점이 다른 과거 후보를 새 설계와 동일시하지 않는다. 동결 당시의 한계도 test_control에서 별도의 합성 반례로 보존한다. 미검증 의미와 초안은 운영 승인과 연결하지 않는다.
