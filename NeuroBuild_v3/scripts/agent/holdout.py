"""Freeze revision bytes, requests and independent acceptance rules before inference.

Only a reviewed, deterministic source builder runs here. No model, plan or answer
program is called by the freeze operation. The model interface must only expose
request, conditions, selection and model summary, never the rubric or checker.
"""

import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import sys
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from backend import sandbox_runner as sandbox
from backend import semantic_checks as semantic
from backend.semantic_checks import sha


DIRECTORY = ROOT / "runtime" / "autonomous" / "quality"
SITE = semantic.PROBES / "site.py"
BUILD = Path(__file__).resolve()
CRITERIA = [
    "검증한 기준 IFC의 SHA-256, IFC 스키마, 단위, 기존 루트와 관련 속성을 보존한다.",
    "요청한 새 객체의 실제 폐합 메시·분류·층 관계·개수와 외곽선 및 부피를 검사한다.",
    "치수 오차는 1cm와 목표치 2% 중 작은 값, 위치 5mm, 부피 3%, 다각형 평면 대칭차 1.5% 이내다.",
    "여러 새 객체의 세계좌표 외접 상자 간 중첩은 허용하지 않는다. 허용 산술 오차는 1e-6m다.",
    "이동·회전 시 같은 GUID, 배치 원점 오차 0.1mm, 축 1e-6, 모든 메시 정점 1mm 이내를 확인한다.",
]
CONDITIONS = ("세계 좌표, 모든 길이 m 단위. 위치는 달리 지정하지 않으면 세계좌표 외접 상자의 최소 XYZ이다. "
              "새 객체는 달리 지정하지 않으면 L0 층에 직접 포함한다. 다른 기존 객체를 보존한다.")


def body(ifc_class, size, low, **kwargs):
    return {"ifc_class": ifc_class, "size": size, "low": low, **kwargs}


def add(*products, **kwargs):
    return {"action": "add", "products": list(products), **kwargs}


def transform(dx=0.0, dy=0.0, dz=0.0, **kwargs):
    return {"action": "transform", "delta": [dx, dy, dz], **kwargs}


def development():
    return [
        ("선택한 가구를 세계 Y축 음의 방향으로 0.6m 이동해줘.",
         transform(dy=-0.6), ["Cabinet"]),
        ("최소 좌표 (1,1,0)에 크기 XYZ 1.5×0.5×0.65m인 직육면체 보관용 가구(IfcFurniture)를 한 개 추가해줘.",
         add(body("IfcFurniture", [1.5, 0.5, 0.65], [1, 1, 0])), []),
        ("평면 중심 (3,2), 바닥 높이 0에 지름 0.5m, 높이 2.4m의 원형 기둥(IfcColumn) 하나를 만들어줘.",
         add(body("IfcColumn", [0.5, 0.5, 2.4], [2.75, 1.75, 0], shape="circle")), []),
    ]


