"""Make offline review and UTF-8 result tables from immutable request/response pairs."""
from collections import Counter
import csv
import json
from itertools import combinations
from pathlib import Path
from statistics import median
import sys

from wire import save,read
from bench import LABELS
from evaluate import requests, observation, sha
from criteria import LIMITS, sequence
from language import FORMATS
from tasks import TASKS, OLD, NEW
from guides import GUIDES
from reading import READ

STEPS=dict(start='최초',x='X 변경',xy='X → Y',xy_y0='Y 원복',xy_back='X 원복 · 최초값',
           y='Y 변경',yx='Y → X',yx_x0='X 원복',yx_back='Y 원복 · 최초값',
           extra_x='추가 조합 X',extra='추가 조합 X → Y',near='기본 경계 유효',
           narrow='좁은 폭',wide='넓은 폭 경계',thin='좁은 폭 경계')
BASIC=list(STEPS)[:11]


def write_csv(path,rows):
    if not rows:
        return
    with path.open('x',newline='',encoding='utf-8-sig') as stream:
        w=csv.DictWriter(stream,fieldnames=list(dict.fromkeys(k for r in rows for k in r)))
        w.writeheader()
        for row in rows:
            safe={k:("'"+v if isinstance(v,str) and v.startswith(('=','+','-','@','\t','\r')) else v)
                  for k,v in row.items()}
            w.writerow(safe)


