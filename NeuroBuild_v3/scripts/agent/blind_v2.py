"""Reserve blind suite. Operator-only, no model integration or host IFC parsing.

--freeze builds fresh inputs and checks them on the real isolated guest.
prepare_cases only returns previously sealed and verified fixtures. The evaluator
must never expose the rubric, this module, controls or checker to the model.
"""
import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import sys
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from backend import autonomous_agent, sandbox_runner as sandbox, semantic_checks as semantic
from backend.semantic_checks import sha
from scripts.agent import holdout
from scripts.agent.holdout import add, body, transform


TARGET = holdout.DIRECTORY / "blind-v2"
CONTROL = semantic.PROBES / "control.py"
KEYS = tuple(f"H{i:02}" for i in range(1, 21))
MM = {2, 4, 6, 8, 11, 13, 15, 17, 19}
UPPER = {6, 10, 14, 20}
TURN = {3, 4, 7, 10, 12, 15, 19}
CONDITIONS = (
    "좌표와 회전축은 세계 좌표계 기준이다. 별도 단위가 없으면 길이는 m이고, "
    "치수는 XYZ 순서, 위치는 세계 외접 상자의 최소 XYZ이다. "
    "새 요소를 명시한 층(기본 L0)에 직접 포함하고 요청하지 않은 요소와 속성은 보존한다."
)


