"""Independent readback of all assigned documents, once per distinct (case, F2)."""
from collect7 import *
import oracle7 as oracle
import cad
import grade
from collections import Counter

def state(a,origin,base):
    start=time.perf_counter()
    root=base/'probes'/a['key']
    actual=observe(a,origin['G'],root)
    assert encode(actual)==(BATCH/'probes'/a['key']/'report.json').read_bytes(),a
    return actual

def plan(case,g,rr,gg):
    t=TASKS[case]
    errors={}
    for role,record,fn in [('R',rr,relation),('G',gg,geometry)]:
        try:
            if record['stage']!='ok':
                raise Problem(record['stage'],'no completed response')
            item=fn(record['text'],t,DIMS[g])
            if role=='R':
                expr=item
            else:
                geom=item
        except Problem as exc:
            errors[role]=[exc.stage,str(exc)]
    if not errors:
        try:
            return compose(t,expr,geom)[0],{}
        except Problem as exc:
            errors['join']=[exc.stage,str(exc)]
    return None,errors

def check_result(path,c,r):
    expected=oracle.sequence(c,TASKS[c]['inputs'])
    assert list(r['steps'])==[s for s,_,_ in expected]
    assert r['valid']==all(x['ok'] for x in r['steps'].values())
    assert r['success']==(r['valid'] and all(x['correct'] for x in r['invalid']))
    assert len(r['invalid'])==sum(len(x[-1]) for x in oracle.boundaries(c))
    counts=grade.sustained(path,r)
    assert not counts.get('environment'),path
    for st in [*r['steps'].values(),*r['invalid']]:
        assert st['status'] not in ('infrastructure','observer'),st
        if 'worker' in st:
            assert st['preserved']
    if r['valid']:
        def files(s):
            return r['steps'][s]['files']
        assert files('xy')==files('yx') and files('start')==files('xy_back')==files('yx_back'),path
    return dict(stable=digest(encode(cad.reduced(path,r))),counts=counts)

def run(target,workers,watch=False,repeat_probes=False):
    start=time.perf_counter()
    base=LAB/target
    assert not base.exists()
    frozen=freeze(False)
    e=engine(base,oracle)
    table={}
    pending={}
    unique={}
    def submit(token,case,doc):
        path=base/'docs'/token
        start=time.perf_counter()
        r=e.design(path,case,'F2',doc)
        save(path/'submission.json',doc)
        save(path/'result.json',r)
        check=check_result(path,case,r)
        save(path/'time.json',time.perf_counter()-start)
        return check,r
    with ThreadPoolExecutor(workers) as pool:
        for i,a in enumerate(frozen['order']):
            k,g=a['key'],a['group']
            path=BATCH/'done'/(k+'.json')
            while watch and not path.exists() and time.perf_counter()-start<5600:
                time.sleep(1)
            origin=initial(a,False)
            # First run uses the originals, second runs every extra CAD probe afresh.
            if watch and not repeat_probes:
                report=read(BATCH/'probes'/k/'report.json')
            else:
                report=state(a,origin,base)
            result=reviews(a,origin,report,False)
            assert encode(result)==path.read_bytes()
            for arm,v in result['chosen'].items():
                for index,case in enumerate(PAIR[g]):
                    for method in (['G'] if a['scope']=='synthetic' else ['RG','G']):
                        rr=origin[str(index+1)] if method=='RG' else dict(stage='ok',text=oracle.ref_r(case))
                        gg=v['record']
                        doc,errors=plan(case,g,rr,gg)
                        token=digest(encode([case,doc]))[:24] if doc else None
                        if doc:
                            if token not in pending:
                                pending[token]=pool.submit(submit,token,case,doc)
                                unique[token]=(case,doc)
                            assert unique[token]==(case,doc)
                        key=f'{k}/{arm}/{method}/{case}'
                        table[key]=dict(key=k,case=case,group=g,arm=arm,seed=a['seed'],method=method,scope=a['scope'],
                            measured=result['measured'],static=result['static'],action=v['action'],token=token,
                            errors=errors,r_hash=digest(encode(rr['text'])),g_hash=digest(encode(gg['text'])))
            if (i+1)%4==0:
                print('adjudicating',i+1,len(pending),sum(f.done() for f in pending.values()),flush=True)
        while watch and not (BATCH/'records.json').exists() and time.perf_counter()-start<5600:
            time.sleep(1)
        assert read(BATCH/'records.json')=={a['key']:sha(BATCH/'done'/(a['key']+'.json')) for a in frozen['order']}
        checked={}
        results={}
        counts=Counter()
        for k,f in pending.items():
            checked[k],results[k]=f.result()
            counts.update(checked[k]['counts'])
    for row in table.values():
        if row['token']:
            result=results[row['token']]
            row.update({label:result[label] for label in ('cad','initial','valid','success','stage','reason','first')})
        else:
            err=row['errors']
            key=next(iter(err))
            row.update(cad=False,initial=False,valid=False,success=False,
                stage=key+'_'+err[key][0],reason=err[key][1],first=None)
    assert len(table)==624
    data=dict(rows=table,checks=checked,counts=dict(counts),source=sha(BATCH/'records.json'))
    save(base/'summary.json',data)
    elapsed=time.perf_counter()-start
    save(base/'time.json',dict(watch=watch,elapsed=elapsed,summary=sha(base/'summary.json')))
    print(len(table),len(checked),counts,elapsed,sha(base/'summary.json'),flush=True)

def compare(a,b):
    for folder in (a,b):
        data=read(folder/'summary.json')
        assert sha(folder/'summary.json')==read(folder/'time.json')['summary']
        for tok,c in {r['token']:r['case'] for r in data['rows'].values() if r['token']}.items():
            path=folder/'docs'/tok
            assert tok==digest(encode([c,read(path/'submission.json')]))[:24]
            assert data['checks'][tok]==check_result(path,c,read(path/'result.json'))
    assert sha(a/'summary.json')==sha(b/'summary.json')
    print('identical',sha(b/'summary.json'))

if __name__=='__main__':
    action,x,y=sys.argv[1:]
    if action=='compare':
        compare(LAB/x,LAB/y)
    else:
        assert action in ('watch','follow','offline') and 1<=int(y)<=10
        run(x,int(y),action!='offline',action=='follow')
