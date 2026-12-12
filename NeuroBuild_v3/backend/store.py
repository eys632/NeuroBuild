import os
import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path


ROOT = Path(__file__).resolve().parent.parent


def frontend_dir() -> Path:
    """Keep the active studio's static files intact during side-by-side evaluation."""
    if os.environ.get("NEUROBUILD_GENERAL_BUILD") == "1":
        return ROOT / "runtime/generalization/ui-v2"
    if os.environ.get("NEUROBUILD_REVIEW_BUILD") == "1":
        return ROOT / "runtime/web-reassessment/frontend-dist"
    return ROOT / "frontend/dist"


def runtime_dir() -> Path:
    path = ROOT / os.environ.get("NEUROBUILD_RUNTIME_DIR", "runtime")
    path.mkdir(parents=True, exist_ok=True)
    return path


def now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds")


@contextmanager
def connect() -> Iterator[sqlite3.Connection]:
    db = sqlite3.connect(runtime_dir() / "neurobuild.sqlite3", timeout=10)
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA foreign_keys = ON")
    try:
        with db:
            yield db
    finally:
        db.close()
