"""Launch the local workbench on a project-private application DB."""

import argparse
from contextlib import closing
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import sqlite3
import sys
from threading import Event, Thread
from uuid import uuid4

import uvicorn


ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from backend import autonomous_web
from backend.model_gateway import gateway
from backend.store import frontend_dir


def logical_digest(db):
    result = sha256()
    for line in db.iterdump():
        result.update(line.encode())
        result.update(b"\n")
    return result.hexdigest()


def copy_workspace(name):
    """Copy only a quiescent workbench database, never replace any directory."""
    if not autonomous_web.enabled() or not re.fullmatch("[a-zA-Z0-9][a-zA-Z0-9_-]{0,63}", name):
        raise ValueError("Specify a new workspace name under runtime/autonomous.")
    autonomous_web.check_runtime()
    source = ROOT / os.environ["NEUROBUILD_RUNTIME_DIR"] / "neurobuild.sqlite3"
    if not source.is_file():
        raise ValueError("The source workspace database does not exist.")
    destination = ROOT / "runtime/autonomous" / name
    if destination.resolve() != destination or destination.exists():
        raise ValueError("Use a fresh, non-existing workspace name.")
    with autonomous_web.service_lock(), closing(sqlite3.connect(source.as_uri() + "?mode=ro", uri=True)) as original:
        original.execute("PRAGMA query_only=ON")
        original.execute("BEGIN")
        if not original.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='ifc_jobs'").fetchone():
            raise ValueError("The source is not an IFC workbench.")
        if original.execute("SELECT 1 FROM jobs WHERE status IN ('running','queued')").fetchone():
            raise ValueError("Resolve active requests before copying the workspace.")
        destination.mkdir()
        staged = destination / "snapshot.partial"
        with closing(sqlite3.connect(staged)) as clone:
            original.backup(clone)
            digest = logical_digest(clone)
            if (digest != logical_digest(original)
                    or clone.execute("PRAGMA integrity_check").fetchone()[0] != "ok"
                    or clone.execute("PRAGMA foreign_key_check").fetchone() is not None):
                raise ValueError("The database copy failed verification.")
            revisions = clone.execute("SELECT count(*) FROM project_revisions").fetchone()[0]
            pending = clone.execute("SELECT count(*) FROM ifc_candidates WHERE status='pending'").fetchone()[0]
        staged.rename(destination / "neurobuild.sqlite3")
    return {"workspace": name, "revisions": revisions, "pending_rows": pending,
            "sqlite_dump_sha256": digest, "integrity": "ok", "foreign_key_errors": 0}


def serve(location, port):
    """Accept shutdown requests from the local CLI only, even without a console."""
    previous = set(location.glob("stop-*.request"))
    server = uvicorn.Server(uvicorn.Config("backend.main:app", host="127.0.0.1", port=port, access_log=False))
    done = Event()

    def watch():
        while not done.wait(0.5):
            if server.started and any(path not in previous for path in location.glob("stop-*.request")):
                server.should_exit = True
                return

    watcher = Thread(target=watch, name="local-shutdown", daemon=True)
    watcher.start()
    try:
        server.run()
    finally:
        done.set()
        watcher.join(timeout=1)
    return 0 if server.started else 1


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=8081)
    parser.add_argument("--workspace", default="studio", help="Directory name within runtime/autonomous")
    parser.add_argument("--design", default=os.getenv("NEUROBUILD_DESIGN_MODEL") or "qwen3-coder:30b")
    parser.add_argument("--review", default=os.getenv("NEUROBUILD_REVIEW_MODEL") or "qwen3:4b")
    action = parser.add_mutually_exclusive_group()
    action.add_argument("--check", action="store_true", help="Probe configured models and guest, then exit.")
    action.add_argument("--copy-to", metavar="NAME", help="Verified SQLite copy of a stopped workspace to a fresh name.")
    action.add_argument("--stop", action="store_true", help="Ask the local workbench for this workspace to shut down.")
    args = parser.parse_args()
    if not 1 <= args.port <= 65535 or not re.fullmatch("[a-zA-Z0-9][a-zA-Z0-9_-]{0,63}", args.workspace):
        parser.error("Supply a valid TCP port and a simple workspace name.")
    location = ROOT / "runtime/autonomous" / args.workspace
    os.environ.update(NEUROBUILD_RUNTIME_DIR=str(location), NEUROBUILD_AUTONOMOUS="1",
                      NEUROBUILD_DESIGN_MODEL=args.design, NEUROBUILD_REVIEW_MODEL=args.review)
    autonomous_web.check_runtime()
    if args.stop:
        if not (location / "workbench.lock").is_file():
            parser.error("No workbench here.")
        try:
            with autonomous_web.service_lock():
                parser.error("The workspace is already stopped.")
        except RuntimeError as exc:
            if getattr(exc.__cause__, "sqlite_errorcode", None) != sqlite3.SQLITE_BUSY:
                raise
        (location / f"stop-{uuid4().hex}.request").touch(exist_ok=False)
        print("Shutdown requested. Wait for the web process to exit.")
        return 0
    if args.copy_to:
        try:
            report = copy_workspace(args.copy_to)
        except (RuntimeError, ValueError, OSError, sqlite3.Error) as exc:
            parser.error(str(exc))
        print(json.dumps(report, indent=2))
        return 0
    if args.check:
        from backend.autonomous_agent import check_isolation
        models = gateway.models(gateway.inventory())
        try:
            isolation = check_isolation()
        except (ValueError, RuntimeError, OSError, KeyError) as exc:
            isolation = {"error": str(exc)[:250]}
        built = (frontend_dir() / "index.html").is_file()
        print(json.dumps({"directory": str(location), "frontend_built": built, "models": models,
                          "isolation": isolation}, ensure_ascii=False, indent=2))
        return 0 if built and all(m["available"] for m in models) and "error" not in isolation else 1
    if not (frontend_dir() / "index.html").is_file():
        parser.error(f"Build {frontend_dir()} first. See docs/autonomous/OPERATIONS.md.")
    print(f"IFC workspace {location}   http://127.0.0.1:{args.port}/", flush=True)
    return serve(location, args.port)


if __name__ == "__main__":
    raise SystemExit(main())
