# NeuroBuild 기초 연구 1 · 벽을 늘려도 창이 의도한 곳에 있으려면

2026-12-14 KST · 기준 소스 `5bd2b30` · [한 장 비교 화면](01_wall_window.html) · [실행 전 조건](../../experiments/foundation01/protocol.md)

**저장해야 하는 핵심은 무엇을 기준으로 어떤 관계를 유지할 것인가이다.** 두 창은 6 m 벽에서 같은 3 m에 있다. A의 입력은 시작점과 고정 거리 3 m다. B의 입력은 두 끝과 등거리라는 규칙이다. 현재의 숫자 3 m, 벽의 ID, 뚫린 형상이 모두 같아도 다음 편집에서 필요한 답은 다르다. 어느 규칙인지 모르면 현재 위치만으로 추정하지 말고 사용자의 결정을 받는다.

**현재 관찰 범위**. 1차원 수식의 저장·재개방 및 원문 재전달 없는 재편집과 기존 NeuroBuild 입력 계약을 실행해 확인했다. FreeCAD, Open CASCADE, Revit에서 이번 실험의 실체를 측정한 결과는 아직 없다. 게스트 브로커에 연결되지 않아 신규 합성 IFC도 미측정이다. **기초 연구 1의 CAD 재현은 미완료**다. 아래의 예상값, 수식 시험, 소스 확인, CAD 실측을 섞지 않았다.

## 1. 조작과 예상값

벽 시작점을 S, 끝점을 E, 위쪽 단위벡터를 k라 하자. 직선 벽 길이는 L = ‖E − S‖, 길이 방향은 u = (E − S)/L이다. 시험의 원점은 벽의 한쪽 하단 모서리다. 두께 방향 n은 벽의 로컬 +Y이고 폭 중심을 지나는 기준선은 S에서 n 방향으로 두께의 절반만큼 들어간다. 방향이 뒤집히면 어느 끝이 시작점인지 식별해야 한다.

|조작|A 중심과 열린 구간 (m)|B 중심과 열린 구간 (m)|
|---|---|---|
|6 m 생성|3 · 2.5~3.5|3 · 2.5~3.5|
|끝점만 10 m로|3 · 2.5~3.5|5 · 4.5~5.5|
|원본 저장·종료 후 재개방|3 · 2.5~3.5|5 · 4.5~5.5|
|끝점만 8 m로|3 · 2.5~3.5|4 · 3.5~4.5|

- A의 중심 거리 c = 3 m. B는 c = L/2 또는 c = L − c, 0 ≤ c ≤ L로 표현한다. 이 직선 위에서는 같은 해를 준다. 어느 표현이 특정 CAD에서 저장·복구되는지는 따로 시험한다.
- 폭 w = 1 m이므로 절삭 시작과 끝은 c − w/2, c + w/2다. 절삭체 모서리는 S + (c − w/2)u − 0.02n + 0.9k다. 수치는 m 단위다. CAD 커터는 1 × 0.24 × 1 m다. 실제 창을 놓는다면 하단 중심은 S + cu + 0.1n + 0.9k다. 하단 중심, 모서리와 창 패밀리의 기준면이 일치하는지 별도로 본다.
- 벽 길이만 변경한 후 저장된 의존 관계를 따라 유효한 기준점, 중심, 구간, 배치, 바탕 벽, 절삭체, 차집합, 창 배치, 표시 형상을 갱신한다. A의 고정 거리 자체는 길이에 무관해도 새 벽에 들어맞는지 다시 검사해야 한다. L = 0, 기준 소실 또는 범위를 벗어난 구간은 해가 없거나 불명확하다. 중앙 이동이나 폭 축소는 새 의사결정이다.
- 이전 절삭 결과 위에 새 구멍을 계속 빼면 옛 구멍이 남는다. 이 예에서는 **새 길이의 절삭 전 벽**과 현재의 절삭체로 차집합을 구한다. 복수 개구부라면 다른 개구부의 관계도 보존해야 한다.

## 2. 실제 실행한 수식 시험

