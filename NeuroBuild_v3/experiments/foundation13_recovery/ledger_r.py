"""Study 13 recovery. One locked dispatch, two independent journal chains, no retry."""
from contextlib import contextmanager
import os

from paths_r import LAB, RUN, LIVE
import collection_p02 as previous
import dispatch10 as dispatch
from plan_r import validate, POSTS, LOAD, PILOT
from stage10 import encode, exclusive, require, sha


def directory(path, create=False):
    require((path.is_relative_to(RUN) or path.is_relative_to(LAB/'tmp'))
            and '..' not in path.parts and path.resolve() == path, 'outside recovery')
    if create:
        path.mkdir(mode=0o700)
        dispatch._sync(path.parent)
    st = path.stat()
    require(path.is_dir() and st.st_uid == os.getuid() and not st.st_mode & 0o077, 'private directory')
    return path


def save(path, raw):
    directory(path.parent)
    dispatch._save(path, raw, True)
    return sha(raw)


@contextmanager
def books(root, seal, plan, *, mock, create=False):
    """Opening an existing ledger verifies it, even if dispatch stopped mid-flight."""
    require(type(mock) is bool and (root.parent in (RUN/'tmp', LAB/'tmp') if mock else root == LIVE),
            'wrong recovery lane')
    require(type(seal) is str and dispatch.HEX.fullmatch(seal), 'seal')
    validate(plan)
    directory(root)
    paths = [directory(root/k, create) for k in ('journal', 'anchor')]
    with exclusive(paths[0]), exclusive(paths[1]):
        def build(lane, items, cls):
            dirs = [directory(path/lane, create) for path in paths]
            book = cls(*dirs, [(k, sha(v)) for k, v in items], seal, mock, lane == 'pilot', create)
            book.requests = dict(items)
            return book

        items = list(plan.items())
        pilot = build('pilot', items[:2], previous.SetupBook)
        main = build('main', items[2:], dispatch._Journal)
        require(all({p.name for p in path.iterdir()} == {'pilot', 'main'} for path in paths), 'lane drift')
        yield pilot, main
        pilot.verify()
        main.verify()


def _receipt(root, row, digest, mock, sequence):
    """The raw transport receipt and pre/post service observations have different hashes."""
    key = row['key']
    service = directory(root/'service')
    raw = dispatch._read(service/(key+'-before.json'))
    before = dispatch._loads(raw)
    after = dispatch._loads(dispatch._read(service/(key+'-after.json')))
    require(before['posts'] == sequence-1 and after['posts'] == sequence
            and before.get('mock', False) is mock and after.get('mock', False) is mock
            and before['sample']['key'] == after['sample']['key'] == key, 'service POST sequence')
    previous.verified_record(root, row, digest, mock)
    if not mock:
        require(before['sample']['at_ns'] <= after['clock']['start']
                and after['clock']['end'] <= after['sample']['start_ns'], 'service clock')
    return dict(before=sha(raw), evidence=digest, receipt=row['receipt_sha'])


def _gate(seal, proofs):
    return encode(dict(seal=seal, setup={k: proofs[k] for k in (LOAD, PILOT)}))


def _marker(seal, plan, mock):
    return encode(dict(seal=seal, mock=mock, requests=[[k, sha(v)] for k, v in plan.items()]))


