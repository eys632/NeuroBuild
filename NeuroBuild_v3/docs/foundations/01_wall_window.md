# NeuroBuild 기초 연구 1 · 벽을 늘려도 창이 의도한 곳에 있으려면

2026-12-14 KST · CAD 실측 기준 `f22ae92` · [한 장 비교 화면](01_wall_window.html) · [실행 전 조건](../../experiments/foundation01/protocol.md)

**저장해야 하는 핵심은 무엇을 기준으로 어떤 관계를 유지할 것인가이다.** 두 창은 6 m 벽에서 같은 3 m에 있다. A의 입력은 시작점과 고정 거리 3 m다. B의 입력은 두 끝과 등거리라는 규칙이다. 현재의 숫자 3 m, 벽의 ID, 뚫린 형상이 모두 같아도 다음 편집에서 필요한 답은 다르다. 어느 규칙인지 모르면 현재 위치만으로 추정하지 말고 사용자의 결정을 받는다.

**실측 결론**　FreeCAD 26.3에서 10 m 벽을 저장하고 닫은 뒤 새 프로세스로 열어 8 m로 줄였다. A의 개구부 중심은 3 m, B는 4 m였다. B의 식만 지운 사본을 12 m로 늘리면 5 m에 머물렀다. 기둥만 각각 1 m씩 옮긴 별도 대조에서도 표지판의 실제 중심이 저장한 기준을 따라갔다. 별도 IFC4 시험에서 벽과 창의 연결은 확인됐다. 기존 공간 도구로 표지판을 배치하고 다른 작업에서 기둥을 옮겼을 때 표지판은 이전 좌표에 남았다.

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

## 3. 도구별 소스와 문서 근거

### Open CASCADE · 공식 문서와 소스 확인

