"""Loopback-only Chrome trial server. Independent app DB, code snapshot and event archive."""
from contextlib import closing
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import shutil
import socket
import sqlite3
import sys
from threading import Thread
from zipfile import ZipFile

import uvicorn

ROOT = Path(__file__).resolve().parents[2]
BASE = ROOT / 'runtime/web-reassessment'
REFERENCE = BASE / 'baseline-31c10e3'
DB = REFERENCE / 'studio.sqlite3'
ZIP_HASH = 'ec66334da734f1782fa7d508a3a05a46cbf8c17ef191ca1187e2410c96d2954e'
DB_HASH = '1452bc2e2b43b3cfdab300d87ebec4bb51f143260b52caa825d68a6b06a85992'


def digest(file):
    return sha256(file.read_bytes()).hexdigest()


def snapshots(source):
    return {p.relative_to(source).as_posix(): digest(p)
            for folder in ('backend', 'scripts/sandbox/guest', 'frontend/dist')
            for p in sorted((source / folder).rglob('*')) if p.is_file()}


def prepare(run, edition):
    source = run / 'source'
    source.mkdir()
    if edition == 'baseline':
        archive = REFERENCE / 'source.zip'
        assert digest(archive) == ZIP_HASH
        with ZipFile(archive) as files:
            for item in files.namelist():
                if item.startswith(('backend/', 'scripts/sandbox/guest/')):
                    assert (source / item).resolve().is_relative_to(source)
                    files.extract(item, source)
        frontend = BASE / 'server-31c10e3/frontend/dist'
    else:
        for path in ('backend', 'scripts/sandbox/guest'):
            shutil.copytree(ROOT / path, source / path, ignore=shutil.ignore_patterns('__pycache__', '*.pyc'))
        frontend = BASE / 'frontend-dist'
    shutil.copytree(frontend, source / 'frontend/dist')
    assert (source / 'frontend/dist/index.html').is_file()
    assert (source / 'backend/main.py').is_file()
    (run / 'source-hashes.json').write_text(json.dumps(snapshots(source), indent=2), encoding='utf-8')


def serve(run, trial):
    source = run / 'source'
    protocol = json.loads((run / 'protocol.json').read_bytes())
    assert trial in protocol['cases'] and re.fullmatch('[RPN][1-9]', trial)
    assert snapshots(source) == json.loads((run / 'source-hashes.json').read_bytes())
    assert digest(DB) == DB_HASH
    assert protocol['model'] == 'qwen3-coder:30b'
    appdir = source / 'runtime/autonomous' / trial
    appdir.mkdir(parents=True, exist_ok=False)
    os.environ.update(NEUROBUILD_AUTONOMOUS='1', NEUROBUILD_RUNTIME_DIR=str(appdir),
                      NEUROBUILD_REVIEW_BUILD='0',
                      NEUROBUILD_DESIGN_MODEL=protocol['model'], NEUROBUILD_REVIEW_MODEL=protocol['model'],
                      NEUROBUILD_OLLAMA_URL='http://127.0.0.1:11434')
    sys.path.insert(0, str(source))
    from backend import autonomous_agent, bim, sandbox_runner, store
    from backend.main import app

    assert store.ROOT == source
    assert store.runtime_dir() == appdir
    # The original VM configuration, identity checks, isolation marker, smoke evidence
    # and transport remain live. Event files are scoped to the trial source copy.
    sandbox_runner.SANDBOX_ROOT = ROOT / 'runtime/sandbox'

    class TrialFiles:
        def __truediv__(self, name):
            if name == 'isolation.json':
                return ROOT / 'runtime/autonomous/isolation.json'
            if name == 'web-jobs':
                return appdir / 'web-jobs'
            raise ValueError('Unexpected trial path')

    autonomous_agent.DATA = TrialFiles()
    autonomous_agent.check_isolation()
    with closing(sqlite3.connect(DB.as_uri() + '?mode=ro&immutable=1', uri=True)) as saved:
        saved.execute('PRAGMA query_only=ON')
        row = saved.execute("SELECT created_at,description,objects,warnings,ifc FROM project_revisions "
                            "WHERE project_id='demo' AND revision=1").fetchone()
    assert sha256(row[-1]).hexdigest() == protocol['sha256']
    bim.initialize()
    with store.connect() as db:
        update = db.execute("UPDATE project_revisions SET created_at=?,description=?,objects=?,warnings=?,ifc=? "
                            "WHERE project_id='demo' AND revision=1", row)
        assert update.rowcount == 1
        assert db.execute("SELECT COUNT(*) FROM project_revisions").fetchone()[0] == 1
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as listener:
        listener.bind(('127.0.0.1', 0))
        listener.listen()
        port = listener.getsockname()[1]
        print(f'VIEWER_CHECK_PORT={port}', flush=True)
        server = uvicorn.Server(uvicorn.Config(app, host='127.0.0.1', port=port, log_level='warning'))

        def stop():
            sys.stdin.buffer.readline()
            server.should_exit = True

        Thread(target=stop, daemon=True).start()
        server.run(sockets=[listener])


if __name__ == '__main__':
    if not __debug__:
        raise RuntimeError('Run with validation checks enabled')
    work = Path(sys.argv[1]).resolve(strict=True)
    assert work.parent == BASE and re.fullmatch(r'protocol-[a-zA-Z0-9]{6}', work.name)
    if sys.argv[2] in ('baseline', 'current'):
        prepare(work, sys.argv[2])
    else:
        serve(work, sys.argv[2])
