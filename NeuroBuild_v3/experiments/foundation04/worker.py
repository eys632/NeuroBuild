"""No task selector, source text, model client or oracle in this CAD process."""
import os
import json
import engine as cad
import language as data
from pathlib import Path


def execute(log):
    doc=cad.load('document.json')
    change=cad.load('edit.json')
    cad.need(len(change)<=1 and change.keys()<=doc['inputs'].keys(),'edit authority')
    doc['inputs'].update(change)
    outputs=doc['outputs']
    cad.need(set(outputs)<={'o','j','k'} and len(outputs)==len(set(outputs)),'unknown output')
    rows=data.parse('F1',json.dumps(doc['commands'],allow_nan=False))
    data.bind(rows,doc['inputs'],outputs)
    flags=data.inspect_values(rows,doc['inputs'])
    log.update(flags=flags)
    if any(not flag['ok'] for flag in flags.values()):
        log.update(status='guard',error='false: '+', '.join(k for k,v in flags.items() if not v['ok']))
        return
    commands=[]
    for key,(op,*args) in rows:
        if op not in data.GUARD:
            commands.append([key,[op,args] if op=='loft' else [op,*args]])
    source=dict(kind='C',units=['mm','deg'],commands=commands,inputs=doc['inputs'],
                outputs={k:'@'+k for k in outputs})
    shapes=cad.run(source,{},log)
    shapes['u']=cad.Part.makeBox(200,150,300,cad.V(-3000,-1600,0))
    for key,shape in shapes.items():
        cad.need(not shape.isNull() and 0<len(shape.Faces)<=512 and shape.isValid()
                 and len(shape.Solids)==1 and shape.Solids[0].isClosed()
                 and shape.Volume>0,'invalid solid '+key)
    for key,shape in shapes.items():
        shape.exportBrep(key+'.brep')
        cad.need(0<Path(key+'.brep').stat().st_size<=32<<20,'BREP size')
    cad.write('next.json',doc)
    log.update(status='ok')


if __name__=='__main__':
    log=dict(pid=os.getpid(),version=[cad.App.Version()[:3],cad.Part.OCC_VERSION],
             order=[],calculated={},flags={})
    try:
        execute(log)
    except Exception as exc:
        log.update(status=getattr(exc,'stage','cad'),error=type(exc).__name__+' '+str(exc)[:240])
    cad.write('engine-log.json',log)