[relations.py](../../experiments/foundation01/relations.py)는 길이 단위 mm의 참조식만 다룬다. 10 m일 때 직렬화한 데이터에 원래 사용자 문장이나 A/B 분류표를 넣지 않았다. 별도 Python 프로세스는 입력 데이터와 다음 끝점 하나만 받았다. 결과는 `runtime/foundations/01/paper/arithmetic.json`에 보관했다.

|수식 문서|처음|연장|새 프로세스로 읽은 직후|끝점 재편집|B 식 제거 후 12 m|
|---|---:|---:|---:|---:|---:|
|벽 A|3000|3000|3000|3000|해당 없음|
|벽 B|3000|5000|5000|4000|5000|
|기둥 사이 표지판 A|3000|3000|3000|3000|해당 없음|
|기둥 사이 표지판 B|3000|5000|5000|4000|5000|

관찰한 것은 **계산 결과**다. 이 시험에는 3D 입체, 두께, IFC, 재료, CAD 내부 종속성 갱신이 없다. 기둥 비교에서는 두 기둥의 고유 식별자, 각 기둥의 모서리 좌표와 단면 폭으로 중심축을 얻는 정보가 추가됐다. 표지판 폭 600 mm도 중심에서 모서리를 구하는 데 사용했다. 두 번째 기둥만 옮겼다. B 사본에서 중심식을 숫자 5000으로 바꾸면 12 m의 중앙 6000으로 이동하지 않았다. 순환 참조와 사라진 기준은 모두 거부했다.

## 3. 도구별 근거와 아직 필요한 시험

### Open CASCADE · 공식 문서와 소스 확인

