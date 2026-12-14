"""Seven one-shot requests per block. Transmission has no code path to oracle8."""
from base8 import *
import equations, shapes
from itertools import permutations

def blocks(pairs):
    groups=list(pairs.PAIR)
    assert len(groups)==18 and groups[:12]==list(pairs7.PAIR)
    # Interleave cohorts. Every permutation of G appears three times per cohort.
    orders=list(permutations(('G0','G1','G2')))
    for i,seed in enumerate(SEEDS):
        for j in range(6):
            for z in range(3):
                scope=(z+i+j)%3
                g=groups[scope*6+(j+2*i)%6]
                gs=orders[(j+i+scope)%6]
                first=(j+i+scope)%2
                side='ab' if (3*j+i+scope)%4>=2 else 'ba'
                rs=iter(f'R{val}{letter}' for val in (first,1-first) for letter in side)
                gg=iter(gs)
                offset=(i*18+j*3+z)%7
                order=[next(gg if (k+offset)%7 in (1,3,5) else rs) for k in range(7)]
                yield dict(group=g,scope=str(6+scope),key=f'{g}-{seed}',seed=seed,order=order)

def public(p,g,mode,idx):
    key=p.PAIR[g][idx]
    task=p.TASKS[key]
    # Whitelist values. No task IDs, titles, reference values or tests.
    dims=p.DIMS[g]
    if mode[0]=='G':
        t=dict(inputs=task['inputs'],outputs=task['outputs'])
        ms=shapes.messages(mode,t,dims,p.COMMON[g])
        assert ms[1]==messages('G',t,dims,p.COMMON[g])[1]
    else:
        t=dict(inputs=task['inputs'],request=task['request'])
        ms=messages('R',t,dims,None)
        if mode=='R1':
            ms[0]['content']=equations.R1_PROMPT
    assert [m['role'] for m in ms]==['system','user']
    assert sum(len(m['content'].encode()) for m in ms)+256+2048<16384
    return ms

def payload(p,block,role):
    g=block['group']
    ms=public(p,g,role[:2],int(role.endswith('b')))
    if role[0]=='G':
        assert ms==public(p,g,role,1)
    return tr.payload(MODEL,ms,block['seed'])

def previous():
    assert sha(PRIOR/'batch/frozen.json')==OLDHASH and sha(PRIOR/'batch/records.json')==OLDRECORD
    six=read(PRIOR.parent/'06/batch/frozen.json')
    assert sha(PRIOR.parent/'06/batch/frozen.json')=='35debf3c4fe06c72f66489dabfb11862e9255934e81f67bd2a3ab2d580831d9f'
    return read(PRIOR/'batch/frozen.json'),six

def sources():
    from collect7 import system_files
    paths='base8.py sampling.py equations.py shapes.py protocol.md equations.md shapes.md evaluate8.py controls.py pairs8.py oracle8.py reader8.py calibrate.py'
    return {**system_files(),**{'foundation08/'+k:sha(HERE/k) for k in paths.split()},
            **{str(p.relative_to(HERE.parent)):sha(p) for p in (ctx.SIX/'grade.py',F4/'bench.py',F4/'process.py')}}

def freeze(live=False):
    import pairs8
    old,six=previous()
    item=read(LAB/'smoke/context.json')['item']
    assert item==old['identity']==six['identity'][MODEL]
    if live:
        assert tr.identity()[MODEL]==item
    else:
        assert (BATCH/'frozen.json').is_file()
    plan=list(blocks(pairs8))
    assert len({b['key'] for b in plan})==len(plan)==54
    req={}
    for b in plan:
        g,k=b['group'],b['key']
        req[k]={role:payload(pairs8,b,role) for role in b['order']}
        assert len(req[k])==7
        if b['scope']!='8':
            for role,prev in [('G0','G'),('R0a','1'),('R0b','2')]:
                assert encode(req[k][role])==encode(old['samples'][k][prev])
    checks=read(LAB/'calibration/proof.json')['checks']
    assert len(checks)==18 and all(all(x.values()) for x in checks.values())
    assert read(LAB/'manual/primary/summary.json')['matches']==24
    return lock(BATCH/'frozen.json',dict(plan=plan,requests=req,sources=sources(),identity=item,
        controls=sha(LAB/'calibration/proof.json'),manual=sha(LAB/'manual/primary/summary.json'),prior=OLDHASH))

def records(block,requests,live=False):
    out={}
    k=block['key']
    for role in block['order']:
        dest=BATCH/'calls'/k/role
        data=requests[role]
        # Single admitted request, including connection failures. Never resend.
        if not (dest/'1').exists():
            assert live and tr.identity()[MODEL]['digest']==tr.DIGESTS[MODEL]
            tr._send(dest/'1',MODEL,encode(data),tr.WAIT)
        item=tr.call(dest,data,offline=True)
        assert item['calls']==1 and item['prompt']+item['output']<=16384
        if not live:
            assert (dest/'record.json').exists()
        lock(dest/'record.json',item)
        out[role]=item
    return out

def collect(live):
    frozen=freeze(live)
    record={}
    for i,b in enumerate(frozen['plan']):
        key=b['key']
        rec=records(b,frozen['requests'][key],live)
        done=BATCH/'done'/(key+'.json')
        if not live:
            assert done.exists()
        lock(done,{k:digest(encode(v)) for k,v in rec.items()})
        record[key]=sha(done)
        print((i+1)*7,'/ 378',key,flush=True)
    if not live:
        assert (BATCH/'records.json').exists()
    lock(BATCH/'records.json',record)

if __name__=='__main__':
    cmd,=sys.argv[1:]
    if cmd=='smoke':
        import smoke7
        smoke7.main()
    elif cmd=='seal':
        freeze(True)
        print(sha(BATCH/'frozen.json'))
    else:
        assert cmd in ('collect','offline')
        collect(cmd=='collect')
