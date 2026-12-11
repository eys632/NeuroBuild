"""Loopback test server with a temporary app DB and the real sandbox transport."""

import os
from pathlib import Path
import socket
import sys

import uvicorn

PROJECT = Path(__file__).resolve().parents[2]
work = Path(sys.argv[1]).resolve(strict=True)
if sys.argv[2:] not in ([], ["--studio"], ["--legacy"]):
    raise ValueError("Unknown test server mode.")
workbench = bool(sys.argv[2:])
expected = PROJECT / ("runtime/autonomous" if workbench else "runtime/sandbox/viewer-checks")
if work.parent != expected or not work.name.startswith("web-" if workbench else "run-"):
    raise ValueError("Use a new project-local test directory.")
if (work / "app-runtime").exists():
    raise ValueError("Test server requires an unused temporary database.")
os.environ["NEUROBUILD_AUTONOMOUS"] = "1" if sys.argv[2:] == ["--studio"] else "0"
os.environ["NEUROBUILD_RUNTIME_DIR"] = str(work / "app-runtime")
sys.path.insert(0, str(PROJECT))

from backend.main import app  # noqa: E402

with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as listener:
    listener.bind(("127.0.0.1", 0))
    listener.listen()
    port = listener.getsockname()[1]
    print(f"VIEWER_CHECK_PORT={port}", flush=True)
    uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning")).run(sockets=[listener])