def novel():
    # New tasks are intentionally explicit. Expected geometry and relationships
    # below are private acceptance data, not a description of how to create them.
    return [
        ("천장 보 한 개를 직육면체 IfcBeam으로 추가해줘. 최소점 (1,2,2.6), 크기 XYZ 4×0.25×0.35m.",
         add(body("IfcBeam", [4, 0.25, 0.35], [1, 2, 2.6])), []),
        ("선택한 기존 기둥의 GUID와 방향을 유지하고 세계 X축 -1.5m, Y축 +1m만큼 이동해줘.",
         transform(-1.5, 1), ["Post"]),
        ("내부 칸막이 직육면체 IfcWall 하나를 최소점 (2,1,0), 크기 XYZ 0.15×3×2.2m로 추가하고 "
         "Pset_WallCommon.IsExternal을 불리언 False로 명시해줘.",
         add(body("IfcWall", [0.15, 3, 2.2], [2, 1, 0], external=False)), []),
        ("선택한 수납장을 현재 배치 원점 그대로 세계 Z축 주위로 반시계 방향 90도 회전해줘.",
         transform(rotation_deg=90), ["Cabinet"]),
        ("IfcFooting 기초 한 개를 직육면체로 넣어줘. 최소점 (3,3,-1), 크기 XYZ 1.2×1.4×0.75m.",
         add(body("IfcFooting", [1.2, 1.4, 0.75], [3, 3, -1])), []),
        ("IfcCovering으로 직육면체 천장 마감 두 장을 나란히 배치해줘. 각각 XYZ 2×3×0.04m, "
         "최소점은 각각 (1,1,2.8), (3.1,1,2.8)로 해서 판 사이 0.1m를 띄워줘.",
         add(*(body("IfcCovering", [2, 3, 0.04], [x, 1, 2.8]) for x in (1, 3.1))), []),
        ("선택한 수납장과 기둥 두 개를 모두 세계 Y 방향으로 +1.25m 평행 이동하고 나머지는 그대로 둬.",
         transform(dy=1.25, count=2), ["Cabinet", "Post"]),
        ("수직 원기둥형 저장 탱크(IfcTank) 한 개를 만들어줘. 바닥의 중심 (2,5,0), 지름 1.6m, 높이 2.1m.",
         add(body("IfcTank", [1.6, 1.6, 2.1], [1.2, 4.2, 0], shape="circle")), []),
        ("선택한 벽의 위치·형상·속성·ID는 보존하고 Name만 'North Spine'으로 바꿔줘.",
         transform(rename="North Spine"), ["Guard"]),
        ("L1 층에만 직육면체 IfcSlab 발코니 한 장을 추가해줘. 세계 최소점 (2,-1,4), 크기 XYZ 3×1×0.16m.",
         add(body("IfcSlab", [3, 1, 0.16], [2, -1, 4]), storey="L1"), []),
        ("길이 방향이 세계 Y인 직육면체 IfcMember 한 개를 배치해줘. 최소점 (1,1,1.4), XYZ 0.12×5×0.15m.",
         add(body("IfcMember", [0.12, 5, 0.15], [1, 1, 1.4])), []),
        ("선택한 기둥을 세계 X 방향으로 +0.75m 이동하고 이름(Name)을 'Support East'로 변경해줘.",
         transform(dx=0.75, rename="Support East"), ["Post"]),
        ("IfcPlate 한 장의 평면 외곽을 삼각형 (1,1), (4,1), (1,3)으로 만들고 세계 Z 1.2m부터 위로 0.1m 돌출해줘.",
         add(body("IfcPlate", [3, 2, 0.1], [1, 1, 1.2], shape="polygon",
                  outline=[[1, 1], [4, 1], [1, 3]])), []),
        ("정사각 단면의 기둥 세 개(IfcColumn)를 새 IfcGroup 'Bay A'에 묶어줘. 직육면체 크기는 각각 "
         "XYZ 0.3×0.3×2.7m, 최소점은 (1,2,0), (3,2,0), (5,2,0). 세 개 모두 L0에도 포함해줘.",
         add(*(body("IfcColumn", [0.3, 0.3, 2.7], [x, 2, 0]) for x in (1, 3, 5)), group="Bay A"), []),
        ("선택한 수납장을 기존 배치 원점 기준으로 세계 Z축을 따라 180도 돌리고, 이어서 세계 X축으로 -2m 이동해줘.",
         transform(-2, rotation_deg=180), ["Cabinet"]),
        ("기존 벽과 별도로 직육면체 난간(IfcRailing) 하나를 추가해줘. 최소점 (2,0,0), 크기 XYZ 4×0.08×1.1m.",
         add(body("IfcRailing", [4, 0.08, 1.1], [2, 0, 0])), []),
        ("직육면체 설비 받침(IfcFooting) 위에 직육면체 기둥(IfcColumn)을 추가해줘. 받침은 최소점 (3,1,0), "
         "XYZ 1×1×0.3m이고 기둥은 최소점 (3.3,1.3,0.3), XYZ 0.4×0.4×2.5m야.",
         add(body("IfcFooting", [1, 1, 0.3], [3, 1, 0]), body("IfcColumn", [0.4, 0.4, 2.5], [3.3, 1.3, 0.3])), []),
        ("선택한 기존 수납장을 세계 Z 방향으로 0.35m 높여줘. 평면 위치, 이름과 회전은 유지해줘.",
         transform(dz=0.35), ["Cabinet"]),
        ("단일 IfcSlab으로 L자 단상을 만들어줘. 평면 꼭짓점 (1,1), (4,1), (4,2), (2,2), (2,4), (1,4)을 "
         "순서대로 연결하고 Z=0에서 위로 0.3m 돌출해줘.",
         add(body("IfcSlab", [3, 3, 0.3], [1, 1, 0], shape="polygon",
                  outline=[[1, 1], [4, 1], [4, 2], [2, 2], [2, 4], [1, 4]])), []),
        ("L1에 직육면체 저장 캐비닛(IfcFurniture) 한 개를 추가해줘. Name은 'Tool Locker', "
         "세계 최소점 (4,5,4), 크기 XYZ 0.8×0.5×1.7m.",
         add(body("IfcFurniture", [0.8, 0.5, 1.7], [4, 5, 4], name="Tool Locker"), storey="L1"), []),
    ]