def tasks():
    return [
        ("위치 (2,1,0)에 크기 (0.6,0.45,3.5)의 직육면체 굴뚝(IfcChimney)을 하나 세우고 이름은 CH-7로 해줘.",
         add(body("IfcChimney", [0.6, 0.45, 3.5], [2, 1, 0], name="CH-7")), []),
        ("선택한 벽을 지금보다 Y축 음의 방향으로 25cm 옮겨줘. 방향과 이름은 그대로 둬.",
         transform(dy=-0.25, ifc_class="IfcWall"), ["Guard"]),
        ("바닥 마감재(IfcCovering) 하나를 납작한 원기둥으로 만들어줘. 밑면 중심은 (3,3,0), "
         "지름은 1.6m, 두께는 30mm야. 이름은 Round mat으로 지정해줘.",
         add(body("IfcCovering", [1.6, 1.6, 0.03], [2.2, 2.2, 0], name="Round mat", shape="circle")), []),
        ("선택한 보를 자체 배치 원점을 지나는 +Z축 중심으로 위에서 보아 반시계 90도 회전한 뒤 "
         "세계 X 방향으로 +0.5m, Y 방향으로 -0.8m 평행이동해줘.",
         transform(0.5, -0.8, rotation_deg=90, ifc_class="IfcBeam"), ["Aux"]),
        ("직육면체 벽(IfcWall) 둘을 추가해줘. (1,1,0)의 외벽 크기는 (3,0.2,2.6), "
         "(1,4,0)의 내벽 크기는 (3,0.1,2.6)으로 하고 각 벽의 Pset_WallCommon.IsExternal을 "
         "외벽에는 참, 내벽에는 거짓으로 기록해.",
         add(body("IfcWall", [3, 0.2, 2.6], [1, 1, 0], external=True),
             body("IfcWall", [3, 0.1, 2.6], [1, 4, 0], external=False)), []),
        ("L1 층에 직육면체 두 개를 적층해줘. (2,2,4)에 크기 (1.2,0.3,0.5)의 IfcMember 한 개와 "
         "(2,2,4.5)에 크기 (1.2,0.3,0.05)의 IfcPlate 한 개를 서로 맞닿게 배치해.",
         add(body("IfcMember", [1.2, 0.3, 0.5], [2, 2, 4]),
             body("IfcPlate", [1.2, 0.3, 0.05], [2, 2, 4.5]), storey="L1"), []),
        ("선택된 난간과 벽을 한 쌍으로 같이 옮겨줘. 두 물체를 각각 세계 Y 방향으로 -40cm, "
         "Z 방향으로 +10cm만 이동하고 회전이나 이름 변경은 하지 마.",
         transform(0, -0.4, 0.1, count=2), ["Aux", "Guard"]),
        ("이름이 Corner인 L자 가구(IfcFurniture)를 한 개 만들어줘. 세계 XY 평면의 밑면 꼭짓점은 "
         "(1,2), (3,2), (3,2.5), (1.6,2.5), (1.6,3.5), (1,3.5) 순서야. 바닥 Z=0에서 높이 90cm로 수직 압출해.",
         add(body("IfcFurniture", [2, 1.5, 0.9], [1, 2, 0], name="Corner", shape="polygon",
                  outline=[[1, 2], [3, 2], [3, 2.5], [1.6, 2.5], [1.6, 3.5], [1, 3.5]])), []),
        ("선택한 펌프의 이름을 Pump-East로 바꾸고 배치 원점은 그대로 둔 채 그 점을 지나는 "
         "세계 수직축을 중심으로 위에서 볼 때 시계 방향으로 90도 돌려줘.",
         transform(rotation_deg=-90, rename="Pump-East", ifc_class="IfcPump"), ["Aux"]),
        ("L1 층에 직육면체 난간(IfcRailing) 하나를 만들어줘. 세계 위치 (1,6,4), "
         "치수 (4,0.09,1.1), 이름은 Upper rail로 해줘.",
         add(body("IfcRailing", [4, 0.09, 1.1], [1, 6, 4], name="Upper rail"), storey="L1"), []),
        ("크기 (1.2,0.6,0.8)의 가구(IfcFurniture)를 (2,2,0)에, 크기 (0.25,0.25,0.4)의 "
         "등(IfcLamp)을 (2.1,2.1,0.8)에 각각 직육면체로 하나씩 추가해줘. 두 새 요소만 Reading이라는 "
         "새 IfcGroup 하나에 넣어줘.",
         add(body("IfcFurniture", [1.2, 0.6, 0.8], [2, 2, 0]),
             body("IfcLamp", [0.25, 0.25, 0.4], [2.1, 2.1, 0.8]), group="Reading"), []),
        ("선택한 판재의 방향을 유지하고 세계 Z 방향으로 350mm 올린 뒤 이름을 Panel-High로 변경해줘.",
         transform(dz=0.35, rename="Panel-High", ifc_class="IfcPlate"), ["Aux"]),
        ("하나의 사다리꼴 기초(IfcFooting)를 만들어줘. XY 꼭짓점 (2,2), (4,2), (3.7,3.2), (2.3,3.2)를 "
         "이어서 Z=-0.85에서 Z=-0.25까지 수직으로 채워줘.",
         add(body("IfcFooting", [2, 1.2, 0.6], [2, 2, -0.85], shape="polygon",
                  outline=[[2, 2], [4, 2], [3.7, 3.2], [2.3, 3.2]])), []),
        ("L1에 원기둥 기둥(IfcColumn) 두 개를 세워줘. 두 밑면 중심은 각각 (2,2,4), (5,2,4)야. "
         "둘 다 반지름 20cm, 높이 2.7m야.",
         add(*(body("IfcColumn", [0.4, 0.4, 2.7], [x, 1.8, 4], shape="circle") for x in (1.8, 4.8)),
             storey="L1"), []),
        ("선택한 가구 두 개를 각각 자기 배치 원점에 고정하고 세계 +Z축을 중심으로 위에서 볼 때 "
         "시계 방향 90도씩 돌려줘. 둘의 이름은 유지해.",
         transform(rotation_deg=-90, count=2, ifc_class="IfcFurniture"), ["Cabinet", "Aux"]),
        ("기존 바닥 아래에 수직 원기둥 말뚝(IfcPile) 하나를 추가해줘. 밑면 중심 (4,3,-2.25), "
         "지름 500mm, 높이 2m이고 이름은 Pile-A야.",
         add(body("IfcPile", [0.5, 0.5, 2], [3.75, 2.75, -2.25], shape="circle", name="Pile-A")), []),
        ("선택한 가구 이름을 Display로 바꾸고 방향을 그대로 유지하면서 세계 X 방향으로 -120cm, "
         "Y 방향으로 600mm 옮겨줘.",
         transform(-1.2, 0.6, rename="Display", ifc_class="IfcFurniture"), ["Cabinet"]),
        ("네모난 환기 장치(IfcFan) 한 개를 (2,2,2.3)에 직육면체로 그려줘. "
         "X 폭 600mm, Y 깊이 35cm, Z 높이 0.3m이고 이름은 Exhaust야.",
         add(body("IfcFan", [0.6, 0.35, 0.3], [2, 2, 2.3], name="Exhaust")), []),
        ("평행한 직육면체 보(IfcBeam)를 세 개 만들어줘. 각각 크기 (3.2,0.2,0.3), "
         "첫 위치 (1,2,2.8), 이후 세계 Y축을 따라 1.4m 간격으로 놓고 새 IfcGroup Truss에 셋만 넣어.",
         add(*(body("IfcBeam", [3.2, 0.2, 0.3], [1, y, 2.8]) for y in (2, 3.4, 4.8)), group="Truss"), []),
        ("L1에 오각형 캐노피(IfcRoof)를 한 개 추가해줘. 세계 XY 평면의 꼭짓점 (1,1), (4,1), "
         "(4,2), (2.5,3), (1,2)를 이어서 Z=6.4부터 위로 15cm 두께가 되게 수직 압출해.",
         add(body("IfcRoof", [3, 2, 0.15], [1, 1, 6.4], shape="polygon",
                  outline=[[1, 1], [4, 1], [4, 2], [2.5, 3], [1, 2]]), storey="L1"), []),
    ]


