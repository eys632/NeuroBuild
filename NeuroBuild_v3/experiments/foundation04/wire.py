"""Loopback-only, single independent chat per request. No sampling retries on answer quality."""
import hashlib
import json
from pathlib import Path
import time
import urllib.request
import datetime
import sys
import os

HERE=Path(__file__).resolve().parent
ROOT=HERE.parents[1]
LAB=ROOT/'runtime/foundations/04'
MODEL='qwen3-coder:30b'
DIGEST='06c1097efce0431c2045fe7b2e5108366e43bee1b4603a7aded8f21689e90bca'
OPTIONS=dict(temperature=.2,top_p=.9,num_ctx=16384,num_predict=2048)
TIMEOUT=100
URL='http://127.0.0.1:11504/api/'
OPENER=urllib.request.build_opener(urllib.request.ProxyHandler({}))


def encode(value):
    return json.dumps(value,ensure_ascii=False,allow_nan=False,separators=(',',':')).encode('utf8')


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def read(path):
    return json.loads(path.read_bytes())


def save(path,value):
    path.parent.mkdir(exist_ok=True,parents=True)
    with path.open('xb') as f:
        f.write(encode(value))


def api(path,data=None):
    rq=urllib.request.Request(URL+path,data=data,headers={'Content-Type':'application/json'})
    with OPENER.open(rq,timeout=TIMEOUT) as r:
        return r.read()


def identity():
    tags=json.loads(api('tags'))
    tag=next(o for o in tags['models'] if o['name']==MODEL)
    version=json.loads(api('version'))['version']
    if tag['digest']!=DIGEST or version!='0.40.21':
        raise ValueError('Ollama version or digest changed')
    return dict(version=version,model=tag)


def payload(messages,seed):
    return dict(model=MODEL,messages=messages,options=dict(OPTIONS,seed=seed),stream=False,keep_alive='15m')


def invoke(dest,body):
    dest.mkdir(parents=True,exist_ok=False)
    raw=encode(body)
    (dest/'request.json').write_bytes(raw)
    stamp=datetime.datetime.now(datetime.timezone.utc).isoformat()
    start=time.perf_counter()
    meta=dict(utc=stamp,request=digest(raw),model_digest=DIGEST)
    try:
        response=api('chat',raw)
        meta.update(seconds=time.perf_counter()-start,response=digest(response))
        (dest/'response.json').write_bytes(response)
        parsed=json.loads(response)
        if parsed.get('model')!=MODEL or not parsed.get('done') or 'error' in parsed:
            raise RuntimeError('incomplete transport')
        text=parsed['message']['content']
        if not isinstance(text,str):
            raise ValueError('no public content')
        meta.update(ok=True,content_sha=digest(text.encode()),**{k:parsed.get(k) for k in
          ('prompt_eval_count','eval_count','prompt_eval_duration','eval_duration','total_duration','load_duration','done_reason')})
    except Exception as exc:
        meta.update(ok=False,error=str(exc)[:200],seconds=time.perf_counter()-start)
    save(dest/'meta.json',meta)
    return meta


def smoke():
    from tasks import PILOT
    from spec import prompt,FORMATS
    base=LAB/('smoke-'+datetime.datetime.now().strftime('%Y%m%d-%H%M%S'))
    save(base/'identity.json',identity())
    print(base,flush=True)
    for fmt in FORMATS:
        meta=invoke(base/fmt,payload(prompt(fmt,PILOT),41))
        print(fmt,meta,flush=True)
        save(base/(fmt+'-ps.json'),json.loads(api('ps')))


def run(folder):
    frozen=read(folder/'frozen.json')
    if identity()!=frozen['identity']:
        raise ValueError('model mismatch')
    for name,h in frozen['sources'].items():
        if digest((HERE/name).read_bytes())!=h:
            raise ValueError('source drift '+name)
    for i,(key,h) in enumerate(frozen['requests'].items(),1):
        item=folder/'requests'/(key+'.json')
        if digest(item.read_bytes())!=h:
            raise ValueError('prompt drift')
        group=folder/'calls'/key
        prior=sorted(group.glob('*/meta.json'))
        if any(read(m)['ok'] for m in prior):
            continue
        if len(prior)>=2 or any(not (p/'meta.json').is_file() for p in group.glob('*')):
            print('blocked or interrupted',key,flush=True)
            continue
        for attempt in range(len(prior)+1,3):
            dest=group/str(attempt)
            meta=invoke(dest,read(item))
            print(i,key,attempt,meta['ok'],meta.get('eval_count'),round(meta['seconds'],2),flush=True)
            if meta['ok']:
                break
            time.sleep(3)
            identity()
        if i in (1,54,108,162,180):
            save(dest/'ps.json',json.loads(api('ps')))


if __name__=='__main__':
    if sys.argv[1]=='smoke':
        smoke()
    elif sys.argv[1]=='run':
        run(Path(sys.argv[2]).resolve())
