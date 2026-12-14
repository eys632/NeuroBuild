"""Offline audit of the public fields, fresh transactions, accounting and saved hashes."""
from collections import Counter
from datetime import datetime
from pathlib import Path
import csv
import hashlib
import json
import math
import sys

if not __debug__:
    raise RuntimeError("Use Python without -O")
sys.dont_write_bytecode = True
import pairs8 as p

HERE = Path(__file__).resolve().parent
LAB = HERE.parents[1] / "runtime/foundations/08"
BATCH = LAB / "batch"
MODEL = "qwen3.5:27b"
DIGEST = "64ae5b1d651fb2709d5928ccb8dcfb4bb2cc9c2c8001ac34497e36a6cf905b59"
VERSION = "0.40.21"
# Hash the fixed grammar, including exactly one equivalent public example per arm.
# The user turn below is constructed separately, with no access to the task oracle.
SYSTEM = {
    "R0":"2cba4e91d5aa1a57da4e05942961de213c4d486b303be897ed18613edac4a0c7",
    "R1":"f9aefe5a2b49129f5c40f4eed210f934243e4e8983eeeabf7edf986e24a85fbe",
    "G0":"72b445ee335c3f16d4e3e68ea27a51d1647ca30d5fd196ca2ef4875b3078f323",
    "G1":"9ff8f1d0f09fbd9f9add5624965015a050d57db39ce54cb23709ffc83243ddeb",
    "G2":"0b3b0e4bc9bd52c375f9969eb9b29908ed611abca30747ca613acba119279d8b",
}
PLAN = "b153a905dd22f3cf393a1deb2794fceec430e435e987b398d533c5d57fb60fa5"
PACKETS = "79d108e2d40a8fc33f3c33c79fe285ba5469406e318b7c28d853e21512e0724e"
PREVIOUS = "72a6868311402fe710260c662864cb1baf98d19c8c4b9fe106b03af4d700639d"


def encode(value):
    return json.dumps(value, ensure_ascii=False, allow_nan=False, separators=(',', ':')).encode()


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def data(path):
    raw = path.read_bytes()
    out = json.loads(raw)
    assert encode(out) == raw, path
    return out


def request(messages, seed):
    return dict(model=MODEL, messages=messages,
                options=dict(temperature=.2, top_p=.9, num_ctx=16384, num_predict=2048, seed=seed),
                stream=False, keep_alive='15m', think=False)


def user_text(group, role):
    first, second = [p.TASKS[k] for k in p.PAIR[group]]
    assert first['inputs'] == second['inputs'] and first['outputs'] == second['outputs']
    assert first['request'] != second['request']
    raw = encode(first['inputs']).decode()
    dims = '\n'.join(key+' = '+definition for key, definition in p.DIMS[group].items())
    if role.startswith('G'):
        return (p.COMMON[group] + '\n이미 정의한 입력 ' + raw + '\n최종 입체 이름 ' +
                ', '.join(first['outputs']) + '\n독립적인 추가 입력\n' + dims)
    task = second if role.endswith('b') else first
    return task['request'] + '\n공개 입력과 현재 값 ' + raw + '\n구할 중간 치수\n' + dims


