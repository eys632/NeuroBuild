"""Precommitted, exposure-limited messages. No fixture input reaches payload construction."""
import sys
from pathlib import Path
from collections import Counter
from interface import LAB,HERE,F5,F4,messages,encode,digest,read,save,sha
from cases import TASKS,PAIR,FAMILY,DIMS,COMMON,NEW
import transport as tr

SEEDS=[101,202,303]
MODELS={'30':tr.MODEL30,'27':tr.MODEL27}

def inputs(group):
    return [dict(model=full,model_id=short,seed=s,pair=g,case=k,scope='new' if k in NEW else 'old',
                    key=f'{short}-{g if role=="G" else k}-{s}-{role}',mode=role)
            for short,full in MODELS.items() for g,pair in PAIR.items() if group==g
            for s in SEEDS for role in 'DRG' for k in (pair[:1] if role=='G' else pair)]

def schedule():
    rows=[r for g in PAIR for r in inputs(g)]
    blocks={}
    for m in MODELS:
        out=[]
        for i,s in enumerate(SEEDS):
            for j in range(6):
                g=list(PAIR)[(j+2*i)%6]
                pair=PAIR[g]
                a,b=pair if (i+j)%2==0 else pair[::-1]
                pattern=[('D',a),('R',b),('G',pair[0]),('R',a),('D',b)]
                offset=(j+i*2)%5
                for role,k in pattern[offset:]+pattern[:offset]:
                    out.append(next(r for r in rows if r['model_id']==m and r['seed']==s and
                                    r['case']==k and r['mode']==role))
        assert Counter(r['mode'] for r in out)=={'G':18,'R':36,'D':36}
        blocks[m]=out if m=='27' else out[::-1]
    order=blocks['27'][:45]+blocks['30']+blocks['27'][45:]
    assert len(set(r['key'] for r in order))==len(order)==180
    return order

def request(row):
    g=row['pair']
    def pack(k):
        return tr.payload(row['model'],messages(row['mode'],TASKS[k],DIMS[g],COMMON[g]),row['seed'])
    data=pack(row['case'])
    if row['mode']=='G':
        assert encode(data)==encode(pack(PAIR[g][1]))
    return data

def files():
    own='interface execute cases measure standards targets schedule transport calibration judge'
    paths=[HERE/(m+'.py') for m in own.split()]+[HERE/f for f in ('contract.md','protocol.md','transport.md')]
    paths+=[F5/(m+'.py') for m in ['core','designs','cad','checks','readback']]
    paths+=[F4/(m+'.py') for m in 'language bench worker observe process wire spec tasks criteria'.split()]
    paths+=[F4.parent/'foundation03/engine.py']
    return {p.relative_to(HERE.parent).as_posix():sha(p) for p in paths}

def frozen(batch):
    lock=read(batch/'frozen.json')
    assert lock['files']==files() and lock['order']==schedule()
    assert sha(batch/'frozen.json')==(batch/'frozen.sha256').read_text('ascii').strip()
    assert len(lock['requests'])==180
    for r in lock['order']:
        assert lock['requests'][r['key']]==digest(encode(request(r)))==sha(batch/'requests'/(r['key']+'.json'))
    return lock

def seal(batch,cal):
    assert not batch.exists() and batch.is_relative_to(LAB)
    ready=read(cal/'checks.json')
    assert len(ready['refs'])==12 and len(ready['defects'])==7
    models=tr.identity()
    assert set(models)==set(MODELS.values())
    order=schedule()
    requests={}
    match=[]
    for r in order:
        key=r['key']
        q=request(r)
        if r['model_id']=='30' and r['mode']=='D' and r['scope']=='old':
            old=LAB.parent/'05/batch/calls'/f"{r['case']}-{r['seed']}-A"/'00/1/request.json'
            assert old.read_bytes()==encode(q)
            match.append(key)
        save(batch/'requests'/(key+'.json'),q)
        requests[key]=digest(encode(q))
    assert len(match)==18
    save(batch/'frozen.json',dict(files=files(),identity=models,order=order,requests=requests,
         pairedG=36,old_identical=match,controls=sha(cal/'checks.json')))
    (batch/'frozen.sha256').write_text(sha(batch/'frozen.json'),encoding='ascii')
    print(len(frozen(batch)['requests']),sha(batch/'frozen.json'))

def collect(batch,offline):
    lock=frozen(batch)
    got={}
    for i,r in enumerate(lock['order']):
        k=r['key']
        folder=batch/'calls'/k
        item=tr.call(folder,request(r),offline=offline)
        dest=folder/'record.json'
        if not offline and not dest.exists():
            save(dest,item)
        assert dest.read_bytes()==encode(item)
        got[k]=item
        if not offline and i in [0,44,45,89,134,135,179]:
            ps=folder/'ps.json'
            if not ps.exists():
                save(ps,tr._get('ps'))
            assert any(o['digest']==tr.DIGESTS[r['model']] and o['context_length']==16384 for o in read(ps)['models'])
        if not offline and (i+1)%5==0:
            print(i+1,k,Counter(v['stage'] for v in got.values()),round(sum(v['seconds'] for v in got.values()),1),flush=True)
    digests={k:digest(encode(v)) for k,v in got.items()}
    if not offline and not (batch/'records.json').exists():
        save(batch/'records.json',digests)
    assert read(batch/'records.json')==digests
    return got

if __name__=='__main__':
    cmd,folder,*args=sys.argv[1:]
    assert cmd in ['seal','collect','offline']
    batch=LAB/folder
    if cmd=='seal':
        seal(batch,LAB/args[0])
    else:
        collect(batch,cmd=='offline')
