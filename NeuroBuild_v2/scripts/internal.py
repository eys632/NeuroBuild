#!/usr/bin/env python3
"""User-owned internal services: init/start/status/stop; no system service changes."""

import argparse
import fcntl
import json
import os
from pathlib import Path
import secrets
import signal
import subprocess
import sys
import threading
import time

from psycopg.conninfo import make_conninfo

import postgres
from show_runtime_info import merge, read_config, validate_url
from neurobuild.application.projects import ProjectApplication
from neurobuild.infrastructure.artifacts import LocalArtifactStore
from neurobuild.infrastructure.ifc_engine import IfcEngine
from neurobuild.infrastructure.jobs import JobRepository, WorkflowWorker
from neurobuild.infrastructure.local_model import LocalRequirementClient
from neurobuild.infrastructure.operations import Operations
from neurobuild.infrastructure.persistence import PostgresStore
from neurobuild.infrastructure.viewer import ViewerBuilder
from neurobuild.web.auth import OperatorAuth
from neurobuild.web.api import create_app

ROOT = Path(__file__).resolve().parents[1]


def context():
    profile = os.environ.get("NEUROBUILD_PROFILE", "rtx5090")
    if profile not in ("rtx5090", "a100"):
        raise ValueError("Choose an existing runtime profile")
    settings = merge(read_config("common.json"), read_config(profile + ".json"))
    state = Path(os.environ.get("NEUROBUILD_STATE_DIR", str(ROOT / "var"))).resolve()
    if not state.is_relative_to((ROOT / "var").resolve()):
        raise ValueError("Service state must remain in this project's ignored var directory")
    state.mkdir(parents=True, exist_ok=True)
    dsn = make_conninfo(host=str(postgres.SOCKET), port=postgres.PORT, dbname="neurobuild", user=postgres.USER,
                        connect_timeout="5")
    store = PostgresStore(dsn, LocalArtifactStore(state / "artifacts"), os.environ.get("NEUROBUILD_SCHEMA", "neurobuild"))
    repository = JobRepository(store, IfcEngine())
    viewer = ViewerBuilder(LocalArtifactStore(state / "viewers", suffix=".glb"))
    return settings, state, store, repository, viewer


def initialize():
    postgres.initialize()
    postgres.start()
    settings, state, store, repository, viewer = context()
    store.migrate()
    private = state / "private"
    private.mkdir(mode=0o700, exist_ok=True)
    auth_path = private / "operator.json"
    if not auth_path.exists():
        password = os.environ.get("NEUROBUILD_OPERATOR_PASSWORD") or secrets.token_urlsafe(24)
        auth = OperatorAuth.from_password(password)
        for path, content in ((auth_path, json.dumps(auth.export())),
                              (private / "operator-login.txt", password + "\n")):
            fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
            with os.fdopen(fd, "w") as stream:
                stream.write(content)
                stream.flush()
                os.fsync(stream.fileno())
        print("Operator credentials created in the private state directory; values are not printed.")
    else:
        OperatorAuth.load(auth_path)
    print("Internal database, artifact storage, and operator configuration ready.")


def run(component):
    settings, state, store, repository, viewer = context()
    if component == "model":
        if settings["profile"] != "rtx5090":
            raise ValueError("Use the previously documented A100 model launcher on that server; not validated here")
        environment = dict(os.environ, CUDA_VISIBLE_DEVICES="1")
        os.execve(sys.executable, [sys.executable, "-B", str(ROOT / "scripts/rtx_model_server.py")], environment)
    if component == "worker":
        runtime = settings["runtime"]
        model = LocalRequirementClient(settings["network"]["model_server_url"], runtime["served_model_name"],
            timeout=50, max_tokens=runtime["max_tokens"], prompt_path=ROOT / runtime["prompt"],
            protocol=runtime["structured_output_protocol"])
        stop = threading.Event()
        for sig in (signal.SIGTERM, signal.SIGINT):
            signal.signal(sig, lambda *_: stop.set())
        with WorkflowWorker(repository, model, viewer=viewer) as worker:
            print(json.dumps({"event": "WORKER_READY", "profile": settings["profile"]}), flush=True)
            worker.run(stop)
        return
    if component == "api":
        import uvicorn
        port = int(os.environ.get("NEUROBUILD_API_PORT", "8000"))
        if not 1024 <= port <= 65535:
            raise ValueError("Use an unprivileged loopback port")
        origins = (f"http://127.0.0.1:{port}", f"http://localhost:{port}")
        auth = OperatorAuth.load(state / "private/operator.json")
        app = create_app(ProjectApplication(repository), auth, origins=origins,
            web_directory=ROOT / "web/dist", viewer_store=viewer,
            operations=Operations(repository, state, settings))
        uvicorn.run(app, host="127.0.0.1", port=port, access_log=False, proxy_headers=False,
                    limit_concurrency=32, timeout_keep_alive=5, timeout_graceful_shutdown=10)


