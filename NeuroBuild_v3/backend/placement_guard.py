"""Supplementary web-only checks against independently measured world geometry."""
import json
import math
from pathlib import Path
import re
from uuid import UUID

from . import contract_validation, sandbox_runner, semantic_checks


TOL_M = 0.0001

# The original IFC stays opaque on the host. Elevation alone can be absent or
# relative to a parent. Measure the world origin of the actual placement chain.
# Re-emit the exact original bytes for the independent Phase 1 verification.
STOREY_PROBE = """
from hashlib import sha256
import json
from pathlib import Path
import ifcopenshell
import ifcopenshell.util.placement as placement
import ifcopenshell.util.unit as unit
import numpy as np

path = Path("/job/input.ifc")
data = path.read_bytes()
model = ifcopenshell.open(str(path), readonly=True)
level, = model.by_type("IfcBuildingStorey")
project, = model.by_type("IfcProject")
if sum(u.UnitType == "LENGTHUNIT" for u in project.UnitsInContext.Units
       if hasattr(u, "UnitType")) != 1:
    raise ValueError("Missing or ambiguous length units")
scale = unit.calculate_unit_scale(model)
position = level.ObjectPlacement
seen = set()
while position is not None:
    if (not position.is_a("IfcLocalPlacement") or position.id() in seen
            or len(seen) >= 64 or not position.RelativePlacement.is_a("IfcAxis2Placement3D")):
        raise ValueError("Unsupported placement chain")
    seen.add(position.id())
    position = position.PlacementRelTo
if not np.isfinite(scale) or scale <= 0:
    raise ValueError("No unique spatial datum")
basis = "storey_placement"
if seen:
    world = placement.get_local_placement(level.ObjectPlacement)
else:
    # A conceptual free placement needs an explicit datum even in a minimal
    # model with no storey coordinates. Use only a unique unambiguous model
    # origin, never override a real elevation, parent offset or map conversion.
    context, = [c for c in project.RepresentationContexts
                if c.is_a() == "IfcGeometricRepresentationContext" and c.ContextType == "Model"
                and c.CoordinateSpaceDimension == 3]
    if level.Elevation is not None or getattr(context, "HasCoordinateOperation", ()):
        raise ValueError("Unknown vertical reference")
    world = placement.get_axis2placement(context.WorldCoordinateSystem)
    for item in model.by_type("IfcSite") + model.by_type("IfcBuilding"):
        if item.ObjectPlacement and not np.allclose(placement.get_local_placement(item.ObjectPlacement),
                                                   np.eye(4),atol=1e-8,rtol=0):
            raise ValueError("Parent coordinate system is not the project origin")
    if not np.allclose(world, np.eye(4), atol=1e-8, rtol=0):
        raise ValueError("Ambiguous origin")
    basis = "model_origin_assumption"
if not np.isfinite(world).all() or not np.allclose(world[:3,2], [0,0,1], atol=1e-7, rtol=0):
    raise ValueError("Non-horizontal or unknown storey")
print(json.dumps({"input_sha256":sha256(data).hexdigest(), "storey_world_z_m":float(world[2,3]*scale),
                  "height_basis":basis},
                 allow_nan=False, separators=(",",":")))
Path("/work/candidate.ifc").write_bytes(data)
"""


def _coordinate(value):
    return type(value) in (int, float) and abs(value) <= 1e9 and math.isfinite(value)


def storey_evidence_valid(verdict):
    """Check the recorded free-addition evidence without a new guest job at approval."""
    try:
        m = verdict["measurements"]
        probe = m["storey_probe_job_id"]
        item, = m["new_objects"]
        low, level = item["min_m"], m["storey_world_z_m"]
        return (verdict["checks"]["free_placement_at_storey_height"] is True
                and isinstance(probe, str) and str(UUID(probe)) == probe and probe != verdict["checker_job_id"]
                and re.fullmatch("[0-9a-f]{64}", m["storey_probe_input_sha256"]) is not None
                and m["storey_probe_input_sha256"] == verdict["input_sha256"]
                and type(m["new_element_count"]) is int and m["new_element_count"] == 1
                and isinstance(low, list) and len(low) == 3 and all(_coordinate(x) for x in low)
                and _coordinate(level) and abs(low[2]-level) <= TOL_M
                and (m["height_basis"] == "storey_placement" or
                     (m["height_basis"] == "model_origin_assumption" and abs(level) <= TOL_M)))
    except (ValueError, TypeError, KeyError):
        return False


