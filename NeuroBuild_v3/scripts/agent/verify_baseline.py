"""Read-only Phase 2 checkpoint and production integrity comparison."""
from contextlib import closing
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import sqlite3
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[2]
BACKUP = ROOT.parent / "NeuroBuild_backups" / "phase2_baseline"
DATABASE = Path("runtime/neurobuild.sqlite3")


def sha(data):
    return hashlib.sha256(data).hexdigest()


def inspect_db(folder):
    extra = "&immutable=1" if folder == BACKUP else ""
    uri = (folder / DATABASE).as_uri() + "?mode=ro" + extra
    with closing(sqlite3.connect(uri, uri=True)) as db:
        db.execute("PRAGMA query_only=ON")
        db.execute("BEGIN")
        if db.execute("pragma integrity_check").fetchall() != [("ok",)]:
            raise ValueError("Database integrity")
        if db.execute("pragma foreign_key_check").fetchone() is not None:
            raise ValueError("Database relationships")
        logical = sha("\n".join(db.iterdump()).encode())
        blobs = [sha(r[0]) for r in db.execute("SELECT ifc FROM project_revisions ORDER BY project_id,revision")]
        return {"logical_sha256":logical, "revisions":blobs}


def main():
    raw = (BACKUP/"manifest.json").read_bytes()
    manifest = json.loads(raw)
    evidence = {}
    for rel, expected in manifest["files"].items():
        path = (BACKUP/rel).resolve()
        if not path.is_relative_to(BACKUP) or sha(path.read_bytes()) != expected:
            raise ValueError(f"Baseline checksum {rel}")
        if rel.startswith("runtime/") and rel != DATABASE.as_posix():
            live = (ROOT/rel).resolve()
            if not live.is_relative_to(ROOT) or sha(live.read_bytes()) != expected:
                raise ValueError(f"Archived evidence mismatch {rel}")
            evidence[rel] = expected
    restored = inspect_db(BACKUP)
    live = inspect_db(ROOT)
    report = dict(utc=datetime.now(timezone.utc).isoformat(), manifest=sha(raw),
                  archived_files=len(manifest["files"]), unchanged_evidence=len(evidence),
                  restored=restored, production=live, matches=live == restored == manifest["db"])
    path = ROOT / "runtime/autonomous" / ("preservation-"+uuid4().hex+".json")
    path.write_text(json.dumps(report,indent=2), encoding="utf8")
    print(path,report)
    if not report["matches"]:
        raise ValueError("Stored data changed since checkpoint")


if __name__ == "__main__":
    main()
