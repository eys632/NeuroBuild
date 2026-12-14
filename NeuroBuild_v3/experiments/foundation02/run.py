"""Run with a Python that can load FreeCAD, MeshPart, numpy, scipy and vtk."""
import argparse
import hashlib
import json
import platform
import random
import statistics
import sys
import time
import traceback
from pathlib import Path
from . import cases, engine as e, measure
import numpy as np
import scipy
from vtkmodules.vtkCommonCore import vtkVersion

HERE=Path(__file__).resolve().parent
HOLD_SHA="c793af23f34e17a8cde09e7038a6c37e938897ca6bd3a04fbf1b0c19c5d393e1"
FILES=['boxes.py','cases.py','engine.py','mesh.py','profiles.py','oracle.py','measure.py','run.py','protocol.md']


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def input_parts(key,edit):
    if key in cases.CASES:
        return [dict(key=key,p=cases.variant(key,edit))]
    if key!='held':
        raise KeyError(key)
    path=HERE/'held.json'
    if sha(path)!=HOLD_SHA:
        raise ValueError('assembly hash mismatch')
    d=json.loads(path.read_bytes())
    parts=d['parts']
    if edit:
        i,k,value=d['edit']
        parts[i]['p'][k]=value
    return parts


def run_one(output,key,edit,method,repeats=3):
    tag=f'{key}-{edit}-{method}'
    folder=output/tag
    folder.mkdir()
    parts=input_parts(key,edit)
    ref=measure.reference(parts)
    row=dict(key=key,edit=edit,method=method,tag=tag,parts=parts,passed=False)
    try:
        times=[]
        for _ in range(repeats):
            start=time.perf_counter_ns()
            shape,recipe,ops=e.build(method,parts)
            times.append((time.perf_counter_ns()-start)/1e6)
        data=e.dumps(recipe)
        if method!='D':
            (folder/'recipe.json').write_bytes(data)
        row.update(ms=statistics.median(times),times_ms=times,ops=ops,bytes=len(data),
                   recipe_sha=hashlib.sha256(data).hexdigest())
        shape,file=e.reload_shape(method,shape,folder)
        row.update(output_bytes=file.stat().st_size,output_sha=sha(file))
        v,f=e.triangulate(method,shape)
        # Store the actual points submitted to the common checker for replay.
        np.savez_compressed(folder/'surface.npz',v=np.asarray(v),f=np.asarray(f))
        if method=='D':
            outcome=measure.check(v,f,ref)
        else:
            outcome=measure.check(v,f,ref,shape.Volume,len(shape.Solids))
        row.update(outcome)
    except Exception as err:
        row['exception']=str(err)
        (folder/'failure.txt').write_text(traceback.format_exc(),encoding='utf8')
    (folder/'result.json').write_bytes(e.dumps(row))
    print(tag,round(row.get('ms',0),2),row.get('passed'),round(row.get('error_mm',-1),3),
          row.get('wrong_sides'),row.get('exception',''),flush=True)
    return row


def main():
    ap=argparse.ArgumentParser()
    ap.add_argument('out',type=Path,help='new, empty output directory')
    ap.add_argument('--assembly',type=Path,help='path to completed main results folder')
    args=ap.parse_args()
    if not __debug__:
        raise SystemExit('Do not disable assertions')
    names=list(cases.CASES)
    sources={n:sha(HERE/n) for n in FILES}
    if args.assembly:
        base=json.loads((args.assembly/'run.json').read_bytes())
        if not (len(base['rows'])==88 and base['files']==sources and base['hold_hash']==HOLD_SHA):
            raise ValueError('complete main run of same code required')
        names=['held']
    out=args.out
    out.mkdir(parents=True,exist_ok=False)
    tasks=[(name,edit,m) for name in names for edit in (0,1) for m in 'ABCD']
    random.Random(217).shuffle(tasks)
    meta=dict(files=sources,hold_hash=HOLD_SHA,python=sys.version,platform=platform.system(),
              cad=e.App.Version()[:3],occt=e.Part.OCC_VERSION,vtk=vtkVersion.GetVTKVersion(),
              numpy=np.__version__,scipy=scipy.__version__,order=tasks)
    (out/'plan.json').write_bytes(e.dumps(meta))
    # Warm up the APIs. Time excludes this, export, checking and display.
    for m in 'ABCD':
        e.build(m,input_parts('box',0))
    rows=[run_one(out,*task) for task in tasks]
    (out/'run.json').write_bytes(e.dumps(dict(meta,rows=rows)))
    if any('exception' in r for r in rows):
        raise SystemExit('Some cases did not finish. See individual records.')


if __name__=='__main__':
    main()
