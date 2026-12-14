# 기초 연구 2 부록 · 점에서 편집 가능한 입체까지

이 부록은 FreeCAD 26.3과 Open CASCADE Technology(OCCT) 8.0.2 공개 소스, buildingSMART IFC 4.3.2.0의 문서 조사다. 소스 링크는 해당 버전 파일의 줄을 가리킨다. 표의 대체 조건은 기하학적 추론이다. 실제 생성 성공과 오차는 별도 실험으로 판정한다.

## 1. 기하, 위상, 재료 영역

|무엇을 정하는가|표현에 필요한 정보|공식 근거|
|---|---|---|
|점과 직선|점은 좌표계 안의 위치다. 직선은 기준점과 방향을 정하면 결정된다. 선분에는 유효 구간도 필요하다.|[Geom_Line 32~41행](https://github.com/Open-Cascade-SAS/OCCT/blob/V8_0_2/src/ModelingData/TKG3d/Geom/Geom_Line.hxx#L32-L41)|
|원과 원호|원은 중심·반경·평면으로 정해진다. 원호에는 시작, 끝, 어느 쪽을 통과하는지가 더 필요하다. 원 위 두 점만으로는 두 호 중 하나를 결정할 수 없다.|[Geom_Circle 37~55행](https://github.com/Open-Cascade-SAS/OCCT/blob/V8_0_2/src/ModelingData/TKG3d/Geom/Geom_Circle.hxx#L37-L55) · [IfcIndexedPolyCurve](https://ifc43-docs.standards.buildingsmart.org/IFC/RELEASE/IFC4x3/HTML/lexical/IfcIndexedPolyCurve.htm)|
|스플라인|B-스플라인의 차수, 제어점, 매듭값과 중복도가 형상과 연결부 연속성에 관여한다. 유리형에는 가중치도 있다. 매듭은 곡선의 매개변수 값이고 제어점은 공간 위치다.|[Geom_BSplineCurve 39~79행](https://github.com/Open-Cascade-SAS/OCCT/blob/V8_0_2/src/ModelingData/TKG3d/Geom/Geom_BSplineCurve.hxx#L39-L79) · [IfcBSplineCurveWithKnots](https://ifc43-docs.standards.buildingsmart.org/IFC/RELEASE/IFC4x3/HTML/lexical/IfcBSplineCurveWithKnots.htm)|
|평면과 곡면|평면은 원점과 두 독립 방향으로 펼친다. 일반 곡면은 두 매개변수를 3차원 위치에 대응시킨다. 실제 면이 차지하는 부분은 경계에서 정한다.|[Geom_Plane 34~57행](https://github.com/Open-Cascade-SAS/OCCT/blob/V8_0_2/src/ModelingData/TKG3d/Geom/Geom_Plane.hxx#L34-L57) · [TopAbs 33~44행](https://github.com/Open-Cascade-SAS/OCCT/blob/V8_0_2/src/ModelingData/TKG3d/TopAbs/TopAbs_ShapeEnum.hxx#L33-L44)|

**연결 정보가 필요한 이유** 같은 좌표에 놓인 두 끝점도 서로 다른 위상 정점일 수 있다. OCCT에서 정점(Vertex)이 변(Edge)의 끝을 정하고, 이어진 변이 와이어(Wire)를 이룬다. 닫힌 외곽선과 내부 경계가 곡면에서 면(Face)을 한정한다. 면이 변을 공유하면 셸(Shell)을 이룰 수 있다. 솔리드(Solid)는 셸이 구획하는 공간 영역이다. 여러 형상을 넣은 컴파운드(Compound)만으로는 연결된 재료 영역 하나임을 보장하지 않는다. [위상 분류 27~45행](https://github.com/Open-Cascade-SAS/OCCT/blob/V8_0_2/src/ModelingData/TKG3d/TopAbs/TopAbs_ShapeEnum.hxx#L27-L45) · [형상·배치·방향의 분리 320~327행](https://github.com/Open-Cascade-SAS/OCCT/blob/V8_0_2/src/ModelingData/TKBRep/TopoDS/TopoDS_Shape.hxx#L320-L327)

예컨대 상반구 곡면 한 장에는 두께가 없다. 채운 반구는 바닥 원판으로 경계를 닫을 수 있다. 아래가 열린 두꺼운 돔은 바깥면과 안쪽 면을 밑단의 고리로 이어 재료 자체의 경계를 닫는다. 건물 내부로 열린 공간과 재료 셸의 틈은 구분해야 한다.

## 2. 같은 모양을 어떤 정보로 남기는가

|표현|저장하는 정보와 편집 시 고려할 점|
|---|---|
|삼각 메시(Mesh)|정점 위치와 세 인덱스의 순서로 면을 정한다. 공유 변의 방향, 폐합, 자기교차는 따로 검사한다. IFC의 Closed 속성은 생략할 수 있어 값이 없으면 닫힘을 단정할 수 없다. [IfcTriangulatedFaceSet](https://ifc43-docs.standards.buildingsmart.org/IFC/RELEASE/IFC4x3/HTML/lexical/IfcTriangulatedFaceSet.htm)|
|경계 표현(B-Rep)|표면과 그 경계의 연결 및 방향으로 안과 밖을 구별한다. 곡면을 그대로 쓰거나 평면 조각으로 구성할 수 있다. IFC의 매니폴드 솔리드에는 외부 셸과 내부 빈 공간의 배치, 면 교차 등에 제약이 있다. [IfcManifoldSolidBrep](https://ifc43-docs.standards.buildingsmart.org/IFC/RELEASE/IFC4x3/HTML/lexical/IfcManifoldSolidBrep.htm)|
|구성적 입체 기하(CSG)|입체를 잎으로, 불리언 연산과 피연산자 순서를 내부 노드로 기록한다. 평가하여 얻은 경계만 저장하면 어떤 절삭체를 썼는지 유일하게 복원하기 어렵다. [IfcCsgSolid](https://ifc43-docs.standards.buildingsmart.org/IFC/RELEASE/IFC4x3/HTML/lexical/IfcCsgSolid.htm)|
|파라메트릭 모델링|입력 치수, 참조, 식과 의존 관계로 변경을 전파한다. FreeCAD는 식을 저장·복원하고 재계산 시 입력식 평가, 객체 갱신, 출력식 평가를 구분한다. [Save·Restore 431~485행](https://github.com/FreeCAD/FreeCAD/blob/26.3/src/App/PropertyExpressionEngine.cpp#L431-L485) · [_recomputeFeature 3264~3279행](https://github.com/FreeCAD/FreeCAD/blob/26.3/src/App/Document.cpp#L3264-L3279)|

이 네 범주는 겹친다. 예를 들어 치수에 연결된 차집합을 계산해 B-Rep으로 저장하고 화면에는 삼각형을 표시할 수 있다. IFC도 단면·돌출 방향·깊이를 기록하는 [IfcExtrudedAreaSolid](https://ifc43-docs.standards.buildingsmart.org/IFC/RELEASE/IFC4x3/HTML/lexical/IfcExtrudedAreaSolid.htm)와 삼각면 표현을 모두 정의한다. 파일 확장자나 화면만으로 생성 명령과 재편집 규칙을 판별하기 어렵다.

## 3. 생성 명령이 커널에 전달되는 경로

아래는 **소스에서 확인한** FreeCAD Part의 대표 Python 호출 경로다. 다른 작업대나 모든 편집 명령이 이 경로를 거친다고 가정하지 않는다.

|연산|FreeCAD 26.3에서 전달하는 내용|OCCT 8.0.2에서 확인한 동작|
|---|---|---|
|돌출 Extrude|[extrude 665~681행](https://github.com/FreeCAD/FreeCAD/blob/26.3/src/Mod/Part/App/TopoShapePyImp.cpp#L665-L681)가 벡터를 받아 [makeElementPrism 4644~4654행](https://github.com/FreeCAD/FreeCAD/blob/26.3/src/Mod/Part/App/TopoShapeExpansion.cpp#L4644-L4654)에 전달한다.|[MakePrism 36~69행](https://github.com/Open-Cascade-SAS/OCCT/blob/V8_0_2/src/ModelingAlgorithms/TKPrim/BRepPrimAPI/BRepPrimAPI_MakePrism.cxx#L36-L69)이 입력 형상과 벡터로 프리즘을 만들고 결과 형상을 받는다.|
|회전 생성 Revolve|[revolve 684~707행](https://github.com/FreeCAD/FreeCAD/blob/26.3/src/Mod/Part/App/TopoShapePyImp.cpp#L684-L707)가 회전축과 각도를 [makeElementRevolve 4854~4879행](https://github.com/FreeCAD/FreeCAD/blob/26.3/src/Mod/Part/App/TopoShapeExpansion.cpp#L4854-L4879)에 전달한다.|[MakeRevol 46~105행](https://github.com/Open-Cascade-SAS/OCCT/blob/V8_0_2/src/ModelingAlgorithms/TKPrim/BRepPrimAPI/BRepPrimAPI_MakeRevol.cxx#L46-L105)은 지정 각도와 한 바퀴 회전을 지원한다.|
|경로 쓸기 Sweep|[makePipeShell 286~320행](https://github.com/FreeCAD/FreeCAD/blob/26.3/src/Mod/Part/App/TopoShapeWirePyImp.cpp#L286-L320)에서 [경로·단면 설정 2066~2113행](https://github.com/FreeCAD/FreeCAD/blob/26.3/src/Mod/Part/App/TopoShape.cpp#L2066-L2113)으로 이어진다. 경로 와이어, 프레네 프레임 사용 여부와 모서리 전환 방식을 지정한다.|[MakePipeShell 207~238행](https://github.com/Open-Cascade-SAS/OCCT/blob/V8_0_2/src/ModelingAlgorithms/TKOffset/BRepOffsetAPI/BRepOffsetAPI_MakePipeShell.cxx#L207-L238)에서 셸을 만드는 Build와 입체로 닫는 MakeSolid는 별도 단계다.|
|단면 연결 Loft|[makeLoft 2195~2240행](https://github.com/FreeCAD/FreeCAD/blob/26.3/src/Mod/Part/App/AppPartPy.cpp#L2195-L2240)가 [makeElementLoft 4567~4637행](https://github.com/FreeCAD/FreeCAD/blob/26.3/src/Mod/Part/App/TopoShapeExpansion.cpp#L4567-L4637)로 이어진다. 단면을 순서대로 넣고 CheckCompatibility를 켜서 변 수·방향·시작점의 대응을 조정한다.|[단면 호환 처리 412~436행](https://github.com/Open-Cascade-SAS/OCCT/blob/V8_0_2/src/ModelingAlgorithms/TKOffset/BRepOffsetAPI/BRepOffsetAPI_ThruSections.cxx#L412-L436) 후 [생성 방식 선택 538~554행](https://github.com/Open-Cascade-SAS/OCCT/blob/V8_0_2/src/ModelingAlgorithms/TKOffset/BRepOffsetAPI/BRepOffsetAPI_ThruSections.cxx#L538-L554)에서 단면이 두 개이거나 ruled가 켜졌으면 직선 연결을 택한다. 그 외에는 매끄러운 연결을 시도한다.|

**기하학적 해석**　점·선·면 중 무엇을 움직였는가에 따라 결과 차원이 달라진다. 닫힌 윤곽선의 옆면만 생긴 경우 끝을 막거나 면 영역을 입력해야 입체를 얻는다. 로프트에서 같은 두 끝 단면을 주어도 어느 꼭짓점을 잇느냐에 따라 중간 모양이 달라진다. 설계자가 지정한 대응과 커널이 선택한 대응이 같은지는 중간 단면으로 검사해야 한다.

## 4. 조합·변환과 대체 조건

FreeCAD의 [fuse·common 748~795행](https://github.com/FreeCAD/FreeCAD/blob/26.3/src/Mod/Part/App/TopoShapePyImp.cpp#L748-L795)과 [cut 853~857행](https://github.com/FreeCAD/FreeCAD/blob/26.3/src/Mod/Part/App/TopoShapePyImp.cpp#L853-L857)은 [불리언 종류 선택과 실행 6263~6324행](https://github.com/FreeCAD/FreeCAD/blob/26.3/src/Mod/Part/App/TopoShapeExpansion.cpp#L6263-L6324)을 통해 대상과 도구를 전달한다. OCCT는 [BOP 입력 검사 106~201행](https://github.com/Open-Cascade-SAS/OCCT/blob/V8_0_2/src/ModelingAlgorithms/TKBO/BOPAlgo/BOPAlgo_BOP.cxx#L106-L201)에서 허용 연산과 피연산자의 차원을 검사한다. 입체끼리의 합집합은 어느 한쪽에 속하는 재료, 교집합은 양쪽에 공통인 재료, 차집합은 첫째에서 둘째를 제외한 재료를 뜻한다. 접촉만 하는 면이나 선에는 공통 체적이 없다.

[이동·회전·균일 축척 1128~1222행](https://github.com/FreeCAD/FreeCAD/blob/26.3/src/Mod/Part/App/TopoShapePyImp.cpp#L1128-L1222)은 벡터·축과 각도·기준점과 배율을 각각 사용한다. [평면 대칭 4051~4068행](https://github.com/FreeCAD/FreeCAD/blob/26.3/src/Mod/Part/App/TopoShapeExpansion.cpp#L4051-L4068)은 반사 기준을 지정한다. Draft의 [직교·극 배열 468~524행](https://github.com/FreeCAD/FreeCAD/blob/26.3/src/Mod/Draft/draftobjects/array.py#L468-L524)은 배치 목록을 계산한다. IFC에서도 [IfcMappedItem](https://ifc43-docs.standards.buildingsmart.org/IFC/RELEASE/IFC4x3/HTML/lexical/IfcMappedItem.htm)으로 원본 표현과 인스턴스별 변환을 연결할 수 있다.

다음은 **대체 가능성에 관한 추론**이다. 비용이나 성공률은 여기서 판정하지 않는다.

|원래 기능|대체가 성립하는 조건과 한계|
|---|---|
|원·원호|반경 R, 한 선분의 중심각 θ이면 현 중앙에서 원까지의 차는 R(1−cos(θ/2))다. 허용오차에서 분할 수를 정할 수 있다. 유한 개의 직선으로 연속적인 원의 곡률을 정확히 유지할 수는 없다.|
|돌출·쓸기|직선 경로에서 단면 방향과 크기를 고정하면 돌출로 나타낼 수 있다. 단면의 법선을 경로의 접선과 일치시키는 쓸기는 비스듬한 돌출과 다를 수 있다.|
|회전 생성·쓸기|단면 전체가 한 축 주위로 고정 회전하는 원호 경로는 회전 생성으로 나타낼 수 있다. 경로를 따라 별도 비틀림이나 단면 변화가 있으면 이 조건이 깨진다. 완성물의 자세만 바꾸는 Rotation 한 번으로는 중간 각도가 지나간 영역이 생기지 않는다.|
|로프트|평행한 직선 이동으로 겹치는 동일 단면이면 돌출로 대체할 수 있다. 크기·모양·대응이 달라지면 단면 사이를 잇는 추가 규칙이 필요하다. 층별 돌출은 경계에 계단이 남을 수 있다.|
|차집합·합집합|깊이 전체에서 단면이 같으면 평면에서 외곽과 구멍을 정한 뒤 한 번에 돌출할 수 있다. 바닥과 만나는 출입구는 바깥 윤곽을 따라 홈을 낸다. 막힌 홈은 같은 관통 고리로 표현할 수 없다.|
|교집합|집합으로는 A∩B = A∖(A∖B)다. 경계가 겹치거나 얇은 부분이 있는 실제 커널에서는 두 번의 절삭과 직접 교집합의 수치 결과를 대조해야 한다.|
|이동·회전·축척·대칭·배열|좌표에 직접 변환을 적용할 수 있다. 반복 간격이나 참조 원본을 남기려면 변환 규칙도 보존해야 한다. 균일한 양의 축척은 길이 비를 유지한다. 반사는 좌표계의 방향을 뒤집어 메시의 바깥쪽을 유지하려면 면의 정점 순서도 뒤집어야 한다. 배열된 분리 입체들이 연속체를 구성하는지는 별도로 확인한다.|
