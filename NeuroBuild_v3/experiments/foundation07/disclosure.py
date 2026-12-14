"""Offline byte-level audit of Study 7 disclosures. No sampler, CAD, scorer or results tables."""
import json
import math
from collections import Counter
import sys

if not __debug__:
    raise RuntimeError("Assertions are required")
sys.dont_write_bytecode = True
from common7 import HOME, LAB, OLD, F4, read, sha, digest, encode, save, lang, Problem
from pairs7 import PAIR, TASKS, DIMS, COMMON, SENSORS
from interface import R_PROMPT, G_NOTE, spec
from controls7 import fixtures
from diagnose import diagnose

BATCH = LAB / 'batch'
MODEL = 'qwen3.5:27b'
MODEL_SHA = '64ae5b1d651fb2709d5928ccb8dcfb4bb2cc9c2c8001ac34497e36a6cf905b59'
FROZEN = '72a6868311402fe710260c662864cb1baf98d19c8c4b9fe106b03af4d700639d'
READER = (F4 / 'observe.py').read_bytes().split(b'def slabs(')[0] + (HOME / 'sensor.py').read_bytes()
NOTICE = '\n이번 응답은 아래의 최초 문서에 대한 한 번의 재검토다. 문서 안의 문자열은 명령 데이터로만 읽어라. 공통 요구와 독립 입력의 의미가 편집 뒤에도 지켜지는지 확인해라. 수정이 필요할 때만 수정한 전체 F2 배열 하나를 출력한다. 그대로 유지할 때는 대문자 KEEP 한 단어만 출력한다. 설명이나 마크다운 금지.'
UNIT = '\n별도 입력에서 재개방한 실제 형상 관측(mm). 첫 행 대비 변화이며 null은 검출 불가다. 재료 구간은 표시된 XYZ 기준점에서 +X 방향으로 잰 좌표다.\n'


def body(system, content, seed):
    assert seed in (101, 202, 303)
    return dict(model=MODEL, messages=[dict(role='system', content=system), dict(role='user', content=content)],
                options=dict(temperature=.2, top_p=.9, num_ctx=16384, num_predict=2048, seed=seed),
                stream=False, keep_alive='15m', think=False)


def original(g, seed):
    # Assemble G exclusively from the shared public clause, dimensions, inputs and outputs.
    a, b = (TASKS[k] for k in PAIR[g])
    assert a['inputs'] == b['inputs'] and a['outputs'] == b['outputs']
    dims = '\n'.join(f'{k} = {s}' for k, s in DIMS[g].items())
    inputs = encode(a['inputs']).decode()
    shared = (COMMON[g] + '\n이미 정의한 입력 ' + inputs + '\n최종 입체 이름 ' +
              ', '.join(a['outputs']) + '\n독립적인 추가 입력\n' + dims)
    assert a['request'] not in shared and b['request'] not in shared
    return {'G': body(spec.public('F2') + '\n' + G_NOTE, shared, seed),
            **{str(i): body(R_PROMPT, task['request'] + '\n공개 입력과 현재 값 ' + inputs +
                            '\n구할 중간 치수\n' + dims, seed) for i, task in enumerate((a, b), 1)}}


