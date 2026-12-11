"""Reserve evaluation, operator only. No trial import, inference or host-side IFC parsing.

The batch harness must pass only request, conditions, selection and inspected model
facts to the agents. Never expose this file, the manifest or control/checker source.
"""
import argparse
import json
from pathlib import Path
import sys
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from backend import autonomous_agent, sandbox_runner as sandbox, semantic_checks as semantic
from backend.semantic_checks import sha
from scripts.agent import blind_v2, holdout
from scripts.agent.blind_v2 import now, read, write
from scripts.agent.holdout import add, body, transform


TARGET = holdout.DIRECTORY / "blind-v3"
KEYS = tuple(f"H{i:02}" for i in range(1, 21))
MM = {1, 3, 4, 6, 8, 10, 12, 15, 17, 20}
GALLERY = {3, 4, 9, 11, 15, 16, 20}
TURN = {2, 3, 5, 7, 10, 12, 14, 17, 18, 20}
CONDITIONS = (
    "좌표는 세계 좌표이며 길이 단위는 별도 표기가 없으면 m다. 크기·위치는 XYZ 순서고 "
    "위치는 세계 좌표 외접 상자의 최솟값이다. 새 물체를 지정 층에 직접 포함해. "
    "기존 공간·그룹 관계와 요청하지 않은 모든 객체, 속성, 형상을 보존해."
)


