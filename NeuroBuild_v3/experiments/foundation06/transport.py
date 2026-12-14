"""Pinned, loopback-only Ollama requests and read-only replay for Study 6."""
import datetime
import hashlib
import http.client
import json
from pathlib import Path
import sys
import time
import uuid


HERE = Path(__file__).resolve().parent
LAB = HERE.parents[1] / 'runtime/foundations/06'
HOST, PORT = '127.0.0.1', 11506
VERSION = '0.40.21'
MODEL30, MODEL27 = MODELS = ('qwen3-coder:30b', 'qwen3.5:27b')
DIGESTS = {
    MODEL30: '06c1097efce0431c2045fe7b2e5108366e43bee1b4603a7aded8f21689e90bca',
    MODEL27: '64ae5b1d651fb2709d5928ccb8dcfb4bb2cc9c2c8001ac34497e36a6cf905b59',
}
OPTIONS = dict(temperature=.2, top_p=.9, num_ctx=16384, num_predict=2048)
TIMEOUT, WAIT = 100, 180


def encode(value):
    return json.dumps(value, ensure_ascii=False, allow_nan=False, separators=(',', ':')).encode('utf8')


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def _save(path, raw):
    with path.open('xb') as f:
        f.write(raw)


def _request(endpoint, raw=None, timeout=TIMEOUT):
    # No OS proxy, redirect, alternate endpoint, remote model or pull API.
    if endpoint not in ('version', 'tags', 'ps', 'chat'):
        raise ValueError('unsupported local endpoint')
    client = http.client.HTTPConnection(HOST, PORT, timeout=timeout)
    try:
        client.request('GET' if raw is None else 'POST', '/api/'+endpoint, raw,
                       {'Content-Type': 'application/json'})
        response = client.getresponse()
        return response.status, response.read()
    finally:
        client.close()


def _get(endpoint):
    status, raw = _request(endpoint)
    if status != 200:
        raise RuntimeError(f'{endpoint} returned {status}')
    return json.loads(raw)


def identity():
    version = _get('version')['version']
    if version != VERSION:
        raise ValueError('Ollama version changed')
    tags = {item['name']: item for item in _get('tags')['models']}
    return {name: dict(version=version, **tags[name]) for name in MODELS
            if name in tags and tags[name]['digest'] == DIGESTS[name]}


def payload(model, messages, seed):
    if model not in MODELS or type(seed) is not int:
        raise ValueError('unregistered model or seed')
    # Preserve the exact 30B byte stream, including field order, used in studies 4 and 5.
    body = dict(model=model, messages=messages, options=dict(OPTIONS, seed=seed),
                stream=False, keep_alive='15m')
    if model == MODEL27:
        body['think'] = False
    return body


def _parse(model, status, response):
    """Retain measurements for truncated responses. Only public content can be graded."""
    meta = dict(response=digest(response), status=status, stage='transport')
    try:
        data = json.loads(response)
        if status != 200 or data.get('model') != model or data.get('done') is not True or 'error' in data:
            raise ValueError('HTTP status or incomplete response')
        message = data['message']
        text = message['content']
        if type(text) is not str or message.get('role') != 'assistant':
            raise ValueError('missing public reply')
        for k in ('prompt_eval_count', 'eval_count'):
            if type(data[k]) is not int or data[k] < 0:
                raise ValueError('missing token accounting')
        meta.update(content_sha=digest(text.encode('utf8')), thinking_present=bool(message.get('thinking')),
                    **{k:data.get(k) for k in ('done_reason', 'prompt_eval_count', 'eval_count',
                       'eval_duration', 'prompt_eval_duration', 'total_duration', 'load_duration')})
        if data['eval_count'] > OPTIONS['num_predict'] or data['done_reason'] not in ('length', 'stop'):
            raise ValueError('unexpected budget or finish reason')
        meta['stage'] = 'truncated' if data['done_reason'] == 'length' else 'ok'
        return meta, text
    except (ValueError, AttributeError, KeyError, TypeError, RecursionError) as exc:
        meta['error'] = str(exc)[:160]
        return meta, None


