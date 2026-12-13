"""Cache sealed, neutral, original/candidate-specific observations; no ground truth."""
from .protocol import LAB,HERE,vm,read,write,digest,fingerprint,ready
from experiments.minimal16.measure import measure
from .protocol import OLD
from experiments.minimal16.invariants import validate
from experiments.minimal12 import api
PAIR=LAB/'pairs'
CACHE=LAB/'measurements'

def path(s,v):
    return CACHE/(fingerprint([s['sha256'],s['selected_ids'],v['sha256']])+'.json')

def catalog(s):
    return read(CACHE/(s['sha256']+'.json'))

def record(s,v):
    m=read(path(s,v))
    assert s['sha256']==m['input_sha256'] and v['sha256']==m['candidate_sha256']
    return dict(runner=read(PAIR/v['runner']),measurement=m,code_sha256=None,
                attempt=1,input_sha256=s['sha256'],candidate_sha256=v['sha256'])

def run():
    ready()
    for p,h in read(OLD/'measurements/sealed.json')['files'].items():
        assert digest((OLD/'measurements'/p).read_bytes())==h
        write(CACHE/p,read(OLD/'measurements'/p))
    for s in read(PAIR/'inputs.json')['jobs']:
        raw=(PAIR/s['filename']).read_bytes()
        assert digest(raw)==s['sha256']
        c=CACHE/(s['sha256']+'.json')
        if not c.exists():write(c,api.catalog(raw))
        for v in s['variants']:
            out=path(s,v)
            candidate=(PAIR/v['filename']).read_bytes()
            assert digest(candidate)==v['sha256'] and read(PAIR/v['runner'])['verification']['status']=='passed'
            if not out.exists():write(out,measure(raw,candidate,s['selected_ids'],[]))
            validate(record(s,v)['measurement'],source=s['sha256'],candidate=v['sha256'],selected=s['selected_ids'],live=True)
        print(s['key'],'measured',flush=True)
    write(CACHE/'sealed.json',dict(files={p.name:digest(p.read_bytes())for p in CACHE.glob('*.json')if p.name!='sealed.json'},
          code={f:digest((HERE/f).read_bytes())for f in ['../minimal16/measure.py','../minimal16/observe_guest.py','observations.py']}))

if __name__=='__main__':run()
