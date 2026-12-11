"""Exercise the real VM, SQLite and FastAPI on a disposable local application database."""

from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
import json
import os
from pathlib import Path
import sqlite3
import sys
import time
from uuid import uuid4

from fastapi.testclient import TestClient


ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from backend import autonomous_web, sandbox_runner
from backend.main import app
from backend.store import connect, now
from scripts.agent.workbench import copy_workspace


def sha(content):
    return sha256(content).hexdigest()


def expect(response, expected=200):
    if response.status_code != expected:
        raise AssertionError(f"Expected HTTP {expected}, received {response.status_code}: {response.text[:300]}")
    return response


def submit(client, head, guid, dx=1.25):
    body = {"base_revision": head, "command": {"type": "move", "object_id": guid, "dx": dx, "dy": -0.5}}
    response = expect(client.post("/api/agent/projects/demo/move", json=body), 202)
    return response.json()["id"]


def wait(client, job_id):
    deadline = time.monotonic() + 120
    while time.monotonic() < deadline:
        job = expect(client.get("/api/jobs/" + job_id)).json()
        if job["status"] == "completed":
            return job
        if job["status"] != "running" and job["status"] != "queued":
            raise AssertionError(f"Job {job_id}: {job['error']}")
        time.sleep(0.15)
    raise TimeoutError("The direct-edit VM job did not finish")


def proposal(client, head, guid, report):
    job = wait(client, submit(client, head, guid))
    candidate = job["candidate"]
    details = {event["kind"]: event["payload"] for event in job["events"]}
    if not candidate["authorized"] or not all(candidate["checks"].values()) or not job["direct_move"]:
        raise AssertionError("Missing owner scope or independent check")
    report["jobs"].append({"job": job["id"], "candidate": candidate, "runner": details["completed"],
                           "verdict": details["verdict"]})
    return ("/api/agent/candidates/" + candidate["id"],
            {"project_id": "demo", "base_revision": head, "sha256": candidate["sha256"]})


def database_digest(file):
    with sqlite3.connect(file.as_uri() + "?mode=ro", uri=True) as db:
        db.execute("PRAGMA query_only=ON")
        return sha("\n".join(db.iterdump()).encode())