def audit_requests(plan, packets):
    old = LAB.parent/'07/batch/frozen.json'
    assert sha(old.read_bytes()) == PREVIOUS
    originals = data(old)['samples']
    assert sha(encode(plan)) == PLAN and sha(encode(packets)) == PACKETS
    assert len(plan) == len(packets) == 54
    assert [(r['key'],r['order']) for r in plan] == [(k,list(v)) for k,v in packets.items()]
    assert {(b['group'],b['seed']) for b in plan} == {(g,s) for g in p.PAIR for s in (101,202,303)}
    by_role, lengths, ids, reused = Counter(), Counter(), set(), 0
    for block in plan:
        g, key, seed = block['group'], block['key'], block['seed']
        assert key == f'{g}-{seed}' and block['scope'] == str(6+list(p.PAIR).index(g)//6)
        assert sorted(block['order']) == ['G0','G1','G2','R0a','R0b','R1a','R1b']
        for role, body in packets[key].items():
            mode = role[:2]
            system = body['messages'][0]['content']
            assert sha(system.encode()) == SYSTEM[mode]
            user = user_text(g,role)
            raw = encode(request([dict(role='system',content=system),dict(role='user',content=user)],seed))
            assert raw == encode(body), (key,role)
            ids.add(sha(raw))
            by_role[mode] += 1
            lengths[mode] = max(lengths[mode], len((system+user).encode()))
            if block['scope'] != '8' and mode in ('R0','G0'):
                old_role = {'R0a':'1','R0b':'2','G0':'G'}[role]
                assert encode(originals[key][old_role]) == raw
                reused += 1
    assert len(ids) == 378 and reused == 108 and max(lengths.values())+256+2048 < 16384
    assert by_role == dict(R0=108,R1=108,G0=54,G1=54,G2=54)
    order = {}
    for scope in '678':
        blocks = [b['order'] for b in plan if b['scope']==scope]
        kinds = {kind:Counter(' '.join(r for r in seq if r.startswith(kind)) for seq in blocks)
                 for kind in 'RG'}
        assert sorted(kinds['G'].values()) == [3]*6
        assert sorted(kinds['R'].values()) == [4,4,5,5]
        order[scope] = kinds
    return dict(plan=PLAN, packets=PACKETS, systems=SYSTEM, expected=by_role,
                previous_prompt_matches=reused, max_message_bytes=lengths, orders=order)


def transaction(folder, body, smoke=False):
    """Inspect the single saved request and response without invoking the client."""
    raw = encode(body)
    path = folder/'1'
    assert {f.name for f in folder.iterdir()} == {'1','context.json' if smoke else 'record.json'}, folder
    assert (path/'request.json').read_bytes() == raw, folder
    m = data(path/'meta.json')
    assert m['request'] == sha(raw) and m['version'] == VERSION and m['model_digest'] == DIGEST
    assert math.isfinite(m['seconds']) and m['seconds'] >= 0
    utc = datetime.fromisoformat(m['utc'])
    assert utc.utcoffset().total_seconds() == 0
    status, text = m['stage'], None
    assert status in ('ok','truncated','transport')
    files = {'meta.json','request.json'}
    if 'response' in m:
        files.add('response.json')
        response = (path/'response.json').read_bytes()
        assert sha(response) == m['response']
        if status != 'transport':
            doc = json.loads(response)
            assert m['status'] == 200 and doc['model']==MODEL and doc['done'] is True and 'error' not in doc
            created = datetime.fromisoformat(doc['created_at'].replace('Z','+00:00'))
            assert -2 <= (created-utc).total_seconds() <= m['seconds']+2, folder
            message = doc['message']
            assert message['role']=='assistant' and not message.get('thinking') and not m['thinking_present']
            text = message['content']
            assert m['content_sha'] == sha(text.encode())
            assert doc['done_reason'] == ('stop' if status=='ok' else 'length')
            for field in ('done_reason','prompt_eval_count','eval_count','prompt_eval_duration',
                          'eval_duration','total_duration','load_duration'):
                assert doc.get(field) == m[field], field
            assert all(type(doc[k]) is int and doc[k]>=0 for k in ('prompt_eval_count','eval_count'))
        else:
            from transport import _parse
            failed, result = _parse(MODEL,m['status'],response)
            assert result is None and all(m[k]==v for k,v in failed.items())
    else:
        assert status=='transport' and m['error'] and 'retryable' in m
    assert files == {f.name for f in path.iterdir()}
    if m['seconds'] > 180:
        status, text = 'transport', None
    row = dict(utc=m['utc'], request=m['request'], response=m.get('response'), public=m.get('content_sha'),
               stage=status, seconds=m['seconds'], prompt=m.get('prompt_eval_count',0),
               output=m.get('eval_count',0), meta=sha(encode(m)))
    assert row['prompt']+row['output']<=16384 and row['output']<=2048
    if not smoke:
        rec = dict(text=text,stage=status,calls=1,model=MODEL,model_digest=DIGEST,seconds=m['seconds'],
                   attempts=[m],transport=int(m['stage']=='transport'),prompt=row['prompt'],output=row['output'],
                   eval_ns=m.get('eval_duration') or 0,done_reason=m.get('done_reason'),
                   thinking_present=m.get('thinking_present'))
        assert (folder/'record.json').read_bytes() == encode(rec), folder
        row['record'] = sha(encode(rec))
    return row


def preflight():
    """Can run before seal. Never calls the server, writes files or imports answers."""
    smoke = LAB/'smoke'
    context = data(smoke/'context.json')
    tag = context['item']
    assert (tag['name'],tag['digest'],tag['version']) == (MODEL,DIGEST,VERSION)
    assert any(x['digest']==DIGEST and x['context_length']==16384 for x in context['ps']['models'])
    pilot = transaction(smoke,request([dict(role='user',content='연결 점검. OK 한 단어만 답해 줘.')],47),True)
    assert pilot['stage']=='ok'
    path = BATCH/'frozen.json'
    if path.is_file():
        fixed = data(path)
        assert fixed['identity'] == tag and fixed['prior']==PREVIOUS
        assert fixed['controls']==sha((LAB/'calibration/proof.json').read_bytes())
        for name, expected in fixed['sources'].items():
            source = (HERE.parent/name).resolve()
            assert source.is_relative_to(HERE.parent) and sha(source.read_bytes())==expected, name
        plan, packets = fixed['plan'], fixed['requests']
    else:
        from sampling import blocks, payload
        plan = list(blocks(p))
        packets = {b['key']:{role:payload(p,b,role) for role in b['order']} for b in plan}
    return dict(smoke=pilot, model=MODEL, version=VERSION, digest=DIGEST,
                frozen=sha(path.read_bytes()) if path.exists() else None, **audit_requests(plan,packets))


def verify():
    report = preflight()
    assert report['frozen']
    frozen = data(BATCH/'frozen.json')
    records = data(BATCH/'records.json')
    keys = list(frozen['requests'])
    assert list(records) == keys
    assert {x.name for x in (BATCH/'calls').iterdir()} == set(keys)
    assert {x.name for x in (BATCH/'done').iterdir()} == {k+'.json' for k in keys}
    with (LAB/'prior/sources.csv').open(encoding='utf-8-sig',newline='') as stream:
        old = list(csv.DictReader(stream))
    assert len(old)==108
    historical = {r['response'] for r in old}
    same_public = {r['request']:r['content'] for r in old}
    rows = []
    previous = datetime.fromisoformat(report['smoke']['utc'])
    for key, requests in frozen['requests'].items():
        folder = BATCH/'calls'/key
        assert {p.name for p in folder.iterdir()} == set(requests)
        done = data(BATCH/'done'/(key+'.json'))
        assert list(done) == list(requests) and sha(encode(done)) == records[key]
        for role, body in requests.items():
            item = transaction(folder/role,body)
            assert item['record']==done[role]
            stamp = datetime.fromisoformat(item['utc'])
            assert stamp > previous, (key,role)
            previous = stamp
            assert item['response'] not in historical, (key,role)
            matched = same_public.get(item['request'])
            rows.append(dict(block=key,role=role,prior_request=bool(matched),
                             repeated_public=bool(matched and matched==item['public']),**item))
    replies = [r['response'] for r in rows if r['response']]
    assert len(replies)==len(set(replies)) and len(rows)==378
    assert sum(r['prior_request'] for r in rows)==108
    usage = {}
    for mode in SYSTEM:
        group = [r for r in rows if r['role'].startswith(mode)]
        usage[mode] = dict(calls=len(group), stages=Counter(r['stage'] for r in group),
                           prompt=sum(r['prompt'] for r in group), output=sum(r['output'] for r in group),
                           seconds=sum(r['seconds'] for r in group),
                           max_context=max(r['prompt']+r['output'] for r in group))
    return dict(**report, records=sha(encode(records)), attempts=len(rows), replies=len(replies),
                stages=Counter(r['stage'] for r in rows), usage=usage,
                repeated_public=sum(r['repeated_public'] for r in rows), transactions=rows)


if __name__ == '__main__':
    if sys.argv[1:]==['preflight']:
        print(encode(preflight()).decode())
    elif sys.argv[1:]==['verify']:
        evidence = verify()
        path = LAB/'tables/disclosure.json'
        path.parent.mkdir(parents=True,exist_ok=True)
        if not path.exists():
            with path.open('xb') as stream:
                stream.write(encode(evidence))
        assert path.read_bytes()==encode(evidence)
        print(path,sha(path.read_bytes()),evidence['stages'],evidence['usage'])
    else:
        raise SystemExit('disclosure8.py preflight | verify')