def identity(pid):
    path = Path(f"/proc/{pid}")
    try:
        if path.stat().st_uid != os.getuid():
            return None
        values = (path / "stat").read_text().rsplit(")", 1)[1].split()
        if values[0] in ("Z", "X", "x"):
            return None
        return int(values[19])
    except (OSError, ValueError, IndexError):
        return None


def manage(action, components):
    _, state, _, _, _ = context()
    directory = state / "run"
    directory.mkdir(mode=0o700, exist_ok=True)
    record = directory / "internal-services.json"
    fd = os.open(directory / "internal-services.lock", os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW, 0o600)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        registry = json.loads(record.read_text()) if record.exists() else {}
        if action == "start":
            postgres.start()
            for name in components:
                item = registry.get(name)
                if item and identity(item["pid"]) == item["start_ticks"]:
                    print(name + ": already running")
                    continue
                logdir = state / "logs"
                logdir.mkdir(mode=0o700, exist_ok=True)
                log = logdir / (name + "-" + time.strftime("%Y%m%d-%H%M%S") + ".log")
                environment = dict(os.environ, CUDA_VISIBLE_DEVICES="", PYTHONNOUSERSITE="1")
                with log.open("xb") as stream:
                    child = subprocess.Popen([sys.executable, "-B", str(Path(__file__).resolve()), "run", name],
                        cwd=ROOT, env=environment, stdin=subprocess.DEVNULL, stdout=stream,
                        stderr=subprocess.STDOUT, start_new_session=True)
                ticks = identity(child.pid)
                if ticks is None:
                    raise RuntimeError("Service exited during startup; inspect its private log")
                registry[name] = {"pid": child.pid, "start_ticks": ticks, "log": str(log.relative_to(state))}
                print(name + ": started")
        elif action == "stop":
            for name in reversed(components):
                item = registry.get(name)
                if not item or identity(item["pid"]) != item["start_ticks"]:
                    print(name + ": not running")
                    continue
                pidfd = os.pidfd_open(item["pid"])
                try:
                    if identity(item["pid"]) == item["start_ticks"]:
                        signal.pidfd_send_signal(pidfd, signal.SIGTERM)
                finally:
                    os.close(pidfd)
                deadline = time.monotonic() + 10
                while identity(item["pid"]) == item["start_ticks"] and time.monotonic() < deadline:
                    time.sleep(0.2)
                print(name + (": stopping; current operation may still be finishing" if identity(item["pid"]) == item["start_ticks"] else ": stopped"))
        for name in components:
            item = registry.get(name)
            print(json.dumps({"service": name, "running": bool(item and identity(item["pid"]) == item["start_ticks"]),
                              "pid": item["pid"] if item else None}))
        temporary = directory / (".services-" + secrets.token_hex(8))
        file = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(file, "w") as stream:
            json.dump(registry, stream)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, record)
    finally:
        os.close(fd)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("init", "start", "stop", "status", "run"))
    parser.add_argument("components", nargs="*", choices=("model", "worker", "api"))
    args = parser.parse_args()
    if args.action == "init":
        initialize()
    elif args.action == "run":
        if len(args.components) != 1:
            parser.error("run requires exactly one component")
        run(args.components[0])
    else:
        manage(args.action, args.components or ["model", "worker", "api"])


if __name__ == "__main__":
    main()
