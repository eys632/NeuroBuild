"""Study 11 lanes. Reuse the journal format and reservation/receipt logic, never the old run."""
from contextlib import contextmanager
import json
import os

from paths11 import RUN
import dispatch10 as dispatch
import collection_p02 as previous
from packets import LOAD, PILOT
from stage10 import encode, exclusive, require, sha, source
from schedule11 import schedule

LIVE = RUN / 'live'


def directory(path, create=False):
    require(path.is_relative_to(RUN) and path.resolve() == path, 'outside study 11')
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
    require(dispatch.HEX.fullmatch(seal) and list(plan) == [LOAD, PILOT, *(s['key'] for s in schedule())]
            and len(set(plan.values())) == 146, 'seal or plan')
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


def send(root, seal, plan, gpu, *, mock, progress):
    with books(root, seal, plan, mock=mock) as (pilot, main):
        require(all(r['state'] == 'unreached' for b in (pilot, main) for r in b.rows.values()),
                'already attempted or unresolved')
        proofs = {}
        for book in (pilot, main):
            for index, (key, _) in enumerate(book.plan):
                def guard(actual, phase):
                    require(actual == key, 'order drift')
                    if phase == 'before':
                        return gpu.guard(key, phase)
                    row = book.row(index)
                    require(row['state'] == 'received' and row['receipt_sha'], 'unresolved POST')
                    require(gpu.guard(key, phase) is True, 'device verification')
                    fingerprint = gpu.proof(key)
                    previous.verified_record(root, row, fingerprint, mock)
                    proofs[key] = dict(evidence=fingerprint, receipt=row['receipt_sha'])
                    return True

                dispatch._one(book, index, gpu.transport, guard, mock)
                row = book.row(index)
                require(row['state'] == 'confirmed' and not row['hold'], 'unconfirmed')
                progress(key, len(proofs))
            book.verify()
            if book is pilot:
                save(root/'gate.json', encode(dict(seal=seal, setup=proofs)))
        save(root/'proofs.json', encode(dict(seal=seal, proofs=proofs)))


def read_complete(root, seal, plan, *, mock=False):
    """Reconstruct every raw receipt and anchor from disk, with no transport."""
    with books(root, seal, plan, mock=mock) as (pilot, main):
        records = {**pilot.rows, **main.rows}
        doc = json.loads(source(root/'proofs.json'))
        proofs = doc['proofs']
        require(doc['seal'] == seal and list(proofs) == list(plan), 'proof index')
        for key, row in records.items():
            require(row['state'] == 'confirmed' and not row['hold']
                    and proofs[key]['receipt'] == row['receipt_sha'], 'receipt')
            previous.verified_record(root, row, proofs[key]['evidence'], mock)
        gate = dict(seal=seal, setup={k: proofs[k] for k in (LOAD, PILOT)})
        require(source(root/'gate.json') == encode(gate), 'changed gate')
        end = json.loads(source(root/'service/released.json'))
        require(end['returned'] is True and end['monitor_ok'] is True and end['pending'] is None
                and end['posts'] == 146 and end['samples'] > 0 and bool(end.get('mock')) == mock
                and end['pilot_sha256'] == proofs[PILOT]['evidence'], 'incomplete monitoring/release')
        return records
