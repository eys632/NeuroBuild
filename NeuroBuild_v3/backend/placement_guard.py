"""Supplementary web-only checks of free placements in the independent guest scene."""
import json
from pathlib import Path

from . import sandbox_runner, semantic_checks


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
            if all(min(hi[i],end[i])-max(lo[i],start[i]) > 0.0001 for i in range(3)):
                collisions.append(dict(added=item["id"], low=lo, high=hi, existing=other["id"],
                                       occupied_min=start, occupied_max=end))
                if len(collisions) == 4:
                    return collisions
    return collisions


def validate(case, candidate):
    verdict = semantic_checks.validate(case, candidate)
    if not verdict["passed"]:
        return verdict
    rule = semantic_checks.parse_request(case["request"],case["selected_ids"])
    if not rule or rule["action"] != "add":
        return verdict
    try:
        added = {obj["guid"] for obj in verdict["measurements"]["new_objects"]}
        scene = json.loads(sandbox_runner.read_artifact(verdict["checker_job_id"],"scene.json"))
        if not added or scene["warnings"]:
            raise ValueError("Incomplete placement evidence")
        conflicts = overlaps(scene["objects"],added)
    except (ValueError,KeyError,OSError,TypeError):
        return dict(verdict,passed=False,unverified=["독립 메시에서 새 객체와 기존 객체의 배치 범위를 확인할 수 없습니다."])
    verdict["placement_sha256"] = semantic_checks.sha(Path(__file__).read_bytes())
    verdict["measurements"]["overlapping_bounds_m"] = conflicts
    verdict["checks"]["free_placement_has_clear_world_bounds"] = not conflicts
    if conflicts:
        verdict["passed"] = False
    return verdict
