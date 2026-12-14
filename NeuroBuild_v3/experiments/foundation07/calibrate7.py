"""Prior to sampling, run code-independent CAD readers and both signed probe edits."""
from common7 import *
from pairs7 import *
from trials import ThreadPoolExecutor,probe,points
from controls7 import checks,fixtures
from interface import calculate
import oracle7 as oracle
from execute import observations
import cad

def exercise(folder):
    assert not folder.exists()
    e=engine(folder/'cad',oracle)
    m=engine(folder/'probes')
    def run(k):
        g=FAMILY[k]
        t=TASKS[k]
        path=folder/'cad'/k
        expr=relation(oracle.ref_r(k),t,DIMS[g])
        raw=oracle.ref_g(g)
        doc=compose(t,expr,geometry(raw,t,DIMS[g]))[0]
        result=e.design(path,k,'F2',doc)
        save(path/'result.json',result)
        if not result['success']:
            print(k,result['reason'],result['stage'],flush=True)
        ob=observations(path,result)
        digest_brep={}
        for s,record in result['steps'].items():
            digest_brep[s]={x:h for x,h in record.get('files',{}).items() if x.endswith('.brep')}
            vals=calculate(expr,record['p'])
            for name,v in vals.items():
                assert all(abs(v-x[name])>1e-5 for x in points(DIMS[g],SENSORS[g])),(k,s,name)
        reduced=cad.reduced(path,result)
        return dict(ok=result['success'],files=digest_brep,stable=digest(encode(reduced)))
    def sensor(g):
        t=TASKS[PAIR[g][0]]
        path=folder/'probes'/g
        r=probe(m,path,t,DIMS[g],COMMON[g],dict(stage='ok',text=oracle.ref_g(g)),SENSORS[g])
        obs=read(path/'public.json')['seen']
        for row in obs:
            assert row and all(abs(row['read'][k]-v)<.05 for k,v in row['test'].items()),(g,row)
        return sha(path/'report.json')
    with ThreadPoolExecutor(8) as pool:
        first=dict(zip(PAIR,pool.map(sensor,PAIR)))
        print('probe controls',len(first),flush=True)
        refs=dict(zip(TASKS,pool.map(run,TASKS)))
    for g,(a,b) in PAIR.items():
        aa,bb=refs[a],refs[b]
        assert aa['ok'] and bb['ok'],g
        assert aa['files']['start']==bb['files']['start'],g
        assert any(aa['files'][s]!=bb['files'][s] for s in ('x','y','xy')),g
    diag={}
    for label,g,text in checks():
        path=folder/'negative'/label
        c=PAIR[g][0]
        t=TASKS[c]
        probe(m,path,t,DIMS[g],COMMON[g],dict(stage='ok',text=text),SENSORS[g])
        diag[label]=read(path/'report.json')['diagnosis']
        if label=='strict':
            expr=relation(oracle.ref_r(c),t,DIMS[g])
            doc=compose(t,expr,geometry(text,t,DIMS[g]))[0]
            result=e.design(path,c,'F2',doc)
            save(path/'result.json',result)
            assert result['stage']=='guard'
        else:
            assert read(path/'report.json')['stage']!='ok'
    save(folder/'proof.json',dict(probes=first,refs=refs,negative=diag))
    print('controls',len(refs),sha(folder/'proof.json'))

if __name__=='__main__':
    exercise(LAB/sys.argv[1])
