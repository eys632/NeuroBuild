"""Decision rules, fixed before any design call. Each entry can consume only its assigned replies."""
import json
from interface import Problem,lang,calculate,compose,relation,geometry,encode,digest
from cases import FAMILY,PAIR,TASKS,DIMS,NEW
from standards import geometry_text,relation_text
import targets

ARMS=('ref','R','G','RG','D')

def component(item,kind,t,dims):
    if item['stage']!='ok':
        return None,(item['stage'],kind+' '+item['stage'])
    try:
        fn=relation if kind=='R' else geometry
        return fn(item['text'],t,dims),None
    except Problem as exc:
        return None,(kind+'_'+exc.stage,str(exc)[:250])

def task_id(case,seed,m,mode):
    return f"{m}-{FAMILY[case] if mode=='G' else case}-{seed}-{mode}"

def cost(items):
    return {k:sum(x[k] for x in items) for k in ('calls','prompt','output','seconds')}

def judge_r(trees,error,case):
    table={}
    for s,params in targets.states(case,TASKS[case]['inputs']).items():
        tr=targets.goals(case,params)
        calc=None
        if not error:
            try:
                calc=calculate(trees,params)
            except ArithmeticError:
                pass
        ok=calc!=None and all(abs(v-calc[k])<=.05 for k,v in tr.items())
        table[s]=dict(p=params,target=tr,computed=calc,r_pass=ok)
    return table

def plan(model,mid,case,seed,arm,replies):
    t=TASKS[case]
    g=FAMILY[case]
    dims=DIMS[g]
    def get(mode):
        return replies[task_id(case,seed,mid,mode)]
    used=[task_id(case,seed,mid,k) for k in ('RDG') if k in arm]
    direct=arm=='D'
    r=get('R') if 'R' in arm else dict(text=relation_text(case),stage='ok')
    geom=get('D') if direct else get('G') if 'G' in arm else dict(text=geometry_text(g),stage='ok')
    trees,rerr=component(r,'R',t,dims) if not direct else (None,('not_applicable',''))
    rows,gerr=component(geom,'D' if direct else 'G',t,{} if direct else dims)
    series=judge_r(trees,rerr,case)
    if direct:
        for sample in series.values():
            sample['r_pass']=None
    job=dict(case=case,seed=seed,pair=g,model=model,arm=arm,scope='new' if case in NEW else 'old',
             request=t['request'],inputs=t['inputs'],outputs=t['outputs'],dimensions=dims,
             relation='' if direct else r['text'],geometry=geom['text'],sources=used,
             cost=cost([replies[k] for k in used]),series=series,
             r_ok=None if direct else all(v['r_pass'] for v in series.values()),
             r_error=None if direct else rerr,g_error=gerr,g_ok=None,probe=None)
    errors=[err for err in [None if direct else rerr,gerr] if err]
    if not errors:
        try:
            if direct:
                text=geom['text']
            else:
                text,links=compose(t,trees,rows)
                job['bindings']=links
        except Problem as exc:
            errors=[('compose_'+exc.stage,str(exc)[:250])]
    if errors:
        stage,reason=errors[0]
        return job,None,dict(steps={},invalid=[],success=False,cad=False,initial=False,valid=False,
                             stage=stage,reason=reason,first=None)
    return job,text,None

def decide(job,r,series_observed,probe):
    job.update({k:r[k] for k in ('stage','reason','first','success','initial','valid','cad')})
    if job['arm']!='D':
        job['probe']=probe
        job['g_ok']=probe['ok']
    job['environment']=any(x[0]=='transport' for x in [job['r_error'],job['g_error']] if x)
    for s,trace in job['series'].items():
        x=r['steps'].get(s,{})
        tr=trace['target']
        act=series_observed.get(s,{k:None for k in tr})
        trace.update(actual=act,ok=x.get('ok',False),status=x.get('status','blocked'),
                     error={k:act[k]-v if act[k] is not None else None for k,v in tr.items()})
        if x.get('ok'):
            assert all(v is not None and abs(v)<=.05 for v in trace['error'].values())
    job['invalid']=[{k:x.get(k) for k in ('verdict','edit','correct','near','flips','preserved')} for x in r['invalid']]
    job['environment']|=any(x['status'] in ('infrastructure','observer')
                            for x in [*r['steps'].values(),*r['invalid']])
    return job

def recovery(group):
    if not group['ref']['success']:
        return 'reference_failed'
    if any(group[k]['environment'] for k in ('R','G','RG')):
        return 'environment'
    if group['RG']['success']:
        if not group['R']['success'] or not group['G']['success']:
            return 'compensation_candidate'
        return 'success'
    return {(True,False):'replace_R',(False,True):'replace_G',
            (True,True):'either',(False,False):'both'}[group['G']['success'],group['R']['success']]