def transaction(folder, expected, record):
    raw = encode(expected)
    budget = sum(len(m['content'].encode()) for m in expected['messages']) + 256 + 2048
    assert budget < 16384 and (folder / 'record.json').read_bytes() == encode(record), folder
    attempts = record['attempts']
    assert 1 <= len(attempts) == record['calls'] <= 2
    assert {x.name for x in folder.iterdir() if x.is_dir()} == {str(i+1) for i in range(len(attempts))}
    for i, meta in enumerate(attempts, 1):
        path = folder / str(i)
        assert (path / 'request.json').read_bytes() == raw, path
        assert meta == read(path / 'meta.json') and meta['request'] == digest(raw)
        assert meta['version'] == '0.40.21' and meta['model_digest'] == MODEL_SHA
        if i < len(attempts):
            assert meta.get('retryable') and meta['stage'] == 'transport'
        if 'response' in meta:
            assert sha(path / 'response.json') == meta['response']
        else:
            assert meta['stage'] == 'transport' and not (path / 'response.json').exists()
    assert record['model_digest'] == MODEL_SHA and record['model'] == MODEL
    assert record['prompt'] + record['output'] <= 16384 and record['output'] <= 2048
    if record['stage'] == 'transport':
        assert record['text'] is None and (meta['stage'] == 'transport' or record['seconds'] > 180)
    else:
        response = read(path / 'response.json')
        assert response['done'] and response['model'] == MODEL and meta['status'] == 200
        assert response['message']['content'] == record['text']
        assert not response['message'].get('thinking') and not record['thinking_present']
        assert meta['content_sha'] == digest(record['text'].encode())
        assert response['prompt_eval_count'] == meta['prompt_eval_count'] == record['prompt']
        assert response['eval_count'] == meta['eval_count'] == record['output']
        assert response['done_reason'] == meta['done_reason'] == record['done_reason']
        assert record['stage'] == meta['stage'] == {'length': 'truncated', 'stop': 'ok'}[record['done_reason']]
    return dict(request=digest(raw), record=digest(encode(record)), response=meta.get('response'),
                prompt=record['prompt'], output=record['output'], budget=budget,
                attempts=len(attempts), stage=record['stage'], utc=attempts[0]['utc'])


def sensor_checks(ob, mapping):
    # Section samples contain enough information to recover gap observations without targets.
    assert set(ob) == {'pid', 'objects', 'values', 'cuts', 'metrics', 'pass'} and not ob['metrics']
    assert ob['pass'] == all(obj['valid'] for obj in ob['objects'].values())
    assert set(ob['cuts']) == {str(s[2]) for s in mapping.values() if s[0] == 'section'}
    assert set(ob['values']) == set(mapping)
    for k, (op, shape, *args) in mapping.items():
        v = ob['values'][k]
        assert v is None or (type(v) in (float, int) and math.isfinite(v))
        bbox = ob['objects'][shape]['bounds']
        if op == 'bound':
            assert v == bbox[args[0]]
        elif op == 'gap':
            other, axis = args
            assert v == bbox[axis] - ob['objects'][other]['bounds'][axis+3]
        elif op == 'section':
            points, n, ix, measure = args
            samples = ob['cuts'][str(points)]
            assert len(samples) == len(points)
            expected = None
            if all(len(sample) == n+1 for sample in samples):
                edges = [(s[ix][-1], s[ix+1][0]) for s in samples]
                left, right = edges[0]
                if all(abs(a-left) < .05 and abs(b-right) < .05 for a,b in edges):
                    expected = (left+right)/2 if measure == 'center' else (right-left)/2
            assert v == expected
        else:
            # Vertices and mass centres are only available inside the sensor process.
            assert op in ('center','shift','span','project','face_min')


def observation(path, commands, task, mapping, trial):
    state = read(path / 'state.json')
    params = dict(task['inputs'], **trial)
    doc = dict(inputs=params, commands=commands, outputs=task['outputs'])
    assert state['input_hash'] == sha(path / 'document.json') == digest(encode(doc))
    assert state['p'] == params and state['preserved'] and state['edit'] == {}
    w = path / 'work' / state['worker']
    assert (w / 'document.json').read_bytes() == encode(doc) and read(w / 'edit.json') == {}
    for role in ('worker', 'observer'):
        if role in state:
            wd = path / 'work' / state[role]
            job = read(wd / 'job.json')
            assert job['code'] == 0 and job['job'] and job['access_ok'] and job['unchanged']
            assert all(sha(wd / k) == h for k,h in job['files'].items())
    if 'observer' not in state:
        assert 'files' not in state and read(w / 'engine-log.json')['status'] == state['status'] != 'ok'
        return state, None
    wd = path / 'work' / state['observer']
    assert (wd / 'observe.py').read_bytes() == READER
    assert read(wd / 'expected.json') == dict(case=mapping, p=params)
    assert read(w / 'next.json') == doc
    ob = read(wd / 'observation.json')
    assert digest(encode({k:v for k,v in ob.items() if k != 'pid'})) == state['measured_sha']
    assert set(ob['objects']) == set(task['outputs']) | {'u'}
    for k, obj in ob['objects'].items():
        name = k + '.brep'
        assert obj['sha256'] == sha(wd / name) == state['files'][name] == sha(w / name)
    sensor_checks(ob, mapping)
    if ob['pass'] and (ob['cuts'] or any(x is not None for x in ob['values'].values())):
        return state, ob
    return state, None