[MakeBox](https://dev.opencascade.org/doc/refman/html/class_b_rep_prim_a_p_i___make_box.html)는 기준점 또는 축계와 세 치수를 받아 박스를 만든다. [BRepAlgoAPI_Cut](https://dev.opencascade.org/doc/refman/html/class_b_rep_algo_a_p_i___cut.html)은 남길 벽을 인수로, 뺄 입체를 도구로 받아 Build 후 결과 Shape를 돌려준다. [OCCT 7.9.2의 차집합 구현](https://github.com/Open-Cascade-SAS/OCCT/blob/V7_9_2/src/BRepAlgoAPI/BRepAlgoAPI_Cut.cxx#L40-L46)과 [불리언 연산의 두 입력](https://github.com/Open-Cascade-SAS/OCCT/blob/V7_9_2/src/BRepAlgoAPI/BRepAlgoAPI_BooleanOperation.cxx#L188-L199)을 대조했다. 이 소스 버전은 실제 실행 버전과 구별한다.

기본 연산에서 10 m라면 호출자가 새 벽 길이 10000과 커터의 X(A 2500, B 4500)를 공급한다. B에서 호출자가 4500을 계산해 건네면 자동으로 유지된 증거가 되지 않는다. 기존 커터를 재사용하는 대조에서는 중심이 3000에 남을 것으로 예상한다. [OCAF 문서 계층](https://dev.opencascade.org/doc/overview/html/occt_user_guides__ocaf.html)에는 데이터와 의존성을 관리할 별도 수단이 있다. 이 비교의 범위는 기본 입체 연산 호출까지다.

### FreeCAD · 26.3 공식 소스 확인

[공식 배포 버전](https://github.com/FreeCAD/FreeCAD/releases/tag/26.3)에서 확인한 순서다. 실제 문서에서 관찰한 실행 추적과 구별한다.

|질문|소스에서 확인한 길|
|---|---|
|치수 변경은 어디로 가나?|[FeaturePartBox.cpp](https://github.com/FreeCAD/FreeCAD/blob/26.3/src/Mod/Part/App/FeaturePartBox.cpp#L39-L77)에서 치수 변경 여부를 확인하고 MakeBox 결과를 Shape에 넣는다.|
|무엇에서 무엇을 빼나?|[FeaturePartBoolean.cpp](https://github.com/FreeCAD/FreeCAD/blob/26.3/src/Mod/Part/App/FeaturePartBoolean.cpp#L78-L176)가 Base와 Tool의 형상을 읽어 연산하고 결과를 기록한다. [FeaturePartCut.cpp](https://github.com/FreeCAD/FreeCAD/blob/26.3/src/Mod/Part/App/FeaturePartCut.cpp#L33-L47)에서 [FCBRepAlgoAPI_Cut](https://github.com/FreeCAD/FreeCAD/blob/26.3/src/Mod/Part/App/FCBRepAlgoAPI_Cut.cpp#L32-L41)으로 이어진다.|
|누가 식을 평가하나?|[PropertyExpressionEngine](https://github.com/FreeCAD/FreeCAD/blob/26.3/src/App/PropertyExpressionEngine.cpp#L707-L759)이 순서를 정하고 속성에 결과를 쓴다. [Document.cpp](https://github.com/FreeCAD/FreeCAD/blob/26.3/src/App/Document.cpp#L3264-L3277)는 비출력 식, 객체 재계산, 출력 식의 순서를 보인다.|
|벽이 바뀌면 어디까지 갱신하나?|[의존 순서와 재계산 전파](https://github.com/FreeCAD/FreeCAD/blob/26.3/src/App/Document.cpp#L2928-L2997)는 속성 또는 객체 단위로 영향받는 대상을 찾는다. A에서도 차집합의 Base는 바뀐다. B에서는 Cutter의 배치 역시 Wall.Length에 의존한다.|
|문서에 무엇이 남나?|[식의 경로·내용 저장과 읽기](https://github.com/FreeCAD/FreeCAD/blob/26.3/src/App/PropertyExpressionEngine.cpp#L431-L483), [복구 시 다시 연결하는 코드](https://github.com/FreeCAD/FreeCAD/blob/26.3/src/App/PropertyExpressionEngine.cpp#L523-L553), [재개방 시 평가 조건](https://github.com/FreeCAD/FreeCAD/blob/26.3/src/App/PropertyExpressionEngine.cpp#L664-L681)을 확인했다. 직후 화면이 같아도 다음 편집까지 관찰해야 한다.|

`Cutter.Placement.Base.x`에 A는 `3000 mm - Length / 2`, B는 `(Wall.Length - Length) / 2`를 연결하도록 준비했다. 식 안의 Length는 절삭체 자신의 X 치수다. [FreeCAD 식 문서](https://github.com/FreeCAD/FreeCAD-documentation/blob/main/wiki/Expressions.md)와 [식 제거를 받는 Python 인터페이스](https://github.com/FreeCAD/FreeCAD/blob/26.3/src/App/DocumentObjectPyImp.cpp#L405-L433)가 근거다. 90° 조건은 같은 로컬 관계를 가진 장면 전체를 회전한다. 회전된 형상에서 월드 범위를 검사한 뒤 벽 축으로 되돌려 잰다. 벽만 회전시키고 창을 자동 추종시키는 추가 시험과 구분한다.

### Revit · 문서 근거만 확인

Autodesk의 [창 배치 7단계](https://help.autodesk.com/cloudhelp/2026/ENU/Revit-GetStarted/files/GUID-27E9FE5D-6B1D-407C-9DBA-36D61F301DAF.htm)는 여러 창의 중심을 포함하는 연속 치수에 EQ를 걸고 벽을 옮겨 등간격 유지를 확인한다. 이번의 창 하나와 저장 후 재편집은 다른 시험이다. [창의 호스팅과 자동 절삭](https://help.autodesk.com/cloudhelp/2025/ENU/Revit-ArchDesign/files/GUID-9932B628-E847-47BE-BA41-2486D0342261.htm)은 중앙 구속의 증거가 되지 않는다.

[치수 구속](https://help.autodesk.com/cloudhelp/2025/ENU/Revit-Model/files/GUID-4AD7D371-F757-4BFF-9F3C-8321A77D3A02.htm)을 사용해 A는 시작 기준면과 [창 중심 기준면](https://help.autodesk.com/cloudhelp/2021/ENU/Revit-Customize/files/GUID-63E81ED4-1538-486C-BD38-D06207B910F5.htm) 사이 영구 치수를 3000 mm로 잠근다. B는 시작·창 중심·끝 두 구간에 EQ를 적용한다. 대조군은 호스팅만 한다. 길이 변경, RVT 재개방, 두 번째 변경마다 기준면 거리와 실제 절삭 구간을 각각 기록한다. [IFC 열기](https://help.autodesk.com/cloudhelp/2026/ENU/Revit-Model/files/GUID-21EFC097-96F3-428A-AFA4-BFEA4EDAB3D2.htm)는 별도 모델을 만드는 동작이고 [IFC 링크](https://help.autodesk.com/cloudhelp/2026/ENU/Revit-Model/files/GUID-BAA2ED9C-5107-4F21-ABE1-1ACF609AEEE3.htm)는 읽기 전용이다.

### NeuroBuild · 기존 소스와 입력 계약

|단계|확인된 사실|판정|
|---|---|---|
|개념 도면|[bim.py 22~90](../../backend/bim.py#L22-L90)의 기본 벽은 두께 0.18 m·높이 2.8 m다. 기본 창 폭은 1.2 m다. 레이아웃을 새로 만들면 Revision에 따라 벽 ID도 달라진다.|재생성으로 A/B 편집을 검증할 수 없다.|
|창 생성|[bim.py 220~266](../../backend/bim.py#L220-L266)의 `_window_plan`은 지정된 벽의 현재 x·y와 host_id를 복사한다. 세로 벽은 90° 회전시킨다. 생성 시의 중심과 벽의 연결이 남는다.|시작 거리 또는 동일 간격을 유지하는 규칙을 찾지 못했다.|
|원본 문서|[기록](../../backend/bim.py#L95-L112)과 [다시 읽기](../../backend/bim.py#L152-L178)는 객체 JSON·IFC·Revision을 다룬다. 개념 도면의 창에 기록된 host_id는 JSON에 들어간다.|원본 안에 창을 생성한 순간의 값이 있다. 후속 편집의 자동 재계산은 미입증이다.|
|편집 권한|[프런트엔드 계약](../../frontend/src/api.ts#L3-L6)과 [서버 분기](../../backend/bim.py#L270-L295)에 레이아웃 생성·이동·외벽 창 추가가 있다. [IFC 직접 이동](../../backend/autonomous_web.py#L283-L303)은 이동 가능한 가구만 받는다.|**벽 길이 편집 미지원**. LLM이 다른 요청에서 IFC를 수정할 수 있는지는 이 판정의 범위 밖이다.|
|IFC 작성|[ifc.py 179~239](../../backend/ifc.py#L179-L239)는 하단 중심과 회전으로 배치 원점을 계산한다. 절삭 깊이는 벽 두께 + 0.02 m다. feature와 filling을 각각 만든다.|이 예에서 깊이 220 mm다. CAD의 240 mm와 실험 조건 차이를 남긴다.|
|IFC 재가져오기|[bim.py 369~405](../../backend/bim.py#L369-L405)는 내려받을 때 저장 바이트를 반환한다. [verify_import](../../backend/autonomous_web.py#L305-L345)는 VM에 사본을 보낸 뒤 같은 바이트인지 확인하고 검증 장면을 받는다.|IFC 참조 그래프, 화면에 있는 객체, 편집 가능한 관계는 각각 확인해야 한다.|
|연구 18의 T|[space.py](../../experiments/minimal18/space.py#L26-L32), [위치 계산](../../experiments/minimal18/space_guest.py#L119-L208), [종료 검증](../../experiments/minimal18/space_guest.py#L271-L342). 한 번의 작업에서 새로운 공간 계산 객체가 배치와 조건을 보유한다. 마지막에 IFC를 쓴다.|다음 작업에서 앞선 배치 규칙을 불러오는 코드가 없다. [연구 18](../autonomous/generalization/18_object_relations_and_placement.md)의 본시험 T 47건 중 제안 흔적 1건, 호출·수락 0건을 기존 집계에서 다시 확인했다.|

[직접 입력 계약 검사](../../experiments/foundation01/check_contract.py)를 운영 DB 없이 실행했다. ChangeRequest의 세 명령을 확인했다. `resize_wall`은 명령 유형 검사에서, `move`의 길이 속성과 `add_exterior_windows`의 중앙 규칙 속성은 추가 필드 검사에서 거부됐다. 실제 설계·재편집 결과로 세지 않았다.

**건축 의미**. [IFC4 IfcOpeningElement](https://standards.buildingsmart.org/IFC/RELEASE/IFC4/ADD2_TC1/HTML/schema/ifcproductextension/lexical/ifcopeningelement.htm)에는 벽 W와 개구부 O를 연결하는 IfcRelVoidsElement가 있다. [IfcRelFillsElement](https://standards.buildingsmart.org/IFC/RELEASE/IFC4/ADD2_TC1/HTML/schema/ifcproductextension/lexical/ifcrelfillselement.htm)는 O와 창 F를 연결한다. 개구부에는 얕은 홈도 포함되므로 연결만으로 관통을 확정하지 않는다. 반대로 Part 차집합만으로는 창의 식별자와 채움 관계가 생기지 않는다. IFC4에는 [제약 연계](https://standards.buildingsmart.org/IFC/RELEASE/IFC4/ADD2_TC1/HTML/schema/ifccontrolextension/lexical/ifcrelassociatesconstraint.htm)도 있다. 여기서는 위 두 연결만으로 A와 B가 구별되지 않는다는 범위까지 판단한다. 구속을 직렬화하는 구현과 이를 재편집할 때 수행하는 구현을 모두 확인해야 한다.

## 4. CAD 실측 기록

아래 ‘—’는 값이 없다는 뜻이다. 0건이나 통과로 해석하지 않는다. 측정 전 정한 규약의 SHA-256은 `271158F062516697524528AC180ABE04664A59178BE23D7168AEE811C00579EF`다.

|원본 문서에서 확인할 항목|A 실측|B 실측|근거 상태|
|---|---|---|---|
|6 m에서 중심·폭|—|—|FreeCAD 미실행|
|10 m에서 중심·폭|—|—|FreeCAD 미실행|
|저장 후 다른 프로세스에서 식과 Base·Tool 확인|—|—|FCStd 미생성|
|8 m에서 중심·폭|—|—|FreeCAD 미실행|
|B 사본의 식 삭제 후 재개방 및 12 m 편집|해당 없음|—|미실행|
|90° 장면에서 같은 단계 반복|—|—|미실행|
|높이 1.4 m의 관통·잔류 구멍과 체적|—|—|OCCT 실측 없음|
|W·O·F 연결, GUID·폭·회전·턱|—|—|IFC VM 미연결|
|IFC 재가져오기 뒤의 객체·관계|—|—|VM 미연결, 직접 길이 편집 미지원|
|두 기둥 사이 표지판 실체의 중심|—|—|수식만 시험|

**실행 환경**. Windows의 등록 설치 목록과 일반 설치 위치에서 FreeCAD, Revit 및 독립 OCCT 도구를 찾지 못했다. [공식 FreeCAD 포터블](https://www.freecad.org/download/) 26.3 Windows x86-64는 361,281,290바이트다. 새 도구 설치 승인 전에는 다운로드·실행하지 않는다. Hyper-V 서비스는 실행 중이지만 기존 게스트 소켓은 WinError 10049로 응답하지 않았다. 비관리자 Get-VM 조회도 거부되어 실제 전원 상태는 미확인이다. 기존 VM의 설정·보안·운영 DB와 IFC는 변경하지 않았다. 이번에 실험용 IFC를 Windows에서 열지 않았다. 승인 전에는 호스트 실행으로 우회하지 않는다.

**측정 계획**. 실제 결과 벽에서만 1400 mm 높이의 평면과 앞·중간·뒤쪽 선을 교차시킨다. 빈 구간이 목표 구간 하나인지, 커터가 양면을 가로지르는지, 개구부 중심의 수직 구간이 900~1900 mm인지 본다. 허용오차는 길이 0.1 mm, 체적 0.000001 m³다. 예상 제거량은 1 × 0.2 × 1 = 0.2 m³다. 10000 벽에서 x=3000의 잘못된 동일 체적 구멍, 한쪽이 막힌 구멍, 3000과 5000 두 구멍을 음성 대조로 둔다. 측정에는 커터의 입력 위치나 창 메시를 쓰지 않는다.

**도구별 구분**. [CAD 시험 코드](../../experiments/foundation01/cad_probe.py)는 FreeCAD Part를 통해 OCCT 연산을 먼저 부르고, 다음 프로세스에서 두 박스와 Part::Cut 문서를 생성한다. 10 m 원본을 닫고 다른 프로세스로 다시 열어 8 m로 편집한다. 식 삭제는 B의 별도 파일에서 한 뒤 수치만 저장하고 다시 연다. 일반 Part 솔리드 문서에는 건축 창 제품과 개구부 관계를 따로 만들지 않는다. 이 문서를 IFC로 내보내고 다시 읽는 시험은 수행하지 않았다.

[기존 IFC 경로 비교용 실행기](../../experiments/foundation01/run_vm.py)는 승인된 VM이 준비되면 별도 Phase 1 격리 검사 후 저수준 generate와 add_windows를 사용한다. 0°·90° 각각에서 A·B가 공유할 수 있는 최초 형상만 만들며 기본 개념 배치와 치수가 다르다. [독립 게스트 검사](../../experiments/foundation01/guest_read.py)는 원본 바이트를 다른 작업에서 다시 열고 벽의 실제 월드 메시, GUID, 두 관계와 치수를 확인한다. verify_import 검증 단계까지만 실행하도록 하고 프로젝트에 저장하지 않는다. T 도구에 대한 부가 대조는 첫 배치에서 **오른쪽 기둥 기준 −3 m**를 요청하고 다음 작업에서 오른쪽 기둥만 +4 m 이동하는 것이다. 저장된 관계가 살아 있으면 7 m, 당시 위치만 있으면 3 m로 갈린다. 첫 기둥 기준 고정 거리 시험은 오른쪽만 옮겼을 때 3 m가 남아도 추종과 우연한 정지를 구별하지 못해 이 대조를 따로 준비했다.

## 5. 재현과 다음 질문

실행한 비기하 시험은 아래와 같다. 각 경로는 프로젝트 루트 기준이다.

~~~powershell
.\.venv\Scripts\python.exe -B -m experiments.foundation01.relations
.\.venv\Scripts\python.exe -B -m experiments.foundation01.check_contract
.\.venv\Scripts\python.exe -B -m unittest -v tests.test_code_agent tests.test_agent_diagnostics tests.test_sandbox_runner
.\.tools\node-v22.21.1-win-x64\node.exe experiments/foundation01/print_check.mjs
~~~

선별 백엔드 시험 14개가 통과했고, 프런트엔드 TypeScript·Vite 빌드를 별도 출력 폴더에서 확인했다. 모의 전송 검사를 실제 VM 성공으로 세지 않았다. 전체 IFC 회귀는 미실행이다. 브라우저 두 폭에서 비교 화면 다섯 단계씩을 점검했고, 외부 요청과 스크립트 오류는 없었다. PDF는 한 장으로 렌더링해 확인했다. 입력 계약과 시험·빌드 기록은 `runtime/foundations/01/checks/`, 인쇄본은 `runtime/foundations/01/output/pdf/01_wall_window.pdf`에 있다.

CAD·VM 시험 코드는 구문을 검토했다. 향후 승인된 환경에서만 [run_cad.py](../../experiments/foundation01/run_cad.py)에 해당 포터블의 `bin\python.exe` 경로를 전달한다. 게스트 사전 검사가 통과하면 `python -B -m experiments.foundation01.run_vm`으로 별도 실행한다. 둘 다 작업별 새 폴더를 만든다. 실행 전에 관찰 규약과 도구 버전을 기록하고 실패한 경우 그 원인을 보존한다.

**다음에 검증할 가설 하나.** 기둥의 간격을 고정한 채 두 기둥을 같은 방향으로 1 m씩 옮기면 올바르게 참조된 A·B 표지판은 모두 1 m 따라간다. 이 시험은 한쪽 기준도 실제로 참조하는지, 아니면 고정된 월드 좌표만 기억하는지 구별한다.

이번 연산 목록은 직선 벽과 선형 간격에서 얻은 잠정 후보이다. 곡면, 공간 분할·연결, 구조 안전과 시공성은 검증하지 않았다. LLM을 연결할 때는 원문 의도 선택, 도구 호출, 독립 기하 실측, 재개방 후 편집 성공을 각각 기록한다. 이번 연구에서 LLM 설계나 운영 적용은 하지 않았다.
