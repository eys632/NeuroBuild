"""Transport-level allowed and conflicting targets on an unrelated state."""
from core import (lang, wire, packet, constraint, parse_step, save, read, string, LAB, FINISH)
from tasks import PILOT

STOCK=[dict(id='p',op='rect',origin=[0,0,0],width=20,depth=50),
       dict(id='d',op='circle',center=[0,0,0],normal=[0,0,1],radius=7),
       dict(id='body',op='extrude',profile='@p',vector=[0,0,5]),
       dict(id='tool',op='extrude',profile='@d',vector=[0,0,7]),
       dict(id='v',op='/',left='@s',right=2)]
EX=dict(id='w',op='extrude',profile='@p',vector=[0,0,'@v'])
SUB=dict(id='r',op='cut',base='@body',tool='@tool')
ALT=dict(id='b',op='rect',origin=[2,3,5],width='@s',depth=10)
LEGAL={'profile':EX,'other':dict(EX,profile='@d',vector=[0,0,8]),'cut':SUB,
       'reverse':dict(SUB,base='@tool',tool='@body'),'finish':FINISH,'number':ALT,'prefix':dict(EX,id='bod'),'extension':dict(EX,id='body1'),'output':dict(SUB,id='o')}
BAD={'wrong_type':dict(EX,profile='@body'),'unknown':dict(EX,profile='@later'),
     'protected':dict(SUB,base='@u'),'vector':dict(EX,vector=[1,2]),'extra':dict(SUB,extra=5),
     'field':dict(id='m',op='cut',left='@tool',right='@body'),
     'scalar':dict(ALT,width='@tool'),'reserved':dict(SUB,id='u'),
     'op':dict(SUB,op='remove'),'bad_cut':dict(SUB,tool='@p'),'duplicate':dict(EX,id='body'),'non_solid':dict(ALT,id='o')}


def probe(folder):
    rows=[]
    for name,want in {**LEGAL,**BAD}.items():
        req=wire.payload([dict(role='system',content='Copy the supplied JSON object verbatim. Return only this JSON object.'),
                          dict(role='user',content=string(want))],47)
        for arm in ('B','C'):
            if arm=='C':
                req['format']=constraint(PILOT,STOCK)
            path=folder/(name+'-'+arm)
            meta=wire.invoke(path,req)
            match=valid=False
            text=reason=''
            if meta['ok']:
                text=read(path/'response.json')['message']['content']
                try:
                    cmd=parse_step(PILOT,STOCK,text)
                    match=(cmd if cmd else FINISH)==want
                    valid=True
                except lang.Problem as exc:
                    reason=str(exc)
                    try:
                        import json
                        match=json.loads(text)==want
                    except ValueError:
                        pass
            else:
                raise RuntimeError(meta)
            rows.append(dict(name=name,arm=arm,target_valid=name in LEGAL,match=match,valid=valid,reason=reason))
            print(name,arm,match,valid,reason[:60],flush=True)
    save(folder/'summary.json',rows)


if __name__=='__main__':
    import sys
    probe(LAB/sys.argv[1])
