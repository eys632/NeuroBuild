"""Read study 12 evidence independently. No collector, live imports, locks or writes."""
from hashlib import sha256
from itertools import product
import json
import os
import stat

from paths12b import ORIGINAL, RESULT, SEAL

SETUP = ['preload-p02', 'pilot-p02']
META = ('public.json', 'assignments.json', 'truth.json', 'audit.json', 'controls.json')


def _require(ok, why):
    if not ok:
        raise ValueError(why)


def _sha(raw):
    return sha256(raw).hexdigest()


def _read(name):
    """Only fixed files beneath the original run. Refuse links, drift and special files."""
    path = ORIGINAL / name
    _require(path.is_relative_to(ORIGINAL) and '..' not in path.parts, 'outside study')
    fd = os.open('/', os.O_RDONLY | os.O_DIRECTORY)
    try:
        for part in path.parts[1:-1]:
            child = os.open(part, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=fd)
            os.close(fd)
            fd = child
        flags = os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK
        with os.fdopen(os.open(path.name, flags, dir_fd=fd), 'rb') as file:
            before = os.fstat(file.fileno())
            _require(stat.S_ISREG(before.st_mode) and before.st_nlink == 1 and
                     before.st_size <= 16 * 1024**2, 'invalid archive file')
            data = file.read(before.st_size + 1)
            after = os.stat(path.name, dir_fd=fd, follow_symlinks=False)
            _require(os.path.samestat(before, after) and before.st_ctime_ns == after.st_ctime_ns
                     and before.st_size == len(data) == after.st_size, 'archive changed during read')
            return data
    finally:
        os.close(fd)


def _unique(items):
    doc = dict(items)
    _require(len(doc) == len(items), 'duplicate JSON field')
    return doc


def _json(raw):
    return json.loads(raw.decode('utf-8'), object_pairs_hook=_unique,
                      parse_constant=lambda _: _require(False, 'nonfinite JSON'))


def _line(data):
    return json.dumps(data, ensure_ascii=False, allow_nan=False, separators=(',', ':')).encode() + b'\n'


def _freeze():
    raw = _read('frozen/freeze.json')
    _require(_sha(raw) == SEAL and _read('seal.sha256') == (SEAL + '\n').encode(), 'freeze seal')
    freeze = _json(raw)
    _require(freeze['run'] == ORIGINAL.name and freeze['limits'] == dict(load=1, pilot=1, trial=108)
             and _sha(_read('origin11.json')) == freeze['exploratory_sha'], 'freeze identity')
    names = [f'{i:03}.json' for i in range(110)]
    files = {name: _read('frozen/' + name) for name in [*names, *META]}
    _require({k: _sha(v) for k, v in files.items()} == freeze['files'], 'frozen files')
    slots = _json(files['assignments.json'])
    keys = [f'f{s["family"]}-{s["intent"]}-{s["seed"]}-{s["arm"]}' for s in slots]
    expected = {f'f{f}-{i}-{s}-{a}' for f, i, s, a in product(range(1, 7), 'ab', (101, 202, 303), 'ABC')}
    _require(len(keys) == 108 and set(keys) == expected and [s['key'] for s in slots] == keys
             and freeze['order'] == SETUP + keys, 'assignment coverage or order')
    model = freeze['environment']['model']
    _require(all(_json(files[name])['model'] == model for name in names), 'request model')
    plan = [[k, freeze['files'][name]] for k, name in zip(freeze['order'], names, strict=True)]
    return slots, plan, model, _json(files['truth.json']), _json(files['public.json'])


def _envelope(raw, key, model):
    """Only interpret the outer API response. Keep the submission string as received."""
    reply = _json(raw)
    _require(reply['model'] == model and reply['done'] is True and not reply.get('error'), 'response envelope')
    reason = reply['done_reason']
    msg = reply.get('message', {})
    tokens = {dest: reply[src] for dest, src in [('tokens_in', 'prompt_eval_count'), ('tokens_out', 'eval_count')]
              if type(reply.get(src)) is int and 0 <= reply[src] <= 16384}
    if key == SETUP[0]:
        _require(reason == 'load' and not reply.get('response')
                 and all(type(reply.get(k, 0)) is int and not reply.get(k) for k in ('prompt_eval_count', 'eval_count'))
                 and not any(msg.get(k) for k in ('thinking', 'content', 'tool_calls')), 'preload')
        return dict(stage='load', reason=reason, text='', **tokens)
    if reason == 'length' and key != SETUP[1]:
        return dict(stage='truncated', reason=reason, text='', **tokens)
    _require(reason == 'stop' and msg['role'] == 'assistant' and not msg.get('thinking')
             and not msg.get('tool_calls') and type(msg['content']) is str, 'generation envelope')
    msg['content'].encode('utf-8')
    return dict(stage='ok', reason=reason, text=msg['content'], **tokens)