EXTRA = """
import ifcopenshell.util.representation as representation
from pathlib import Path

def extend(key, seq, cls):
    path = Path("/work/candidate.ifc")
    model = ifcopenshell.open(str(path))
    floor = next(v for v in model.by_type("IfcBuildingStorey") if v.Name == "L0")
    # Additional background component at a distinct location, often not aligned with the storey.
    obj = root.create_entity(model, ifc_class=cls, name="Asset-" + key)
    obj.Description = "Existing equipment record " + key
    obj.Tag = "INV-" + str(9310 + seq)
    obj.GlobalId = ifcopenshell.guid.compress(uuid5(NAMESPACE_URL, "urn:neurobuild:blind-v2:" + key).hex)
    spatial.assign_container(model, products=[obj], relating_structure=floor)
    pose = np.eye(4)
    if seq % 3 != 1:
        pose[:2, :2] = ((0.0, -1.0), (1.0, 0.0))
    pose[:3, 3] = [6.25, 5.75 + seq % 4 * 0.2, 2.6 if cls == "IfcBeam" else 0]
    geometry.edit_object_placement(model, product=obj, matrix=pose, is_si=True)
    ctx = representation.get_context(model, "Model", "Body", "MODEL_VIEW")
    rep = geometry.add_wall_representation(model, context=ctx, length=0.75 + 0.05 * (seq % 5),
                                            thickness=0.32, height=0.3 + 0.08 * (seq % 6))
    geometry.assign_representation(model, product=obj, representation=rep)
    for edge in model.by_type("IfcRelContainedInSpatialStructure"):
        edge.RelatedElements = sorted(edge.RelatedElements, key=lambda x: x.id())
    model.write(str(path))
    print(json.dumps({"Aux": obj.GlobalId}))
"""


def now():
    return datetime.now(timezone.utc).isoformat()


def source(seq):
    key = f"Q{seq:02}"
    attrs = (key, seq in MM or seq == 99, seq in UPPER, seq in TURN or seq == 99, False)
    extra_class = {4: "IfcBeam", 7: "IfcRailing", 9: "IfcPump", 12: "IfcPlate", 15: "IfcFurniture"}.get(
        seq, ("IfcMember", "IfcFurniture", "IfcBeam", "IfcPlate")[seq % 4])
    classes = sorted({spec["ifc_class"] for _, rule, _ in tasks() for spec in rule.get("products", [])})
    return (holdout.SITE.read_text(encoding="utf8") + EXTRA +
            f"\nscratch = project.create_file(version='IFC4')\nfor kind in {classes!r}:\n"
            "    if not scratch.create_entity(kind).is_a('IfcElement'):\n"
            "        raise ValueError('Requested IFC class is not an element')\n"
            f"build(*{attrs!r})\nextend({key!r}, {seq}, {extra_class!r})\n")


def hashes():
    return {**holdout.source_hashes(),
            Path(__file__).resolve().relative_to(ROOT).as_posix(): sha(Path(__file__).read_bytes()),
            CONTROL.relative_to(ROOT).as_posix(): sha(CONTROL.read_bytes())}


def fingerprint(entry):
    _, rule, ids = entry
    products = tuple(sorted((s["ifc_class"], s.get("shape", "box"), "name" in s, "external" in s)
                            for s in rule.get("products", [])))
    return (rule["action"], tuple(sorted(ids)), products, "storey" in rule, "group" in rule,
            "rename" in rule, bool(rule.get("rotation_deg")), any(rule.get("delta", ())))