def _send(dest, model, raw, remaining):
    dest.mkdir(parents=True, exist_ok=False)
    _save(dest/'request.json', raw)
    meta = dict(utc=datetime.datetime.now(datetime.timezone.utc).isoformat(),
                request=digest(raw), model_digest=DIGESTS[model], version=VERSION)
    start = time.perf_counter()
    try:
        status, response = _request('chat', raw, min(TIMEOUT, remaining))
    except (OSError, http.client.HTTPException) as exc:
        # Never resample after a possibly processed request with an unknown outcome.
        meta.update(seconds=time.perf_counter()-start, stage='transport',
                    error=type(exc).__name__, retryable=isinstance(exc, ConnectionRefusedError))
    else:
        meta['seconds'] = time.perf_counter()-start
        _save(dest/'response.json', response)
        meta.update(_parse(model, status, response)[0])
    _save(dest/'meta.json', encode(meta))


def _load(dest, model, raw):
    if not (dest/'meta.json').is_file():
        raise RuntimeError(f'unresolved transaction, no resampling: {dest}')
    meta = json.loads((dest/'meta.json').read_bytes())
    if (meta['version'] != VERSION or meta['model_digest'] != DIGESTS[model]
            or meta['request'] != digest(raw) or (dest/'request.json').read_bytes() != raw):
        raise ValueError('request or identity drift')
    path = dest/'response.json'
    if 'response' in meta:
        verified, text = _parse(model, meta['status'], path.read_bytes())
        if any(meta[k] != v for k, v in verified.items()) or 'retryable' in meta:
            raise ValueError('response drift')
        return meta, text
    if (path.exists() or meta['stage'] != 'transport'
            or meta['retryable'] != (meta['error'] == 'ConnectionRefusedError')):
        raise ValueError('inconsistent failure record')
    return meta, None


def call(folder, body, offline=False):
    """One planned sample. Existing attempts always take precedence over live transport."""
    folder = Path(folder).resolve()
    if folder == LAB.resolve() or not folder.is_relative_to(LAB.resolve()):
        raise ValueError('expected a dedicated study 6 sample directory')
    model = body['model']
    raw = encode(body)
    if raw != encode(payload(model, body['messages'], body['options']['seed'])):
        raise ValueError('payload drift')
    attempts = []
    elapsed = 0
    for n in (1, 2):
        dest = folder/str(n)
        if not dest.exists():
            if offline or (n == 1 and (folder/'2').exists()):
                raise RuntimeError(f'missing transport transaction: {dest}')
            if model not in identity():
                raise RuntimeError('pinned local model unavailable')
            _send(dest, model, raw, WAIT-elapsed)
        meta, text = _load(dest, model, raw)
        attempts.append(meta)
        elapsed += meta['seconds']
        if not meta.get('retryable') or elapsed >= WAIT:
            break
    if (folder/str(len(attempts)+1)).exists():
        raise ValueError('unplanned extra transaction')
    stage = meta['stage'] if elapsed <= WAIT else 'transport'
    return dict(text=text if stage != 'transport' else None, stage=stage, calls=len(attempts),
                model=model, model_digest=DIGESTS[model], seconds=elapsed, attempts=attempts,
                transport=sum(m['stage']=='transport' for m in attempts),
                prompt=sum(m.get('prompt_eval_count', 0) for m in attempts),
                output=sum(m.get('eval_count', 0) for m in attempts),
                eval_ns=sum(m.get('eval_duration') or 0 for m in attempts),
                done_reason=meta.get('done_reason'), thinking_present=meta.get('thinking_present'))


def smoke():
    folder = LAB/'transport'/('smoke-'+uuid.uuid4().hex)
    folder.mkdir(parents=True)
    print(folder, flush=True)
    registered = identity()
    _save(folder/'identity.json', encode(registered))
    messages = [dict(role='system', content='연결 점검이다. 한 단어로만 답한다.'),
                dict(role='user', content='연결되었으면 OK라고 답해 줘.')]
    for model in registered:
        dest = folder/model.split(':')[1]
        body = payload(model, messages, 47)
        result = call(dest, body)
        if result != call(dest, body, offline=True):
            raise ValueError('replay mismatch')
        ps = _get('ps')
        _save(dest/'ps.json', encode(ps))
        _save(dest/'result.json', encode(result))
        print({k:v for k,v in result.items() if k != 'attempts'}, flush=True)
        print([(x['name'], x['context_length'], x['size_vram']) for x in ps['models']], flush=True)


if __name__ == '__main__':
    if sys.argv[1:] != ['smoke']:
        raise SystemExit('usage: transport.py smoke')
    smoke()
