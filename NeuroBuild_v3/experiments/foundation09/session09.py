"""Explicit study stages. No entry point starts a server or main collection automatically."""
from concurrent.futures import ThreadPoolExecutor, TimeoutError
from contextlib import contextmanager
from datetime import datetime, timezone
import fcntl
import os
import sys
import uuid

from collector09 import Collector, _exchange
from compat09 import LAB, encode, digest
from linux09 import _directory, _publish, _read, _read_json
from plan09 import keys, traverse, documents
import live09


def ensure(value,why):
    if not value:
        raise ValueError(why)


def clock():
    return datetime.now(timezone.utc).isoformat()


def record(path,data):
    raw = encode(data)
    if path.exists():
        ensure(_read(path)==raw,'changed checkpoint '+path.name)
    else:
        _publish(path,raw)


@contextmanager
def lease(root):
    folder = _directory(root)
    fd = os.open(folder,os.O_DIRECTORY|os.O_RDONLY|os.O_NOFOLLOW)
    try:
        fcntl.flock(fd,fcntl.LOCK_EX|fcntl.LOCK_NB)
        yield folder
    finally:
        os.close(fd)


def within(window):
    start,end = [datetime.fromisoformat(window[k]) for k in ('start','end')]
    return (window.get('exclusive_confirmed') is True and
            start.tzinfo is not None and end.tzinfo is not None and
            start<=datetime.now(timezone.utc)<end)


def collect(window, *, create=False):
    """For a future user-authorized exclusive window. Never called by prepare/verify."""
    from seal09 import verify
    ensure(within(window),'no current exclusive window')
    frozen = verify()
    rid = frozen['id']
    ensure(window['run']==rid and within(window),'window mismatch')
    root = LAB/'runs'/rid
    if not create:
        with Collector(rid,frozen['fingerprints'],keys()) as existing:
            if not existing.summary()['remaining']:
                return existing.summary()
    with lease(root):
        if create and (root/'collector').exists():
            raise FileExistsError('existing ledger, resume only')
        here = _directory(root/'sessions'/uuid.uuid4().hex)
        record(here/'window.json',dict(window,started=clock(),pid=os.getpid()))
        child = None
        pid = live09.listener()
        try:
            if not pid:
                child = live09.launch(here)
                pid = child.pid
            live09.discovery(pid)
            live09.identity(pid)
            if not live09.observe(pid):
                ensure(within(window),'window ended')
                live09.smoke()  # separately logged non-task preflight on a cold service
            baseline = live09.observe(pid)
            ensure(baseline is not None,'no loaded model')
            record(here/'loaded.json',baseline)
            def guard():
                return within(window) and live09.listener()==pid and live09.guard()
            def exchange(raw):
                # All armed requests are already durably reserved, even on interruption.
                token = uuid.uuid4().hex
                observations = []
                with ThreadPoolExecutor(max_workers=1) as pool:
                    attempt = pool.submit(_exchange,raw)
                    try:
                        while not attempt.done():
                            sample = live09.observe(pid)
                            ensure(sample and sample['runner']==baseline['runner'],'GPU or runner drift')
                            observations.append(dict(at=sample['at'],gpu=sample['gpu'],load=os.getloadavg(),
                                                     runner_mib=sample['runner_mib']))
                            if not attempt.done():
                                try:
                                    attempt.result(timeout=5)
                                except TimeoutError:
                                    pass
                        header,data = attempt.result()
                        ensure(live09.guard(),'post-call identity mismatch')
                    except BaseException:
                        live09.stop_owned(child,here)
                        raise
                    finally:
                        record(here/(token+'.json'),dict(request=digest(raw),samples=observations,at=clock()))
                return header,data
            with Collector(rid,frozen['fingerprints'],keys(),guard=guard,create=create,exchange=exchange) as ledger:
                for b,_ in traverse(ledger,frozen['messages']):
                    print(b['key'],ledger.summary(),flush=True)
                record(here/'complete.json',dict(summary=ledger.summary(),at=clock()))
        finally:
            live09.stop_owned(child,here)


