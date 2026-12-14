"""Post-collection diagnostic only. Never imported in the feedback path."""
from collect7 import *
from interface import calculate
import oracle7
from collections import Counter

def analyse():
    result={}
    for a in assignments():
        if a['scope']=='synthetic':
            continue
        initial=read(BATCH/'done'/(a['key']+'.json'))['initial']
        g=a['group']
        for i,case in enumerate(PAIR[g]):
            src=initial[str(i+1)]
            t=TASKS[case]
            ref=relation(oracle7.ref_r(case),t,DIMS[g])
            error=''
            try:
                if src['stage']!='ok':
                    raise Problem(src['stage'],'length or transport')
                expr=relation(src['text'],t,DIMS[g])
            except Problem as err:
                error=err.stage
            states={}
            for s,parent,edit in oracle7.sequence(case,t['inputs']):
                p=dict(t['inputs'] if parent is None else states[parent]['p'],**edit)
                target=calculate(ref,p)
                try:
                    actual=None if error else calculate(expr,p)
                except ArithmeticError:
                    actual=None
                ok=actual is not None and all(abs(actual[k]-v)<=.05 for k,v in target.items())
                states[s]=dict(p=p,reference=target,actual=actual,ok=ok)
            result[a['key']+'/'+case]=dict(scope=a['scope'],group=g,issue=error,start=states['start']['ok'],
                                          valid=all(x['ok'] for x in states.values()),states=states)
    assert len(result)==72
    lock(LAB/'tables/relations.json',result)
    for g in PAIR:
        group=[a for a in result.values() if a['group']==g]
        print(g,'parsed / start / valid',sum(not x['issue'] for x in group),
              sum(x['start'] for x in group),sum(x['valid'] for x in group))
    return result

if __name__=='__main__':
    analyse()
