"""Recheck trusted local experiment outputs and the arrays used for scoring."""
import argparse
import json
import math
from pathlib import Path
import numpy as np
from . import cases, engine, measure
from .run import HERE, FILES, sha, input_parts


def audit(folder, keys):
    data=json.loads((folder/'run.json').read_bytes())
    if data['files']!={n:sha(HERE/n) for n in FILES}:
        raise ValueError('different source files')
    todo={(k,i,m) for k in keys for i in (0,1) for m in 'ABCD'}
    for r in data['rows']:
        key,i,m=r['key'],r['edit'],r['method']
        todo.remove((key,i,m))
        path=folder/f'{key}-{i}-{m}'
        parts=input_parts(key,i)
        if parts!=r['parts'] or r!=json.loads((path/'result.json').read_bytes()):
            raise ValueError(path)
        obj=path/('output.json' if m=='D' else 'output.brep')
        recipe=obj if m=='D' else path/'recipe.json'
        if sha(obj)!=r['output_sha'] or sha(recipe)!=r['recipe_sha']:
            raise ValueError(obj)
        if m=='D':
            v,f=json.loads(obj.read_bytes())
            vol=cnt=None
        else:
            s=engine.Part.Shape()
            s.importBrepFromString(obj.read_bytes().decode('ascii'))
            if not s.isValid():
                raise ValueError(obj)
            v,f=engine.triangulate(m,s)
            vol,cnt=s.Volume,len(s.Solids)
        with np.load(path/'surface.npz',allow_pickle=False) as saved:
            if not np.array_equal(saved['v'],v) or not np.array_equal(saved['f'],f):
                raise ValueError(f'{path} different tessellation, check CAD build and ordering')
        outcome=measure.check(v,f,measure.reference(parts),vol,cnt)
        for k,val in outcome.items():
            if isinstance(val,float):
                if not math.isclose(r[k],val,rel_tol=1e-10,abs_tol=1e-7):
                    raise ValueError((path,k,val))
            elif val!=r[k]:
                raise ValueError((path,k,val))
    if todo:
        raise ValueError(todo)
    print(folder,len(data['rows']),'reopened, checked and rescored')


if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('main',type=Path)
    parser.add_argument('assembly',type=Path)
    args=parser.parse_args()
    audit(args.main,cases.CASES)
    audit(args.assembly,['held'])