def tasks():
    return [
        ("Hall에 흡음 천장재(IfcCovering)를 하나 달아줘. 밑면 XY 꼭짓점 (-4,-3), (-1,-3), "
         "(-1.5,-1), (-3.5,-1)을 이은 사다리꼴이고 밑면은 Z=2.9, 두께는 위로 10cm야.",
         add(body("IfcCovering", [3, 2, 0.1], [-4, -3, 2.9], shape="polygon",
                  outline=[[-4, -3], [-1, -3], [-1.5, -1], [-3.5, -1]]), storey="Hall"), []),
        ("선택한 난간을 자기 배치 원점에 세운 수직축을 중심으로 위에서 볼 때 반시계로 90도 돌려줘. "
         "이어서 세계 X로 -75cm, Y로 +30cm 옮기고 이름은 Gate-West로 지정해.",
         transform(-0.75, 0.3, rotation_deg=90, rename="Gate-West", ifc_class="IfcRailing"), ["A"]),
        ("Gallery에 차양판(IfcShadingDevice)을 수평으로 두 장 추가해줘. 모두 직육면체이고 "
         "크기는 (2.4,0.55,0.06)이야. Lower는 (-4,1,5.1), Upper는 (-4,1,5.7)에 배치하고 "
         "각각 위 이름을 사용해.",
         add(body("IfcShadingDevice", [2.4, 0.55, 0.06], [-4, 1, 5.1], name="Lower"),
             body("IfcShadingDevice", [2.4, 0.55, 0.06], [-4, 1, 5.7], name="Upper"), storey="Gallery"), []),
        ("선택한 조명기구와 급기구 두 개를 모두 세계 Y로 -0.7m, Z로 +200mm 평행 이동해줘. "
         "현재 방향과 두 장치 간 상대 위치는 유지해.",
         transform(0, -0.7, 0.2, count=2), ["A", "B"]),
        ("Hall에 전시 좌대(IfcBuildingElementProxy)를 하나 추가하고 이름은 Podium으로 해. "
         "평면 좌표 (-3,-2), (-2,-2), (-1.5,-1.5), (-1.5,-0.5), (-2,0), (-3,0), "
         "(-3.5,-0.5), (-3.5,-1.5)를 잇는 팔각형을 Z=0에서 위로 45cm 압출해줘.",
         add(body("IfcBuildingElementProxy", [2, 2, 0.45], [-3.5, -2, 0], name="Podium", shape="polygon",
                  outline=[[-3,-2], [-2,-2], [-1.5,-1.5], [-1.5,-0.5], [-2,0], [-3,0], [-3.5,-0.5], [-3.5,-1.5]]),
             storey="Hall"), []),
        ("Hall에 직육면체 받침 가구(IfcFurniture)를 위치 (-3,1,0), 크기 (1.6,1.2,0.6)로 놓고 "
         "그 위에 지름 80cm, 높이 1.4m인 수직 원기둥 저장조(IfcTank)를 하나 올려줘. 원형 밑면 중심은 "
         "받침 윗면 정중앙이야. 새 IfcGroup Display-Set에 이 둘만 묶어.",
         add(body("IfcFurniture", [1.6, 1.2, 0.6], [-3, 1, 0]),
             body("IfcTank", [0.8, 0.8, 1.4], [-2.6, 1.2, 0.6], shape="circle"),
             group="Display-Set", storey="Hall"), []),
        ("선택한 위생 기구를 세계 X축으로 0.4m, Y축으로 -15cm, Z축으로 5cm 옮겨줘. "
         "기존 이름과 설치 각도를 유지해.",
         transform(0.4, -0.15, 0.05, ifc_class="IfcSanitaryTerminal"), ["A"]),
        ("Hall에 ㄱ자 실내 칸막이(IfcWall)를 단일 물체로 만들어줘. XY 꼭짓점 (-4,0), (-1,0), "
         "(-1,0.15), (-3.85,0.15), (-3.85,2), (-4,2)를 이어 Z=0부터 높이 2.2로 수직 압출하고 "
         "Pset_WallCommon.IsExternal을 거짓으로 설정해.",
         add(body("IfcWall", [3, 2, 2.2], [-4, 0, 0], shape="polygon", external=False,
                  outline=[[-4,0], [-1,0], [-1,0.15], [-3.85,0.15], [-3.85,2], [-4,2]]), storey="Hall"), []),
        ("Gallery에 직육면체 부재(IfcMember) 네 개로 격자를 만들어줘. 아래 두 개는 각각 크기 (3,0.1,0.1), "
         "위치 (-4,-3,6)과 (-4,-1,6)이야. 위 두 개는 크기 (0.1,3,0.1), 위치 (-3.5,-3.5,6.1)과 "
         "(-1.5,-3.5,6.1)이야. 네 개만 새 IfcGroup Grid에 묶어.",
         add(*(body("IfcMember", [3,0.1,0.1], [-4,y,6]) for y in (-3,-1)),
             *(body("IfcMember", [0.1,3,0.1], [x,-3.5,6.1]) for x in (-3.5,-1.5)),
             storey="Gallery", group="Grid"), []),
        ("선택한 판재와 보를 각각 자기 배치 원점을 지나는 세계 수직축 주위로 180도 회전하고 "
         "두 개 모두 세계 Y 방향으로 -25cm 이동해줘.",
         transform(dy=-0.25, rotation_deg=180, count=2), ["A", "B"]),
        ("Gallery에 이름이 DB-A인 분전반(IfcElectricDistributionBoard) 한 개를 직육면체로 추가해. "
         "폭 X=80cm, 깊이 Y=25cm, 높이 Z=1.8m이고 위치는 (-1,3,3.8)이야.",
         add(body("IfcElectricDistributionBoard", [0.8, 0.25, 1.8], [-1, 3, 3.8], name="DB-A"),
             storey="Gallery"), []),
        ("선택한 원통 저장조를 세계 X 양의 방향으로 900mm, Y 음의 방향으로 0.5m 옮기고 "
         "그 저장조의 이름을 Reserve로 바꿔줘. 회전하지 마.",
         transform(0.9, -0.5, rename="Reserve", ifc_class="IfcTank"), ["A"]),
        ("Hall에 수직 덕트 구간(IfcDuctSegment) 하나의 외곽을 속이 찬 단순 원기둥으로 그려줘. "
         "원형 밑면 중심은 (-2,-1,0.5), 반지름 30cm, 높이 1.8m야.",
         add(body("IfcDuctSegment", [0.6, 0.6, 1.8], [-2.3, -1.3, 0.5], shape="circle"), storey="Hall"), []),
        ("Hall에 직육면체 외벽(IfcWall) 하나를 위치 (-4,3,0), 크기 (3,0.2,2.7)로 만들고 "
         "Pset_WallCommon.IsExternal을 참으로 설정해줘. 그리고 높이 2.7m, 지름 50cm의 원기둥 "
         "기둥(IfcColumn) 두 개를 각각 밑면 중심 (-3.5,2,0), (-1.5,2,0)에 추가해.",
         add(body("IfcWall", [3, 0.2, 2.7], [-4, 3, 0], external=True),
             *(body("IfcColumn", [0.5, 0.5, 2.7], [x, 1.75, 0], shape="circle") for x in (-3.75, -1.75)),
             storey="Hall"), []),
        ("선택한 공조기 두 대를 각각 현재 배치 원점을 지나는 수직축 중심으로 위에서 볼 때 "
         "시계 방향으로 90도 돌려줘. 두 배치 원점의 좌표는 보존해.",
         transform(rotation_deg=-90, count=2, ifc_class="IfcUnitaryEquipment"), ["A", "B"]),
        ("Gallery에 지름 2m인 원판(IfcPlate) 하나를 놓아줘. 수직 원기둥 형태로 밑면 중심은 "
         "(-2,0,3.8), 위로 두께는 6cm, 이름은 Disc야.",
         add(body("IfcPlate", [2,2,0.06], [-3,-1,3.8], shape="circle", name="Disc"), storey="Gallery"), []),
        ("Hall에 똑같은 크기 (0.5,0.5,0.45)의 직육면체 의자(IfcFurniture) 네 개를 2행 2열로 "
         "놓아줘. 첫 위치는 (-4,-3,0), X방향 좌석 간 빈 간격은 50cm, Y방향 두 행 사이 빈 간격은 1.5m야. "
         "X와 Y 양의 방향으로 늘리고 새 IfcGroup Lounge에 넷만 담아.",
         add(*(body("IfcFurniture", [0.5,0.5,0.45], [x,y,0]) for x in (-4,-3) for y in (-3,-1)),
             storey="Hall", group="Lounge"), []),
        ("선택된 삼각형 마감재의 배치 원점 위치를 고정하고 그 점을 지나는 세계 Z축을 중심으로 "
         "180도 회전해줘. 이름을 Arrow로 바꾸고 나머지 속성은 유지해.",
         transform(rotation_deg=180, rename="Arrow", ifc_class="IfcCovering"), ["A"]),
        ("Hall에 둔각으로 꺾인 일체형 난간(IfcRailing) 한 개를 추가해줘. 평면 꼭짓점 (-4,1), "
         "(-2,1), (-1,2), (-1.1,2.1), (-2.06,1.14), (-4,1.14)를 연결해서 "
         "Z=0에서 높이 1.1m로 수직 압출해.",
         add(body("IfcRailing", [3,1.1,1.1], [-4,1,0], shape="polygon",
                  outline=[[-4,1],[-2,1],[-1,2],[-1.1,2.1],[-2.06,1.14],[-4,1.14]]), storey="Hall"), []),
        ("Gallery에 직육면체 세 개로 문틀 모양의 프레임을 만들어줘. 기둥(IfcColumn) 두 개는 "
         "크기 (0.25,0.25,2.2), 위치 (-4,1,3.8)과 (-1.25,1,3.8)이야. 위에 크기 (3,0.25,0.2)의 "
         "보(IfcBeam) 하나를 (-4,1,6)에 배치해. 세 개만 새 IfcGroup Portal에 묶어.",
         add(*(body("IfcColumn", [0.25,0.25,2.2], [x,1,3.8]) for x in (-4,-1.25)),
             body("IfcBeam", [3,0.25,0.2], [-4,1,6]), storey="Gallery", group="Portal"), []),
    ]