def _lane(name, plan, model):
    folder = f'live/journal/{name}/'
    lines = _read(folder + 'events.jsonl').splitlines(keepends=True)
    _require(len(lines) == 1 + 3 * len(plan) and
             lines[0] == _line(['study10-v1', 'live', name, SEAL, plan]), 'ledger header or event count')
    # Each step chains the previous ASCII hex digest including its trailing newline.
    heads = []
    prev = b''
    for line in lines:
        prev = _sha(prev + line).encode() + b'\n'
        heads.append(prev)
    _require(_read(f'live/anchor/{name}/heads.sha256') == b''.join(heads), 'ledger chain')
    rows = {}
    for i, (key, request_sha) in enumerate(plan):
        reserve, receipt, confirm = lines[1+3*i:4+3*i]
        _require(reserve == _line(['reserve', i, key, request_sha]), 'request binding')
        wire = _read(folder + f'{i:03}.response')
        digest, receipt_sha = _sha(wire), _sha(receipt)
        elapsed = _json(receipt)[-1]
        _require(type(elapsed) is int and elapsed >= 0 and
                 receipt == _line(['receipt', i, 'received', 200, digest, elapsed]), 'wire receipt')
        _require(confirm == _line(['confirm', i, receipt_sha, None]), 'confirmation')
        rows[key] = dict(key=key, request_sha=request_sha, response_sha=digest, receipt_sha=receipt_sha,
                         state='confirmed', status=200, hold=False, evidence_sha=None,
                         latency_ms=elapsed / 1_000_000, **_envelope(wire, key, model))
    return rows


def _proofs(records):
    evidence = _json(_read('live/proofs.json'))
    proofs = evidence['proofs']
    _require(evidence['seal'] == SEAL and list(proofs) == list(records), 'proof index')
    gate = _json(_read('live/gate.json'))
    _require(gate == dict(seal=SEAL, setup={k: proofs[k] for k in SETUP}), 'setup gate')
    for n, (key, row) in enumerate(records.items(), 1):
        prefix = 'live/service/' + key
        raw = _read(prefix + '-after.json')
        _require(proofs[key] == dict(evidence=_sha(raw), receipt=row['receipt_sha']), 'proof binding')
        before, after = _json(_read(prefix + '-before.json')), _json(raw)
        sample, clock = after['sample'], after['clock']
        _require(not after.get('mock') and after['request_sha256'] == row['request_sha']
                 and after['response_sha256'] == row['response_sha'] and before['posts'] + 1 == after['posts'] == n
                 and sample['loaded'] and sample['runner']
                 and clock['start'] <= clock['sent'] < clock['headers'] <= clock['end'], 'service receipt')
        if key == SETUP[0]:
            _require(not before['sample']['loaded'], 'preload state')
        else:
            _require(sample['runner'] == before['sample']['runner'], 'runner changed')
        if key == SETUP[1]:
            _require(row['text'].strip() and after['proof']['positive'] > 0, 'pilot proof')
    end = _json(_read('live/service/released.json'))
    _require(end['returned'] is True and end['monitor_ok'] is True and end['pending'] is None
             and end['posts'] == 110 and end['samples'] > 0 and not end.get('mock')
             and end['pilot_sha256'] == proofs[SETUP[1]]['evidence'], 'release proof')


def read_archive():
    """Return only 108 main records, truth, public inputs and the pinned primary result."""
    slots, plan, model, truth, public = _freeze()
    primary = _read('primary.json')
    _require(_sha(primary) == RESULT and _read('replay.json') == primary, 'primary/replay bytes')
    doc = _json(primary)
    _require(doc['seal'] == SEAL and len(doc['rows']) == len(slots), 'primary identity')
    pilot = _lane('pilot', plan[:2], model)
    main = _lane('main', plan[2:], model)
    _proofs({**pilot, **main})
    for slot, row in zip(slots, doc['rows'], strict=True):
        record = main[slot['key']]
        usage = {k: record.get(k) for k in ('request_sha', 'response_sha', 'tokens_in', 'tokens_out', 'latency_ms')}
        expected = dict(**slot, **usage, envelope=record['stage'])
        _require(all(row[k] == v for k, v in expected.items()), 'primary receipt mapping')
    return main, truth, public, doc