[MakeBox](https://dev.opencascade.org/doc/refman/html/class_b_rep_prim_a_p_i___make_box.html)는 기준점 또는 축계와 세 치수를 받아 박스를 만든다. [BRepAlgoAPI_Cut](https://dev.opencascade.org/doc/refman/html/class_b_rep_algo_a_p_i___cut.html)은 남길 벽을 인수로, 뺄 입체를 도구로 받아 Build 후 결과 Shape를 돌려준다. [OCCT 7.9.2의 차집합 구현](https://github.com/Open-Cascade-SAS/OCCT/blob/V7_9_2/src/BRepAlgoAPI/BRepAlgoAPI_Cut.cxx#L40-L46)과 [불리언 연산의 두 입력](https://github.com/Open-Cascade-SAS/OCCT/blob/V7_9_2/src/BRepAlgoAPI/BRepAlgoAPI_BooleanOperation.cxx#L188-L199)을 대조했다. 이 소스 버전은 실제 실행 버전과 구별한다.

기본 연산에서 10 m라면 호출자가 새 벽 길이 10000과 커터의 X(A 2500, B 4500)를 공급한다. B에서 호출자가 4500을 계산해 건네면 자동으로 유지된 증거가 되지 않는다. 기존 커터를 재사용하는 대조의 사전 예상값은 중심 3000이다. [OCAF 문서 계층](https://dev.opencascade.org/doc/overview/html/occt_user_guides__ocaf.html)에는 데이터와 의존성을 관리할 별도 수단이 있다. 이 비교의 범위는 기본 입체 연산 호출까지다.

### FreeCAD · 26.3 공식 소스 확인

[공식 배포 버전](https://github.com/FreeCAD/FreeCAD/releases/tag/26.3)에서 확인한 순서다. 실제 문서에서 관찰한 실행 추적과 구별한다.

|질문|소스에서 확인한 길|
|---|---|
|치수 변경은 어디로 가나?|[FeaturePartBox.cpp](https://github.com/FreeCAD/FreeCAD/blob/26.3/src/Mod/Part/App/FeaturePartBox.cpp#L39-L77)에서 치수 변경 여부를 확인하고 MakeBox 결과를 Shape에 넣는다.|
|무엇에서 무엇을 빼나?|[FeaturePartBoolean.cpp](https://github.com/FreeCAD/FreeCAD/blob/26.3/src/Mod/Part/App/FeaturePartBoolean.cpp#L78-L176)가 Base와 Tool의 형상을 읽어 연산하고 결과를 기록한다. [FeaturePartCut.cpp](https://github.com/FreeCAD/FreeCAD/blob/26.3/src/Mod/Part/App/FeaturePartCut.cpp#L33-L47)에서 [FCBRepAlgoAPI_Cut](https://github.com/FreeCAD/FreeCAD/blob/26.3/src/Mod/Part/App/FCBRepAlgoAPI_Cut.cpp#L32-L41)으로 이어진다.|
|누가 식을 평가하나?|[PropertyExpressionEngine](https://github.com/FreeCAD/FreeCAD/blob/26.3/src/App/PropertyExpressionEngine.cpp#L707-L759)이 순서를 정하고 속성에 결과를 쓴다. [Document.cpp](https://github.com/FreeCAD/FreeCAD/blob/26.3/src/App/Document.cpp#L3264-L3277)는 비출력 식, 객체 재계산, 출력 식의 순서를 보인다.|
|벽이 바뀌면 어디까지 갱신하나?|[의존 순서와 재계산 전파](https://github.com/FreeCAD/FreeCAD/blob/26.3/src/App/Document.cpp#L2928-L2997)는 속성 또는 객체 단위로 영향받는 대상을 찾는다. A에서도 차집합의 Base는 바뀐다. B에서는 Cutter의 배치 역시 Wall.Length에 의존한다.|
|문서에 무엇이 남나?|[식의 경로·내용 저장과 읽기](https://github.com/FreeCAD/FreeCAD/blob/26.3/src/App/PropertyExpressionEngine.cpp#L431-L483), [복구 시 다시 연결하는 코드](https://github.com/FreeCAD/FreeCAD/blob/26.3/src/App/PropertyExpressionEngine.cpp#L523-L553), [재개방 시 평가 조건](https://github.com/FreeCAD/FreeCAD/blob/26.3/src/App/PropertyExpressionEngine.cpp#L664-L681)을 확인했다. 직후 화면이 같아도 다음 편집까지 관찰해야 한다.|

`Cutter.Placement.Base.x`에 A는 `3000 mm - Length / 2`, B는 `(Wall.Length - Length) / 2`를 연결했다. 식 안의 Length는 절삭체 자신의 X 치수다. [FreeCAD 식 문서](https://github.com/FreeCAD/FreeCAD-documentation/blob/main/wiki/Expressions.md)와 [식 제거를 받는 Python 인터페이스](https://github.com/FreeCAD/FreeCAD/blob/26.3/src/App/DocumentObjectPyImp.cpp#L405-L433)가 근거다. 90° 조건은 같은 로컬 관계를 가진 장면 전체를 회전한다. 회전된 형상에서 월드 범위를 검사한 뒤 벽 축으로 되돌려 잰다. 벽만 회전시키고 창을 자동 추종시키는 추가 시험과 구분한다.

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

## 4. 실제 입체를 잘라서 확인한 결과

### 실행 환경과 측정

- [공식 다운로드](https://www.freecad.org/download/)의 [26.3 Windows x86-64 포터블](https://github.com/FreeCAD/FreeCAD/releases/tag/26.3)을 `.tools/FreeCAD-26.3/`에 풀었다. 공식 릴리스 자산의 크기 361,281,290바이트와 SHA-256 `097f7bb05e43770583599ed9f079ae3a70649be23a776fa7c426cb33c3413a5a`가 로컬 파일과 일치했다. 배포 메타데이터는 같은 폴더의 `source.json`에 있다.
- 동봉 Python에서 FreeCAD와 Part를 불러온 무화면 실행이다. FreeCAD **26.3.0** 빌드 `bdfd04f951df2520c80ef7229a83e37b1d89d4a2`, OCCT **8.0.2**로 측정했다. 사용자 설정과 임시 경로는 작업 폴더로 분리했다. 시스템 Python을 변경하지 않았다. GUI 편집이나 독립 C++ 실행 파일을 시험한 것은 아니다.
- [기존 조건](../../experiments/foundation01/protocol.md)의 SHA-256은 `271158f062516697524528ac180abe04664a59178be23d7168aee811c00579ef`다. 시작 전 `cad-preregister-20261214-203334.json`에 추가 조건과 함께 기록했다. 이하 자료 경로는 `runtime/foundations/01/` 기준이다.
- [측정 코드](../../experiments/foundation01/cad_probe.py)는 결과 솔리드와 회전각만 받아 유효성과 월드 외곽을 검사하고 로컬 축에서 잰다. Z=1400 mm 평면의 벽 조각 수와 면적, Y=0·100·200 mm 세 선의 빈 구간을 확인하고 **그 구간에서 얻은 중심**에서 수직으로 다시 자른다. 허용오차는 길이 0.1 mm, 체적 0.000001 m³다. 절삭체 좌표나 식 결과를 개구부 실측값으로 쓰지 않았다.

### OCCT 기본 연산과 음성 대조

`kernel.jsonl`의 10개 관찰 중 6개는 호출자가 위치까지 계산해 `Part.makeBox`와 `cut`에 건넸다. 길이 6→10→8 m에서 A 실측 중심은 3→3→3 m, B는 3→5→4 m다. 일곱 번째는 6 m 때 쓴 절삭체를 그대로 10 m 벽에 적용했다. 중심은 3 m였다. 이 호출에 중앙 유지 지시를 전달한 적이 없다.

|10 m 벽에서 중앙 개구부를 요구한 반례|형상에서 측정한 결과|검출한 문제|
|---|---|---|
|위치 오류|중심 3 m, 관통, 0.20 m³ 제거|체적과 관통이 맞아도 위치 오류|
|뒷면이 막힌 홈|두께 중앙의 빈 구간 4.5~5.5 m, 0.16 m³ 제거|뒷면과 수평 단면에서 관통 실패|
|예전 구멍까지 남김|2.5~3.5 m와 4.5~5.5 m, 0.40 m³ 제거|두 구간 검출|

### FreeCAD 원본 문서

`cad-20261214-203335-024981/`의 `create.jsonl`과 `reopen.jsonl`은 서로 다른 프로세스에서 썼다. 벽 네 문서의 16단계 관찰과 식 삭제 사본의 4단계 관찰을 분리했다. 아래는 각 방향에서 관찰한 중심과 **실제 빈 구간**이다. 단위는 m다.

|조작|A 0°|B 0°|A 90°|B 90°|
|---|---|---|---|---|
|6 m 생성|3 · 2.5~3.5|3 · 2.5~3.5|3 · 2.5~3.5|3 · 2.5~3.5|
|10 m 편집|3 · 2.5~3.5|5 · 4.5~5.5|3 · 2.5~3.5|5 · 4.5~5.5|
|10 m 재개방|3 · 2.5~3.5|5 · 4.5~5.5|3 · 2.5~3.5|5 · 4.5~5.5|
|8 m 재편집|3 · 2.5~3.5|4 · 3.5~4.5|3 · 2.5~3.5|4 · 3.5~4.5|

- 네 문서 모두 `Wall.Length`만 바꾸고 문서를 재계산했다. 90°에서는 길이 축이 월드 +Y이고 두께는 X −0.2~0 m였다. 높이 1.4 m에서 벽 조각 두 개, 세 선 모두 같은 1 m 구간 하나, 수직 0.9~1.9 m, 제거 체적 0.2 m³가 확인됐다. 옛 위치에 추가로 남은 개구부는 0개다. B를 10→8 m로 바꿀 때 기존 구간 4.5~5.5 m는 다시 벽이 됐다.
- **식 삭제 대조**. 두 방향 모두 10 m 사본에서 식을 제거하면 절삭체의 모서리 4.5 m가 남았다. 저장·재개방 후 벽을 12 m로 늘려도 실측은 4.5~5.5 m, 중심 5 m였다. 새 중앙은 6 m다. 같은 문서에서 다른 구속이 중앙을 계속 유지해 주는 현상은 없었다.
- [원본 내부 검사](../../experiments/foundation01/audit_native.py)로 본시험 16개와 별도 대조 6개 FCStd의 압축 무결성, 해시, `Document.xml` 및 저장된 `.Shape.brp` 항목을 확인했다. 별도 사본의 시작 파일 2개는 원본과 바이트가 같다. `checks/native.json`에 기록했다. 10 m의 B에는 `.Placement.Base.x` 식과 계산된 `Px=4500`, `Result.Base=Wall`·`Result.Tool=Cutter`, 결과 형상이 함께 남았다. 식 삭제 사본은 같은 Px를 갖지만 식이 비었다. 이 자료만으로 재개방 바로 그 순간의 식 재평가 순서까지 관찰할 수는 없다.
- A의 3 m는 **고정된 로컬 시작점 0**을 전제한다. A의 절삭체는 벽 길이를 참조하지 않는다. 벽만 별도로 평행 이동할 때의 자동 추종은 이 시험이 입증하지 않는다. 두 방향 모두 실제 창 본체를 넣지 않은 Part 차집합이다.

### 저장된 형상의 추가 검산

기존 `getGlobalPlacement()` 호출에서 FreeCAD 26.3의 폐기 예정 경고가 나왔다. 이 예에는 App::Link가 없지만 회전 적용을 따로 검산했다. [새 조회 함수로 하는 재측정](../../experiments/foundation01/world_section.py)에서 벽 FCStd 12개를 열고 `getGlobalPlacementOf`로 부모 배치까지 적용했다. 역회전 없이 월드 Z=1400 mm에서 잘라 두 벽 조각의 X 또는 Y 끝을 읽었다. 모두 앞선 결과와 0.1 mm 이내로 일치했다. 90° B의 8 m 파일에서 월드 Y=3500~4500 mm가 비어 있었다. 결과는 `world-20261214-203907-818272/sections.json`에 있다. 재검산 전후의 파일 해시도 일치했다. 같은 OCCT를 사용한 다른 측정 절차다.

## 5. 두 기둥과 표지판

기본 대조에서 첫 축은 0 m로 두고 둘째 축을 6→10→재개방 10→8 m로 바꿨다. 실제 표지판 중심은 A 3→3→3→3 m, B 3→5→5→4 m였다. 이때 A의 정지는 첫 축을 참조하지 않아도 나올 수 있다.

[추가 대조 규약](../../experiments/foundation01/supplement.md)에 따라 [별도 사본](../../experiments/foundation01/sign_control.py)을 만들었다. **표지판의 좌표와 식에는 쓰지 않았다.** 각 기둥의 모서리 X와 폭의 절반으로 축 p, q를 얻는다. 표지판 모서리 식은 A에서 p + 3000 − 300, B에서 (p + q)/2 − 300이다. 300은 표지판 자체 폭의 절반이고 계산 단위는 mm다. 아래 관찰은 각 실체의 X 최솟값·최댓값과 그 평균이다.

|기둥 축 실측 (m)|변경한 항목|A 양 끝 → 중심 (m)|B 양 끝 → 중심 (m)|저장 후 다시 읽은 중심 A / B (m)|
|---|---|---|---|---|
|0 · 8|최초 사본 열기|2.7~3.3 → 3|3.7~4.3 → 4|3 / 4|
|1 · 8|첫 기둥만 +1|3.7~4.3 → 4|4.2~4.8 → 4.5|4 / 4.5|
|1 · 9|둘째 기둥만 +1|3.7~4.3 → 4|4.7~5.3 → 5|4 / 5|

첫 변화에서 A는 1 m, B는 0.5 m 이동했다. 둘째 변화에서 A는 정지하고 B는 0.5 m 더 이동했다. 처음과 끝만 비교하면 두 방식 모두 1 m 이동한다. **중간 단계가 어느 기둥을 참조하는지 판별하는 데 결정적이다.** 두 기둥을 한 번의 동시 편집으로 움직이는 경우는 별도로 실행하지 않았다.

`sign-control-20261214-203412-977523/results.json`의 10행에서 표지판 600×40×200 mm, Y −20~20, Z 1800~2000 mm, 기둥 치수, 유효한 단일 솔리드, 체적, 회전, 참조 대상, 식과 시작 사본 해시를 확인했다. 첫 시도에서는 FreeCAD 초기화 뒤 스크립트 전역의 json 이름을 찾지 못해 측정 전 중단됐다. 모듈을 분리한 두 번째 시도에서는 위치 판정은 맞았으나 `OutList`에 기둥마다 이름이 두 번 나와 참조 목록 비교가 실패했다. 원시 참조 목록의 보존과 고유한 대상 집합을 나누어 다시 검사했다. 첫 두 폴더(203342, 203359)도 로컬에 남겼다. 예상 위치, 형상 조건과 허용오차는 바꾸지 않았다.

## 6. Hyper-V에서 실제로 생성하고 다시 읽은 IFC

**두 방향 모두 관통과 벽·개구부·창의 연결을 확인했다.** 별도 표지판 대조에서 오른쪽 기둥을 옮긴 뒤 기존 공간 도구가 이전 작업의 상대 배치를 다시 적용하지 않는 것도 관찰했다. 이 결과는 이번에 사용한 NeuroBuild 작성·재읽기 경로에 한정한다.

### 격리 확인과 실행 순서

첫 시도에서 관리자 실행 요청이 취소됐고 `vm-20261214-203736-582106/blocked.json`에 소켓 오류 10049가 남았다. 재승인 후 20시 42분 53초에 VM ID와 네트워크 어댑터 0개를 확인하고 저장 상태의 기존 VM을 재개했다. 시작 후에도 어댑터는 0개였다. `host-preflight-20261214-204253.json`이 해당 기록이다. 개발 SSH 자격 회수와 게스트 브로커 응답을 확인했다.

- [기존 격리 검사](../../scripts/sandbox/verify_phase1.py) 12개 항목이 실제 Hyper-V 소켓에서 기대한 결과로 통과했다. 비관리자 작업, 외부 파일 접근과 소켓 차단, 실행시간·메모리·작업공간 상한, CPU 25% 시험의 측정 비율 0.250, 오류 반환, 잘못된 IFC와 링크 거부, 자식 프로세스 정리, 읽기 전용 입력과 작업 공간 초기화를 포함한다. 제한 시험의 의도된 실패도 검사에 포함한다.
- 원기록은 `runtime/sandbox/phase1-smoke-20261214-114306-9a979ca0.json`이다. SHA-256은 `0635b5caf6ada9a7f46bbcddf21cd217bc4966ebf630a50d1bbb14c0793b8549`다. 연구 폴더의 증명만 사용했다. 실험 기본 상한은 30초, 1024 MiB, CPU 100%, 작업 공간 64 MiB였다.
- [실험 실행기](../../experiments/foundation01/run_vm.py)는 격리 검사 후에만 VM에 합성 자료를 제출했다. `vm-20261214-204306-112435/`에 계획, 시작·종료 검사, 작업별 결과, IFC와 `observations.json`을 남겼다. 별도 기록한 10개 작업 모두 독립 검증을 통과했다. 벽 두 파일에 대한 기존 `verify_import` 호출과 격리 회귀는 이 10개에서 제외했다. 운영 프로젝트에는 저장하지 않았다.

### 벽과 창을 다시 읽은 결과

기존 `generate`와 `add_windows`로 각 방향의 6 m 벽에 창을 넣었다. 벽의 시작점은 원점이다. 90° 장면은 월드 +Y를 따라 측정했다. [독립 게스트 검사](../../experiments/foundation01/guest_read.py)는 IfcOpenShell 0.8.4에서 같은 IFC4 바이트를 다시 열었다. 벽 메시를 높이 1.4 m에서 잘라 빈 구간을 구하고 그 중심에서 수직 단면을 확인했다. 창 메시는 별도로 쟀다.

|저장 파일|길이축·벽 길이|수평 빈 구간·중심|수직 빈 구간|창 실측 폭×높이·하단|남은 벽 / 제거 체적|관통|
|---|---|---|---|---|---|---|
|`wall0.ifc`|X · 6 m|2.5~3.5 m · 3 m|0.9~1.9 m|1×1 m · 0.9 m|3.4 / 0.2 m³|확인|
|`wall90.ifc`|Y · 6 m|2.5~3.5 m · 3 m|0.9~1.9 m|1×1 m · 0.9 m|3.4 / 0.2 m³|확인|

- 두 경우 모두 수평 단면에서 빈 영역은 두께 0.2 m 전체에 걸쳐 0.2 m²였다. 실제 창 중심과 구멍 중심이 일치했다. `OverallWidth`·`OverallHeight`도 각각 1 m였다. 벽·개구부·창의 GUID를 생성 시점과 대조했다. 각 파일에 `IfcRelVoidsElement`와 `IfcRelFillsElement`가 하나씩 있었고 연결 끝점이 정확했다.
- 기존 가져오기 검증은 두 파일에서 각각 표시 객체 2개를 반환했다. 개구부의 존재는 IFC 관계와 벽 단면으로 확인했다. 각 원본과 별도 재읽기 산출물의 SHA-256은 일치했다. 앞 12자리는 0° `551d59cbdf78`, 90° `12cfb7f0e7e0`이다.
- 이 두 파일에서 `IfcRelAssociatesConstraint`는 0건이고, 벽·개구부·창의 속성 세트 조회는 모두 비어 있었다. 처음부터 A·B 규칙을 심지 않았다. 현재의 중심과 연결만으로 두 의도를 구별할 수 없다. IFC 전체의 제약 표현 능력에 관한 결론은 내리지 않는다.

### 공간 도구가 다음 작업까지 관계를 유지하는가

FreeCAD의 첫 기둥 기준 A와 두 축의 중앙 B는 5절의 별도 실험이다. 여기서는 **오른쪽 기둥보다 3 m 왼쪽**이라는 다른 관계를 사용했다. 다음 작업에서 오른쪽 기둥만 +4 m 옮기면 관계가 유지될 때 표지판은 7 m, 첫 위치가 유지될 때 3 m라는 예상을 `plan.json`에 먼저 썼다.

|다른 VM 작업에서 재개방한 IFC|왼쪽 기둥 X|오른쪽 기둥 X|표지판 중심 X|오른쪽 축에서의 상대 위치|
|---|---:|---:|---:|---:|
|`offset.ifc`|0 m|6 m|3 m|−3 m|
|`only_move.ifc`|0 m|10 m|3 m|−7 m|

첫 작업의 도구 기록에는 표지판이 0.8 m에서 3 m로 이동했다. 두 번째는 첫 파일과 같은 해시의 바이트를 입력으로 받았고 첫 작업의 기준물 GUID에 +4 m 이동만 적용했다. 두 호출 모두 수락과 종료를 확인했다. 표의 중심은 각 IFC를 다시 읽어 실체 양 끝에서 얻었다. 두 단계 모두 재읽기 전후 파일 해시가 일치했다. **최초 배치 계산은 성공했고 후속 편집에서 관계는 유지되지 않았다.** 이 결과는 실행 도구의 작업 간 동작을 보여 준다. 모델의 설계 성능은 시험하지 않았다.

### 여전히 확인하지 못한 항목

FCStd 원본은 일반 Part 입체로 만들었다. 의미 있는 창 IFC를 별도 생성해 검증했으므로 FreeCAD에서 IFC로 내보낸 뒤 재가져와 식을 복구하는 경로는 미검증이다. NeuroBuild의 기존 직접 편집은 벽 길이 변경을 지원하지 않아 IFC에서 10 m·8 m 편집 후 창 추종은 확인하지 못했다. Revit의 잠금·EQ·호스팅 대조도 실행 환경이 없어 문서 근거까지만 확인했다.

## 7. 무엇이 저장되고 누가 다시 계산하는가

|구분|이번에 구별할 수 있었던 것|
|---|---|
|1. 프로그램이 저장한 원본 입력|벽·절삭체·두 기둥·표지판의 각 치수와 배치, 장면의 로컬 축, 관계식이 읽는 속성 경로, 차집합의 두 입력이다. 기둥 축은 각 기둥의 모서리와 폭으로 복원한다.|
|2. 입력에서 계산되는 값|길이축, 기준점, 중심, 폭의 양 끝, 배치 원점, 절삭체의 위치, 갱신된 입체다. 계산한 숫자와 형상도 파일에 함께 남을 수 있다.|
|3. 기하학 엔진|OCCT가 입체를 생성하고 두 모양의 차집합과 평면·선 교차를 계산한다. 시험 코드는 그 단면과 체적을 해석한다. 기본 차집합 호출에는 설계 의도가 들어 있지 않았다.|
|4. CAD 문서|FreeCAD가 속성 간 참조를 보관하고 식과 영향을 받는 객체를 재계산한다. 이번 코드가 길이 또는 기둥 배치를 변경한 후 `recompute()`를 호출했다. 모델이 새 좌표를 공급하는 단계는 없었다.|
|5. 설계자의 선택|무엇이 기준물인지, 어느 끝을 고정할지, 중심·면·모서리 중 어디까지 잴지, 부호·단위·고정 거리·등거리 중 무엇을 의도했는지 정해야 한다. 기준이 사라지거나 폭이 맞지 않을 때의 처리도 결정해야 한다.|
|6. FreeCAD 원본에 유지된 정보|저장된 식·숫자·객체 링크·입체를 직접 대조했다. 재개방 뒤 기준 입력 하나를 바꿔 관계의 작동까지 확인했다. 일반 Part 상자에 벽·창이라는 IFC 역할이 저절로 붙지는 않는다.|
|7. IFC에서 구별할 정보|현재 객체와 개구부의 연결, 위치를 산출할 편집 규칙, 그 규칙을 재실행할 수 있는 가져오기 기능은 각각 확인해야 한다. 이번 확인 범위는 6절과 같다.|
|8. 객체에 공통인 연산|참조 대상을 찾고, 치수와 배치로 기준점을 구하고, 고정 거리 또는 중점을 적용하고, 중심을 모서리로 변환하고, 의존 대상을 갱신하고, 결과에서 다시 잰다. 벽과 표지판에서 모두 관찰했다.|

### 공통 연산의 성립 조건과 경계

직선의 두 기준점을 P, Q라 하고 그 축의 정방향을 u라 두면 고정 거리는 P + d·u, 중점은 (P + Q)/2다. 같은 축에서 기준점 이동량이 Δp, Δq일 때 A의 중심 변화는 Δp, B는 (Δp + Δq)/2다. 이번 표지판의 두 단계에서 관찰한 변화량과 일치한다. 벽은 시작점을 고정했으므로 Δp=0인 특수한 경우다. 벽에서는 오른쪽 기준이 길이에서 계산되고, 표지판에서는 독립된 두 객체에서 나온다.

- **참조와 축**　대상의 식별과 역할이 유지되고 좌표계와 단위가 일치해야 한다. 길이가 0이거나 두 기둥의 순서가 뒤집히면 방향 정의가 필요하다. 기둥의 폭 절반으로 축을 얻는 방식은 현재의 대칭 단면과 정렬된 로컬 축에 한정된다.
- **중점과 폭**　중점과 양 끝 등거리는 같은 직선 위로 제한할 때 일치한다. 평면에서 등거리만 지정하면 수직이등분선 위 여러 점이 가능하다. 중심에서 폭의 절반을 빼는 방식도 원점이 폭 방향 모서리에 있는 물체에서만 그대로 맞는다. 기둥 축과 마주 보는 두 면의 중앙도 구분해야 한다.
- **변경 전파와 검산**　변경된 기준을 읽는 종속값을 먼저 다시 구하고 영향을 받는 실체를 갱신한다. 벽은 절삭 전 입체에서 다시 빼고 잔류 구멍·관통·높이를 검사한다. 표지판은 배치만 갱신하고 좌우 끝과 보존 치수를 검사한다. 두 대상에 공통인 부분은 상대 위치 계산과 갱신 순서다. 절삭, 창 채움, 지지 방식은 역할에 따라 달라진다.

**남기는 가설 하나**　첫 기둥의 폭만 바꾸되 축 위치를 고정하면, 축을 참조한 표지판의 중심은 그대로이고 기둥 안쪽 면을 참조한 표지판은 달라질 수 있다. 이 가설은 실행하지 않았다.

## 8. 재현과 검토 자료

프로젝트 루트의 PowerShell에서 다음 순서로 재현한다. 현재 실행의 파일명은 4~6절을 따른다. 새 실행은 별도 시각 폴더를 만든다. `$cad`는 run_cad가 출력한 경로, `$sign`은 sign_control의 새 결과 폴더로 지정한다.

~~~powershell
$py = '.\.venv\Scripts\python.exe'
$fc = '.\.tools\FreeCAD-26.3\FreeCAD_26.3-Windows-x86_64\bin\python.exe'
Get-FileHash .\.tools\FreeCAD-26.3\*.7z -Algorithm SHA256
& $py -B -m experiments.foundation01.relations
& $py -B -m experiments.foundation01.check_contract
& $py -B -m experiments.foundation01.run_cad $fc
# 위 실행에서 출력된 폴더를 $cad로 지정한 다음 진행한다.
& $fc -I -B experiments/foundation01/world_section.py $cad
& $fc -I -B experiments/foundation01/sign_control.py $cad
# 위 실행에서 출력된 폴더를 $sign으로 지정한다.
& $py -B -m experiments.foundation01.audit_native $cad $sign
& $py -B -m unittest tests.test_code_agent tests.test_agent_diagnostics tests.test_sandbox_runner
.\.tools\node-v22.21.1-win-x64\node.exe experiments/foundation01/print_check.mjs
~~~

연구 VM의 ID·어댑터 0개와 가동 상태를 확인한 환경에서만 `& $py -B -m experiments.foundation01.run_vm`을 실행한다. 실행기가 사전 검사, 실제 Phase 1 격리 회귀와 작업별 증명 검사를 수행한다.

수식 시험과 기존 입력 계약 검사, 선별 백엔드 14건, 별도 출력 디렉터리의 TypeScript·Vite 빌드가 통과했다. 브라우저에서 폭 390·1050 px에 각각 8개 상태를 확인했다. 외부 요청과 스크립트 오류는 없었다. `output/pdf/01_wall_window.pdf`를 한 장으로 렌더링해 확인했다. 추가로 [격리 회귀 어댑터](../../experiments/minimal18/backend_regression.py)로 전체 백엔드 **140건 통과, 건너뜀 0건**을 확인했다. 이 수에 선별 14건을 더하지 않는다. 별도 프로세스에서 이번 실험의 격리 증명과 합성 입력을 지정하고 임시 DB를 사용했다. IFC 처리용 VM 작업 68건이 통과했다. 결과는 `vm-20261214-204306-112435/tests-204352-314914/`의 `suite.log`와 `regression` 아래 `backend.json`에 있다.

형상 원본, 실행 로그와 로컬 검토 자료는 Git에서 제외한다. 이번 연구의 범위는 선형 관계와 직육면체다. 곡면, 공간 분할·연결, 창틀 여유, 구조 안전과 시공성은 미검증이다. 기존 작업실, 운영 DB·IFC·Revision을 변경하지 않았고 신규 Agent 개발·모델 비교·다음 연구를 진행하지 않았다.