def _measure_storey(case, verdict, scene):
    data = case["input_ifc"]
    job = sandbox_runner.run_code(STOREY_PROBE, data)
    if (job["status"] != "succeeded" or job["verification"]["status"] != "passed" or job["warnings"]
            or sandbox_runner.read_artifact(job["job_id"], "candidate.ifc") != data):
        raise ValueError("Unverified storey probe")
    result = json.loads(job["stdout"])
    if (not isinstance(result, dict) or set(result) != {"input_sha256", "storey_world_z_m","height_basis"}
            or result["input_sha256"] != case["input_sha256"] or result["input_sha256"] != verdict["input_sha256"]
            or not _coordinate(result["storey_world_z_m"])):
        raise ValueError("Unbound storey measurement")
    m = verdict["measurements"]
    item, = m["new_objects"]
    actual, = [o["z"] for o in scene["objects"] if o["id"] == item["guid"]]
    if not _coordinate(actual) or abs(item["min_m"][2] - actual) > 1e-6:
        raise ValueError("Independent bounds disagree")
    level = result["storey_world_z_m"]
    m.update(storey_world_z_m=level, storey_probe_job_id=job["job_id"], height_basis=result["height_basis"],
             storey_probe_input_sha256=result["input_sha256"], storey_offset_m=round(actual-level, 9))
    verdict["checks"]["free_placement_at_storey_height"] = (
        abs(actual-level) <= TOL_M and abs(item["min_m"][2]-level) <= TOL_M)
    if verdict["checks"]["free_placement_at_storey_height"] and not storey_evidence_valid(verdict):
        raise ValueError("Incomplete storey evidence")


def bounds(item):
    half_x, half_y = item["width"]/2, item["depth"]/2
    return ([item["x"]-half_x,item["y"]-half_y,item["z"]],
            [item["x"]+half_x,item["y"]+half_y,item["z"]+item["height"]])


def overlaps(objects, added):
    found = {obj["id"] for obj in objects}
    if len(found) != len(objects) or not added <= found:
        raise ValueError("Incomplete independent geometry")
    collisions = []
    for item in objects:
        if item["id"] not in added:
            continue
        lo, hi = bounds(item)
        for other in objects:
            if item["id"] == other["id"]:
                continue
            start, end = bounds(other)
            if all(min(hi[i],end[i])-max(lo[i],start[i]) > TOL_M for i in range(3)):
                collisions.append(dict(added=item["id"], low=lo, high=hi, existing=other["id"],
                                       occupied_min=start, occupied_max=end))
                if len(collisions) == 4:
                    return collisions
    return collisions


def validate(case, candidate):
    dynamic = case.get("derive_contract") or "contract" in case
    verifier = contract_validation if dynamic else semantic_checks
    verdict = verifier.validate(case, candidate)
    if not verdict["passed"]:
        return verdict
    rule = case["contract"]["rule"] if dynamic else semantic_checks.parse_request(case["request"],case["selected_ids"])
    if not rule or rule.get("action") not in ("add", "transform"):
        return dict(verdict, passed=False, unverified=["배치 검사 대상이 확정되지 않았습니다."])
    try:
        if rule["action"] == "transform":
            change, = verdict["measurements"]["changes"]
            if list(case["selected_ids"]) != [change["guid"]]:
                raise ValueError("Selection differs from measured change")
            targets = {change["guid"]}
        else:
            targets = {obj["guid"] for obj in verdict["measurements"]["new_objects"]}
        scene = json.loads(sandbox_runner.read_artifact(verdict["checker_job_id"],"scene.json"))
        if not targets or scene["warnings"]:
            raise ValueError("Incomplete placement evidence")
        conflicts = overlaps(scene["objects"],targets)
    except (ValueError,KeyError,OSError,TypeError):
        return dict(verdict,passed=False,unverified=["독립 메시에서 새 객체와 기존 객체의 배치 범위를 확인할 수 없습니다."])
    verdict["placement_sha256"] = semantic_checks.sha(Path(__file__).read_bytes())
    verdict["measurements"]["overlapping_bounds_m"] = conflicts
    verdict["checks"]["free_placement_has_clear_world_bounds"] = not conflicts
    if not dynamic and rule["action"] == "add":
        try:
            _measure_storey(case, verdict, scene)
        except (ValueError, TypeError, KeyError, IndexError, OSError, RecursionError, sandbox_runner.SandboxError):
            verdict["checks"]["free_placement_at_storey_height"] = False
            return dict(verdict, passed=False, unverified=["기준 IFC의 단일 층 월드 높이와 새 객체의 최저점을 확인할 수 없습니다."])
    verdict["passed"] = all(check is True for check in verdict["checks"].values())
    return verdict