SELECTIONS = {
    2: ("IfcRailing",), 4: ("IfcLightFixture", "IfcAirTerminal"), 7: ("IfcSanitaryTerminal",),
    10: ("IfcPlate", "IfcBeam"), 12: ("IfcTank",), 15: ("IfcUnitaryEquipment", "IfcUnitaryEquipment"),
    18: ("IfcCovering",),
}


SITE = """
from uuid import NAMESPACE_URL, uuid5
import ifcopenshell.api.aggregate as aggregate
import ifcopenshell.api.context as context
import ifcopenshell.api.geometry as geom
import ifcopenshell.api.group as groups
import ifcopenshell.api.project as project
import ifcopenshell.api.pset as psets
import ifcopenshell.api.root as root
import ifcopenshell.api.spatial as spatial
import ifcopenshell.api.unit as unit
import ifcopenshell.guid
import json
import numpy as np


def generate(seq, millimetres, gallery, turn, classes, expected_classes):
    scratch = project.create_file(version="IFC4")
    for kind in expected_classes:
        if not scratch.create_entity(kind).is_a("IfcElement"):
            raise ValueError("Unsupported requested class")
    model = project.create_file(version="IFC4")
    def new(kind, name):
        return root.create_entity(model, ifc_class=kind, name=name)
    project_node = new("IfcProject", f"Civic facility {seq}")
    length = unit.add_si_unit(model, unit_type="LENGTHUNIT", prefix="MILLI" if millimetres else None)
    unit.assign_unit(model, units=[length, unit.add_si_unit(model, unit_type="AREAUNIT"),
                                   unit.add_si_unit(model, unit_type="VOLUMEUNIT")])
    ctx = context.add_context(model, context_type="Model")
    body = context.add_context(model, context_type="Model", context_identifier="Body",
                               target_view="MODEL_VIEW", parent=ctx)

    def place(item, point, quarter):
        pose = np.eye(4)
        quarter_matrix = np.array([[0.,-1.],[1.,0.]])
        pose[:2,:2] = np.linalg.matrix_power(quarter_matrix, quarter)
        pose[:3,3] = point
        geom.edit_object_placement(model, product=item, matrix=pose, is_si=True)

    def node(parent, kind, name, point, quarter):
        obj = new(kind, name)
        aggregate.assign_object(model, products=[obj], relating_object=parent)
        place(obj, point, quarter)
        return obj

    project_scale = 1000 if millimetres else 1
    site = node(project_node, "IfcSite", "문화 공원", (0., 0., 0.), 0)
    building = node(site, "IfcBuilding", "Pavilion", (-2., 1., 0.), seq % 2)
    hall = node(building, "IfcBuildingStorey", "Hall", (-3., 1., 0.), 1 if turn else 0)
    hall.Elevation = 0.
    if gallery:
        upper = node(building, "IfcBuildingStorey", "Gallery", (1., -1., 3.8), 3 if turn else 0)
        upper.Elevation = 3.8 * project_scale

    records = {}
    def element(identifier, storey, kind, name, point, dims, quarter=0, profile="rectangle"):
        obj = new(kind, name)
        obj.Tag = f"PA-{seq}-{identifier}"
        obj.Description = "기존 설비와 마감 보존 대상 " + identifier
        spatial.assign_container(model, products=[obj], relating_structure=storey)
        place(obj, point, quarter)
        dx, dy, dz = dims
        if profile == "triangle":
            rep = geom.add_slab_representation(model, context=body, depth=dz,
                    polyline=[(0., 0.), (dx, 0.), (0., dy), (0., 0.)])
        elif profile == "round":
            circle = model.create_entity("IfcCircleProfileDef", ProfileType="AREA", Radius=dx*project_scale/2)
            rep = geom.add_profile_representation(model, context=body, profile=circle, depth=dz)
        else:
            rep = geom.add_wall_representation(model, context=body, length=dx, thickness=dy, height=dz)
        geom.assign_representation(model, product=obj, representation=rep)
        records[identifier] = obj
        return obj

    span = 14.5 + 0.1 * seq
    element("Deck", hall, "IfcSlab", "Ground", (-6., -5., -0.25), (span, 11., 0.25))
    wall = element("Wall", hall, "IfcWall", "North facade", (-6., 5.8, 0.), (span, 0.2, 3.5))
    common = psets.add_pset(model, product=wall, name="Pset_WallCommon")
    psets.edit_pset(model, pset=common, properties={"IsExternal": True})
    element("Post", hall, "IfcColumn", "기둥", (7.5, 4., 0.), (0.45, 0.45, 3.5), profile="round")
    if gallery:
        element("Floor", upper, "IfcSlab", "Gallery floor", (-6., -5., 3.6), (span, 11., 0.2))
    for j, kind in enumerate(classes):
        z = (3.8 if gallery else 0.) + (2.5 if seq == 4 else 0.)
        shape = "round" if kind == "IfcTank" else "triangle" if kind == "IfcCovering" else "rectangle"
        size = (0.7 + 0.05 * (seq % 5), 0.45, 0.18 if seq in (4,18) else 0.85)
        element("AB"[j], upper if gallery else hall, kind, f"Asset {seq}-{j}",
                (3.2 + 3*j, -2. + 0.25*(seq % 4), z), size, (seq + j) % 4, shape)
    group = groups.add_group(model, name="Existing inventory")
    groups.assign_group(model, products=[records["A"], records["Post"]], group=group)
    for entity in model.by_type("IfcRoot"):
        stable = uuid5(NAMESPACE_URL, f"urn:neurobuild:blind-v3:{seq}:{entity.id()}")
        entity.GlobalId = ifcopenshell.guid.compress(stable.hex)
    for rel in model.by_type("IfcRelContainedInSpatialStructure"):
        rel.RelatedElements = sorted(rel.RelatedElements, key=lambda x: x.id())
    for kind in ("IfcRelAggregates", "IfcRelAssignsToGroup"):
        for rel in model.by_type(kind):
            rel.RelatedObjects = sorted(rel.RelatedObjects, key=lambda x: x.id())
    for assignment in model.by_type("IfcUnitAssignment"):
        assignment.Units = sorted(assignment.Units, key=lambda x: x.id())
    model.header.file_name.time_stamp = "2026-12-12T00:00:00Z"
    model.write("/work/candidate.ifc")
    print(json.dumps({name: obj.GlobalId for name, obj in records.items()}))
"""


