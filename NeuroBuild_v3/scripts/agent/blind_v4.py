"""Operator-only reserve. Reuse the frozen site builder and checker controls.

The suite contains no model invocation. Only the request, selection, inspected
model facts and user constraints can be sent to the agent. Never send rubrics.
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
from scripts.agent import blind_v2, blind_v3 as v3, holdout
from scripts.agent.blind_v2 import now, read, write
from scripts.agent.holdout import add, body, transform


TARGET = holdout.DIRECTORY / "blind-v4"
REGISTRATION = TARGET.with_name("blind-v4-registration.json")
KEYS = v3.KEYS
CONDITIONS = (
    "세계 좌표와 XYZ 순서를 사용해. 다른 단위가 없는 길이는 m이고, 물체 위치는 세계 좌표 외접 상자의 "
    "최소 XYZ야. 새 요소는 명시한 층에 직접 포함해. 기존 객체, 속성, 관계는 요청한 변경 외에는 유지해."
)


def tasks():
    # The third field names the kinds of the pre-existing elements selected by the user.
    return [
        ("Hall에 크기 (3,0.2,2.6), 위치 (-4,2,0)의 외벽(IfcWall) 하나와 그 앞에 "
         "크기 (3,1,0.12), 위치 (-4,1,0)의 단(IfcSlab) 하나를 모두 직육면체로 만들어줘. "
         "새 벽의 Pset_WallCommon.IsExternal은 참으로 해.",
         add(body("IfcWall", [3,0.2,2.6], [-4,2,0], external=True),
             body("IfcSlab", [3,1,0.12], [-4,1,0]), storey="Hall"), ()),
        ("Gallery에서 선택한 차양을 자체 배치 원점을 지나는 수직축 주위로 위에서 보아 "
         "시계 방향 90도 회전하고 세계 Z 방향으로 35cm 올려줘.",
         transform(dz=0.35, rotation_deg=-90, ifc_class="IfcShadingDevice"), ("IfcShadingDevice",)),
        ("Hall에 얇은 수직 원기둥 형태의 원형 지붕(IfcRoof)을 하나 추가해줘. 밑면 중심은 "
         "(-2,1,2.8), 지름은 2.4m, 두께는 위로 120mm야.",
         add(body("IfcRoof", [2.4,2.4,0.12], [-3.2,-0.2,2.8], shape="circle"), storey="Hall"), ()),
        ("Hall에 단면이 ㄱ자인 기둥(IfcColumn)을 하나 세워줘. XY 꼭짓점 (-3,-3), (-2.4,-3), "
         "(-2.4,-2.8), (-2.8,-2.8), (-2.8,-2.4), (-3,-2.4)를 이은 밑면을 Z=0부터 "
         "수직으로 3.2m 압출한 모양이야.",
         add(body("IfcColumn", [0.6,0.6,3.2], [-3,-3,0], shape="polygon",
                  outline=[[-3,-3],[-2.4,-3],[-2.4,-2.8],[-2.8,-2.8],[-2.8,-2.4],[-3,-2.4]]),
             storey="Hall"), ()),
        ("Hall의 선택한 조명기구를 회전 없이 세계 X 방향으로 -450mm, Y 방향으로 60cm 옮기고 "
         "이름은 Accent로 바꿔줘.",
         transform(-0.45, 0.6, rename="Accent", ifc_class="IfcLightFixture"), ("IfcLightFixture",)),
        ("Gallery에 크기 (0.4,0.4,2), 위치 (-2.7,-1.4,3.8)의 직육면체 기둥(IfcColumn) 하나와 "
         "그 위에 삼각형 슬래브(IfcSlab) 하나를 놓아줘. 슬래브의 XY 꼭짓점은 (-4,-2), (-1,-2), "
         "(-2.5,0)이고 Z=5.8부터 위로 두께 15cm야. 이 두 개만 새 IfcGroup Kiosk에 포함해.",
         add(body("IfcColumn", [0.4,0.4,2], [-2.7,-1.4,3.8]),
             body("IfcSlab", [3,2,0.15], [-4,-2,5.8], shape="polygon", outline=[[-4,-2],[-1,-2],[-2.5,0]]),
             storey="Gallery", group="Kiosk"), ()),
        ("Hall에 전시 안내판 한 개를 직육면체 IfcBuildingElementProxy로 추가해. "
         "이름은 Map, 위치는 (-2,3,0), 크기는 (1.2,0.08,1.9)로 해줘.",
         add(body("IfcBuildingElementProxy", [1.2,0.08,1.9], [-2,3,0], name="Map"), storey="Hall"), ()),
        ("Hall에서 선택한 굴뚝을 현재 위치에서 세계 X 방향으로 20cm, Z 방향으로 700mm 평행 이동해줘.",
         transform(0.2, 0, 0.7, ifc_class="IfcChimney"), ("IfcChimney",)),
        ("Gallery에 리프트 한 대의 외곽을 직육면체 IfcTransportElement로 단순화해 그려줘. "
         "위치 (-5,2,3.8)에 크기 (1.7,1.6,2.3)이고 이름은 Lift-B야.",
         add(body("IfcTransportElement", [1.7,1.6,2.3], [-5,2,3.8], name="Lift-B"),
             storey="Gallery"), ()),
        ("Hall에서 선택한 가구와 램프를 함께 평행 이동해줘. 두 물체의 현재 방향은 그대로 두고 "
         "각각 세계 X로 -0.8m, Y로 1.2m 옮겨줘.",
         transform(-0.8, 1.2, count=2), ("IfcFurniture", "IfcLamp")),
        ("Hall에 직육면체 저장조(IfcTank) 두 개를 만들어줘. 각각 크기 (1.4,1,1.6), "
         "첫 위치는 (-4,-3,0)이야. 두 번째는 첫 번째에서 X 양의 방향으로 측면 사이가 60cm "
         "떨어지게 하고 Y와 Z는 같게 해. 둘만 새 IfcGroup Water에 넣어줘.",
         add(*(body("IfcTank", [1.4,1,1.6], [x,-3,0]) for x in (-4,-2)), storey="Hall", group="Water"), ()),
        ("Gallery에 직육면체 내벽(IfcWall) 세 개로 U자 부스를 만들어줘. 뒤쪽은 위치 (-4,2,3.8), "
         "크기 (3,0.1,2.1)이고 양옆은 위치 (-4,0,3.8)와 (-1.1,0,3.8), 크기 (0.1,2,2.1)이야. "
         "새 벽마다 Pset_WallCommon.IsExternal은 거짓으로 해.",
         add(body("IfcWall", [3,0.1,2.1], [-4,2,3.8], external=False),
             *(body("IfcWall", [0.1,2,2.1], [x,0,3.8], external=False) for x in (-4,-1.1)),
             storey="Gallery"), ()),
        ("Hall의 선택한 팬을 그 배치 원점을 지나는 수직축 중심으로 180도 돌리고 이름을 Return으로 바꿔. "
         "배치 원점은 옮기지 마.",
         transform(rotation_deg=180, rename="Return", ifc_class="IfcFan"), ("IfcFan",)),
        ("Gallery에 차양판(IfcShadingDevice) 하나를 만들어줘. 평면 XY 꼭짓점 (-3,1), (0,1), "
         "(-0.4,1.8), (-2.6,1.8)을 이은 사다리꼴을 Z=6.1부터 위로 80mm 압출한 모양이야.",
         add(body("IfcShadingDevice", [3,0.8,0.08], [-3,1,6.1], shape="polygon",
                  outline=[[-3,1],[0,1],[-0.4,1.8],[-2.6,1.8]]), storey="Gallery"), ()),
        ("Hall에 수직 원기둥 기둥(IfcColumn) 하나와 그 위에 원형 수평판(IfcSlab) 하나를 만들어줘. "
         "기둥 밑면 중심은 (-2,1,0), 지름은 60cm, 높이는 2.5m야. 판은 기둥과 같은 수직축을 갖는 "
         "지름 2m의 원기둥이고 기둥 윗면부터 위로 두께 18cm야.",
         add(body("IfcColumn", [0.6,0.6,2.5], [-2.3,0.7,0], shape="circle"),
             body("IfcSlab", [2,2,0.18], [-3,0,2.5], shape="circle"), storey="Hall"), ()),
        ("Gallery의 선택한 난간과 기둥을 각각 자기 배치 원점에 세운 수직축 주위로 위에서 보아 "
         "반시계 90도 돌린 다음 두 객체 모두 세계 Y 방향으로 -40cm 옮겨줘.",
         transform(dy=-0.4, rotation_deg=90, count=2), ("IfcRailing", "IfcColumn")),
        ("Hall에 원형 조명기구(IfcLightFixture)를 한 개 추가해줘. 수직 원기둥 모양이고 "
         "밑면 중심은 (-1.5,-1.5,2.7), 반지름 35cm, 높이는 90mm, 이름은 Halo야.",
         add(body("IfcLightFixture", [0.7,0.7,0.09], [-1.85,-1.85,2.7], shape="circle", name="Halo"),
             storey="Hall"), ()),
        ("Hall에 평행한 직육면체 부재(IfcMember)를 두 개 달아줘. 크기는 각각 (0.1,3,0.12)이고 "
         "위치는 (-3,-2,2.9)와 (-1,-2,2.9)야. 둘만 새 IfcGroup Tracks에 묶어줘.",
         add(*(body("IfcMember", [0.1,3,0.12], [x,-2,2.9]) for x in (-3,-1)), storey="Hall", group="Tracks"), ()),
        ("Hall에서 선택한 급기구를 자기 배치 원점을 지나는 수직축 주위로 위에서 보아 반시계 90도 돌려줘. "
         "그 뒤 세계 X 방향으로 0.5m, Z 방향으로 0.3m 옮기고 이름을 Supply로 바꿔.",
         transform(0.5, 0, 0.3, rotation_deg=90, rename="Supply", ifc_class="IfcAirTerminal"), ("IfcAirTerminal",)),
        ("Gallery에 수평 판재(IfcPlate)를 두 개 쌓아줘. 아래 판은 위치 (-4,0,3.8), 크기 (3,2,0.1)의 "
         "직육면체야. 위 판은 XY 꼭짓점 (-4,0), (-1,0), (-4,2)를 잇는 삼각형을 Z=3.9부터 "
         "위로 5cm 압출한 모양으로 해.",
         add(body("IfcPlate", [3,2,0.1], [-4,0,3.8]),
             body("IfcPlate", [3,2,0.05], [-4,0,3.9], shape="polygon", outline=[[-4,0],[-1,0],[-4,2]]),
             storey="Gallery"), ()),
    ]


def previous_signatures():
    # Structural comparison only, against pre-registered specifications, never trial records.
    signatures = set()
    for entries in (holdout.development(), holdout.novel(), blind_v2.tasks(), v3.tasks()):
        for i, entry in enumerate(entries, 1):
            aliases = {"Guard": "IfcWall", "Cabinet": "IfcFurniture", "Post": "IfcColumn", "Deck": "IfcSlab",
                       "Aux": {4:"IfcBeam", 7:"IfcRailing", 9:"IfcPump", 12:"IfcPlate", 15:"IfcFurniture"}.get(i),
                       **dict(zip("AB", v3.SELECTIONS.get(i, ())))}
            signatures.add(v3.signature(entry, [aliases[x] for x in entry[2]]))
    return signatures


def definitions():
    # Bind tasks to the pre-existing unit and storey-placement strata by a deterministic
    # permutation. This is a curated benchmark, not an IID sample of all real requests.
    order = sorted(enumerate(tasks(), 1), key=lambda x: sha(f"NB-reserve-v4/{x[0]}".encode()))
    seen, positions = previous_signatures(), []
    for _, entry in order:
        request, rule, selected = entry
        signature = v3.signature(entry, selected)
        if signature in seen or sum(name in request for name in ("Hall", "Gallery")) != 1:
            raise ValueError("Duplicate signature or ambiguous storey")
        seen.add(signature)
        if selected:
            if (rule["action"] != "transform" or len(selected) != rule.get("count", 1)
                    or any(rule.get("ifc_class", x) != x for x in selected)):
                raise ValueError("Invalid selection")
        else:
            if rule["action"] != "add" or rule["storey"] not in request:
                raise ValueError("Invalid storey")
            bounds = []
            for item in rule["products"]:
                low, size = item["low"], item["size"]
                high = [a+b for a,b in zip(low,size)]
                if not (min(size) > 0 and -6 <= low[0] < high[0] <= 2 and -5 <= low[1] < high[1] <= 5.8
                        and low[2] >= (3.8 if rule["storey"] == "Gallery" else 0)):
                    raise ValueError("Outside the reserved bay")
                if item.get("shape") == "circle" and size[0] != size[1]:
                    raise ValueError("Different diameters")
                for axis, coords in enumerate(zip(*item.get("outline", ()))):
                    if abs(min(coords)-low[axis]) > 1e-6 or abs(max(coords)-high[axis]) > 1e-6:
                        raise ValueError("Footprint dimensions disagree")
                if any(all(min(p,q)-max(r,s) > 1e-6 for p,q,r,s in zip(high,b,low,a)) for a,b in bounds):
                    raise ValueError("Overlapping targets")
                bounds.append((low,high))
        positions.append(entry)
    if len(positions) != 20 or sum(bool(e[2]) for e in positions) != 7:
        raise ValueError("Unexpected benchmark distribution")
    return positions


def source(i, entry):
    request, _, selected = entry
    background = (("IfcLamp", "IfcFurniture"), ("IfcCovering",), ("IfcTank", "IfcFan"), ("IfcMember",))
    classes = selected or background[i % len(background)]
    kinds = sorted({p["ifc_class"] for _, rule, _ in tasks() for p in rule.get("products", [])})
    args = (40+i, i in v3.MM, "Gallery" in request, i in v3.TURN, classes, kinds)
    return v3.SITE + f"\ngenerate(*{args!r})\n"


def registration(entries):
    path = Path(__file__).resolve()
    hashes = {**v3.hashes(), path.relative_to(ROOT).as_posix(): sha(path.read_bytes())}
    return dict(suite=TARGET.name, version=4, sources=hashes, criteria=holdout.CRITERIA, conditions=CONDITIONS,
                minimum_passed=16, tasks=len(entries), checker_sha256=semantic.checker_digest(),
                specification_sha256=sha(json.dumps(entries, sort_keys=True, allow_nan=False).encode()),
                fixture_sources=[sha(source(i, e).encode()) for i,e in enumerate(entries, 1)],
                calibration_source_sha256=sha(v3.source(99).encode()))


def registered(entries):
    content, digest = read(REGISTRATION)
    if content["plan"] != registration(entries):
        raise ValueError("Pre-registered v4 sources or specifications changed")
    return {**content["plan"], "registered_at": content["registered_at"], "registration_sha256": digest}


def metadata(i, entry, job, data):
    request, rubric, selection = entry
    ids = json.loads(job["stdout"])
    return dict(fixture_job_id=job["job_id"], fixture_source_sha256=sha(source(i, entry).encode()),
                input_sha256=sha(data), revision=f"blind-v4-{KEYS[i-1]}", request=request, conditions=CONDITIONS,
                selected_ids=[ids[k] for k in "AB"[:len(selection)]], rubric=rubric)


def freeze():
    if TARGET.exists():
        raise FileExistsError("Existing reserve is immutable")
    entries = definitions()
    manifest = dict(**registered(entries), started_at=now(), isolation=autonomous_agent.check_isolation(), cases={})
    folder = TARGET.with_name("pending-v4-" + uuid4().hex)
    folder.mkdir(parents=True)
    print("Staging", folder, flush=True)
    for i, (key, entry) in enumerate(zip(KEYS, entries), 1):
        job, data = v3.produce(source(i, entry))
        (folder / f"{key}.ifc").write_bytes(data)
        manifest["cases"][key] = metadata(i, entry, job, data)
    manifest["frozen_at_utc"] = now()
    checksum = write(folder / "manifest.json", manifest)
    print("Frozen", checksum, flush=True)
    # Repeat the identical isolated calibration procedure, including a fresh run
    # of its fixed neutral control seed. No former artifacts or scores are read.
    v3.calibrate(folder, manifest, checksum)
    load(folder)
    folder.rename(TARGET)
    print("Ready", TARGET, flush=True)


def load(folder):
    entries = definitions()
    manifest, checksum = read(folder / "manifest.json")
    log, _ = read(folder / "controls.json")
    expected = {**dict.fromkeys(KEYS, False), **v3.CONTROL_RESULTS}
    if (any(manifest[k] != value for k,value in registered(entries).items())
            or tuple(manifest["cases"]) != KEYS or not log["complete"] or log["manifest_sha256"] != checksum
            or log["checker_sha256"] != semantic.checker_digest() or set(log["items"]) != set(expected)
            or not manifest["registered_at"] <= manifest["started_at"] <= manifest["frozen_at_utc"] <= log["started_at"]):
        raise ValueError("Unbound suite or calibration")
    base = sha(sandbox.read_artifact(log["control_fixture"], "candidate.ifc"))
    for label, passed in expected.items():
        row = log["items"][label]
        job = sandbox.get_job(row["checker_job_id"])
        measured = json.loads(job["stdout"])
        if (row["expected"] is not passed or row["passed"] is not passed or row["unverified"]
                or row.get("evaluation_error") or not row["checks"] or all(row["checks"].values()) != passed
                or row["checker_sha256"] != semantic.checker_digest() or job["warnings"]
                or any(row[k] != measured[k] for k in ("candidate_sha256", "input_sha256", "checks", "measurements"))
                or sha(sandbox.read_artifact(job["job_id"], "candidate.ifc")) != row["candidate_sha256"]):
            raise ValueError("Control evidence mismatch")
        if label not in KEYS and (row["input_sha256"] != base
                or sha(sandbox.read_artifact(row["producer"], "candidate.ifc")) != row["candidate_sha256"]):
            raise ValueError("Invalid control candidate")
    cases, seen = {}, set()
    for i, (key, entry) in enumerate(zip(KEYS, entries), 1):
        meta = manifest["cases"][key]
        job = sandbox.get_job(meta["fixture_job_id"])
        ids = json.loads(job["stdout"])
        data = (folder / f"{key}.ifc").read_bytes()
        row = log["items"][key]
        if (meta != metadata(i, entry, job, data) or seen.intersection(ids.values())
                or len(ids) != len(set(ids.values())) or job["warnings"]
                or row["input_sha256"] != sha(data) or row["candidate_sha256"] != sha(data)
                or row["checks"]["changed_bytes"] is not False
                or data != sandbox.read_artifact(job["job_id"], "candidate.ifc")):
            raise ValueError("Unbound fixture")
        seen.update(ids.values())
        cases[key] = {**meta, "input_ifc": data, "criteria": manifest["criteria"],
                      "checker_sha256": manifest["checker_sha256"]}
    return cases


def prepare_cases():
    return load(TARGET)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--register", action="store_true", help="Pre-register specifications, no VM/model access")
    mode.add_argument("--freeze", action="store_true", help="Build once in the real isolated guest")
    args = parser.parse_args()
    if args.register:
        print("Pre-registered", write(REGISTRATION, dict(registered_at=now(), plan=registration(definitions()))))
    elif args.freeze:
        freeze()
    else:
        print("Integrity checked", len(prepare_cases()))
