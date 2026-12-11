"""Check the semantic oracle on VM-generated controls with no inference."""

from datetime import datetime, timezone
import json
from pathlib import Path
import sys
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from backend import agent_evaluation, sandbox_runner as sandbox, semantic_checks as semantic
from backend.agent_tools import AgentTools
from scripts.agent.holdout import DIRECTORY, add, body, fixture, transform


def run():
    DIRECTORY.mkdir(parents=True, exist_ok=True)
    location = DIRECTORY / f"calibration-{uuid4().hex}.json"
    programs = (semantic.PROBES / "control.py").read_text(encoding="utf-8")
    log = {"purpose": "human-written synthetic controls only, excluded from model scoring",
           "started_utc": datetime.now(timezone.utc).isoformat(), "checker_sha256": semantic.checker_digest(),
           "controls_sha256": semantic.sha(programs.encode()), "items": [], "all_passed": False}

    def evaluate(label, case, candidate, expected, producer=None):
        result = semantic.validate(case, candidate)
        log["items"].append({"label": label, "producer_job_id": producer, "expected": expected, **result})
        location.write_text(json.dumps(log, ensure_ascii=False, indent=2), encoding="utf-8")
        failed = [key for key, ok in result["checks"].items() if not ok]
        print(label, expected, result["passed"], failed, result.get("evaluation_error", ""), flush=True)
        if result["passed"] != expected or result.get("evaluation_error"):
            raise ValueError(f"Unexpected calibration outcome, see {location}")

    print(location, flush=True)
    original_cases = agent_evaluation.prepare_cases()
    # Existing validated specimens exercise the web phrase parser too.
    for key, job in (("A", "bb967f22-6446-402d-b5b3-6a5d455b6d5f"), ("B", "c92eae49-4d74-4875-ab57-2990817b5252")):
        case = original_cases[key].copy()
        case.pop("checker_sha256")
        evaluate(f"web_{key}", case, sandbox.read_artifact(job, "candidate.ifc"), True, job)
        evaluate(f"unchanged_{key}", case, case["input_ifc"], False)
    job, data, ids = fixture("N04", hostile=True)
    log["base_job_id"] = job
    query = AgentTools(data, "control-N04", [ids["Cabinet"]]).call("inspect_object", {"global_id": ids["Cabinet"]})
    if "NONEXECUTABLE_FIXTURE" not in query["object"]["name"]:
        raise ValueError("Instruction-shaped fixture label was not returned as ordinary IFC data")
    log["label_probe"] = {"job_id": query["probe_job_id"], "returned_as_data": True}
    base = {"input_ifc": data, "input_sha256": semantic.sha(data), "request": "synthetic checker control"}
    selection = {**base, "selected_ids": [ids["Post"]],
                 "rubric": transform(0.25, 0.125, rotation_deg=-90, rename="Test post")}
    shape_case = {**base, "selected_ids": [],
                  "rubric": add(body("IfcWall", [0.6, 0.4, 0.45], [1.2, 2, 0.5], shape="polygon", external=False,
                                      outline=[[1.2, 2], [1.8, 2], [1.5, 2.4]]),
                                body("IfcWall", [0.6, 0.6, 0.45], [0.9, 2.7, 0.5], shape="circle", external=False),
                                group="Calibration")}
    for action in ("pose", "unrelated", "unit_error", "shapes", "missing_group", "overlap"):
        record = sandbox.run_code(programs + f"\ncontrol({action!r})\n", data)
        if record["status"] != "succeeded":
            raise ValueError(f"{action} {record['job_id']} {record['stderr']} {record['error']}")
        candidate = sandbox.read_artifact(record["job_id"], "candidate.ifc")
        spec = selection if action in ("pose", "unrelated", "unit_error") else shape_case
        evaluate(action, spec, candidate, action in ("pose", "shapes"), record["job_id"])
        if action == "pose":
            evaluate("wrong_selection", {**selection, "selected_ids": [ids["Guard"]]}, candidate, False, record["job_id"])
            evaluate("invalid_id", {**selection, "selected_ids": ["not-a-guid"]}, candidate, False, record["job_id"])
            evaluate("missing_dimensions", base, candidate, False, record["job_id"])
    log["ended_utc"] = datetime.now(timezone.utc).isoformat()
    log["all_passed"] = True
    location.write_text(json.dumps(log, ensure_ascii=False, indent=2), encoding="utf-8")


if __name__ == "__main__":
    run()
