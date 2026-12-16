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

from paths13 import HERE, LAB, ROOT, RUN
from ledger13 import directory, LIVE, save
import ledger13
import plan13
import schedule13
from stage10 import encode, exclusive, require, sha, source

BASE = 'a8836fc30f202dd4731f26698624b86d7fcfa697'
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
    require(tree and all(p.startswith('NeuroBuild_v3/experiments/foundation13/') for p in tree),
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
            and not git('ls-files', '--others', '--exclude-standard', 'experiments/foundation13'),
            'unfrozen source or wrong commit')


def dependencies():
    folders = ['experiments/foundation'+k for k in ('04','05','06','07','08','09','10',
               '10_p02','10_recovery','11','12','12b')] + ['scripts/implementation_gpu']
    require(not git('diff','--name-only',BASE,'--',*folders), 'prior source changes')
    files = git('ls-files','--',*folders).decode().splitlines()
    return {k:sha(source(ROOT/k)) for k in files if k.endswith('.py')}


def material():
    from scene_seal import scene_data
    import controls13
    raw = source(RUN/'scenes.json')
    require(sha(raw)=='6ee1d6dd3a33739ba2bb0aaade8b18b3abc3d8dfc80fb87d28ba0a8d24949c90'
            and raw==encode(scene_data()), 'changed scene')
    plan,audit = plan13.make_plan()
    files = {f'{i:03d}.json':payload for i,payload in enumerate(plan.values())}
    files.update({'assignments.json':encode(schedule13.schedule()),'audit.json':encode(audit),
                  'scenes.json':raw,'controls.json':encode(controls13.check())})
    return files,plan


def freeze():
    require(not LIVE.exists() and not FROZEN.exists(), 'existing attempt or freeze')
    commit = git('rev-parse', 'HEAD').decode().strip()
    clean_revision(commit)
    pins = sources(commit)
    files, plan = material()
    data = dict(run=RUN.name, base=BASE, commit=commit, source=pins,
                question='D-A paired 17 states; B-A, D-C, C-A, D-B; DC-BA', endpoint_mm=1e-9,
                dependencies=dependencies(),
                environment=environment(), limits=plan13.LIMITS, order=list(plan),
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
    require(doc['run'] == RUN.name and doc['base'] == BASE and doc['limits'] == plan13.LIMITS
            and sources(doc['commit']) == doc['source'], 'changed code')
    require(dependencies()==doc['dependencies'], 'dependency change')
    files = {k: source(FROZEN/k) for k in doc['files']}
    require({k: sha(v) for k, v in files.items()} == doc['files'], 'changed evidence')
    plan = {k: files[f'{i:03d}.json'] for i, k in enumerate(doc['order'])}
    require(len(plan) == 290 and json.loads(files['assignments.json']) == schedule13.schedule(), 'plan')
    if for_run:
        clean_revision(doc['commit'])
        require(doc['environment'] == environment() and material() == (files, plan), 'preflight drift')
    return seal, plan, json.loads(files['scenes.json'])


def inspect():
    seal, plan, _ = read_seal()
    result = dict(run=RUN.name, seal=seal, limits=plan13.LIMITS, pristine=not LIVE.exists())
    if LIVE.exists():
        with ledger13.books(LIVE, seal, plan, mock=False) as books:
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
    from live13 import Live
    require(not LIVE.exists() and not LIVE.is_symlink(), 'attempt exists, no restart')
    seal, plan, _ = read_seal(for_run=True)
    require(supplied == seal, 'seal mismatch')
    cancelled = []
    for sig in (signal.SIGINT, signal.SIGTERM, signal.SIGHUP):
        signal.signal(sig, lambda signum, _: cancelled.append(signum))

    def progress(key, n):
        print(time.time_ns(), key, n, '/290 confirmed', flush=True)

    with local.gpu_lock():
        host = preflight()
        require(not cancelled, 'cancelled')
        directory(LIVE, True)
        save(LIVE/'begin.json', encode(dict(seal=seal, host=host)))
        print('start', host, flush=True)
        try:
            with ledger13.books(LIVE, seal, plan, mock=False, create=True):
                pass
            with Live(LIVE, lambda: not cancelled, plan) as gpu:
                ledger13.send(LIVE, seal, plan, gpu, mock=False, progress=progress)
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
    from stats13 import result
    seal, plan, truth = read_seal()
    require(json.loads(source(LIVE/'returned.json'))['lock_reacquired_and_freed'], 'return not confirmed')
    records = ledger13.read_complete(LIVE, seal, plan)
    data = result(records, truth, seal)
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
    return dict(count=len(data['rows']),sha256=sha(raw),replay=replay,summary_sha256=data['summary_sha256'],
                results={m:{a:[v['format_ok'],v['initial'],v['final'],v['pairs']] for a,v in d['arms'].items()}
                         for m,d in data['summary'].items()})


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
