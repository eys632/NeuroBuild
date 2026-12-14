"""Common observation mappings are declared before seeing any new submissions."""
from common7 import *
import cases
from concurrent.futures import ThreadPoolExecutor

def section(points,count,index,measure='center'):
    return ['section','o',points,count,index,measure]

DOOR=[[0,y,1050] for y in (.05,100,199.95)]
# G sees the same original public parameters, only these independent inputs move.
MAP={
 'incline':([231],[['shift','o',0]]),
 'support':([-412],[['bound','j',0]]),
 'wall':([1779,4186],[section(DOOR,2,0),section(DOOR,2,1)]),
 'stack':([241],[['gap','j','o',2]]),
 'bore':([213],[section([[0,0,z] for z in (1,300,599)],1,0,'radius')]),
 'ray':([526,119],[['center','o',0],['center','o',1]])}

def points(dims,config):
    base=dict(zip(dims,config[0],strict=True))
    return [base]+[dict(base,**{k:v+change}) for k,v in base.items() for change in (-31,46)]

def packet(t,dims,common,record,seen):
    return dict(inputs=t['inputs'],outputs=t['outputs'],dims=dims,stage=record['stage'],
                initial=record['text'] or '',messages=messages('G',t,dims,common),seen=seen)

def feedback(public):
    r=subprocess.run([sys.executable,'-I','-B',str(HOME/'review_prompt.py')],
                     input=encode(public),stdout=subprocess.PIPE,check=True,timeout=12)
    return __import__('json').loads(r.stdout)

def probe(e,folder,t,dims,common,record,config):
    start=time.perf_counter()
    try:
        if record['stage']!='ok':
            raise Problem(record['stage'],'termination')
        rows=geometry(record['text'],t,dims)
        stage='ok'
    except Problem as ex:
        stage=ex.stage
    seen=[]
    detail=[]
    if stage=='ok':
        instruments=dict(zip(dims,config[1],strict=True))
        for i,trial in enumerate(points(dims,config)):
            # Initial guard failure does not hide a valid positive/negative probe.
            where=folder/str(i)
            params=dict(t['inputs'],**trial)
            doc=where/'document.json'
            save(doc,dict(inputs=params,commands=rows,outputs=t['outputs']))
            rec=e.state(where,instruments,doc,{},params,True)
            assert rec['status'] not in ('observer','infrastructure'),rec
            item=None
            if 'observer' in rec:
                ob=read(where/'work'/rec['observer']/'observation.json')
                actual=ob['values']
                base=seen[0]['read'] if i and seen[0] else {}
                delta={k:val-base[k] if val!=None and base.get(k)!=None else None
                       for k,val in actual.items()}
                if ob['pass'] and (any(v is not None for v in actual.values()) or ob['cuts']):
                    item=dict(test=trial,read=actual,change=delta,cuts=ob['cuts'])
                ob.pop('pid')
                rec['measured_sha']=digest(encode(ob))
            seen.append(item)
            save(where/'state.json',rec)
            detail.append({k:v for k,v in rec.items() if k not in ('worker','observer')})
    public=packet(t,dims,common,record,seen)
    out=feedback(public)
    assert bool(out['feedback'])==any(seen)
    save(folder/'public.json',public)
    result=dict(stage=stage,packet=sha(folder/'public.json'),detail=detail,**out)
    save(folder/'report.json',result)
    save(folder/'time.json',time.perf_counter()-start)
    return result

def adopt(a,b):
    if b['stage']=='ok' and b['text'].strip()=='KEEP':
        return 'keep',a
    if b['stage']!='ok':
        return b['stage'],b
    return ('identical' if b['text']==a['text'] else 'replace'),b

def body(report,arm,seed):
    return tr.payload(MODEL,report['messages'][arm],seed)

def ordering(i,synthetic=False):
    return ('CD','DC')[i%2] if synthetic else ('BCD','CDB','DBC','DCB','CBD','BDC')[i%6]