def report(batch,base,out):
    info=requests(batch)
    brief=read(base/'primary.json')
    assert sha(base/'primary.json')==read(base/'run.json')['primary']
    dest=out/'tables'
    dest.mkdir(parents=True,exist_ok=False)
    results={}
    states=[]
    dims=[]
    failures=[]
    limited=[]
    sessions=[]
    sampled={}
    reading=[]
    for key,d in info.items():
        path=base/'rows'/key
        r=results[key]=read(path/'result.json')
        assert brief['rows'][key]['decision']=={k:v for k,v in r.items() if k not in ('steps','invalid')}
        case=d['case']
        m=d['meta']
        main=d['kind']=='main'
        if d['kind']=='read':
            prompt=read(batch/'requests'/(key+'.json'))['messages'][1]['content']
            reading.append(dict(key=key,question=prompt,answer=READ[case]['answer'],response=d['content'],
                                relation=r.get('relation'),numeric=r.get('numeric')))
        grp='old' if case in OLD else 'new'
        label=dict(key=key,group=grp if main else d['kind'])
        sessions.append(dict(**label,kind=d['kind'],case=case,fmt=d['fmt'],seed=d['seed'],attempts=d['attempts'],**m))
        steps={}
        for i,s in list(r.get('steps',{}).items())+[(f'bad{j+1}',t) for j,t in enumerate(r.get('invalid',[]))]:
            met=None
            obj=s.get('observer')
            if obj and (path/'work'/obj/'observation.json').exists():
                met=observation(path,s)
                for metric in met['metrics']:
                    dims.append(dict(key=key,step=i,**metric))
            states.append(dict(key=key,step=i,parent=s.get('parent'),p=json.dumps(s['p']),status=s['status'],
                               reason=s['reason'],worker=s.get('worker'),observer=obj,previous_intact=s.get('preserved'),
                               verdict=s.get('verdict'),correct=s.get('correct'),flips=' '.join(s.get('flips',[])),
                               document_sha=s.get('files',{}).get('next.json'),u_sha=s.get('files',{}).get('u.brep')))
            if 'verdict' in s:
                limited.append(dict(key=key,step=i,**s['p'],near=s['near'],near_pass=r['steps'][s['near']]['ok'],
                                    verdict=s['verdict'],reason=s['reason'],correct=s['correct']))
            elif s['status']!='blocked' and d['kind']!='read':
                steps[i]=dict({'pass':s['ok']},mesh=met['mesh'] if met else None,metrics=met['metrics'] if met else [],
                              reason=s['reason'],p=s['p'],status=s['status'],hashes=s.get('files'))
        plain=all(r.get('steps',{}).get(step,{}).get('ok') for step in BASIC)
        invalid=r.get('invalid',[])
        explanation=r.get('reason','')
        if r.get('first') and r['stage']!='invalid':
            explanation=STEPS[r['first']]+' · '+explanation
        if d['kind']!='read':
            summary='해당 없음'
            if case in LIMITS:
                summary='미실행' if not invalid else ' · '.join(
                    f"{dict(rejected='비교로 거부',wrong_guard='근거 불충분',accepted='잘못 수락',blocked='미실행').get(k,k)} {v}건"
                    for k,v in Counter(x['verdict'] for x in invalid).items())
            sampled[d['kind'],case,d['seed'],d['fmt']]=dict({'pass':r['success']},code=d['content'] or '',
                    stage=LABELS[r['stage']],reason=explanation,seconds=m['seconds'],steps=steps,invalid=summary,
                    tokens=[m.get('prompt_eval_count'),m.get('eval_count')],key=key,response=m.get('response'))
        failures.append(dict(**label,**brief['rows'][key]['decision'],
                             ordinary=plain if d['kind']!='read' else None))
    cases=[]
    designs=[('main',key) for key in TASKS]+[('copy',key) for key in GUIDES]
    for kind,k in designs:
        t=TASKS[k]
        for seed in ((101,202,303) if kind=='main' else (101,)):
            labels=[]
            for i,_,edit in sequence(k,t['inputs']):
                suffix='  '+', '.join(str(x)+'='+str(y) for x,y in edit.items()) if edit else ''
                labels.append(dict(id=i,label=STEPS[i]+suffix))
            name=k if kind=='main' else 'copy_'+k
            group=('본시험 기존' if k in OLD else '본시험 신규') if kind=='main' else '옮겨 쓰기'
            prompt=read(batch/'requests'/f'{kind}-{k}-{seed}-F1.json')['messages'][1]['content']
            cases.append(dict(id=name,title=t['title'],request=prompt,kind=kind,seed=seed,group=group,
                              steps=labels,runs={f:sampled[kind,k,seed,f] for f in FORMATS}))
    count=brief['counts']
    summary={f:dict(success=count['main'][f]['success'],relation=count['read'][f]['relation'],
                    numeric=count['read'][f]['numeric'],copy=count['copy'][f]['success']) for f in FORMATS}
    save(out/'view.json',dict(cases=cases,summary=summary,reading=reading,primary_sha256=sha(base/'primary.json')))
    totals={}
    comparisons=[]
    for name,group in [('main',TASKS),('old',OLD),('new',NEW),('read',None),('copy',None)]:
        totals[name]={}
        selected={k:d for k,d in info.items() if (d['kind']=='main' and group and d['case'] in group)
                  or (not group and d['kind']==name)}
        for fmt in FORMATS:
            keys=[key for key,d in selected.items() if d['fmt']==fmt]
            meta=[info[k]['meta'] for k in keys]
            t=[m['seconds'] for m in meta]
            totals[name][fmt]=dict(**count[name][fmt],seconds=sum(t),median=median(t),
                prompt=sum(m.get('prompt_eval_count',0) for m in meta),output=sum(m.get('eval_count',0) for m in meta),
                stops=dict(Counter(m.get('done_reason') for m in meta)),
                successful=[k for k in keys if results[k]['success']])
        def hits(f):
            return {(d['case'],d['seed']) for k,d in selected.items() if d['fmt']==f and results[k]['success']}
        for f,g in combinations(FORMATS,2):
            a,b=hits(f),hits(g)
            comparisons.append(dict(group=name,one=f,two=g,only_one=len(a-b),only_two=len(b-a),
                                    both=len(a&b),neither=len(selected)//3-len(a|b)))
    save(dest/'totals.json',totals)
    for name,table in dict(attempts=sessions,decisions=failures,states=states,measurements=dims,
                           invalid=limited,paired=comparisons).items():
        write_csv(dest/(name+'.csv'),table)
    print(len(results),'submissions',len(states),'states',len(dims),'metrics',summary,flush=True)


if __name__=='__main__':
    report(*[Path(a).resolve() for a in sys.argv[1:]])