def _row(root, block, submission):
    from grader09 import grade, diagnose
    item = dict(submission)
    info = item.pop('submitted')
    folder = _directory(root/item['key'])
    record(folder/'compiled.json',info)
    item.update({k:block[k] for k in ('group','cohort','seed')})
    item.update(success=False,counts={},cad_seconds=0.,diagnostic_seconds=0.,
                errors=info['errors'],use=info.get('use',{}))
    if info['doc'] is None:
        item['stage'] = next(iter(info['errors'].values()))
    else:
        index = folder/'design-index.json'
        if index.exists():
            previous = _read_json(index)
            path = folder/previous['folder']
            ensure(path.resolve()==path and path.parent==folder and
                   digest(_read(path/'result.json'))==previous['hash'],'design record changed')
        else:
            path = folder/'design'
            if path.exists() and not (path/'result.json').exists():
                # A partial CAD attempt is preserved. The public response is immutable.
                path = folder/('design-'+uuid.uuid4().hex)
        result = grade(path,item['case'],info['doc'])
        ensure(not result['environment'],'investigate '+item['key'])
        record(index,dict(folder=path.name,hash=digest(_read(path/'result.json'))))
        item.update(success=result['success'],stage=result['stage'],counts=result['evidence']['counts'],
                    cad_seconds=result['elapsed'],proof=result['stable'])
    if item['arm'] in ('B','C') and info.get('rows') and info.get('trees'):
        # Preserve interrupted diagnostics. A new attempt never reissues an HTTP request.
        pointer = folder/'diagnostic-index.json'
        if pointer.is_file():
            mark = _read_json(pointer)
            path = folder/mark['folder']/'diagnostic.json'
            ensure(path.resolve()==path and path.parent.parent==folder and
                   digest(_read(path))==mark['hash'],'diagnostic changed')
            rec = _read_json(path)
        else:
            target = folder/('diagnostic-'+uuid.uuid4().hex)
            rec = diagnose(target,item['case'],info)
            ensure(not rec['environment'],'diagnostic environment '+item['key'])
            record(pointer,dict(folder=target.name,hash=digest(_read(target/'diagnostic.json'))))
        item.update(diagnostic_seconds=rec['elapsed'],diagnostic_proof=rec['stable'])
    record(folder/'verdict.json',item)
    return item


def evaluate(phase,window):
    """Read-only ledger, independent output roots and one phase lock for both evaluations."""
    from seal09 import verify
    from summary09 import summary, usage
    ensure(phase in ('primary','replay') and within(window),'exclusive evaluation required')
    frozen = verify()
    rid = frozen['id']
    root = LAB/'runs'/rid
    ensure(window['run']==rid and (root/'collector/checkpoint.json').is_file(),'missing collection')
    with lease(root):
        if phase=='replay':
            original = _read_json(root/'primary/summary.json')
        records,items = {},[]
        with Collector(rid,frozen['fingerprints'],keys()) as ledger:
            ensure(not ledger.summary()['remaining'],'collection incomplete')
            for b,rec in traverse(ledger,frozen['messages']):
                records.update({b['key']+'-'+role:r for role,r in rec.items()})
                items.extend((b,item) for item in documents(b,rec))
        folder = _directory(root/phase)
        record(folder/'usage.json',usage(records))
        attempt = _directory(folder/'timing'/uuid.uuid4().hex)
        record(attempt/'start.json',dict(at=clock(),load=os.getloadavg(),pid=os.getpid()))
        def process(pair):
            ensure(within(window),'pause at window boundary')
            return _row(folder,*pair)
        with ThreadPoolExecutor(max_workers=2) as pool:
            rows = list(pool.map(process,items))
        stable = [{k:v for k,v in r.items() if not k.endswith('_seconds')} for r in rows]
        out = dict(rows=rows,aggregate=summary(rows),stable=digest(encode(stable)))
        record(folder/'summary.json',out)
        if phase=='replay':
            ensure(original['stable']==out['stable'],'preserve and investigate replay disagreement')
        record(attempt/'end.json',dict(at=clock(),load=os.getloadavg(),pid=os.getpid()))
        return out['aggregate']['primary']


if __name__=='__main__':
    if sys.argv[1:]!=['status']:
        raise SystemExit('Use status. Collection requires a separately confirmed exclusive window.')
    from seal09 import FILE
    frozen = _read_json(FILE)
    path = LAB/'runs'/frozen['id']/'collector'
    if path.exists():
        with Collector(frozen['id'],frozen['fingerprints'],keys()) as current:
            print(current.summary())
    else:
        print(frozen['id'],'no collector, 0 / 396 main requests')