def fixture(key, *, hostile=False):
    index = int(key[1:])
    flags = (key, index % 3 == 1, index in (10, 20), index % 4 == 0, hostile)
    source = SITE.read_text(encoding="utf-8") + "\nbuild(*" + repr(flags) + ")\n"
    job = sandbox.run_code(source)
    if job["status"] != "succeeded" or job["verification"]["status"] != "passed" or job["warnings"]:
        raise RuntimeError(f"Fixture {key} failed ({job['job_id']}): {job['error']} {job['stderr'][:400]}")
    return job["job_id"], sandbox.read_artifact(job["job_id"], "candidate.ifc"), json.loads(job["stdout"])


def source_hashes():
    return {p.relative_to(ROOT).as_posix(): sha(p.read_bytes()) for p in (
        BUILD, SITE, semantic.BASE, semantic.PROBES / "measure.py", Path(semantic.__file__),
        ROOT / "scripts/sandbox/guest/verify_ifc.py")}


def freeze(suite):
    target = DIRECTORY / suite
    if target.exists():
        raise FileExistsError(f"Refusing to overwrite {target}")
    prefix, tasks = ("H", novel()) if suite == "holdout" else ("V", development())
    staging = DIRECTORY / f"{suite}-{uuid4().hex}"
    staging.mkdir(parents=True)
    manifest = {"suite": suite, "version": 1, "sources": source_hashes(), "cases": {},
                "criteria": CRITERIA, "checker_sha256": semantic.checker_digest()}
    for index, (request, rubric, selection) in enumerate(tasks, 1):
        key = f"{prefix}{index:02d}"
        job_id, data, ids = fixture(key)
        (staging / f"{key}.ifc").write_bytes(data)
        manifest["cases"][key] = {
            "fixture_job_id": job_id, "input_sha256": sha(data), "revision": f"{suite}-v1-{key}",
            "request": request, "conditions": CONDITIONS, "selected_ids": [ids[label] for label in selection],
            "rubric": rubric,
        }
        print(key, job_id, sha(data), flush=True)
    if source_hashes() != manifest["sources"]:
        raise RuntimeError("A source file changed while freezing tasks")
    manifest["frozen_at_utc"] = datetime.now(timezone.utc).isoformat()
    text = json.dumps(manifest, ensure_ascii=False, indent=2, allow_nan=False).encode("utf-8")
    (staging / "manifest.json").write_bytes(text)
    (staging / "manifest.sha256").write_text(sha(text), encoding="ascii")
    staging.rename(target)
    print(target, sha(text), flush=True)


def load_cases(suite):
    folder = DIRECTORY / suite
    raw = (folder / "manifest.json").read_bytes()
    if sha(raw) != (folder / "manifest.sha256").read_text(encoding="ascii"):
        raise ValueError("Frozen acceptance manifest changed")
    data = json.loads(raw)
    if data["suite"] != suite or data["sources"] != source_hashes():
        raise ValueError("Frozen sources changed. Keep the original evaluation and prepare a new test version.")
    cases = {}
    for key, meta in data["cases"].items():
        source = (folder / f"{key}.ifc").read_bytes()
        if sha(source) != meta["input_sha256"]:
            raise ValueError(f"Frozen baseline {key} changed")
        cases[key] = {**meta, "input_ifc": source, "criteria": data["criteria"],
                      "checker_sha256": data["checker_sha256"]}
    return cases


def prepare_cases():
    return load_cases("holdout")


def development_cases():
    return load_cases("development")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--freeze", required=True, choices=["development", "holdout"])
    freeze(parser.parse_args().freeze)
