"""Local evidence only. No inference, CAD or dispatch functions."""
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path

from pairs09b import LAB, RUN, csv_bytes, read_table, require, unique
from vocabulary09b import CONTRACT, evaluate

HERE = Path(__file__).absolute().parent
ORIGINAL = '8b93f05a31beb0823b7f311e6eb2d8239aacb5510089d7f09ec5b304166eff28'
PLAN = '6d96a1bfefba56f3235cb5496dc2868078f4fb2fb00eb47b12eeb6a436c7471c'
PINS = {
    'protocol.md': 'bc3b3379597cd32892891a32c1ea2f65d8eb8f76ae687a0567b8f35cd2fafdc0',
    'vocabulary09b.py': '19a6808d87eea58d30450c36998f1faa8806c9a3ea5d10afe0089da037315768',
    'test_vocabulary09b.py': 'bec892b8246a89a768c588641bbc088c9b7fd2a81bc00b45ab2fd1df54686f44',
}
MODEL = 'qwen3.5:27b'
DIGEST = '64ae5b1d651fb2709d5928ccb8dcfb4bb2cc9c2c8001ac34497e36a6cf905b59'
PUBLIC = '\n이미 정의한 입력 '
NAMES = '\n최종 입체 이름 '
DIMS = '\n독립적인 추가 입력\n'


def encode(obj):
    return json.dumps(obj, ensure_ascii=False, separators=(',', ':'), allow_nan=False).encode()


def parse(data):
    return json.loads(data, object_pairs_hook=unique)


def sha(data):
    return sha256(data).hexdigest()


def read(path, digest=None):
    require(path.resolve(strict=True) == path and path.is_file() and path.stat().st_nlink == 1, 'linked input')
    data = path.read_bytes()
    require(digest is None or sha(data) == digest, 'digest ' + path.name)
    return data


def write(path, content):
    if type(content) != bytes:
        content = (json.dumps(content, ensure_ascii=False, indent=2, allow_nan=False)+'\n').encode()
    with path.open('xb') as handle:
        handle.write(content)
    path.chmod(0o400)


def receipt(data, slot):
    require(sha(data) == slot['receipt'], 'BR receipt sha')
    head, raw = data.split(b'\n', 1)
    header = parse(head)
    proof = header.pop('header_sha')
    require(proof == sha(encode(header)) and header['key'] == slot['key'] and
            header['request'] == slot['request'] and header['response_sha'] == sha(raw)
            and header['status'] == 200 and header['phase'] == 'receive', 'BR header')
    answer = parse(raw)
    require(answer['done'] is True and answer['done_reason'] == 'stop' and answer['model'] == MODEL and
            answer['message']['role'] == 'assistant' and not answer['message'].get('thinking'), 'BR termination')
    return answer['message']['content'], sha(raw)


def public_fields(br, seed, system_sha):
    system, user = br['messages']
    require(system['role'] == 'system' and sha(system['content'].encode()) == system_sha and
            user['role'] == 'user' and set(user) == set(system) == {'role', 'content'}, 'BR messages')
    opts = dict(temperature=0.2, top_p=0.9, num_ctx=16384, num_predict=2048, seed=seed)
    expect = dict(model=MODEL, messages=[system, user], options=opts, stream=False, keep_alive='15m', think=False)
    require(seed in (101, 202, 303) and encode(br) == encode(expect), 'BR packet contract')
    request, remaining = user['content'].split(PUBLIC)
    values, objects = remaining.split(NAMES)
    inputs = parse(values)
    outputs = tuple(objects.split(', '))
    require(type(inputs) is dict and encode(inputs).decode() == values and all(outputs), 'public rendering')
    return request, tuple(inputs), outputs


def render(br, g_system, dims):
    user = br['messages'][1]['content'] + DIMS + '\n'.join(k+' = '+v for k, v in dims.items())
    messages = [dict(role='system', content=g_system), dict(role='user', content=user)]
    require(sum(len(m['content'].encode()) for m in messages)+256+2048 < 16384, 'context limit')
    return encode(dict(br, messages=messages))


