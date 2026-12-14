"""Ablations, counterexamples and structural mutations on independent copies."""
import copy
import math

from author import initial, dims, splice, graph

TESTS = dict(number='mid', binding='kit', offset='frame', expanded='frame', names='mid',
             reverse='mid', film='edge', former='mid')
INVALID = ('delete','cycle','short','denied')


def rewrite(cmds, mapping):
    def replace(v):
        if isinstance(v,list):
            return [replace(i) for i in v]
        if isinstance(v,str) and v.startswith('@') and v[1:] in mapping:
            return '@'+mapping[v[1:]]
        return v
    return replace(cmds)


def mutate(c,variant):
    nodes=dict(c['commands'])
    if variant=='number':
        nodes['left']=['+',1000,0]
    elif variant=='binding':
        nodes['last'][1]='@fixed'
    elif variant in ('offset','expanded'):
        x=800*math.cos(math.pi/6)-50
        y=400+100*math.cos(math.pi/6)
        nodes.pop('offset')
        nodes['spin'][1]='@body'
        nodes.pop('result')
        if variant=='expanded':
            nodes.update(cosine=['cos','@angle'],sine=['sin','@angle'],
                         a=['*','@d','@cosine'],b=['*',100,'@sine'],
                         c=['*','@d','@sine'],e=['*',100,'@cosine'],
                         x=['-','@a','@b'],y=['+','@c','@e'])
            x,y='@x','@y'
        nodes['placed']=['translate','@spin',[x,y,0]]
        nodes['result']=['translate','@placed',[1000,800,0]]
    elif variant=='names':
        names={k:'n'+str(i) for i,k in enumerate(nodes)}
        nodes={names[k]:rewrite(v,names) for k,v in nodes.items()}
        c['outputs']={k:rewrite(v,names) for k,v in c['outputs'].items()}
        c['limits']=rewrite(c['limits'],names)
    elif variant=='reverse':
        nodes=dict(reversed(list(nodes.items())))
    elif variant=='film':
        nodes['cutterP'][3]=219.75
    elif variant=='former':
        nodes['oldP']=['rect',[1000,-20,-10],1000,240]
        nodes['old']=['extrude','@oldP',[0,0,2110]]
        nodes['more']=['cut','@result','@old']
        c['outputs']['o']='@more'
    elif variant=='delete':
        del nodes['stage']
    elif variant=='cycle':
        nodes['inside']=['+','@inside',1]
    c['commands']=[[k,v] for k,v in nodes.items()]
    return c


def chain(api,root,variant,arm):
    task=TESTS[variant]
    doc=mutate(api.read(root/'designs'/(task+'-C.json')),variant)
    if arm=='D':
        doc=graph(doc)
    params=initial(task)
    rows=[]
    for edit in [{},*[{k:v[1]} for k,v in dims(task).items()]]:
        params.update(edit)
        row=api.trial(root,doc,edit,task,params)
        rows.append(row)
        if 'document' not in row:
            break
        doc=root/'workers'/row['run']/'next.json'
    return rows


def structural(api,root,arm):
    doc=api.read(root/'designs'/('plain-'+arm+'.json'))
    params=initial('plain')
    stages=[]
    for case,insert,edit in [('plain',None,{}),('notch',True,{}),('notch',None,{'L':3200}),('plain',False,{})]:
        if insert is not None:
            doc=splice(doc,insert)
        params.update(edit)
        row=api.trial(root,doc,edit,case,params)
        stages.append(row)
        if 'document' not in row:
            break
        doc=api.read(root/'workers'/row['run']/'next.json')
    return stages


def invalid(api,root,rows,arm,kind):
    ref=rows['edge-'+arm]['start']
    if not ref['ok']:
        return dict(ok=False,reason='no valid base')
    folder=root/'workers'/ref['run']
    key=arm+'-'+kind
    receipt=root/'rows'/('last-'+key+'.json')
    def digest():
        return {p.name:api.sha(p) for p in [folder/'next.json',*api.shapes(folder).values()]}
    old=digest()
    api.put(receipt,dict(pointer=folder.name,hashes=old))
    before=api.sha(receipt)
    request={'L':2600} if kind=='short' else {'height':22} if kind=='denied' else {}
    doc=api.read(folder/'next.json')
    if kind in ('delete','cycle'):
        if arm=='D':
            if kind=='cycle':
                doc['graph']['inside']=['+','@inside',1]
            else:
                del doc['graph']['stage']
        else:
            doc=mutate(doc,kind)
    static=api.shapes(folder) if arm=='A' else None
    candidate=api.execute(root,doc,request,static)
    log=api.read(candidate/'engine-log.json')
    if log['ok']:
        # Report a real engine miss without publishing an unmeasured invalid request.
        api.put(root/'rows'/('unverified-'+key+'.json'),dict(candidate=candidate.name))
    rejected=not log['ok'] and not (candidate/'next.json').exists() and not api.shapes(candidate)
    intact=before==api.sha(receipt) and digest()==old
    return dict(ok=bool(rejected and intact),preserved=intact,rejected=rejected,
                run=candidate.name,base=folder.name,error=log.get('error'))


def run(api,root,pool,rows):
    tasks={v+'-'+a:pool.submit(chain,api,root,v,a) for v in TESTS for a in 'CD'}
    structural_jobs={a:pool.submit(structural,api,root,a) for a in 'BCD'}
    invalid_jobs={k+'-'+a:pool.submit(invalid,api,root,rows,a,k)
                  for k in INVALID for a in ('ABCD' if k in ('short','denied') else 'CD')}
    for label,batch in [('mutations',tasks),('splice',structural_jobs),('invalid',invalid_jobs)]:
        api.put(root/(label+'.json'),{k:v.result() for k,v in batch.items()})