def source(seq):
    if seq == 99:
        # A separate new input for the reviewed calibration program, never used by model tasks.
        return holdout.SITE.read_text(encoding="utf8") + "\nbuild('R99', True, False, True, False)\n"
    defaults = (("IfcLightFixture",), ("IfcFurniture", "IfcPlate"), ("IfcTank", "IfcPump"))
    classes = SELECTIONS.get(seq, defaults[seq % 3])
    kinds = sorted({p["ifc_class"] for _, rule, _ in tasks() for p in rule.get("products", [])})
    args = (seq, seq in MM, seq in GALLERY, seq in TURN, classes, kinds)
    return SITE + f"\ngenerate(*{args!r})\n"


def signature(entry, selected):
    """Exclude numbers, wording, labels, names, units and level choice from novelty checks."""
    _, rule, ids = entry
    if ids:
        return ("transform", tuple(sorted(selected)), "rename" in rule, bool(rule.get("rotation_deg")),
                any(rule.get("delta", [])))
    return ("add", tuple(sorted((p["ifc_class"], p.get("shape", "box")) for p in rule["products"])))


def definitions():
    entries = tasks()
    older = set()
    requests = set()
    # Compare only the preregistered specifications. Never access trial logs or outcomes.
    for source_set in (holdout.development(), holdout.novel(), blind_v2.tasks()):
        for index, entry in enumerate(source_set, 1):
            roles = {"Guard": "IfcWall", "Cabinet": "IfcFurniture", "Post": "IfcColumn", "Deck": "IfcSlab",
                     "Aux": {4:"IfcBeam", 7:"IfcRailing", 9:"IfcPump", 12:"IfcPlate", 15:"IfcFurniture"}.get(index)}
            kinds = [roles[label] for label in entry[2]]
            if any(not kind for kind in kinds):
                raise ValueError("Unknown prior selection")
            older.add(signature(entry, kinds))
            requests.add(entry[0])
    if len(entries) != 20:
        raise ValueError("Expected 20 blind tasks")
    for i, entry in enumerate(entries, 1):
        request, rule, labels = entry
        selection = SELECTIONS.get(i, ())
        key = signature(entry, selection)
        if request in requests or key in older:
            raise ValueError(f"Repeated blind task signature {i}")
        requests.add(request)
        older.add(key)
        if rule["action"] == "transform":
            if (len(selection) != rule.get("count", 1) or labels != list("AB"[:len(selection)])
                    or any(rule.get("ifc_class", t) != t for t in selection)):
                raise ValueError("Inconsistent selected elements")
            continue
        if labels or selection or rule["storey"] != ("Gallery" if i in GALLERY else "Hall"):
            raise ValueError("Inconsistent containment")
        prior = []
        for obj in rule["products"]:
            low, size = obj["low"], obj["size"]
            high = [a+b for a, b in zip(low, size)]
            if not all(x > 0 for x in size) or not (
                -6 <= low[0] < high[0] <= 2 and -5 <= low[1] < high[1] <= 5.8
                and low[2] >= (3.8 if i in GALLERY else 0)
            ):
                raise ValueError("Element outside test bay")
            if obj.get("shape") == "circle" and size[0] != size[1]:
                raise ValueError("Inconsistent diameter")
            if "outline" in obj:
                for axis, coords in enumerate(zip(*obj["outline"])):
                    if abs(min(coords)-low[axis]) > 1e-6 or abs(max(coords)-high[axis]) > 1e-6:
                        raise ValueError("Footprint and dimensions conflict")
            for a, b in prior:
                if all(min(p, q)-max(r, s) > 1e-6 for p,q,r,s in zip(high,b,low,a)):
                    raise ValueError("Requested objects intersect")
            prior.append((low, high))
    return entries


