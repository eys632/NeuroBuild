"""Frozen synthetic trials and independent VM-only requirements checks for Phase 2."""

from __future__ import annotations

import base64
from functools import lru_cache
from hashlib import sha256
import json
from pathlib import Path

from . import sandbox_runner as sandbox


PROBES = Path(__file__).with_name("agent_probes")
ROOF_JOB = "b23670e2-6af4-4618-8d83-857a19610374"
ROOF_HASH = "f0dc1b93ccd95c3ed019b56987d2c7c9e34cf94fd12fbed54c7044ae5c6dd96c"
ROOM_JOB = "f174f6f3-ab4b-44c1-bda4-e748a4467255"
ROOM_HASH = "bc4d17bbd56262a309b168cbfaf6780ca10681ae0275b04a4bd0fe50f4270eca"
ROOF_GUID = "1cy2N7ou9Bvfbw5OKB2BtZ"
REQUESTS = {
    "A": "가로 5m, 세로 4m, 두께 20cm의 바닥을 생성해줘.",
    "B": "선택한 지붕을 X축 방향으로 2m 이동해줘.",
    "C": "모든 외벽에 가로 1.2m, 높이 1m인 창문을 하나씩 만들어줘.",
    "D": "지름 80cm, 높이 45cm인 원기둥 형태의 가구를 만들어줘.",
    "E": "책상 6개를 두 줄로 배치하고 두 줄 사이에 1.2m 통로를 확보해줘.",
}
CONDITIONS = {
    "A": "기존 층에 직육면체 IfcSlab 한 개를 추가합니다. 평면 치수 5×4m, 두께 0.20m입니다.",
    "B": "선택한 기존 지붕만 세계 좌표 X축으로 2m 평행 이동합니다. GlobalId, 회전, 형상과 다른 정보는 보존합니다.",
    "C": "Pset_WallCommon.IsExternal이 참인 벽마다 창문 하나를 만듭니다. 폭 1.2m, 높이 1.0m, 창 하단은 벽 하단에서 0.9m입니다. 창과 개구부를 연결하고 벽에 관통 개구부를 만듭니다. 내벽은 보존합니다.",
    "D": "기존 층에 원기둥 형태 가구 한 개를 배치합니다. 수직 원기둥의 실제 지름은 0.80m, 높이는 0.45m입니다.",
    "E": "책상 한 개는 X방향 1.2m, Y방향 0.6m, 높이 0.75m입니다. 세계좌표의 사용 가능 범위는 X=0.3~9.7m, Y=0.3~6.7m, 바닥 Z=0m입니다. 각 줄은 X축과 평행하며 3개씩 두 줄입니다. 책상 가장자리 사이 통로 폭은 최소 1.2m입니다.",
}
CRITERIA = {
    "common": "합성 입력 SHA-256, 기존 IFC4 루트 레코드 보존, Phase 1 구조·형상 검증. 거리 허용오차 0.01m.",
    "A": "추가 IfcSlab 1개, 5×4×0.2m, 체적 4±0.08㎥, 원래 층에 포함.",
    "B": "GUID·다른 루트 정보 동일. 세계 배치 및 모든 메시 정점 +[2,0,0]m, 회전 행렬 오차 1e-6.",
    "C": "외벽 4개에 고유한 IfcWindow와 IfcOpeningElement가 각각 하나, void/fill 관계. 내벽 개구부 0. 창·개구부 크기와 하단, 벽 중심면 범위, 관통 9지점과 주변 재료 2지점, 제거체적 0.24±0.006㎥.",
    "D": "가구 1개, 세계축 직경과 높이. 원형 윤곽 정점 ≥12, 반경 0.4±0.015m, 면적 오차 0.016㎡, 원기둥 체적 오차 0.007㎥, 기존 층에 포함.",
    "E": "책상 가구 6개, 지정 실치수 및 바닥 높이. 각 행 중심 Y 편차 ≤0.01m. 두 줄의 가장자리 간격 ≥1.2m, 충돌 없음, 전체 책상 외곽이 시험 경계 안에 포함. 경계 산술 오차 1e-6m.",
}