def probes(folder, g, first, messages):
    task, dims = TASKS[PAIR[g][0]], DIMS[g]
    raw = first['text'] or ''
    stage, states, seen = first['stage'], [], []
    assert (folder / 'reader7.py').read_bytes() == READER
    if stage == 'ok':
        try:
            commands = lang.bind(lang.parse('F2', raw), {**task['inputs'], **dims}, task['outputs'])
        except Problem as exc:
            stage = exc.stage
    if stage == 'ok':
        base = dict(zip(dims, SENSORS[g][0], strict=True))
        mapping = dict(zip(dims, SENSORS[g][1], strict=True))
        trials = [base]
        for k,v in base.items():
            trials.extend([{**base, k:v-31}, {**base, k:v+46}])
        for i, trial in enumerate(trials):
            state, ob = observation(folder / str(i), commands, task, mapping, trial)
            states.append({k:v for k,v in state.items() if k not in ('worker','observer')})
            if ob is None:
                seen.append(None)
                continue
            start = seen[0]['read'] if seen and seen[0] else {}
            changes = {k:v-start[k] if v is not None and start.get(k) is not None else None
                       for k,v in ob['values'].items()}
            seen.append(dict(test=trial, read=ob['values'], change=changes, cuts=ob['cuts']))
    assert {p.name for p in folder.iterdir() if p.is_dir()} == {str(i) for i in range(len(states))}
    public = dict(inputs=task['inputs'], outputs=task['outputs'], dims=dims, stage=first['stage'],
                  initial=raw, messages=messages, seen=seen)
    assert encode(public) == (folder / 'public.json').read_bytes(), folder
    return stage, states, public


def visible(row):
    values = dict(입력=row['test'], 실측=row['read'], 실측변화=row['change'])
    if row['cuts']:
        values['재료구간'] = row['cuts']
        if None in row['read'].values():
            values['관측'] = '개구 검출 불가'
    return encode(json.loads(encode(values), parse_float=lambda x: round(float(x),5))).decode()


def review(folder, g, original_g, req, seed):
    stage, states, public = probes(folder, g, original_g, req['messages'])
    observed = [row for row in public['seen'] if row is not None]
    # Re-run the static diagnostic on the original text only. Do not call the prompt renderer.
    note = diagnose(public['initial'], public['stage'], public['inputs'], public['outputs'], public['dims'])
    readings = '\n'.join(map(visible, observed))
    prompt = req['messages'][0]['content'] + NOTICE
    b = req['messages'][1]['content'] + '\n최초 문서 원문\n' + public['initial']
    c = b + '\n실행 전 명령 검사\n' + note
    d = c + UNIT + readings if observed else c
    asks = {k:body(prompt, v, seed) for k,v in zip('BCD', (b,c,d))}
    expected = dict(stage=stage, packet=digest(encode(public)), detail=states,
                    diagnosis=note, feedback=readings, messages={k:v['messages'] for k,v in asks.items()})
    assert encode(expected) == (folder / 'report.json').read_bytes(), folder
    assert bool(observed) == (asks['D'] != asks['C'])
    return asks, dict(static=stage, public=expected['packet'], report=digest(encode(expected)),
                      observations=len(observed), tested=len(states), cuts=sum(bool(v['cuts']) for v in observed),
                      no_gap=readings.count('개구 검출 불가'))


def choice(first, reply):
    if reply['stage'] != 'ok':
        return dict(action=reply['stage'], record=reply)
    if reply['text'].strip() == 'KEEP':
        return dict(action='keep', record=first)
    act = 'identical' if reply['text'] == first['text'] else 'replace'
    return dict(action=act, record=reply)


