"""Study 12b: offline-only verification, quote manifest, scoring and replay."""
import argparse
import json
import os
from pathlib import Path
import subprocess
import sys

if __name__ == '__main__':
    sys.path.insert(0, str(Path(__file__).resolve().parent))

from paths12b import BASE, HERE, ROOT, RUN, RESULT, SEAL
from analysis12b import analyze, baseline, derive, digest, encode, require
from archive_reader import read_archive
import truth12


def source(path):
    require(path.is_relative_to(ROOT) and path.resolve(strict=True) == path
            and path.is_file() and path.stat().st_nlink == 1, 'unexpected evidence path')
    return path.read_bytes()


def publish(name, raw):
    path = RUN/name
    require(path.parent == RUN and not path.is_symlink(), 'unexpected output')
    if not path.exists():
        with path.open('xb') as output:
            output.write(raw)
            output.flush()
            os.fsync(output.fileno())
    require(source(path) == raw, 'different existing output: '+name)
    return digest(raw)


def pin(name, raw):
    sha = publish(name, raw)
    publish(name+'.sha256', (sha+'  '+name+'\n').encode())
    return sha


def pinned(name):
    raw = source(RUN/name)
    require(source(RUN/(name+'.sha256')) == (digest(raw)+'  '+name+'\n').encode(), 'changed '+name)
    return json.loads(raw)


def git(*args):
    return subprocess.check_output(['git', *args], cwd=ROOT.parent).decode().strip()


def rules(commit):
    prefix = str(HERE.relative_to(ROOT.parent))+'/'
    require(git('rev-parse', commit+'^') == BASE, 'different source base')
    files = git('diff', '--name-only', BASE, commit).splitlines()
    require(files and all(p.startswith(prefix) and Path(p).suffix in ('.py','.md') for p in files),
            'unrelated files')
    hashes = {}
    for p in files:
        data = source(ROOT.parent/p)
        require(data == subprocess.check_output(['git','show',commit+':'+p], cwd=ROOT.parent),
                'changed rule source')
        hashes[Path(p).name] = digest(data)
    require(not git('diff', BASE, '--name-only', '--', 'NeuroBuild_v3/experiments/foundation12',
                    'NeuroBuild_v3/experiments/foundation11', 'NeuroBuild_v3/experiments/foundation10',
                    'NeuroBuild_v3/experiments/foundation09', 'NeuroBuild_v3/experiments/foundation08'),
            'prior study changes')
    return dict(commit=commit, base=BASE, study12=SEAL, official=RESULT, files=hashes)


def deny_writes_elsewhere(event, args):
    if event == 'open':
        name, _, flags = args
        if isinstance(name, (bytes, str)):
            path = Path(os.fsdecode(name))
            if path.is_absolute() and str(path).startswith('/dev/nvidia'):
                raise PermissionError('device unavailable')
            if flags & (os.O_WRONLY | os.O_RDWR | os.O_APPEND | os.O_CREAT | os.O_TRUNC):
                if path.resolve().parent != RUN:
                    raise PermissionError('write outside supplement')
    if event in ('socket.__new__','socket.connect','socket.bind','subprocess.Popen','os.system',
                 'os.rename','os.remove','os.mkdir','os.rmdir','os.chmod','os.link','os.symlink'):
        raise PermissionError(event)


def run(mode):
    os.umask(0o077)
    require(RUN.resolve(strict=True) == RUN and RUN.stat().st_uid == os.getuid()
            and not RUN.stat().st_mode & 0o077, 'private supplement directory required')
    if mode == 'seal':
        commit = git('rev-parse','HEAD')
        require(not git('status','--porcelain','--', str(HERE)), 'uncommitted rules')
        return dict(commit=commit, rules=pin('rules.json', encode(rules(commit))))
    doc = pinned('rules.json')
    require(rules(doc['commit']) == doc, 'rules drift')
    sys.addaudithook(deny_writes_elsewhere)
    records, truth, public, primary = read_archive()
    require(truth == truth12.table(), 'physical targets mismatch')
    before = baseline(records, truth, primary)
    expected = dict(rules=digest(encode(doc)), primary=RESULT, rows=len(before),
                    pairs=len(before)//2, states=sum(len(r['states']) for r in before))
    if mode == 'baseline':
        return dict(**expected, baseline=pin('baseline.json', encode(expected)))
    require(pinned('baseline.json') == expected, 'verify original first')
    if mode == 'derive':
        content = derive(records, public)
        return dict(rows=len(content), quoted=sum(bool(m['insertions']) for m in content.values()),
                    manifest=pin('manifest.json', encode(content)))
    content = pinned('manifest.json')
    if mode == 'replay':
        require(encode(derive(records, public)) == encode(content), 'quote replay mismatch')
    data, summary = analyze(records, truth, before, content)
    data.update(rules=expected['rules'], manifest=digest(encode(content)), primary=RESULT)
    out = {}
    for name, obj in [('judgments',data),('summary',summary)]:
        raw = encode(obj)
        if mode == 'replay':
            require(raw == encode(pinned('first-'+name+'.json')), 'replay mismatch: '+name)
        out[name] = pin(mode+'-'+name+'.json', raw)
    return out


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('mode', choices=['seal','baseline','derive','first','replay'])
    print(json.dumps(run(parser.parse_args().mode), indent=2))
