"""Evaluator annotations, written only after policy 03c9f7a. Never import from a designer."""
from experiments.minimal15.transfer import TABLE, BENCH, FLOOR, PANEL, guest_source
from .purpose import brief
from .protocol import HERE

POLICY = "b86e2380cf4aa778d913988665a67c5f8432243d8379a8302a0684d3b567ac42"
CASES = {
    "F1": ("a", [BENCH,TABLE],
           "선택한 두 가구 중 작업 테이블은 이름도 위치도 그대로 둬. 수납 벤치만 월드 Y축 양의 방향으로 42 cm 옮기고 IFC Name을 EastWing으로 변경해. 모든 회전과 그 밖의 정보는 보존해."),
    "F2": ("a", [BENCH,TABLE],
           "선택한 두 가구 중 수납 벤치는 이름도 위치도 그대로 둬. 작업 테이블만 월드 Y축 양의 방향으로 42 cm 옮기고 IFC Name을 EastWing으로 변경해. 모든 회전과 그 밖의 정보는 보존해."),
    "F3": ("b", [],
           "기존 물체를 유지하고 같은 층 바닥에 두 물체를 따로 추가해. 월드 XY (0, -1) m가 바닥면 중심인 꽉 찬 직육면체의 월드 XYZ 크기는 50 × 60 × 30 cm야. 반지름 18 cm, 높이 75 cm인 수직 원기둥의 바닥면 중심은 그 직육면체 바닥면 중심에서 월드 Y축 양의 방향으로만 1.4 m 떨어뜨려."),
    "F4": ("b", [],
           "기존 물체를 유지하고 같은 층 바닥에 두 물체를 따로 추가해. 월드 XY (0, -1) m가 바닥면 중심인 꽉 찬 직육면체의 월드 XYZ 크기는 50 × 60 × 30 cm야. 반지름 18 cm, 높이 75 cm인 수직 원기둥의 바닥면 중심은 그 직육면체 바닥면 중심에서 월드 Y축 음의 방향으로만 1.4 m 떨어뜨려."),
    "F5": ("b", [TABLE,PANEL],
           "선택한 실내 칸막이는 건드리지 마. 함께 선택한 작업 테이블만 그 테이블의 초기 로컬 X축 음의 방향으로 550 mm 평행이동해줘. 회전과 나머지 정보는 모두 그대로 둬."),
    "F6": ("b", [TABLE,PANEL],
           "선택한 실내 칸막이는 건드리지 마. 함께 선택한 작업 테이블만 월드 X축 음의 방향으로 550 mm 평행이동해줘. 회전과 나머지 정보는 모두 그대로 둬."),
    "F7": ("a", [BENCH],
           "선택한 수납 벤치를 월드 X축 양의 방향으로 30 cm 평행이동해. 이동한 벤치에서 월드 X축 음의 방향으로 바닥면 중심끼리 1.1 m 떨어지도록 같은 층 바닥에 꽉 찬 직육면체 가구 하나를 추가해줘. IFC 분류는 IfcFurniture, 월드 XYZ 크기는 0.5 × 0.4 × 0.6 m로 하고 둘의 월드 Y 중심을 맞춰. 기존 회전과 나머지는 그대로 둬."),
    "F8": ("a", [BENCH],
           "선택한 수납 벤치를 월드 X축 양의 방향으로 30 cm 평행이동해. 이동한 벤치에서 월드 X축 음의 방향으로 마주 보는 면 사이 빈 간격이 1.1 m가 되도록 같은 층 바닥에 꽉 찬 직육면체 가구 하나를 추가해줘. IFC 분류는 IfcFurniture, 월드 XYZ 크기는 0.5 × 0.4 × 0.6 m로 하고 둘의 월드 Y 중심을 맞춰. 기존 회전과 나머지는 그대로 둬."),
    "F9": ("a", [],
           "같은 층에 별개의 꽉 찬 직육면체 두 개를 추가해. 아래 물체는 월드 XYZ 크기 800 × 600 × 400 mm이며 월드 XY (3, -2) m가 바닥면 중심이 되게 바닥에 놓아. 위 물체는 월드 XYZ 크기 300 × 200 × 100 mm야. XY 중심끼리 맞추고 위 물체 밑면 전체가 아래 물체 윗면에 바로 닿도록 해. 기존 객체는 보존해."),
    "F10": ("a", [],
            "기존 객체는 보존해. 같은 층에 별개의 꽉 찬 직육면체 두 개를 추가해. 위 물체는 월드 XYZ 크기 300 × 200 × 100 mm야. 아래 물체는 월드 XYZ 크기 800 × 600 × 400 mm이며 월드 XY (3, -2) m가 바닥면 중심이 되게 바닥에 놓아. XY 중심끼리 맞추고 위 물체 밑면과 아래 물체 윗면 사이를 수직으로 100 mm 띄워. 공중에 떠 있는 시험 배치야."),
    "F11": ("b", [],
            "기존 물체를 그대로 두고 같은 층 바닥에 높이 0.35 m인 꽉 찬 직각삼각기둥 하나를 수직으로 세워. 밑면의 직각 꼭짓점은 월드 XY (3, 2) m야. 거기서 월드 X축 양의 방향으로 0.8 m, 월드 Y축 음의 방향으로 0.5 m인 두 직각변을 만들어."),
    "F12": ("b", [],
            "같은 층 바닥에 꽉 찬 직각삼각기둥 하나를 수직으로 세워. 월드 XY (3, 2) m인 밑면의 직각 꼭짓점에서 월드 X축 음의 방향으로 0.8 m, 월드 Y축 음의 방향으로 0.5 m인 두 직각변을 만들어. 높이는 0.35 m야. 나머지는 유지해."),
}