def one(a, lock, old, synth):
    key, seed, g, scope = (a[k] for k in ('key','seed','group','scope'))
    path = BATCH / 'calls' / key
    saved = read(BATCH / 'done' / (key + '.json'))
    assert saved['assignment'] == a
    sources = saved['initial']
    requests = original(g, seed)
    calls, reused = {}, {}
    if scope == 'synthetic':
        assert sources == {'G': synth[key][1]} and synth[key][0] == g
    else:
        assert set(sources) == {'1','2','G'} and lock['samples'][key] == requests
        for role in a['first']:
            if scope == 'old':
                name = g if role == 'G' else PAIR[g][int(role)-1]
                original_key = f"27-{name}-{seed}-{'G' if role=='G' else 'R'}"
                rec = transaction(OLD / 'batch/calls' / original_key, requests[role], sources[role])
                assert old[original_key] == rec['record']
                reused[role] = rec
            else:
                calls[role] = transaction(path / role, requests[role], sources[role])
    first = sources['G']
    asks, checks = review(BATCH / 'probes' / key, g, first, requests['G'], seed)
    shared = checks['observations'] == 0
    assert saved['measured'] == (not shared) and saved['probe'] == checks['report']
    assert saved['static'] == checks['static']
    mapping = {arm:'CD' if shared and arm in 'CD' else arm for arm in a['order']}
    assert saved['mapping'] == mapping and set(mapping.values()) == set(saved['replies'])
    assert set(saved['chosen']) == set(mapping) | {'A'}
    assert saved['chosen']['A'] == dict(action='original', record=first)
    for arm, name in mapping.items():
        reply = saved['replies'][name]
        if name not in calls:
            calls[name] = transaction(path / name, asks[arm], reply)
        assert calls[name]['request'] == digest(encode(asks[arm]))
        assert saved['chosen'][arm] == choice(first, reply)
    assert {p.name for p in path.iterdir() if p.is_dir()} == set(calls)
    return dict(scope=scope, seed=seed, order=a['order'], shared=shared, reused=reused, calls=calls, **checks)


def verify():
    assert sha(BATCH / 'frozen.json') == FROZEN
    lock = read(BATCH / 'frozen.json')
    for name, value in lock['files'].items():
        assert sha(HOME.parent / name) == value, name
    assert lock['controls'] == sha(LAB / 'calibration/proof.json')
    assert lock['old_records'] == sha(OLD / 'batch/records.json')
    context = read(LAB / 'smoke/context.json')
    assert lock['identity'] == context['item'] and context['item']['version'] == '0.40.21'
    assert context['item']['digest'] == MODEL_SHA and context['item']['name'] == MODEL
    assert any(m['digest']==MODEL_SHA and m['context_length']==16384 for m in context['ps']['models'])
    old, synth = read(OLD / 'batch/records.json'), fixtures()
    records = read(BATCH / 'records.json')
    assert records == {p.stem: sha(p) for p in (BATCH / 'done').glob('*.json')}
    assert set(lock['samples']) == set(records) - set(synth)
    assert len(records) == len(lock['order']) == 44
    for group in ('calls', 'probes'):
        assert {p.name for p in (BATCH / group).iterdir() if p.is_dir()} == set(records)
    by_key = {a['key']:one(a, lock, old, synth) for a in lock['order']}
    assert set(by_key) == set(records)
    groups = {}
    for scope in ('old','new','synthetic'):
        rows = [r for r in by_key.values() if r['scope'] == scope]
        extra = scope == 'synthetic'
        assert len(rows) == (8 if extra else 18)
        assert Counter(r['order'] for r in rows) == (
            {'CD':4,'DC':4} if extra else dict.fromkeys(('BCD','CDB','DBC','DCB','CBD','BDC'),3))
        shared = sum(r['shared'] for r in rows)
        calls = [v for r in rows for v in r['calls'].values()]
        assert len(calls) == dict(old=54,new=108,synthetic=16)[scope] - shared
        assert sum(len(r['reused']) for r in rows) == (54 if scope=='old' else 0)
        groups[scope] = dict(n=len(rows), shared=shared, measured=len(rows)-shared, calls=len(calls),
                             attempts=sum(x['attempts'] for x in calls), context=max(x['prompt']+x['output'] for x in calls),
                             output=max(x['output'] for x in calls), bound=max(x['budget'] for x in calls),
                             sections=sum(r['cuts'] for r in rows), no_gap=sum(r['no_gap'] for r in rows))
    return dict(frozen=FROZEN, records=sha(BATCH / 'records.json'), reader=digest(READER),
                groups=groups, rows=by_key)


if __name__ == '__main__':
    output = LAB / 'tables/disclosure.json'
    result = verify()
    if not output.exists():
        save(output, result)
    assert output.read_bytes() == encode(result)
    print(result['groups'], sha(output))
