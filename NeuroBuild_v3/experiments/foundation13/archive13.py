"""Build and verify the private evidence ZIP. Only explicitly selected records enter it."""
from hashlib import sha256
import json
import os
from pathlib import Path
import stat
import sys
from tempfile import NamedTemporaryFile
from zipfile import ZIP_DEFLATED, ZipFile

if __name__ == '__main__':
    sys.path.insert(0, str(Path(__file__).resolve().parent))

from paths13 import HERE, ROOT, RUN
from ledger13 import directory, save
from run13 import FROZEN, read_seal
from proof13 import verified, CONFIRMED
from stage10 import encode, exclusive, require, source


def _regular(path):
    require(path.is_relative_to(ROOT) and path.resolve(strict=True) == path, 'redirected evidence')
    info = path.lstat()
    require(stat.S_ISREG(info.st_mode) and info.st_nlink == 1, 'non-regular or linked evidence')


def selected(plan):
    require(len(plan) == 290, 'plan size')
    directory(FROZEN)
    frozen = json.loads(source(FROZEN/'freeze.json'))
    items = sorted(FROZEN.iterdir())
    require({p.name for p in items} == {'freeze.json', *frozen['files']}, 'unexpected frozen files')
    yield from items
    for name in ('seal.sha256', 'partial-primary.json', 'partial-replay.json', 'service-audit.json',
                 'requests.csv', 'labels.json', 'states.csv', 'pairs.csv', 'review.html', 'report.md',
                 'live/begin.json', 'live/interrupted.json', 'live/gate.json'):
        yield RUN/name
    for lane, n in (('pilot', 2), ('main', CONFIRMED-2)):
        yield RUN/f'live/journal/{lane}/events.jsonl'
        yield RUN/f'live/anchor/{lane}/heads.sha256'
        for i in range(n):
            yield RUN/f'live/journal/{lane}/{i:03d}.response'
    for key in list(plan)[:CONFIRMED]:
        for phase in ('before', 'after'):
            yield RUN/f'live/service/{key}-{phase}.json'
    for name in ('begin.json', 'released.json', 'child.json', 'resident.json', 'child.log',
                 'monitor.jsonl', 'timeline.jsonl', 'observations.jsonl'):
        yield RUN/'live/service'/name
    for folder, suffixes in ((RUN/'checks', ('.log', '.sha256')), (HERE, ('.md', '.py', '.html'))):
        require(folder.resolve(strict=True) == folder, 'redirected folder')
        for path in sorted(folder.iterdir()):
            if path.suffix in suffixes and stat.S_ISREG(path.lstat().st_mode):
                yield path
    for name in ('browser.py','independent.py','browser-check.json','review-1440.png','review-390.png',
                 'rules.commit','scenes.commit','product/compat-result.json','product/native-result.json',
                 'product/offline.py','product/build_guard.py','product/dist.sha256'):
        yield RUN/'checks'/name
    yield ROOT/'docs/foundations/13_results.md'


def checksums(manifest):
    return ''.join(f'{digest}  {name}\n' for name, digest in manifest.items()).encode()


def write_bundle(output, files):
    manifest = {}
    with ZipFile(output, 'w', compression=ZIP_DEFLATED, compresslevel=6) as z:
        for path in files:
            _regular(path)
            key = path.relative_to(ROOT).as_posix()
            require(key not in manifest and key != 'SHA256SUMS' and not any(c in key for c in '\r\n\\'),
                    'duplicate or ambiguous name')
            raw = source(path)
            manifest[key] = sha256(raw).hexdigest()
            z.writestr(key, raw)
        z.writestr('SHA256SUMS', checksums(manifest))
    return manifest


def verify_bundle(target, files):
    manifest = {}
    with ZipFile(target) as z:
        require(z.testzip() is None, 'ZIP CRC')
        for path in files:
            _regular(path)
            key = path.relative_to(ROOT).as_posix()
            data = z.read(key)
            require(data == source(path), 'archive/source mismatch')
            manifest[key] = sha256(data).hexdigest()
        require(len(manifest) == len(files) and z.namelist() == [*manifest, 'SHA256SUMS']
                and z.read('SHA256SUMS') == checksums(manifest), 'ZIP manifest')
    return manifest


def main():
    os.umask(0o077)
    with exclusive(RUN):
        seal, plan, _ = read_seal()
        primary = source(RUN/'partial-primary.json')
        result = json.loads(primary)
        require(primary == source(RUN/'partial-replay.json') and result['seal'] == seal, 'grade mismatch')
        require(result['summary_sha256'] == sha256(encode(result['summary'])).hexdigest(), 'summary hash')
        require(verified(seal, plan, result['rows']) == source(RUN/'service-audit.json'), 'service proof mismatch')
        require(result['status']=='interrupted' and result['complete'] is False
                and result['unattempted']==list(plan)[CONFIRMED:], 'changed suffix')
        files = sorted(selected(plan))
        live = RUN/'live'
        # A service home can have private identity material. Never traverse or archive it.
        def evidence_paths(folder):
            for path in folder.iterdir():
                require(not path.is_symlink(), 'redirected live record')
                if path == live/'service/home':
                    continue
                if path.is_dir():
                    yield from evidence_paths(path)
                else:
                    yield path
        require(set(evidence_paths(live)) == {k for k in files if k.is_relative_to(live)},
                'unaccounted live evidence')
        target = RUN/(RUN.name+'-partial-evidence.zip')
        sidecar = target.with_suffix('.zip.sha256')
        if not target.exists():
            require(not sidecar.exists() and not sidecar.is_symlink(), 'orphaned checksum')
            # Link only a fully verified file, without replacing any previous bundle.
            with NamedTemporaryFile(dir=directory(RUN/'tmp')) as tmp:
                manifest = write_bundle(tmp, files)
                tmp.flush()
                os.fsync(tmp.fileno())
                require(verify_bundle(tmp, files) == manifest, 'ZIP verification')
                os.link(tmp.name, target)
        _regular(target)
        manifest = verify_bundle(target, files)
        digest = sha256(source(target)).hexdigest()
        expected = f'{digest}  {target.name}\n'.encode()
        if not sidecar.exists():
            save(sidecar, expected)
        _regular(sidecar)
        require(source(sidecar) == expected, 'checksum mismatch')
        print(len(manifest), target.name, target.stat().st_size, digest)


if __name__ == '__main__':
    main()
