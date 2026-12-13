"""Local experiment only. No publication channel or reference labels."""
from pathlib import Path
from hashlib import sha256
import json, time
import psutil
from backend import autonomous_agent as core
from backend.code_agent import LocalModel,utc

HERE=Path(__file__).resolve().parent
ROOT=HERE.parents[1]
LAB=ROOT/'runtime/generalization/experiment14'
OLD=LAB.parent/'experiment13'
MODELS=['qwen3-coder:30b','qwen3.5:27b']
def digest(data):
    return sha256(data).hexdigest()
def read(path):
    return json.loads(path.read_bytes())
def write(path,data):
    raw=json.dumps(data,ensure_ascii=False,allow_nan=False,indent=2).encode()
    path.parent.mkdir(parents=True,exist_ok=True)
    if path.exists():
        if path.read_bytes()!=raw:raise RuntimeError('Changed immutable artifact '+str(path))
        return
    with path.open('xb') as f:f.write(raw)

def fingerprint(doc):
    return digest(core.compact(doc).encode())

def identity(name):
    model=LocalModel(name)
    before=read(LAB/'before.json')
    old=read(OLD/'frozen.json')
    snap=before['models'][MODELS.index(name)]
    assert all(model.identity[k]==snap[k] for k in ('digest','quantization','capabilities','ollama_version'))
    assert model.identity['digest']==old['arms']['D' if name==MODELS[0] else 'E']['digest']
    assert old['settings']['options']==core.OPTIONS and old['settings']['budget']==core.LIMITS
    return model

def archived():
    spec=read(OLD/'frozen.json')
    assert digest((OLD/'frozen.json').read_bytes())==(OLD/'frozen.sha256').read_text()
    for entry in spec['order']:
        folder=OLD/'jobs'/entry['job_id']
        job=read(folder/'result.json')
        assert job['input_sha256']==spec['inputs']['sha256']
        assert job['request']==spec['inputs']['jobs'][entry['case']-1]['request']
        for t in job['attempts']:
            if not t.get('candidate_sha256'):continue
            view=entry['key']+'-'+str(t['attempt'])
            assert digest((OLD/'views'/view/'candidate.ifc').read_bytes())==t['candidate_sha256']
            assert t['runner']['verification']['status']=='passed'
            yield view,folder,job,t

def invoke(model,body):
    assert body['model']==model.identity['name']
    assert body['options']['num_ctx']==core.OPTIONS['num_ctx']
    assert body.get('think',False)==False
    start=time.monotonic()
    rec=dict(body=body,input_hash=fingerprint(body),digest=model.identity['digest'],time=utc(),public_response='',action='invalid')
    try:
        reply=model.request('/api/chat',body)
        assert reply['model']==body['model'] and reply['done']
        rec.update(stats={k:reply.get(k) for k in ('prompt_eval_count','eval_count','eval_duration','load_duration','done_reason')})
        rec['duration_ms']=round((time.monotonic()-start)*1000)
        rec['ram_used']=psutil.virtual_memory().used
        rec['resident']=next(r for r in core.residents(model) if r['digest']==rec['digest'])
        answer=reply['message']['content'].rpartition('</think>')[-1].strip()
        if '<think>' not in answer:
            rec['public_response']=answer
        if reply['done_reason']=='stop':
            obj=json.loads(rec['public_response'])
            if set(obj)==set(body['format']['required']):
                rec['response_order']=list(obj)
                rec['parsed']=obj
                rec['action']=obj['action']
    except Exception as exc:
        rec['error']=str(exc)[:250]
    rec.setdefault('duration_ms',round((time.monotonic()-start)*1000))
    return rec