def definitions():
    entries = tasks()
    old = holdout.novel() + holdout.development()
    if (len({fingerprint(e) for e in entries}) != 20
            or set(map(fingerprint, old)).intersection(map(fingerprint, entries))
            or {e[0] for e in old}.intersection(e[0] for e in entries)):
        raise ValueError("Repeated acceptance family or exact prompt")
    for i, (_, rule, selection) in enumerate(entries, 1):
        if rule["action"] == "transform":
            if len(selection) != rule.get("count", 1) or len(set(selection)) != len(selection):
                raise ValueError("Inconsistent selected elements")
            continue
        if rule.get("storey") != ("L1" if i in UPPER else None) or selection:
            raise ValueError("Inconsistent level or selection")
        previous = []
        for item in rule["products"]:
            low, size = item["low"], item["size"]
            if not all(s > 0 for s in size):
                raise ValueError("Non-positive dimension")
            if "outline" in item:
                for axis, values in enumerate(zip(*item["outline"])):
                    if min(values) != low[axis] or abs(max(values) - min(values) - size[axis]) > 1e-6:
                        raise ValueError("Inconsistent footprint bounds")
            high = [x + s for x, s in zip(low, size)]
            for a, b in previous:
                if all(min(p, q) - max(r, s) > 1e-6 for p, q, r, s in zip(high, b, low, a)):
                    raise ValueError("Overlapping target envelopes")
            previous.append((low, high))
    return entries


def generate(seq):
    text = source(seq)
    job = sandbox.run_code(text)
    if job["status"] != "succeeded" or job["warnings"]:
        raise RuntimeError(f"Guest failed creating fixture {seq}, see {job['job_id']}")
    data = sandbox.read_artifact(job["job_id"], "candidate.ifc")
    first, second = map(json.loads, job["stdout"].splitlines())
    return data, {**first, **second}, job["job_id"]


def metadata(seq, definition, data, labels, job):
    request, rubric, selected = definition
    key = KEYS[seq - 1]
    return dict(fixture_job_id=job, fixture_source_sha256=sha(source(seq).encode()),
                input_sha256=sha(data), revision=f"blind-v2-{key}", request=request, conditions=CONDITIONS,
                selected_ids=[labels[label] for label in selected], rubric=rubric)


def write(path, value):
    content = json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False).encode()
    with path.open("xb") as stream:
        stream.write(content)
    with path.with_suffix(".sha256").open("x", encoding="ascii") as stream:
        stream.write(sha(content))
    return sha(content)


def read(path):
    raw = path.read_bytes()
    if sha(raw) != path.with_suffix(".sha256").read_text(encoding="ascii"):
        raise ValueError("Blind set manifest or controls changed")
    return json.loads(raw), sha(raw)


def controls(folder, manifest, checksum):
    log = {"purpose": "synthetic controls only, no model trials", "started_at": now(),
           "manifest_sha256": checksum, "checker_sha256": semantic.checker_digest(),
           "items": {}, "complete": False}

    def evaluate(label, case, candidate, expected, producer=None):
        result = semantic.validate(case, candidate)
        facts = result["checks"]
        log["items"][label] = dict(expected=expected, producer=producer, **result)
        if (result["passed"] is not expected or not facts or result["unverified"]
                or result.get("evaluation_error") or not result["checker_job_id"]
                or (label in KEYS and facts["changed_bytes"] is not False)):
            raise ValueError(f"Incorrect control verdict for {label}")
        if label in KEYS:
            if not facts["schema_preserved"] or not facts["units_preserved"]:
                raise ValueError("Invalid baseline")
            if case["rubric"]["action"] == "transform":
                if (not facts["selection"] or not facts["same_all_identifiers"]
                        or not facts["attributes_and_other_objects_preserved"]
                        or not all(facts[f"selected_{i}_class"] for i in range(len(case["selected_ids"])))):
                    raise ValueError("Transformation target does not match baseline")
            elif facts["exact_new_element_count"] is not False:
                raise ValueError("Missing addition was accepted")

    try:
        for key, entry in manifest["cases"].items():
            data = (folder / f"{key}.ifc").read_bytes()
            evaluate(key, {**entry, "input_ifc": data}, data, False)
        # Positive and negative calibration use an extra independent fixture and existing reviewed
        # controls. No model ever receives a reference answer to any of the reserved tasks.
        data, ids, job = generate(99)
        log["control_fixture"] = job
        base = dict(input_ifc=data, input_sha256=sha(data), request="independent control")
        pose = dict(**base, selected_ids=[ids["Post"]],
                    rubric=transform(0.25, 0.125, rotation_deg=-90, rename="Test post"))
        shapes = dict(**base, selected_ids=[], rubric=add(
            body("IfcWall", [0.6, 0.4, 0.45], [1.2, 2, 0.5], shape="polygon", external=False,
                 outline=[[1.2, 2], [1.8, 2], [1.5, 2.4]]),
            body("IfcWall", [0.6, 0.6, 0.45], [0.9, 2.7, 0.5], shape="circle", external=False),
            group="Calibration"))
        for action in ("pose", "unrelated", "unit_error", "shapes", "missing_group", "overlap"):
            program = CONTROL.read_text(encoding="utf8") + f"\ncontrol({action!r})\n"
            produced = sandbox.run_code(program, data)
            candidate = sandbox.read_artifact(produced["job_id"], "candidate.ifc")
            evaluate(action, pose if action in ("pose", "unrelated", "unit_error") else shapes,
                     candidate, action in ("pose", "shapes"), produced["job_id"])
        log["complete"] = True
    finally:
        log["finished_at"] = now()
        write(folder / "controls.json", log)


