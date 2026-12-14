"""Compile actual public replies, then evaluate only bounded F2 documents in CAD."""
import sampling as s
from base8 import *
from equations import compile_r1, check_r1
from shapes import compile_g

def packet(text):
    return dict(stage='ok',text=text)

def component(rec):
    return dict(termination=rec['stage'],body=digest((rec['text'] or '').encode()),
                stage=rec['stage'],reason='',trace={})

def relation_states(c,p,o,g,mode,rec):
    t,dims=p.TASKS[c],p.DIMS[g]
    ref=relation(o.ref_r(c),t,dims)
    out=component(rec)
    trace=out['trace']
    trees=None
    if out['stage']=='ok':
        try:
            if mode=='R1':
                trees,trace=compile_r1(rec['text'],t,dims)
                out.update(trace=trace)
            else:
                trees=relation(rec['text'],t,dims)
        except Problem as ex:
            out.update(stage=ex.stage,reason=str(ex),trace=getattr(ex,'trace',{}))
    states={}
    def verify(label,parent,edit,valid):
        params=dict(states[parent]['p'] if parent else t['inputs'],**edit)
        target=calculate(ref,params) if valid else None
        actual,condition,error=None,{},None
        if trees:
            try:
                if mode=='R1':
                    actual,condition=check_r1(trees,trace,params)
                else:
                    actual=calculate(trees,params)
            except (Problem,ArithmeticError) as ex:
                error=str(ex)
        ok=valid and actual is not None and all(abs(target[k]-actual[k])<=.05 for k in target)
        states[label]=dict(p=params,valid=valid,target=target,actual=actual,ok=ok,check=condition,error=error)
    for step,parent,edit in o.sequence(c,t['inputs']):
        verify(step,parent,edit,True)
    i=0
    for _,parent,key,_,values in o.boundaries(c):
        for v in values:
            verify('bad'+str(i),parent,{key:v},False)
            i+=1
    out.update(trees=trees,states=states,initial=states['start']['ok'],
               all=all(a['ok'] for a in states.values() if a['valid']))
    return out

def shape_plan(p,g,mode,rec):
    out=component(rec)
    t=p.TASKS[p.PAIR[g][0]]
    if out['stage']=='ok':
        try:
            rows=compile_g(mode if mode!='G*' else 'G0',rec['text'],t,p.DIMS[g],out['trace'])
            out.update(rows=rows)
        except Problem as ex:
            out.update(stage=ex.stage,reason=str(ex))
    return out

def combine(t,r,h):
    errors={k:[v['stage'],v['reason']] for k,v in [('R',r),('G',h)] if v['stage']!='ok'}
    info={}
    if not errors:
        try:
            text,aliases=compose(t,r['trees'],h['rows'])
            commands=lang.parse('F2',text)
            info=dict(aliases=aliases,commands=len(commands),bytes=len(text.encode()),
                      prefix=commands[:len(commands)-len(h['rows'])])
            return text,errors,info
        except Problem as exc:
            stage='expansion' if str(exc) in ('expected 1..64 commands','response limit') else exc.stage
            errors['join']=[stage,str(exc)]
    return None,errors,info

def prior_blocks():
    old,_=s.previous()
    pinned=read(PRIOR/'batch/records.json')
    for a in old['order']:
        if a['scope']!='new':
            continue
        path=PRIOR/'batch/done'/(a['key']+'.json')
        assert sha(path)==pinned[a['key']]
        initial=read(path)['initial']
        # Re-read the exact strings and verify them against transport-level hashes.
        for k,v in initial.items():
            assert v==read(PRIOR/'batch/calls'/a['key']/k/'record.json')
            assert digest(v['text'].encode())==v['attempts'][0]['content_sha']
        yield dict(a,scope='7'),{'R0a':initial['1'],'R0b':initial['2'],**{'G'+n:initial['G'] for n in '012'}}

def current_blocks(watch):
    frozen=s.freeze()
    start=time.perf_counter()
    hashes={}
    for b in frozen['plan']:
        k=b['key']
        done=BATCH/'done'/(k+'.json')
        while watch and not done.exists() and time.perf_counter()-start<14400:
            time.sleep(.5)
        rec=s.records(b,frozen['requests'][k])
        assert read(done)=={role:digest(encode(x)) for role,x in rec.items()}
        hashes[k]=sha(done)
        yield b,rec
    while watch and not (BATCH/'records.json').exists() and time.perf_counter()-start<14400:
        time.sleep(.5)
    assert hashes==read(BATCH/'records.json')

