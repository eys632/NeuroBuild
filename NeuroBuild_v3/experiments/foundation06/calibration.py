"""Codex-authored counterexamples and independent control run."""
from concurrent.futures import ThreadPoolExecutor
import sys
import json
from interface import LAB,save,sha,relation,geometry,calculate,compose,lang,read,encode
from cases import DIMS,PAIR,TASKS,FAMILY
from standards import relation_text,geometry_text
import targets
from execute import engine_at,observations,measured,run_probe

def exercise(root):
    assert root.is_relative_to(LAB) and not root.exists()
    e=engine_at(root,TASKS,targets)
    def one(k):
        g=FAMILY[k]
        t=TASKS[k]
        expr=relation(relation_text(k),t,DIMS[g])
        geom=geometry(geometry_text(g),t,DIMS[g])
        text,_=compose(t,expr,geom)
        path=root/k
        r=e.design(path,k,'F2',text)
        save(path/'result.json',r)
        assert r['success'],(k,r['stage'],r['reason'])
        info=observations(path,r)
        states=targets.states(k,t['inputs'])
        audit={}
        for s,p in states.items():
            vals=calculate(expr,p)
            m=measured(info[s],targets.labels(g))
            wanted=targets.goals(k,p)
            for k0,x in wanted.items():
                assert abs(vals[k0]-x)<1.e-7 and abs(m[k0]-x)<.05,(k,s,x,m)
            audit[s]=dict(target=wanted,observed=m,computed=vals)
        if k==PAIR[g][0]:
            pr=run_probe(e,root/('probe-'+g),k,t,targets.labels(g),geom,targets.probes(k,t['inputs']))
            save(root/('probe-'+g)/'check.json',pr)
            assert pr['ok'],g
        return dict(states=audit,native={s:a['files'] for s,a in r['steps'].items()},invalid=len(r['invalid']))
    with ThreadPoolExecutor(7) as pool:
        refs=dict(zip(TASKS,pool.map(one,TASKS)))
    for g,(a,b) in PAIR.items():
        left,right=refs[a],refs[b]
        def files(r,s):
            return {f:v for f,v in r['native'][s].items() if f.endswith('.brep')}
        assert files(left,'start')==files(right,'start'),g
        assert any(files(left,s)!=files(right,s) for s in ('x','y','xy'))
        assert any(left['states'][s]['target']!=right['states'][s]['target'] for s in ('x','y','xy'))
    defects={}
    for label,k,expect in [('constant','ratio','edit'),('wrong_axis','orbit','edit'),
                 ('origin','total','initial'),('dangling','flush','initial'),
                 ('guard','radial','invalid'),('strict','radial','guard'),
                 ('leak','clear','edit')]:
        g=FAMILY[k]
        t=TASKS[k]
        expr=relation(relation_text(k),t,DIMS[g])
        rows=geometry(geometry_text(g),t,DIMS[g])
        if label=='constant':
            expr={'d':300}
        elif label=='wrong_axis':
            rows[0][1][1]=['@d',0,'@e']
        elif label=='origin':
            rows[3][1][1][2]='@d'
        elif label=='dangling':
            rows[2][1][1][0]=0
            rows.append(['moved',['translate','@j',['@d',0,0]]])
        elif label=='guard':
            rows.pop(0)
        elif label=='strict':
            rows[0][1][0]='>'
        else:
            expr=relation('{"d":"h/2+t-300"}',t,DIMS[g])
        path=root/('defect-'+label)
        r=e.design(path,k,'F2',compose(t,expr,rows)[0])
        save(path/'result.json',r)
        assert r['stage']==expect,(label,r['stage'],r['reason'])
        defects[label]={k:r[k] for k in ('stage','first','reason')}
    save(root/'checks.json',dict(refs=refs,defects=defects))
    print('references',len(refs),'defects',defects,'hash',sha(root/'checks.json'))

if __name__=='__main__':
    exercise(LAB/sys.argv[1])
