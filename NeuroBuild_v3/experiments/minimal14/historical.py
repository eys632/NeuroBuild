"""Exact first observe request replay. Original input includes the original proposals."""
from .protocol import *
OUT=LAB/'historical'
def main():
    core.check_isolation()
    queue=[]
    for view,p,j,t in archived():
        if view[0] not in 'DE':continue
        first=next(((n,c) for n,c in enumerate(j['calls'],1) if c['stage']=='observe' and c['attempt']==t['attempt']),None)
        if not first:continue
        i,c=first
        body=read(p/f'call-{i}.json')
        payload=json.loads(body['messages'][1]['content'])
        assert payload['execution']['current_candidate']==t['candidate_sha256']
        assert j['request']==payload['request'] and payload['selected']==j['selected_ids']
        queue.append((view,c['action'] if 'action' in c else json.loads(c['public_response'])['action'],body))
    assert len(queue)==29
    queue.sort(key=lambda r:r[2]['model'])
    write(OUT/'manifest.json',dict(code={f:digest((HERE/f).read_bytes()) for f in ['protocol.py','historical.py']},
          order=[(v,fingerprint(b)) for v,_,b in queue]))
    models={n:identity(n) for n in MODELS}
    for i,(view,action,body) in enumerate(queue,1):
        dst=OUT/(view+'.json')
        if not dst.exists():
            rec=invoke(models[body['model']],body)
            write(dst,dict(rec,original_action=action))
        record=read(dst)
        assert record['body']==body
        print(i,view,action,record['action'],record['duration_ms'],flush=True)
    write(OUT/'sealed.json',{v:digest((OUT/(v+'.json')).read_bytes()) for v,_,_ in queue})
if __name__=='__main__':main()
