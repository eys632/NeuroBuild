"""Pinned single run. No default action, fallback transport or retry."""
import argparse
from collections import Counter
from contextlib import closing
import json
import os
from pathlib import Path
import platform
import signal
import subprocess
import sys
import time

if __name__ == '__main__':
    sys.path.insert(0, str(Path(__file__).resolve().parent))

from paths12 import HERE, LAB, ROOT, RUN
from ledger12 import directory, LIVE, save
import ledger12
import plan12
import schedule12
from stage10 import encode, exclusive, require, sha, source

BASE = '442c95e384033f6c2726abbfae4b9bf7a9a4f94a'
FROZEN = RUN/'frozen'


def git(*args):
    return subprocess.check_output(['git', *args], cwd=ROOT)


def environment():
    import local
    cfg = local.config()
    local.cuda_only(cfg)
    return dict(python=sys.version, kernel=platform.release(), machine=platform.machine(),
                model=cfg['model'], digest=cfg['digest'], store=local.verified_store(cfg),
                service=cfg['version'], quantization='Q4_K_M', endpoint=cfg['endpoint'],
                gpu_uuid=cfg['gpu_uuid'], ollama=cfg['ollama_sha256'], runner=cfg['runner_sha256'],
                policy='parallel', config_sha=local.digest(local.BASE/'config/local.json'))


def sources(commit):
    require(git('merge-base', commit, BASE).decode().strip() == BASE, 'base revision')
    tree = git('diff', '--name-only', BASE, commit).decode().splitlines()
    require(tree and all(p.startswith('NeuroBuild_v3/experiments/foundation12/') for p in tree),
            'nonstudy changes')
    pins = {}
    for path in tree:
        file = ROOT.parent/path
        raw = source(file)
        require(raw == git('show', commit+':'+path), 'source drift')
        pins[file.name] = sha(raw)
    return pins


def clean_revision(commit):
    require(git('rev-parse', 'HEAD').decode().strip() == commit
            and not git('diff', '--name-only', commit, '--', 'experiments', 'scripts/implementation_gpu')
            and not git('ls-files', '--others', '--exclude-standard', 'experiments/foundation12'),
            'unfrozen source or wrong commit')


def material():
    # Never pass an answer or edit table to the packet builder.
    public = plan12.originals()
    plan, audit = plan12.make_plan(public)
    from live12 import validate
    validate(plan)
    import truth12
    import controls12
    truth = truth12.table()
    from paths12 import OLD
    from history12 import FREEZE, RESULT
    from input12 import origins
    previous = source(OLD/'frozen/freeze.json')
    expectations = source(OLD/'frozen/truth.json')
    require(sha(previous) == FREEZE and sha(expectations) == json.loads(previous)['files']['truth.json'],
            'prior targets')
    for f, pair in json.loads(expectations).items():
        for i, states in pair.items():
            for name, expected in states.items():
                expected['inputs']['S'] = origins[int(f)]
                require(truth[f][i][name] == expected, 'changed primary target')
    record = json.loads(source(RUN/'origin11.json'))
    require(record['result'] == RESULT and record['freeze'] == FREEZE, 'previous audit missing')
    require(all(truth[k[0]][k[1]]['start']['inputs'] == dict(item['inputs'], S=origins[int(k[0])])
                for k, item in public.items()),
            'initial values differ')
    files = {f'{i:03d}.json': raw for i, raw in enumerate(plan.values())}
    files.update({'public.json': encode(public), 'assignments.json': encode(schedule12.schedule()),
                  'audit.json': encode(audit), 'truth.json': encode(truth), 'controls.json': encode(controls12.check())})
    return files, plan


def freeze():
    require(not LIVE.exists() and not FROZEN.exists(), 'existing attempt or freeze')
    commit = git('rev-parse', 'HEAD').decode().strip()
    clean_revision(commit)
    pins = sources(commit)
    files, plan = material()
    data = dict(run=RUN.name, base=BASE, commit=commit, source=pins,
                question='C-A (13 states); B-A, C-B; shifts (4), all (17)', endpoint_mm=1e-9,
                exploratory_sha=sha(source(RUN/'origin11.json')),
                environment=environment(), limits=plan12.LIMITS, order=list(plan),
                files={k: sha(raw) for k, raw in files.items()})
    directory(FROZEN, True)
    for k, raw in files.items():
        save(FROZEN/k, raw)
    digest = save(FROZEN/'freeze.json', encode(data))
    save(RUN/'seal.sha256', (digest+'\n').encode())
    return dict(run=RUN.name, seal=digest, commit=commit, files=len(files))