def send(root, seal, plan, gpu, *, mock, progress):
    """One entry only. Never continue a prefix, even after a clean progress callback."""
    plan = dict(plan)
    with books(root, seal, plan, mock=mock) as (pilot, main):
        require(all(b.pending is None and all(row['state'] == 'unreached' and not row['hold']
                                             for row in b.rows.values()) for b in (pilot, main)),
                'spent or unresolved attempt')
        service = directory(root/'service')
        require(not any(p.name.endswith(('-before.json', '-after.json', 'released.json', 'nvml-failure.json'))
                        for p in service.iterdir()) and not any(
            p.name in ('dispatch.json', 'gate.json', 'proofs.json', 'interrupted.json', 'returned.json')
            for p in root.iterdir()), 'existing dispatch or stop evidence')
        require(callable(progress) and gpu.out == service, 'wrong service')
        proofs = {}

        def session():
            require(not (service/'nvml-failure.json').exists() and not (service/'nvml-failure.json').is_symlink(),
                    'NVML failure evidence')
            require(gpu.open is True and gpu.pending is None and gpu.posts == len(proofs)
                    and list(gpu.packets.items()) == list(plan.items()) and gpu.sent == set(proofs)
                    and list(gpu.proofs) == list(proofs)
                    and all(gpu.proofs[k] == evidence['evidence'] for k, evidence in proofs.items())
                    and getattr(gpu, '_attempted', gpu.sent) == gpu.sent, 'different or unresolved session')

        session()
        # This write precedes even the first device guard. It is not a reservation.
        marker = _marker(seal, plan, mock)
        save(root/'dispatch.json', marker)
        gate = root/'gate.json'
        for book in (pilot, main):
            for index, (key, _) in enumerate(book.plan):
                def guard(actual, phase):
                    require(actual == key, 'order drift')
                    if phase == 'before':
                        session()
                        require(len(proofs) < POSTS and list(plan)[len(proofs)] == key
                                and dispatch._read(root/'dispatch.json') == marker, 'dispatch drift')
                        if book is main:
                            pilot.verify()
                            require(dispatch._read(gate) == _gate(seal, proofs), 'changed setup gate')
                        return gpu.guard(key, phase)
                    row = book.row(index)
                    require(phase == 'after' and row['state'] == 'received' and row['receipt_sha'],
                            'unresolved POST')
                    require(gpu.guard(key, phase) is True, 'device verification')
                    proofs[key] = _receipt(root, row, gpu.proof(key), mock, len(proofs)+1)
                    session()
                    return True

                dispatch._one(book, index, gpu.transport, guard, mock)
                row = book.row(index)
                require(row['state'] == 'confirmed' and not row['hold'], 'unconfirmed receipt')
                if key == PILOT:
                    pilot.verify()
                    save(gate, _gate(seal, proofs))
                progress(key, len(proofs))
            book.verify()
        session()
        require(gpu.posts == len(proofs) == POSTS and list(proofs) == list(plan), 'incomplete study')
        save(root/'proofs.json', encode(dict(seal=seal, proofs=proofs)))


def read_complete(root, seal, plan, *, mock=False):
    """Read-only proof check. The caller separately verifies post-release lock and host state."""
    with books(root, seal, plan, mock=mock) as (pilot, main):
        records = {**pilot.rows, **main.rows}
        require(list(records) == list(plan) and pilot.pending is main.pending is None
                and all(row['state'] == 'confirmed' and not row['hold'] for row in records.values()),
                'incomplete collection')
        require(not any(p.name == 'interrupted.json' for p in root.iterdir())
                and dispatch._read(root/'dispatch.json') == _marker(seal, plan, mock), 'dispatch evidence')
        doc = dispatch._loads(dispatch._read(root/'proofs.json'))
        proofs = doc['proofs']
        require(doc['seal'] == seal and list(proofs) == list(plan), 'proof index')
        service = directory(root/'service')
        require({p.name for p in service.iterdir() if p.name.endswith(('-before.json', '-after.json'))}
                == {f'{k}-{phase}.json' for k in records for phase in ('before', 'after')}, 'observation set')
        for i, (key, row) in enumerate(records.items(), 1):
            require(proofs[key] == _receipt(root, row, proofs[key]['evidence'], mock, i), 'receipt')
        require(dispatch._read(root/'gate.json') == _gate(seal, proofs), 'changed setup gate')
        end = dispatch._loads(dispatch._read(service/'released.json'))
        require(end['returned'] is True and end['monitor_ok'] is True and end['pending'] is None
                and type(end['posts']) is int and end['posts'] == POSTS
                and type(end['samples']) is int and end['samples'] > 0 and end.get('mock', False) is mock
                and end['service_exited'] is True and end['pins_exited'] is True and end['port_free'] is True
                and end['nvml_failure'] is None and not any(p.name == 'nvml-failure.json' for p in service.iterdir())
                and end['pilot_sha256'] == proofs[PILOT]['evidence'], 'incomplete monitoring/release')
        if not mock:
            require(end['remaining'] == [] and end['listener'] is None and not end['monitor_error']
                    and not end['shutdown_error'], 'residual process or monitoring error')
        return records
