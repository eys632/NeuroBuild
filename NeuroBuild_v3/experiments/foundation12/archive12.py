"""Build one local proof bundle with an allowlist. Omit caches, home and service keys."""
from hashlib import sha256
import json
import os
from pathlib import Path
import sys
from zipfile import ZIP_DEFLATED, ZipFile

if __name__ == '__main__':
    sys.path.insert(0, str(Path(__file__).resolve().parent))

from paths12 import HERE, ROOT, RUN
from stage10 import exclusive, require, source
from ledger12 import save
from run12 import read_seal


def selected(plan):
    yield from (RUN/'frozen').iterdir()
    for name in ('seal.sha256', 'primary.json', 'replay.json', 'audit.json',
                 'origin11.json', 'submissions.csv', 'requests.csv', 'states.csv', 'review.html', 'report.md',
                 'live/begin.json', 'live/returned.json', 'live/proofs.json', 'live/gate.json'):
        yield RUN/name
    for lane, n in (('pilot', 2), ('main', 108)):
        yield RUN/f'live/journal/{lane}/events.jsonl'
        yield RUN/f'live/anchor/{lane}/heads.sha256'
        for i in range(n):
            yield RUN/f'live/journal/{lane}/{i:03d}.response'
    for key in plan:
        for phase in ('before', 'after'):
            yield RUN/f'live/service/{key}-{phase}.json'
    for name in ('begin.json', 'released.json', 'child.json', 'resident.json', 'child.log',
                 'monitor.jsonl', 'timeline.jsonl', 'observations.jsonl'):
        yield RUN/'live/service'/name
    for name in ('previous.sha256', 'preflight-tests.log', 'frozen.log', 'live.log',
                 'grade.log', 'replay.log', 'offline-tests.log', 'history-check.log',
                 'regression.log', 'browser-check.json', 'post-release.json'):
        yield RUN/'checks'/name
    for p in sorted(HERE.iterdir()):
        if p.suffix in ('.md', '.py'):
            yield p
    yield ROOT/'docs/foundations/12_results.md'


def main():
    os.umask(0o077)
    with exclusive(RUN):
        seal, plan, _ = read_seal()
        directory = sorted(selected(plan))
        manifest = {}
        target = RUN/(RUN.name+'-evidence.zip')
        require(source(RUN/'primary.json') == source(RUN/'replay.json'), 'different grades')
        require(json.loads(source(RUN/'primary.json'))['seal'] == seal, 'different run')
        with ZipFile(target, 'x', compression=ZIP_DEFLATED, compresslevel=6) as z:
            for path in directory:
                key = path.relative_to(ROOT).as_posix()
                require(key not in manifest and path.stat().st_nlink == 1, 'duplicate entry')
                raw = source(path)
                manifest[key] = sha256(raw).hexdigest()
                z.writestr(key, raw)
            z.writestr('SHA256SUMS', ''.join(f'{v}  {k}\n' for k, v in manifest.items()).encode())
        with ZipFile(target) as z:
            require(z.testzip() is None and len(z.namelist()) == len(directory)+1, 'zip integrity')
            for k, v in manifest.items():
                require(sha256(z.read(k)).hexdigest() == v and z.read(k) == source(ROOT/k), 'file drift')
        digest = sha256(source(target)).hexdigest()
        save(target.with_suffix('.zip.sha256'), f'{digest}  {target.name}\n'.encode())
        print(len(manifest), target.name, target.stat().st_size, digest)


if __name__ == '__main__':
    main()