def read_seal(for_run=False):
    raw = source(FROZEN/'freeze.json')
    seal = sha(raw)
    require(source(RUN/'seal.sha256') == (seal+'\n').encode(), 'seal')
    doc = json.loads(raw)
    require(doc['run'] == RUN.name and doc['base'] == BASE and doc['limits'] == plan12.LIMITS
            and sources(doc['commit']) == doc['source'], 'changed code')
    require(sha(source(RUN/'origin11.json')) == doc['exploratory_sha'], 'historical audit changed')
    files = {k: source(FROZEN/k) for k in doc['files']}
    require({k: sha(v) for k, v in files.items()} == doc['files'], 'changed evidence')
    plan = {k: files[f'{i:03d}.json'] for i, k in enumerate(doc['order'])}
    require(len(plan) == 110 and json.loads(files['assignments.json']) == schedule12.schedule(), 'plan')
    if for_run:
        clean_revision(doc['commit'])
        require(doc['environment'] == environment() and material() == (files, plan), 'preflight drift')
    return seal, plan, json.loads(files['truth.json'])


def inspect():
    seal, plan, _ = read_seal()
    result = dict(run=RUN.name, seal=seal, limits=plan12.LIMITS, pristine=not LIVE.exists())
    if LIVE.exists():
        with ledger12.books(LIVE, seal, plan, mock=False) as books:
            result.update(ledger=[dict(Counter(r['state'] for r in b.rows.values())) for b in books])
    return result


def preflight():
    import device
    import local
    cfg = local.config()
    with closing(device.Inventory()) as inv:
        cards = inv.read(cfg['gpu_uuid'])
    own = cards[cfg['gpu_uuid']]
    require(not own['compute'] and own['total_mib']-own['mib'] >= 24000
            and cfg['peer_uuid'] in cards and local.listener() is None, 'GPU or listener unavailable')
    return dict(card=own, peer_compute=any(v['compute'] for k, v in cards.items() if k != cfg['gpu_uuid']),
                port_free=True, wall_ns=time.time_ns())


def execute(supplied):
    import local
    from live12 import Live
    require(not LIVE.exists() and not LIVE.is_symlink(), 'attempt exists, no restart')
    seal, plan, _ = read_seal(for_run=True)
    require(supplied == seal, 'seal mismatch')
    cancelled = []
    for sig in (signal.SIGINT, signal.SIGTERM, signal.SIGHUP):
        signal.signal(sig, lambda signum, _: cancelled.append(signum))

    def progress(key, n):
        print(time.time_ns(), key, n, '/110 confirmed', flush=True)

    with local.gpu_lock():
        host = preflight()
        require(not cancelled, 'cancelled')
        directory(LIVE, True)
        save(LIVE/'begin.json', encode(dict(seal=seal, host=host)))
        print('start', host, flush=True)
        try:
            with ledger12.books(LIVE, seal, plan, mock=False, create=True):
                pass
            with Live(LIVE, lambda: not cancelled, plan) as gpu:
                ledger12.send(LIVE, seal, plan, gpu, mock=False, progress=progress)
        except BaseException as exc:
            save(LIVE/'interrupted.json', encode(dict(kind=type(exc).__name__, reason=str(exc)[:600],
                                                     signals=cancelled, wall_ns=time.time_ns())))
            raise
    with local.gpu_lock():
        done = preflight()
        require(done['card']['mib'] <= host['card']['mib'], 'GPU baseline')
    save(LIVE/'returned.json', encode(dict(host=done, lock_reacquired_and_freed=True)))
    return inspect()


def score(replay):
    from stats12 import score, summary
    seal, plan, truth = read_seal()
    require(json.loads(source(LIVE/'returned.json'))['lock_reacquired_and_freed'], 'return not confirmed')
    records = ledger12.read_complete(LIVE, seal, plan)
    rows = score(records, truth)
    data = dict(seal=seal, rows=rows, summary=summary(rows))
    raw = encode(data)
    primary = RUN/'primary.json'
    if replay:
        require(primary.is_file(), 'run primary scoring first')
        target = RUN/'replay.json'
    else:
        target = primary
    if not target.exists():
        save(target, raw)
    require(source(target) == raw == source(primary), 'reproduction mismatch')
    return dict(count=len(rows), sha256=sha(raw), replay=replay, summary=data['summary'])


def main():
    os.umask(0o077)
    parser = argparse.ArgumentParser()
    parser.add_argument('action', choices=('freeze', 'inspect', 'start', 'grade', 'replay'))
    parser.add_argument('--seal')
    parser.add_argument('--execute', action='store_true')
    args = parser.parse_args()
    import local
    local.safe(LAB, True, True)
    directory(RUN)
    with exclusive(RUN):
        if args.action == 'start':
            require(args.execute and args.seal, 'explicit execution required')
            value = execute(args.seal)
        else:
            require(not args.execute and not args.seal, 'unexpected execution arguments')
            value = dict(freeze=freeze, inspect=inspect, grade=lambda: score(False), replay=lambda: score(True))[args.action]()
    print(json.dumps(value, ensure_ascii=False, indent=2))


if __name__ == '__main__':
    main()