def hashes():
    return {**blind_v2.hashes(),
            Path(__file__).resolve().relative_to(ROOT).as_posix(): sha(Path(__file__).read_bytes())}


def produce(code, data=None):
    job = sandbox.run_code(code, data)
    if job["status"] != "succeeded" or job["warnings"]:
        raise RuntimeError(f"Guest fixture generation failed, see {job['job_id']}")
    return job, sandbox.read_artifact(job["job_id"], "candidate.ifc")


def metadata(i, entry, job, data):
    key = KEYS[i-1]
    request, rule, labels = entry
    ids = json.loads(job["stdout"])
    return dict(fixture_job_id=job["job_id"], fixture_source_sha256=sha(source(i).encode()),
                input_sha256=sha(data), revision=f"blind-v3-{key}", request=request, conditions=CONDITIONS,
                selected_ids=[ids[k] for k in labels], rubric=rule)


CONTROL_RESULTS = {
    "pose": True, "shapes": True, "unrelated": False, "unit_error": False, "missing_group": False,
    "overlap": False, "wrong_attribute": False, "wrong_name": False, "wrong_level": False,
}


def calibrate(folder, manifest, checksum):
    log = dict(purpose="synthetic controls only, no inference", started_at=now(), complete=False,
               manifest_sha256=checksum, checker_sha256=semantic.checker_digest(), items={})

    def check(label, spec, candidate, producer=None):
        expected = CONTROL_RESULTS.get(label, False)
        result = semantic.validate(spec, candidate)
        log["items"][label] = {**result, "producer": producer, "expected": expected}
        facts = result["checks"]
        if (result["passed"] is not expected or not facts or result["unverified"]
                or result.get("evaluation_error") or not result["checker_job_id"]):
            raise ValueError(f"Unexpected independent control verdict {label}")
        if label in KEYS:
            if facts["changed_bytes"] or not facts["schema_preserved"] or not facts["units_preserved"]:
                raise ValueError("Baseline mismatch")
            if result["measurements"]["length_unit_to_m"] != (0.001 if int(label[1:]) in MM else 1.0):
                raise ValueError("Wrong synthetic project units")
            if spec["selected_ids"]:
                if (not facts["selection"] or not facts["same_all_identifiers"]
                        or not facts["attributes_and_other_objects_preserved"]
                        or not all(facts[f"selected_{i}_class"] for i in range(len(spec["selected_ids"])))):
                    raise ValueError("Target did not match baseline")
            elif facts["exact_new_element_count"] is not False:
                raise ValueError("Missing creation was accepted")

    try:
        for key, entry in manifest["cases"].items():
            data = (folder / f"{key}.ifc").read_bytes()
            check(key, {**entry, "input_ifc": data}, data)
        # Calibrate on a separate guest fixture. No reserved case is supplied to the reference program.
        control, data = produce(source(99))
        log["control_fixture"] = control["job_id"]
        base = dict(input_ifc=data, input_sha256=sha(data), request="independent checker control")
        pose = dict(**base, selected_ids=[json.loads(control["stdout"])["Post"]],
                    rubric=transform(0.25, 0.125, rotation_deg=-90, rename="Test post"))
        shapes = dict(**base, selected_ids=[], rubric=add(
            body("IfcWall", [0.6,0.4,0.45], [1.2,2,0.5], shape="polygon", external=False,
                 outline=[[1.2,2], [1.8,2], [1.5,2.4]]),
            body("IfcWall", [0.6,0.6,0.45], [0.9,2.7,0.5], shape="circle", external=False), group="Calibration"))
        for action in ("pose", "unrelated", "unit_error", "shapes", "missing_group", "overlap"):
            program = blind_v2.CONTROL.read_text(encoding="utf8") + f"\ncontrol({action!r})\n"
            job, candidate = produce(program, data)
            check(action, pose if action in ("pose", "unrelated", "unit_error") else shapes,
                  candidate, job["job_id"])
            if action == "pose":
                check("wrong_name", {**pose, "rubric": {**pose["rubric"], "rename": "Different"}},
                      candidate, job["job_id"])
            if action == "shapes":
                first, second = shapes["rubric"]["products"]
                wrong = {**shapes["rubric"], "products": [{**first, "external": True}, second]}
                check("wrong_attribute", {**shapes, "rubric": wrong}, candidate, job["job_id"])
                check("wrong_level", {**shapes, "rubric": {**shapes["rubric"], "storey": "Absent"}},
                      candidate, job["job_id"])
        log["complete"] = True
    finally:
        log["finished_at"] = now()
        write(folder / "controls.json", log)