def run(action,target,workers):
    start=time.perf_counter()
    prior=action=='prior'
    if prior:
        p,o=pairs7,oracle7
    else:
        import pairs8 as p, oracle8 as o
    folder=LAB/target
    assert not folder.exists() and folder.parent==LAB
    e=engine(folder,o)
    m=ctx.engine(folder/'sensors')
    # Keep a numerical rejection local to that edit, without accepting it as a guard.
    state=e.state
    blocked={}
    def gated(root,case,origin,edit,params,initial):
        reason=blocked[root.name].get(encode(params))
        if reason:
            return dict(status='range',reason=reason,flags={},ok=False,p=params,edit=edit)
        return state(root,case,origin,edit,params,initial)
    e.state=gated
    pending,probes,unique,detail,rel,geo,rows={},{},{},{},{},{},{}
    def get_job(tok,c,doc,bad):
        path=folder/'docs'/tok
        blocked[tok]=bad
        return run_doc(e,path,c,doc,o)
    with ThreadPoolExecutor(workers) as pool:
        for i,(a,recs) in enumerate(prior_blocks() if prior else current_blocks(action=='watch')):
            key,g=a['key'],a['group']
            for mode in ('G*','G0','G1','G2'):
                index=key+'/'+mode
                rec=packet(o.ref_g(g)) if mode=='G*' else recs[mode]
                h=geo[index]=shape_plan(p,g,mode,rec)
                if 'rows' in h:
                    token=h['probe']=digest(encode([g,h['rows']]))[:24]
                    if token not in probes:
                        t=p.TASKS[p.PAIR[g][0]]
                        probes[token]=pool.submit(measure,m,folder/'sensors'/token,t,p.DIMS[g],p.SENSORS[g],h['rows'])
                        detail[token]=(g,h['rows'])
                    assert detail[token]==(g,h['rows'])
            for side,c in zip('ab',p.PAIR[g],strict=True):
                for rm in (['R*','R0'] if prior else ['R*','R0','R1']):
                    rid=key+'/'+rm+side
                    rec=packet(o.ref_r(c)) if rm=='R*' else recs[rm+side]
                    r=rel[rid]=relation_states(c,p,o,g,rm,rec)
                    bad={encode(v['p']):v['error'] for v in r['states'].values() if v['error'] and rm=='R1'}
                    for gm in ('G*','G0','G1','G2'):
                        gid=key+'/'+gm
                        doc,errors,info=combine(p.TASKS[c],r,geo[gid])
                        tok=None
                        if doc:
                            identity=[c,doc,sorted((k.decode(),v) for k,v in bad.items())]
                            tok=digest(encode(identity))[:24]
                            if tok not in pending:
                                unique[tok]=identity
                                pending[tok]=pool.submit(get_job,tok,c,doc,bad)
                            assert unique[tok]==identity
                        rows[key+'/'+rm+gm+'/'+c]=dict(key=key,scope=a['scope'],case=c,group=g,
                            seed=a['seed'],arm=rm+gm,rid=rid,gid=gid,token=tok,errors=errors,join=info)
            save(folder/'blocks'/(key+'.json'),dict(key=key,docs=len(pending),probes=len(probes)))
            for f in (*pending.values(),*probes.values()):
                if f.done():
                    f.result()
            print(target,i+1,len(pending),len(probes),sum(f.done() for f in pending.values()),flush=True)
        checks,results,counts={},{},Counter()
        for tok,f in pending.items():
            checks[tok],results[tok]=f.result()
            counts.update(checks[tok]['counts'])
        sensors={k:f.result() for k,f in probes.items()}
    for row in rows.values():
        tok=row['token']
        if tok:
            result=results[tok]
            row.update({k:result[k] for k in ('cad','initial','valid','success','stage','reason','first')})
            for step,item in result['steps'].items():
                if 'files' not in item:
                    continue
                calc=read(folder/'docs'/tok/'work'/item['worker']/'engine-log.json')['calculated']
                values=rel[row['rid']]['states'][step]['actual']
                for k,a in row['join']['aliases'].items():
                    v=a if not isinstance(a,str) else {**item['p'],**calc}[a[1:]]
                    assert abs(v-values[k[1:]])<1e-6,(row,step)
        else:
            k=next(iter(row['errors']))
            stage,reason=row['errors'][k]
            row.update(cad=False,initial=False,valid=False,success=False,stage=k+'_'+stage,reason=reason,first=None)
    assert len(rows)==(288 if prior else 1296)
    data=dict(rows=rows,relations=rel,geometry=geo,checks=checks,counts=dict(counts),sensors=sensors,
              source=OLDRECORD if prior else sha(BATCH/'records.json'))
    save(folder/'summary.json',data)
    save(folder/'time.json',dict(elapsed=time.perf_counter()-start,summary=sha(folder/'summary.json')))
    print(target,len(rows),len(checks),counts,read(folder/'time.json'),flush=True)

def verify(folder,o):
    data=read(folder/'summary.json')
    assert sha(folder/'summary.json')==read(folder/'time.json')['summary']
    for tok,c in {r['token']:r['case'] for r in data['rows'].values() if r['token']}.items():
        path=folder/'docs'/tok
        result=read(path/'result.json')
        assert data['checks'][tok]==checked(path,c,result,o)
        assert read(path/'document.json')==dict(inputs=o.TASKS[c]['inputs'],outputs=o.TASKS[c]['outputs'],
                commands=lang.parse('F2',read(path/'submission.json')))
    for tok,items in data['sensors'].items():
        here=folder/'sensors'/tok
        assert read(here/'proof.json')==items
        for i,item in enumerate(items):
            dest=here/str(i)
            rec=read(dest/'state.json')
            ob={}
            if 'observer' in rec:
                ob=read(dest/'work'/rec['observer']/'observation.json')
                ob.pop('pid')
            assert digest(encode(ob))==item['observation']
            assert all(sha(dest/'work'/rec['worker']/name)==h for name,h in (item['files'] or {}).items())
    return sha(folder/'summary.json')

if __name__=='__main__':
    action,a,b=sys.argv[1:]
    if action=='compare':
        if a.startswith('retro'):
            o=oracle7
        else:
            import oracle8 as o
        x,y=[verify(LAB/k,o) for k in [a,b]]
        assert x==y and a!=b,(x,y)
        print('identical',x)
    else:
        assert action in ('prior','watch','offline') and 1<=int(b)<=10
        run(action,a,int(b))
