"""Study 13 only. Keep the append-only two-lane journal and single-attempt transport."""
from contextlib import contextmanager
import os

from paths13 import RUN
import collection_p02 as previous
import dispatch10 as dispatch
from live13 import LOAD, PILOT, POSTS, validate
from stage10 import encode, exclusive, require, sha, source

LIVE = RUN / 'live'


def directory(path, create=False):
    require(path.is_relative_to(RUN) and '..' not in path.parts and path.resolve() == path, 'outside study 13')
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
    require(type(mock) is bool and (root.parent == RUN/'tmp' if mock else root == LIVE), 'lane')
    require(dispatch.HEX.fullmatch(seal), 'seal')
    validate(plan)
    directory(root)
    paths = [directory(root/k, create) for k in ('journal', 'anchor')]
    with exclusive(paths[0]), exclusive(paths[1]):
        def build(lane, items, cls):
            dirs = [directory(path/lane, create) for path in paths]
            book = cls(*dirs, [(k, sha(v)) for k, v in items], seal, mock, lane == 'pilot', create)
            book.requests = dict(items)
            return book

        pilot = build('pilot', list(plan.items())[:2], previous.SetupBook)
        main = build('main', list(plan.items())[2:], dispatch._Journal)
        require(all({s.name for s in p.iterdir()} == {'pilot', 'main'} for p in paths), 'lane drift')
        yield pilot, main
        pilot.verify()
        main.verify()


def _receipt(root, row, digest, mock, sequence):
    previous.verified_record(root, row, digest, mock)
    after = dispatch._loads(source(root/'service'/(row['key']+'-after.json')))
    require(after['posts'] == sequence and bool(after.get('mock')) == mock, 'service POST sequence')
    return dict(evidence=digest, receipt=row['receipt_sha'])


def _gate(seal, proofs):
    return encode(dict(seal=seal, setup={k: proofs[k] for k in (LOAD, PILOT)}))


def send(root, seal, plan, gpu, *, mock, progress):
    """No automatic retry. Only a clean prefix in the same open session can continue."""
    with books(root, seal, plan, mock=mock) as (pilot, main):
        records = {**pilot.rows, **main.rows}
        prefix = [k for k, r in records.items() if r['state'] == 'confirmed']
        require(not any(r['hold'] or r['state'] not in ('confirmed', 'unreached') for r in records.values())
                and prefix == list(plan)[:len(prefix)] and len(prefix) < POSTS, 'spent or unresolved attempt')
        require(gpu.open and gpu.out == root/'service' and gpu.pending is None and gpu.packets == plan
                and list(gpu.proofs) == prefix and gpu.posts == len(prefix) and gpu.sent == set(prefix),
                'different or unresolved session')
        proofs = {k: _receipt(root, records[k], gpu.proof(k), mock, i) for i, k in enumerate(prefix, 1)}
        gate = root/'gate.json'
        for book in (pilot, main):
            for index, (key, _) in enumerate(book.plan):
                if key in proofs:
                    continue

                def guard(actual, phase):
                    require(actual == key, 'order drift')
                    if phase == 'before':
                        require(gpu.posts == len(proofs) < POSTS and gpu.sent == set(proofs)
                                and list(gpu.proofs) == list(proofs), 'session drift')
                        if book is main:
                            pilot.verify()
                            require(source(gate) == _gate(seal, proofs), 'changed setup gate')
                        return gpu.guard(key, phase)
                    row = book.row(index)
                    require(row['state'] == 'received' and row['receipt_sha'], 'unresolved POST')
                    require(gpu.guard(key, phase) is True, 'device verification')
                    proofs[key] = _receipt(root, row, gpu.proof(key), mock, len(proofs)+1)
                    return True

                dispatch._one(book, index, gpu.transport, guard, mock)
                row = book.row(index)
                require(row['state'] == 'confirmed' and not row['hold'] and gpu.posts == len(proofs),
                        'unconfirmed receipt or unexpected service POST')
                if key == PILOT:
                    pilot.verify()
                    save(gate, _gate(seal, proofs))
                progress(key, len(proofs))
            book.verify()
            if book is pilot:
                require(source(gate) == _gate(seal, proofs), 'changed setup gate')
        require(gpu.posts == len(proofs) == POSTS and list(proofs) == list(plan), 'incomplete study')
        save(root/'proofs.json', encode(dict(seal=seal, proofs=proofs)))


def read_complete(root, seal, plan, *, mock=False):
    """Reconstruct and cross-check both lanes without a device or transport."""
    with books(root, seal, plan, mock=mock) as (pilot, main):
        records = {**pilot.rows, **main.rows}
        doc = dispatch._loads(source(root/'proofs.json'))
        proofs = doc['proofs']
        require(doc['seal'] == seal and list(proofs) == list(plan), 'proof index')
        for i, (key, row) in enumerate(records.items(), 1):
            require(row['state'] == 'confirmed' and not row['hold']
                    and proofs[key] == _receipt(root, row, proofs[key]['evidence'], mock, i), 'receipt')
        require(source(root/'gate.json') == _gate(seal, proofs), 'changed setup gate')
        end = dispatch._loads(source(root/'service/released.json'))
        require(end['returned'] is True and end['monitor_ok'] is True and end['pending'] is None
                and end['posts'] == POSTS and end['samples'] > 0 and bool(end.get('mock')) == mock
                and end['pilot_sha256'] == proofs[PILOT]['evidence'], 'incomplete monitoring/release')
        if not mock:
            require(end['remaining'] == [] and end['listener'] is None and not end['monitor_error']
                    and not end['shutdown_error'], 'residual process or monitoring error')
        return records