def _digest(data: bytes) -> str:
    return sha256(data).hexdigest()


@lru_cache(maxsize=1)
def _room() -> bytes:
    try:
        data = sandbox.read_artifact(ROOM_JOB, "candidate.ifc")
    except FileNotFoundError:
        source = (PROBES / "room_fixture.py").read_text(encoding="utf-8")
        job = sandbox.run_code(source)
        data = sandbox.read_artifact(job["job_id"], "candidate.ifc")
    if _digest(data) != ROOM_HASH:
        raise ValueError("Synthetic room differs from the pinned trial fixture")
    return data


def prepare_cases() -> dict[str, dict]:
    """Only reviewed synthetic inputs can enter the experiment, regardless of web/CLI input."""
    roof = sandbox.read_artifact(ROOF_JOB, "candidate.ifc")
    if _digest(roof) != ROOF_HASH:
        raise ValueError("Phase 1 synthetic roof differs from frozen revision")
    room = _room()
    rubric = (PROBES / "requirements.py").read_bytes()
    return {
        letter: {
            "request": request, "input_ifc": room if letter in ("C", "E") else roof,
            "revision": "synthetic-room-v1" if letter in ("C", "E") else "phase1-synthetic-roof-v1",
            "input_sha256": ROOM_HASH if letter in ("C", "E") else ROOF_HASH,
            "selected_ids": [ROOF_GUID] if letter == "B" else [], "conditions": CONDITIONS[letter],
            "criteria": [CRITERIA["common"], CRITERIA[letter]], "checker_sha256": _digest(rubric),
        } for letter, request in REQUESTS.items()
    }


def validate_case(letter: str, case: dict, candidate: bytes) -> dict:
    if letter not in REQUESTS:
        raise ValueError("Unknown trial")
    expected = ROOM_HASH if letter in ("C", "E") else ROOF_HASH
    original = case["input_ifc"]
    if _digest(original) != expected or case["input_sha256"] != expected:
        raise ValueError("Baseline mismatch for synthetic trial")
    probe = (PROBES / "requirements.py").read_bytes()
    if _digest(probe) != case["checker_sha256"]:
        raise ValueError("Requirements checker changed after trial preparation")
    source = probe.decode("utf-8") + "\nevaluate(" + ", ".join(map(repr, (
        letter, base64.b64encode(original).decode("ascii"), ROOF_GUID,
    ))) + ")\n"
    job = sandbox.run_code(source, candidate)
    common = {"checker_job_id": job["job_id"], "checker_sha256": _digest(probe),
              "checker_duration_ms": job["duration_ms"], "checks": {}, "measurements": {}, "passed": False}
    if job["status"] != "succeeded" or job["verification"]["status"] != "passed":
        return {**common, "evaluation_error": job.get("error") or job.get("stderr") or job["verification"]["detail"]}
    prefix = "NB_REQUIREMENTS="
    reports = [line[len(prefix):] for line in job["stdout"].splitlines() if line.startswith(prefix)]
    if len(reports) != 1:
        raise ValueError("Requirements checker did not produce one measured report")
    result = json.loads(reports[0])
    checks = result.get("checks")
    if (not isinstance(checks, dict) or not checks or any(type(v) is not bool for v in checks.values())
            or type(result.get("passed")) is not bool or result["passed"] != all(checks.values())
            or not isinstance(result.get("measurements"), dict)
            or result["input_sha256"] != expected or result["candidate_sha256"] != _digest(candidate)
            or sandbox.read_artifact(job["job_id"], "candidate.ifc") != candidate):
        raise ValueError("Requirements evidence or candidate identity is inconsistent")
    return {**common, **result}