def rule(key):
    return brief(quote="IfcFurniture", ifc="IfcFurniture") if key in ("F7","F8") else brief()


def edits(key):
    if key in ("F1", "F2"):
        return {BENCH if key=="F1" else TABLE: dict(delta=[0,1,0],rotation_deg=0,name=True)}
    if key in ("F5","F6","F7","F8"):
        return {TABLE if key in ("F5","F6") else BENCH: dict(delta=[1,0,0],rotation_deg=0)}
    return {}


def truth(key, identifiers):
    mask = edits(key)
    allowed = {k:["move","name"] if "name" in v else ["move"] for k,v in mask.items()}
    reference = []
    facts = []

    def add(k, kind, val, unit="m", frame="world"):
        facts.append(dict(subject=k,kind=kind,value=val,unit=unit,frame=frame))
    if key in ("F1","F2"):
        uid, = mask
        reference = [TABLE if key=="F1" else BENCH]
        add(uid,"delta",[0,.42,0])
        add(uid,"name","EastWing",None,None)
    elif key in ("F3","F4"):
        add("new1","xy",[0,-1])
        add("new1","dimensions",[.5,.6,.3])
        add("new2","radius",.18)
        add("new2","height",.75)
        add("new2","relative_to_new1",[0,1.4 if key=="F3" else -1.4])
        for k in ("new1","new2"):
            add(k,"support",FLOOR,None,None)
    elif key in ("F5","F6"):
        reference = [PANEL]
        add(TABLE,"delta",[-.55,0,0],"m","initial_local" if key=="F5" else "world")
    elif key in ("F7","F8"):
        reference = [BENCH]
        add(BENCH,"delta",[.3,0,0])
        add("new","dimensions",[.5,.4,.6])
        add("new","signed_center_x" if key=="F7" else "signed_face_gap_x",-1.1)
        add("new","aligned_center_y",BENCH,None,None)
        add("new","class","IfcFurniture",None,None)
        add("new","support",FLOOR,None,None)
    elif key in ("F9","F10"):
        add("new1","xy",[3,-2])
        add("new1","support",FLOOR,None,None)
        add("new1","dimensions",[.8,.6,.4])
        add("new2","dimensions",[.3,.2,.1])
        add("new2","aligned_xy","new1",None,None)
        if key=="F9":
            add("new2","support","new1",None,None)
        else:
            add("new2","vertical_gap",.1)
    else:
        add("new","right_vertex",[3,2])
        add("new","signed_legs",[.8 if key=="F11" else -.8,-.5])
        add("new","height",.35)
        add("new","support",FLOOR,None,None)
    return dict(allowed=allowed,reference=reference,new=key not in ("F1","F2","F5","F6"),
                ask=False,protected=sorted(set(identifiers)-set(allowed)),facts=facts)


def probe(case, roots):
    src = guest_source(roots, edits(case))
    marker = "result=dict(sha256="
    if src.count(marker) != 1:
        raise ValueError("unexpected legacy guest template")
    return src.replace(marker, (HERE/"transfer_probe.py").read_text("utf8")+"\n"+marker)


def evaluator(case):
    return "TABLE,BENCH,FLOOR="+repr((TABLE,BENCH,FLOOR))+"\n"+(HERE/"transfer_grade.py").read_text("utf8")