def audit(source, pairs):
    for name, fingerprint in PINS.items():
        read(HERE / name, fingerprint)
    frozen = parse(read(source / 'freeze/prepared.json', ORIGINAL))
    require(frozen['id'] == RUN, 'wrong preparation')
    for filename, digest in [('contract09.py', CONTRACT), ('plan09.py', PLAN)]:
        require(frozen['source']['experiments/foundation09/'+filename] == digest, 'interface pin')
        read(HERE.parent / 'foundation09' / filename, digest)
    plan = frozen['messages']
    hashes = parse(read(pairs / 'summary.json'))['source_sha256']
    table = read(source / 'review/relations.json', hashes['review/relations.json'])
    relations = parse(table)
    base = Path('runs') / RUN / 'collector'
    ledger = parse(read(source/base/'checkpoint.json', hashes[str(base/'checkpoint.json')]))
    data = ledger['data']
    require(sha(encode(data)) == ledger['sha256'] and
            data['manifest']['fingerprints'] == frozen['fingerprints'], 'manifest')
    slots = data['slots']
    keys = [b['key']+'-'+role for b in plan['plan'] for role in b['roles']]
    require(keys == data['manifest']['plan'] == [s['key'] for s in slots] and len(set(keys)) == 396, 'order')
    matched = read_table(read(pairs / 'details.csv'))
    require([r['BG_key'] for r in matched] == [key for key in keys if key.split('-')[-1] in ('BGa','BGb')],
            'BG order')
    g_sha = plan['systems']['CG']
    require(g_sha == plan['systems']['D'], 'G2 pin')
    prior = {}
    for i, s in enumerate(slots):
        if s['key'].split('-')[-1] not in ('BGa', 'BGb'):
            continue
        base_name = source/base/f'{i:03}'
        if s['state'] == 'skipped':
            for suffix in ('.request.json', '.receipt'):
                name = base_name.with_suffix(suffix)
                require(not name.exists() and not name.is_symlink(), 'unexplained BG file')
            continue
        raw = read(base_name.with_suffix('.request.json'), s['request'])
        system = parse(raw)['messages'][0]
        require(system['role'] == 'system' and sha(system['content'].encode()) == g_sha, 'G2 system')
        prior[i] = raw
    require(len(prior) == 45, 'BG count')
    g_system = parse(next(iter(prior.values())))['messages'][0]['content']
    records, packets, targets = [], {}, []
    for row in matched:
        i = int(row['BG_slot'])-1
        br, bg = slots[i-1], slots[i]
        require(br['key'] == row['BR_key'] and br['state'] == 'received' and bg['key'] == row['BG_key']
                and plan['packets'][bg['key']] == dict(dynamic=br['key'], schema='definitions-only')
                and plan['packets'][br['key']] == br['request'], 'BR dependency')
        packet = parse(read(source/base/f'{i-1:03}.request.json', br['request']))
        first, response_sha = receipt(read(source/base/f'{i-1:03}.receipt'), br)
        req, inputs, outputs = public_fields(packet, int(row['seed']), plan['systems']['BR'])
        # The decision is strictly a function of these four fields.
        result = evaluate(req, inputs, outputs, first)
        for extra in result['extras']:
            for hit in extra['witnesses']:
                require(req[hit['start']:hit['stop']] == extra['token'] and
                        req[hit['start']:hit['word_stop']] == hit['word'] == extra['token']+hit['suffix'],
                        'source span')
        # Only after classification, reconcile with the prior review.
        rel = relations[row['B_key']]
        kept = result['decision'] == 'retained'
        require((i in prior) == kept == rel['definition_ok'] == (row['BG']=='sent')
                and rel['r_key'] == br['key'] and not result['reason']
                and set(rel['oov']) == {e['token'] for e in result['extras']}, 'baseline '+br['key'])
        identity = dict(slot=i+1, key=bg['key'], br_key=br['key'], seed=int(row['seed']),
                        br_request_sha=br['request'], br_receipt_sha=br['receipt'], response_sha=response_sha,
                        first_sha=sha(first.encode()), public_sha=sha(req.encode()))
        request_sha = None
        if result['dims'] is not None:
            body = render(packet, g_system, result['dims'])
            request_sha = sha(body)
            if kept:
                require(body == prior[i] and request_sha == bg['request'], 'wire mismatch '+bg['key'])
            else:
                require(bg['state'] == 'skipped' and result['decision'] == 'new', 'already submitted')
                filename = f"{i+1:03}.request.json"
                packets[filename] = body
                targets.append(dict(identity, file=filename, sha256=request_sha, size=len(body)))
        flags = sorted({f for e in result['extras'] for f in e['flags']})
        records.append(dict(identity, decision=result['decision'], extras=result['extras'], flags=flags,
                            wire_identical=True if kept else None, rendered_sha=request_sha,
                            isolated_r0_stage=rel['isolated_r0_stage']))
    require(len(records) == 72 and len({t['slot'] for t in targets}) == len(targets) <= 22, 'budget')
    budget = dict(mode='offline-unsubmitted', order='original BG slots, one-based', model=MODEL, digest=DIGEST,
                  quantization='Q4_K_M', system_sha=g_sha, freeze_sha=ORIGINAL, rule_pins=PINS,
                  bg_limit=len(targets), br_limit=0, unrelated_pilot_limit=int(bool(targets)), retries=0,
                  targets=targets)
    return records, packets, budget


def run(source, output):
    source, output = Path(source).absolute(), Path(output).absolute()
    require(source == LAB/'09' and output.is_relative_to(LAB/'09b') and output.resolve() == output,
            'study paths')
    records, packets, budget = audit(source, output.parent/'pairs')
    output.mkdir(mode=0o700)
    (output/'packets').mkdir(mode=0o700)
    for name, data in packets.items():
        write(output/'packets'/name, data)
    write(output/'budget.json', budget)
    write(output/'decisions.json', records)
    flat = []
    for row in records:
        terms = [e['token'] for e in row['extras']]
        flat.append(dict(slot=row['slot'], key=row['key'], decision=row['decision'],
                         flags='|'.join(row['flags']), distinct='|'.join(dict.fromkeys(terms)),
                         occurrences=len(terms), wire_identical=row['wire_identical'],
                         isolated_r0_stage=row['isolated_r0_stage'], rendered_sha=row['rendered_sha']))
    write(output/'decisions.csv', csv_bytes(flat))
    return Counter(r['decision'] for r in records)
