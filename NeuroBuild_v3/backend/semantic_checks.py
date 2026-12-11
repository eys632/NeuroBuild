"""Independent, revision-bound checking for local natural language and frozen lab tasks.

Web callers supply only the request, selection and immutable input revision. Only
trusted operators supply rubrics (e.g. direct edit or a frozen holdout task).
The host treats IFCs as opaque bytes. Geometry and relationship checks run in a
new guest job, followed by the Phase 1 checker on the identical candidate.
"""

import base64
import hashlib
import json
from pathlib import Path
import re
import zlib

from . import sandbox_runner as sandbox


PROBES = Path(__file__).with_name("quality_probes")
BASE = PROBES.parent / "agent_probes" / "requirements.py"
METER = r"(\d{1,4}(?:\.\d{1,6})?)(mm|cm|m|밀리미터|센티미터|미터)"
UNITS = {"mm": 0.001, "밀리미터": 0.001, "cm": 0.01, "센티미터": 0.01, "m": 1, "미터": 1}
CLASSES = {"바닥": "IfcSlab", "슬래브": "IfcSlab", "기둥": "IfcColumn", "보": "IfcBeam",
           "벽": "IfcWall", "가구": "IfcFurniture", "지붕": "IfcRoof", "벽체": "IfcWall"}
NOUN = "(" + "|".join(CLASSES) + ")"
CREATE_VERB = r"(?:을|를)?(?:하나|한개)?(?:생성|추가|배치|만들어)(?:해|해주|주)?(?:줘|주세요|세요|해줘|해 주세요)?"
BOX = re.compile(rf"(?:가로|너비|폭){METER}(?:세로|깊이){METER}(?:두께|높이){METER}"
                 rf"(?:의|인)?(?:직육면체(?:형태의)?)?{NOUN}{CREATE_VERB}")
CIRCLE = re.compile(rf"(?:지름|직경){METER}높이{METER}(?:의|인)?원기둥(?:형태의|형)?{NOUN}{CREATE_VERB}")
MOVE = re.compile(rf"선택(?:한|된)({NOUN}|객체)(?:을|를)?(?:세계(?:좌표)?)?"
                  rf"([+-]?)([xyz])(?:축)?(?:방향)?(?:으로|로)?([+-]?){METER}(?:만큼)?(?:평행)?이동(?:해줘|해주세요|시켜줘)")


def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def checker_source() -> bytes:
    return BASE.read_bytes() + b"\n\n" + (PROBES / "measure.py").read_bytes()


def checker_digest() -> str:
    return sha(checker_source())


def metres(value: str, unit: str) -> float:
    return round(float(value) * UNITS[unit], 9)


def parse_request(request: str, selected_ids=()) -> dict | None:
    """Accept the entire phrase or defer it. Never salvage a partial instruction."""
    if not isinstance(request, str) or len(request) > 2000:
        return None
    phrase = re.sub(r"\s+|(?<!\d),|,(?!\d)", "", request.strip().lower().rstrip(".!"))
    move = MOVE.fullmatch(phrase)
    if move and len(selected_ids) == 1:
        noun, _, axis_sign, axis, sign, amount, unit = move.groups()
        if axis_sign and sign:
            return None
        length = metres(amount, unit)
        if not 0.001 <= length <= 1000:
            return None
        delta = [0.0, 0.0, 0.0]
        delta["xyz".index(axis)] = -length if "-" in (axis_sign, sign) else length
        return {"action": "transform", "ifc_class": CLASSES.get(noun), "delta": delta, "rotation_deg": 0.0}
    box, circle = BOX.fullmatch(phrase), CIRCLE.fullmatch(phrase)
    if box:
        dx, ux, dy, uy, dz, uz, noun = box.groups()
        size = [metres(dx, ux), metres(dy, uy), metres(dz, uz)]
    elif circle:
        diameter, ud, dz, uz, noun = circle.groups()
        size = [metres(diameter, ud)] * 2 + [metres(dz, uz)]
    else:
        return None
    if not all(0.01 <= length <= 1000 for length in size):
        return None
    return {"action": "add", "products": [{"ifc_class": CLASSES[noun], "size": size,
                                           "shape": "box" if box else "circle"}]}


def validate(case: dict, candidate: bytes) -> dict:
    data = case["input_ifc"]
    source = checker_source()
    checked = {"checker_sha256": sha(source), "input_sha256": sha(data), "candidate_sha256": sha(candidate),
               "checker_job_id": None, "checker_duration_ms": 0, "passed": False, "unverified": [],
               "measurements": {}, "checks": {}}
    if not 0 < len(data) <= sandbox.MAX_IFC or not 0 < len(candidate) <= sandbox.MAX_IFC:
        return {**checked, "evaluation_error": "IFC size outside the Phase 1 contract"}
    if checked["input_sha256"] != case["input_sha256"]:
        return {**checked, "evaluation_error": "Source revision hash mismatch"}
    if case.get("checker_sha256", checked["checker_sha256"]) != checked["checker_sha256"]:
        return {**checked, "evaluation_error": "Independent checker differs from the frozen version"}
    selected = case.get("selected_ids", [])
    if not isinstance(selected, (list, tuple)) or len(selected) > 16 or any(
        not isinstance(x, str) or not re.fullmatch(r"[0-3][0-9A-Za-z_$]{21}", x) for x in selected
    ):
        return {**checked, "unverified": ["잘못된 선택 객체 ID입니다."]}
    rule = case.get("rubric") or parse_request(case["request"], selected)
    if not rule:
        return {**checked, "unverified": ["요청의 모든 조건을 독립 검사할 수 없습니다. 객체, 치수, 방향, 단위를 확인해 주세요."]}
    payload = {"selected": list(selected), "rule": rule,
               "original": base64.b64encode(zlib.compress(data)).decode("ascii")}
    serialized = json.dumps(payload, separators=(",", ":"), ensure_ascii=True, allow_nan=False)
    code = source.decode("utf-8") + "\nmeasure(json.loads(" + repr(serialized) + "))\n"
    if len(code.encode("utf-8")) > sandbox.MAX_CODE:
        return {**checked, "unverified": ["원본 IFC와 검사 명세가 게스트 비교 작업의 크기 제한을 초과했습니다."]}
    job = sandbox.run_code(code, candidate)
    checked.update(checker_job_id=job["job_id"], checker_duration_ms=job["duration_ms"])
    if job["status"] != "succeeded" or job["verification"]["status"] != "passed":
        error = job.get("error") or job.get("stderr") or job["verification"].get("detail")
        return {**checked, "evaluation_error": (error or "Guest checker failed")[:1000]}
    if job.get("warnings"):
        return {**checked, "unverified": ["모든 객체의 표시 메시를 확인할 수 없습니다."]}
    try:
        report = json.loads(job["stdout"])
        checks = report["checks"]
        if (not isinstance(checks, dict) or not checks or len(checks) > 200
                or any(type(value) is not bool for value in checks.values())
                or report["input_sha256"] != checked["input_sha256"]
                or report["candidate_sha256"] != checked["candidate_sha256"]
                or not isinstance(report["measurements"], dict)
                or sandbox.read_artifact(job["job_id"], "candidate.ifc") != candidate):
            raise ValueError("Mismatched semantic checker result")
        json.dumps(report, allow_nan=False)
    except (TypeError, KeyError, ValueError, OSError, RecursionError) as error:
        return {**checked, "evaluation_error": f"Invalid guest evidence: {type(error).__name__}"}
    return {**checked, "passed": all(checks.values()), "checks": checks, "measurements": report["measurements"]}