def freeze():
    if TARGET.exists():
        raise FileExistsError("The reserve suite cannot be overwritten")
    entries = definitions()
    folder = TARGET.with_name(f"pending-v2-{uuid4().hex}")
    folder.mkdir(parents=True)
    print("Staging", folder, flush=True)
    manifest = dict(suite=TARGET.name, version=2, criteria=holdout.CRITERIA, sources=hashes(),
                    checker_sha256=semantic.checker_digest(), started_at=now(),
                    isolation=autonomous_agent.check_isolation(), cases={})
    for seq, (key, entry) in enumerate(zip(KEYS, entries), 1):
        data, ids, job = generate(seq)
        (folder / f"{key}.ifc").write_bytes(data)
        manifest["cases"][key] = metadata(seq, entry, data, ids, job)
    manifest["frozen_at_utc"] = now()
    digest = write(folder / "manifest.json", manifest)
    print("Frozen", digest, flush=True)
    controls(folder, manifest, digest)
    if hashes() != manifest["sources"]:
        raise ValueError("Frozen evidence source changed during generation")
    load(folder)
    folder.rename(TARGET)
    print("Ready", TARGET, flush=True)


def load(folder):
    manifest, digest = read(folder / "manifest.json")
    checks, _ = read(folder / "controls.json")
    expected = {**dict.fromkeys(KEYS, False), "pose": True, "shapes": True,
                "overlap": False, "missing_group": False, "unit_error": False, "unrelated": False}
    if (manifest["suite"] != TARGET.name or manifest["version"] != 2 or manifest["sources"] != hashes()
            or manifest["checker_sha256"] != semantic.checker_digest() or manifest["criteria"] != holdout.CRITERIA
            or tuple(manifest["cases"]) != KEYS or not checks["complete"] or checks["manifest_sha256"] != digest
            or checks["checker_sha256"] != semantic.checker_digest() or checks["started_at"] < manifest["frozen_at_utc"]
            or set(checks["items"]) != set(expected)):
        raise ValueError("Frozen contract or controls differ from pre-registration")
    for label, passed in expected.items():
        row = checks["items"][label]
        if (row["expected"] is not passed or row["passed"] is not passed or row["unverified"]
                or row.get("evaluation_error") or not row["checks"] or all(row["checks"].values()) != passed
                or row["checker_sha256"] != semantic.checker_digest()
                or sha(sandbox.read_artifact(row["checker_job_id"], "candidate.ifc")) != row["candidate_sha256"]):
            raise ValueError("Control evidence mismatch")
    cases = {}
    labels = set()
    for seq, (key, entry) in enumerate(zip(KEYS, definitions()), 1):
        meta = manifest["cases"][key]
        job = sandbox.get_job(meta["fixture_job_id"])
        first, second = map(json.loads, job["stdout"].splitlines())
        ids = {**first, **second}
        data = (folder / f"{key}.ifc").read_bytes()
        item = checks["items"][key]
        if (meta != metadata(seq, entry, data, ids, job["job_id"]) or labels.intersection(ids.values())
                or item["input_sha256"] != sha(data) or item["candidate_sha256"] != sha(data)
                or item["checks"]["changed_bytes"] is not False
                or data != sandbox.read_artifact(job["job_id"], "candidate.ifc")):
            raise ValueError("Fixture no longer bound to verified bytes")
        labels.update(ids.values())
        cases[key] = {**meta, "input_ifc": data, "criteria": manifest["criteria"],
                      "checker_sha256": manifest["checker_sha256"]}
    return cases


def prepare_cases():
    return load(TARGET)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--freeze", action="store_true", help="Create once using the real isolated guest")
    args = parser.parse_args()
    if args.freeze:
        freeze()
    else:
        print("Integrity checked", len(prepare_cases()))
