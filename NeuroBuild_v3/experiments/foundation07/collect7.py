"""Sequential local samples. Check every completed transaction, no best-of sampling."""
from trials import *
from pairs7 import PAIR,TASKS,SENSORS,COMMON,DIMS,NEW
import controls7

BATCH=LAB/'batch'
def assignments():
    out=[]
    for i,seed in enumerate(SEEDS):
        for j in range(6):
            q=(j+2*i)%6
            for category in ([0,1] if (i+j)%2==0 else [1,0]):
                g=list(PAIR)[q+6*category]
                scope='new' if category else 'old'
                out.append(dict(key=f'{g}-{seed}',group=g,scope=scope,seed=seed,order=ordering(i*6+j),
                                first=['G12','12G','2G1'][(j+i)%3]))
    for i,(k,(g,r)) in enumerate(controls7.fixtures().items()):
        out.append(dict(key=k,group=g,scope='synthetic',seed=SEEDS[i%3],order=ordering(i,True),first=''))
    assert len(out)==44 and len({a['key'] for a in out})==44
    return out

def system_files():
    from schedule import files
    own='pairs7 trials oracle7 calibrate7 scorer common7 review_prompt sensor diagnose collect7 controls7'
    return dict(files(),**{'foundation07/'+k+'.py':sha(HOME/(k+'.py')) for k in own.split()})

def originals(a):
    g=a['group']
    def pack(role,k):
        return tr.payload(MODEL,messages(role,TASKS[k],DIMS[g],COMMON[g]),a['seed'])
    x,y=PAIR[g]
    assert pack('G',x)==pack('G',y)
    return dict(G=pack('G',x),**{'1':pack('R',x),'2':pack('R',y)})

def freeze(live):
    controls=LAB/'calibration/proof.json'
    assert len(read(controls)['refs'])==24
    old=read(OLD/'batch/frozen.json')
    assert sha(OLD/'batch/frozen.json')=='35debf3c4fe06c72f66489dabfb11862e9255934e81f67bd2a3ab2d580831d9f'
    order=assignments()
    samples={a['key']:originals(a) for a in order if a['first']}
    identity=read(LAB/'smoke/context.json')['item']
    assert identity['digest']==tr.DIGESTS[MODEL]==old['identity'][MODEL]['digest']
    if live:
        assert tr.identity()[MODEL]==identity
    else:
        assert (BATCH/'frozen.json').is_file()
    return lock(BATCH/'frozen.json',dict(order=order,samples=samples,files=system_files(),
        controls=sha(controls),identity=identity,old_records=sha(OLD/'batch/records.json')))

def initial(a,live):
    key,g,seed=a['key'],a['group'],a['seed']
    if not a['first']:
        return {'G':controls7.fixtures()[key][1]}
    records={}
    for role in a['first']:
        data=originals(a)[role]
        if a['scope']=='old':
            k=g if role=='G' else PAIR[g][int(role)-1]
            prev=OLD/'batch/calls'/f"27-{k}-{seed}-{'G' if role=='G' else 'R'}"
            try:
                tr.LAB=OLD
                records[role]=tr.call(prev,data,offline=True)
            finally:
                tr.LAB=LAB
            assert encode(records[role])==(prev/'record.json').read_bytes()
        else:
            records[role]=call(BATCH/'calls'/key/role,data,live)
    return records

def observe(a,rec,root):
    g=a['group']
    e=engine(root)
    return probe(e,root,TASKS[PAIR[g][0]],DIMS[g],COMMON[g],rec,SENSORS[g])

def reviews(a,origin,report,live):
    key=a['key']
    options={arm:body(report,arm,a['seed']) for arm in a['order']}
    share=not report['feedback']
    assert share==(encode(options['C'])==encode(options['D']))
    mapping={arm:('CD' if arm in 'CD' and share else arm) for arm in a['order']}
    revisions={}
    chosen={'A':dict(action='original',record=origin['G'])}
    for arm,id_ in mapping.items():
        if id_ not in revisions:
            revisions[id_]=call(BATCH/'calls'/key/id_,options[arm],live)
        act,record=adopt(origin['G'],revisions[id_])
        chosen[arm]=dict(action=act,record=record)
    return dict(assignment=a,initial=origin,replies=revisions,mapping=mapping,chosen=chosen,
                measured=not share,static=report['stage'],probe=digest(encode(report)))

def collect(live):
    lockfile=freeze(live)
    start=time.perf_counter()
    done={}
    for i,a in enumerate(lockfile['order']):
        k=a['key']
        records=initial(a,live)
        path=BATCH/'probes'/k
        if not (path/'report.json').exists():
            assert live
            observe(a,records['G'],path)
        found=read(path/'report.json')
        assert sha(path/'public.json')==found['packet']
        result=reviews(a,records,found,live)
        dest=BATCH/'done'/(k+'.json')
        if not live:
            assert dest.exists()
        lock(dest,result)
        done[k]=sha(dest)
        print('transactions',i+1,'elapsed',round(time.perf_counter()-start,1),flush=True)
    lock(BATCH/'records.json',done)

if __name__=='__main__':
    assert sys.argv[1] in ('seal','collect','offline')
    if sys.argv[1]=='seal':
        freeze(True)
        print(sha(BATCH/'frozen.json'))
    else:
        collect(sys.argv[1]=='collect')