def check_migration(source, directory):
    """Clone the baseline with SQLite backup. Never start the legacy queue on cloned records."""
    workspace = directory / "migration"
    workspace.mkdir()
    os.environ["NEUROBUILD_RUNTIME_DIR"] = str(workspace)
    autonomous_web.check_runtime()
    with sqlite3.connect(source.as_uri() + "?mode=ro", uri=True) as original, connect() as clone:
        original.execute("PRAGMA query_only=ON")
        original.backup(clone)
        before = list(clone.iterdump())
        tables = {row[0] for row in clone.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        clone.execute("BEGIN IMMEDIATE")
        autonomous_web.initialize(clone)
        clone.commit()
        added = {row[0] for row in clone.execute("SELECT name FROM sqlite_master WHERE type='table'")} - tables
        objects = clone.execute("SELECT sql FROM sqlite_master WHERE name IN "
                                "('ifc_jobs','ifc_candidates','ifc_revisions','local_job_owners')").fetchall()
        after = [line for line in clone.iterdump() if line not in {row[0] + ";" for row in objects}]
        if (added != {"ifc_jobs", "ifc_candidates", "ifc_revisions", "local_job_owners"} or before != after
                or clone.execute("PRAGMA integrity_check").fetchone()[0] != "ok"
                or clone.execute("PRAGMA foreign_key_check").fetchone() is not None):
            raise AssertionError("Migration changed original records or failed integrity checks")
        return {"added_tables": sorted(added), "original_tables": len(tables), "existing_dump_identical": True,
                "logical_sha256": sha("\n".join(before).encode()), "source": str(source)}


def browser():
    return TestClient(app, base_url="http://127.0.0.1", raise_server_exceptions=False)


def verify(report):
    # The fixture is generated inside a fresh application DB. Only its VM copy
    # is opened for unit conversion. The host checks hashes and verified JSON.
    with browser() as client:
        expect(client.get("/api/agent/status"))
        src = expect(client.get("/api/projects/demo/revisions/1/ifc")).content
        report["original"] = sha(src)
        imported = sandbox_runner.run_code("""
import ifcopenshell
import ifcopenshell.util.unit
model = ifcopenshell.open('/job/input.ifc')
copy = ifcopenshell.util.unit.convert_file_length_units(model, 'MILLIMETER')
print(ifcopenshell.util.unit.calculate_unit_scale(copy))
copy.write('/work/candidate.ifc')
""", src)
        if imported["status"] != "succeeded" or float(imported["stdout"]) != 0.001:
            raise AssertionError(f"Unit conversion failed {imported['job_id']}")
        content = sandbox_runner.read_artifact(imported["job_id"], "candidate.ifc")
        report["millimetres"] = {"job_id": imported["job_id"], "sha256": sha(content)}
        route = "/api/projects/demo/import?base_revision=1&filename=test.ifc"
        expect(client.post(route, content=b"not an IFC"), 422)
        expect(client.post(route, content=b"x" * (sandbox_runner.MAX_IFC + 1)), 413)
        blank = expect(client.post("/api/projects", json={"name": "Empty fixture"}), 201).json()
        expect(client.post("/api/jobs", json={"project_id": blank["id"], "base_revision": 1,
                                            "mode": "agent", "prompt": "Create a shape"}), 422)
        project = expect(client.post(route, content=content)).json()
        if not project["ifc_native"] or project["ifc_sha256"] != sha(content):
            raise AssertionError("Imported bytes or provenance changed")
        target = next(obj for obj in project["objects"] if obj["movable"])
        guid = target["id"]
        malformed = {"project_id": "demo", "base_revision": 2, "mode": "agent", "prompt": "Move selected",
                     "selected_object_id": "missing"}
        expect(client.post("/api/jobs", json=malformed), 422)
        malformed.pop("selected_object_id")
        expect(client.post("/api/jobs", json={**malformed, "code": "print(1)"}), 422)
        report["input_checks"] = {"malformed_ifc": 422, "binary_over_16MiB": 413, "blank_project": 422,
                                  "missing_guid": 422, "code_field": 422}
        path, decision = proposal(client, 2, guid, report)
        snapshot = expect(client.get(path)).json()
        candidate_bytes = expect(client.get(path + "/ifc")).content
        moved = next(obj for obj in snapshot["objects"] if obj["id"] == guid)
        delta = [round(moved[k] - target[k], 6) for k in ("x", "y", "z")]
        if (delta != [1.25, -0.5, 0.0] or sha(candidate_bytes) != snapshot["ifc_sha256"]
                or snapshot["ifc_sha256"] != decision["sha256"]):
            raise AssertionError("World delta or preview hash differs")
        report["world_delta_m"] = delta
        owner = client.cookies.get(autonomous_web.COOKIE)
        client.cookies.clear()
        expect(client.post(path + "/approve", json=decision), 403)
        expect(client.get(path + "/ifc"), 403)
        client.cookies.set(autonomous_web.COOKIE, owner, path="/api")
        for mismatch in ({"project_id": blank["id"]}, {"base_revision": 1}, {"sha256": "0" * 64}):
            expect(client.post(path + "/approve", json=decision | mismatch), 409)
        # Change only the disposable DB binding, never a runner artifact.
        with connect() as db:
            row = db.execute("SELECT id,scene_sha256 FROM ifc_candidates").fetchone()
            db.execute("UPDATE ifc_candidates SET scene_sha256=? WHERE id=?", ("0" * 64, row["id"]))
        expect(client.post(path + "/approve", json=decision), 409)
        with connect() as db:
            db.execute("UPDATE ifc_candidates SET scene_sha256=? WHERE id=?", (row["scene_sha256"], row["id"]))
            db.execute("""CREATE TRIGGER simulate_fault BEFORE UPDATE ON ifc_candidates
                BEGIN SELECT RAISE(ABORT, 'test fault'); END""")
        expect(client.post(path + "/approve", json=decision), 500)
        if expect(client.get("/api/projects/demo")).json()["revision"] != 2:
            raise AssertionError("Storage rollback did not preserve head")
        with connect() as db:
            db.execute("DROP TRIGGER simulate_fault")
        report["decision_checks"] = {"wrong_owner": 403, "wrong_project": 409, "wrong_head": 409,
                                     "wrong_hash": 409, "tampered_scene_binding": 409, "injected_rollback": True}

    # Restart the app on the same DB while a validated candidate is pending.
    with browser() as client:
        client.cookies.set(autonomous_web.COOKIE, owner, path="/api")
        if expect(client.get(path + "/ifc")).content != candidate_bytes:
            raise AssertionError("Server restart changed pending candidate")
        with ThreadPoolExecutor(max_workers=2) as pool:
            responses = list(pool.map(lambda _: client.post(path + "/approve", json=decision), (0, 1)))
        report["simultaneous_approval"] = sorted(r.status_code for r in responses)
        if report["simultaneous_approval"] != [200, 409]:
            raise AssertionError("Two concurrent approvals did not have a single winner")
        approved = expect(client.get("/api/projects/demo/revisions/3/ifc")).content
        if approved != candidate_bytes or sha(approved) != decision["sha256"]:
            raise AssertionError("The approved revision did not keep the exact candidate")
        report["approved"] = sha(approved)
        expect(client.post(path + "/approve", json=decision), 409)
        route = "/api/projects/demo/import?base_revision=3&filename=approved.ifc"
        again = expect(client.post(route, content=approved)).json()
        if again["objects"] != snapshot["objects"] or again["ifc_sha256"] != sha(approved):
            raise AssertionError("Reimported scene or bytes changed")
        report["reimported"] = again["ifc_sha256"]
        rejected, refusal = proposal(client, 4, guid, report)
        expect(client.post(rejected + "/reject", json=refusal))
        expect(client.post(rejected + "/approve", json=refusal), 409)
        stale, payload = proposal(client, 4, guid, report)
        restored = expect(client.post("/api/agent/projects/demo/revert",
                                      json={"base_revision": 4, "revision": 2})).json()
        expect(client.post(stale + "/approve", json=payload), 409)
        if restored["revision"] != 5 or restored["ifc_sha256"] != sha(content):
            raise AssertionError("Revert did not append the exact historical bytes")
        report["revision_sha256"] = []
        for revision, expected in enumerate([src, content, approved, approved, content], 1):
            raw = expect(client.get(f"/api/projects/demo/revisions/{revision}/ifc")).content
            if raw != expected:
                raise AssertionError(f"Revision {revision} changed")
            report["revision_sha256"].append(sha(raw))
        cancelled = submit(client, 5, guid)
        route = "/api/jobs/" + cancelled
        expect(client.post(route + "/cancel"))
        if expect(client.get(route)).json()["status"] != "cancelled":
            raise AssertionError("Cancellation failed")
        report["cancelled"] = cancelled
        report["decision_checks"].update(rejected=409, stale=409, duplicate=409, pending_after_restart=True)

    with browser() as client:
        client.cookies.set(autonomous_web.COOKIE, owner, path="/api")
        cancelled_job = expect(client.get("/api/jobs/" + cancelled)).json()
        if cancelled_job["status"] != "cancelled" or "candidate" in cancelled_job:
            raise AssertionError("The cancelled job published a candidate")
        with connect() as db:
            report["integrity"] = db.execute("PRAGMA integrity_check").fetchone()[0]
            report["foreign_key_errors"] = len(db.execute("PRAGMA foreign_key_check").fetchall())
        if report["integrity"] != "ok" or report["foreign_key_errors"]:
            raise AssertionError("Invalid SQLite workspace")


def main():
    directory = ROOT / "runtime/autonomous" / ("web-verification-" + uuid4().hex[:12])
    directory.mkdir(parents=True)
    os.environ.update(NEUROBUILD_AUTONOMOUS="1", NEUROBUILD_RUNTIME_DIR=str(directory))
    production = ROOT / "runtime/neurobuild.sqlite3"
    report = {"passed": False, "started": now(), "source": "direct UI edit, real Hyper-V, isolated TestClient",
              "production_before": database_digest(production), "jobs": []}
    print(directory, flush=True)
    try:
        baseline = ROOT.parent / "NeuroBuild_backups/phase2_baseline/runtime/neurobuild.sqlite3"
        if baseline.is_file():
            report["migration"] = check_migration(baseline, directory)
            os.environ["NEUROBUILD_RUNTIME_DIR"] = str(directory)
        verify(report)
        report["backup"] = copy_workspace(directory.name + "-backup")
        os.environ["NEUROBUILD_RUNTIME_DIR"] = str(directory.parent / report["backup"]["workspace"])
        report["restored"] = copy_workspace(directory.name + "-restored")
        if report["backup"]["sqlite_dump_sha256"] != report["restored"]["sqlite_dump_sha256"]:
            raise AssertionError("Backup and restore digests differ")
        os.environ["NEUROBUILD_RUNTIME_DIR"] = str(directory.parent / report["restored"]["workspace"])
        with browser() as client:
            for number, expected in enumerate(report["revision_sha256"], 1):
                if sha(expect(client.get(f"/api/projects/demo/revisions/{number}/ifc")).content) != expected:
                    raise AssertionError(f"Restoring revision {number} changed bytes")
            report["restored"]["verified_history"] = len(report["revision_sha256"])
        report["production_after"] = database_digest(production)
        if report["production_before"] != report["production_after"]:
            raise AssertionError("Production content changed")
        report["passed"] = True
    except Exception as error:
        report["error"] = str(error)
        raise
    finally:
        report["finished"] = now()
        (directory / "result.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
        print("passed", report["passed"])


if __name__ == "__main__":
    main()
