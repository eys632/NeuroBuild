"""Baseline, divergence, independent probes and guard checks before collection."""
from base8 import *
from evaluate8 import relation_states,shape_plan,combine,packet
import pairs8 as p
import oracle8 as o

def main(tag,n):
    root=LAB/tag
    assert not root.exists() and root.parent==LAB
    e=engine(root/'cad',o)
    m=ctx.engine(root/'sensors')
    def one(c):
        g=p.FAMILY[c]
        t=p.TASKS[c]
        r=relation_states(c,p,o,g,'R*',packet(o.ref_r(c)))
        h=shape_plan(p,g,'G*',packet(o.ref_g(g)))
        text,errors,_=combine(t,r,h)
        assert text and not errors and r['all'],(c,errors)
        path=root/'cad'/c
        proof,out=run_doc(e,path,c,text,o)
        print(c,out['stage'],out['reason'],flush=True)
        shapes={k:{f:v for f,v in step.get('files',{}).items() if f.endswith('.brep')}
                for k,step in out['steps'].items()}
        states=r['states']
        return dict(proof=proof,shapes=shapes,states=states,passed=out['success'])
    def probe(g):
        t=p.TASKS[p.PAIR[g][0]]
        hs=shape_plan(p,g,'G*',packet(o.ref_g(g)))
        obs=measure(m,root/'sensors'/g,t,p.DIMS[g],p.SENSORS[g],hs['rows'])
        if not all(it['ok'] for it in obs):
            print(g,'sensor mismatch',[(v['target'],v['actual']) for v in obs],flush=True)
        return obs
    with ThreadPoolExecutor(n) as pool:
        pp={g:pool.submit(probe,g) for g in p.PAIR}
        refs=dict(zip(p.TASKS,pool.map(one,p.TASKS)))
        sensors={k:f.result() for k,f in pp.items()}
    checks={}
    for g,(a,b) in p.PAIR.items():
        sa,sb=refs[a]['shapes'],refs[b]['shapes']
        checks[g]=dict(passed=refs[a]['passed'] and refs[b]['passed'],same=sa['start']==sb['start'],
                       different=any(sa[i]!=sb[i] for i in ('x','y','xy')),
                       sensed=all(item['ok'] for item in sensors[g]))
    save(root/'proof.json',dict(refs=refs,sensors=sensors,checks=checks))
    print(sha(root/'proof.json'),{k:v for k,v in checks.items() if not all(v.values())})
    assert all(all(check.values()) for check in checks.values())

if __name__=='__main__':
    main(sys.argv[1],int(sys.argv[2]))