def freeze():
    if TARGET.exists():
        raise FileExistsError("Cannot overwrite the reserve set")
    entries = definitions()
    folder = TARGET.with_name("pending-v3-" + uuid4().hex)
    manifest = dict(suite=TARGET.name, version=3, criteria=holdout.CRITERIA, sources=hashes(), started_at=now(),
                    checker_sha256=semantic.checker_digest(), isolation=autonomous_agent.check_isolation(), cases={})
    folder.mkdir(parents=True)
    print("Staging", folder, flush=True)
    for i, (key, entry) in enumerate(zip(KEYS, entries), 1):
        job, data = produce(source(i))
        (folder / f"{key}.ifc").write_bytes(data)
        manifest["cases"][key] = metadata(i, entry, job, data)
    manifest["frozen_at_utc"] = now()
    checksum = write(folder / "manifest.json", manifest)
    print("Frozen", checksum, flush=True)
    calibrate(folder, manifest, checksum)
    load(folder)
    folder.rename(TARGET)
    print("Ready", TARGET, flush=True)


def load(folder):
    manifest, checksum = read(folder / "manifest.json")
    log, _ = read(folder / "controls.json")
    expected = {**dict.fromkeys(KEYS, False), **CONTROL_RESULTS}
    if (manifest["suite"] != TARGET.name or manifest["version"] != 3 or manifest["sources"] != hashes()
            or manifest["checker_sha256"] != semantic.checker_digest() or manifest["criteria"] != holdout.CRITERIA
            or tuple(manifest["cases"]) != KEYS or not log["complete"] or log["manifest_sha256"] != checksum
            or log["checker_sha256"] != semantic.checker_digest() or log["started_at"] < manifest["frozen_at_utc"]
            or set(log["items"]) != set(expected)):
        raise ValueError("Frozen contract or controls differ from pre-registration")
    base = sha(sandbox.read_artifact(log["control_fixture"], "candidate.ifc"))
    for label, should_pass in expected.items():
        row = log["items"][label]
        checker = sandbox.get_job(row["checker_job_id"])
        measured = json.loads(checker["stdout"])
        if (row["expected"] is not should_pass or row["passed"] is not should_pass
                or row["unverified"] or row.get("evaluation_error") or not row["checks"]
                or all(row["checks"].values()) != should_pass or row["checker_sha256"] != semantic.checker_digest()
                or any(row[k] != measured[k] for k in ("candidate_sha256", "input_sha256", "checks", "measurements"))
                or sha(sandbox.read_artifact(checker["job_id"], "candidate.ifc")) != row["candidate_sha256"]):
            raise ValueError("Control evidence mismatch")
        if label not in KEYS and (row["input_sha256"] != base
                or sha(sandbox.read_artifact(row["producer"], "candidate.ifc")) != row["candidate_sha256"]):
            raise ValueError("Control candidate mismatch")
    cases, seen = {}, set()
    for i, (key, entry) in enumerate(zip(KEYS, definitions()), 1):
        meta = manifest["cases"][key]
        job = sandbox.get_job(meta["fixture_job_id"])
        ids = json.loads(job["stdout"])
        data = (folder / f"{key}.ifc").read_bytes()
        item = log["items"][key]
        if (meta != metadata(i, entry, job, data) or seen.intersection(ids.values())
                or len(ids) != len(set(ids.values())) or job["warnings"]
                or item["input_sha256"] != sha(data) or item["candidate_sha256"] != sha(data)
                or item["checks"]["changed_bytes"] is not False
                or data != sandbox.read_artifact(job["job_id"], "candidate.ifc")):
            raise ValueError("Fixture no longer bound to verified bytes")
        seen.update(ids.values())
        cases[key] = {**meta, "input_ifc": data, "criteria": manifest["criteria"],
                      "checker_sha256": manifest["checker_sha256"]}
    return cases


def prepare_cases():
    return load(TARGET)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--freeze", action="store_true", help="Create once via the real isolated guest")
    args = parser.parse_args()
    if args.freeze:
        freeze()
    else:
        print("Integrity checked", len(prepare_cases()))
