"""Post hoc hemisphere check. Read a CAD section at Y=0, including the step edges."""
import argparse
import json
from math import pi, sin, sqrt
from pathlib import Path
import numpy as np
from . import engine as e
from .profiles import disk


def stacked(radius,n):
    # Dedicated sensitivity check without the 128 operand budget.
    q=[]
    for i in range(n):
        a,b=[radius*sin(j*pi/(2*n)) for j in (i,i+1)]
        r=sqrt(radius**2-(a*a+a*b+b*b)/3)
        q.append(['extrude',disk([0,0,a],[0,0,1],r),[0,0,b-a]])
    shapes=[e.feature(item) for item in q]
    return shapes[0].fuse(shapes[1:])


def distances(s,radius):
    # Rectangle in the XZ plane. Include only the positive radial half of the solid.
    path=[(0,0,-1),(radius+1,0,-1),(radius+1,0,radius+1),(0,0,radius+1),(0,0,-1)]
    plane=e.Part.Face(e.Part.makePolygon([e.V(*v) for v in path]))
    contour=s.section(plane)
    segments=[]
    for edge in contour.Edges:
        if not isinstance(edge.Curve,e.Part.Line):
            raise ValueError('unexpected curved boundary on stack')
        pair=[[v.Point.x,v.Point.z] for v in edge.Vertexes]
        if len(pair)!=2:
            raise ValueError('expected a segment')
        if max(point[1] for point in pair)>.0001:
            segments.append(pair)
    a,b=np.asarray(segments).transpose(1,0,2)
    d=b-a
    denom=np.sum(d*d,axis=1)
    theta=np.linspace(0.,pi/2,9001)
    query=radius*np.stack((np.cos(theta),np.sin(theta)),axis=1)
    residuals=[]
    for part in np.array_split(query,100):
        offset=part[:,None,:]-a[None,:,:]
        t=(np.einsum('ijk,jk->ij',offset,d)/denom).clip(0,1)
        diff=offset-t[:,:,None]*d
        residuals.extend(np.sqrt(np.einsum('ijk,ijk->ij',diff,diff).min(axis=1)).tolist())
    return dict(segments=len(segments),samples=len(residuals),error_mm=max(residuals),
                worst_angle_deg=float(np.argmax(residuals))/100)


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('main',type=Path)
    parser.add_argument('out',type=Path)
    args=parser.parse_args()
    args.out.mkdir(exist_ok=False,parents=True)
    results=[]
    for i,r in enumerate((1600,1800)):
        for n in (128,256,512):
            folder=args.out/f'{r}-{n}'
            folder.mkdir()
            if n==128:
                file=args.main/f'dome-{i}-B'/'output.brep'
            else:
                s=stacked(r,n)
                _,file=e.reload_shape('B',s,folder)
            shape=e.Part.Shape()
            shape.importBrepFromString(file.read_bytes().decode('ascii'))
            if not shape.isValid() or len(shape.Solids)!=1:
                raise ValueError('invalid solid')
            item=dict(radius=r,layers=n,**distances(shape,r))
            print(item,flush=True)
            results.append(item)
    (args.out/'cross.json').write_text(json.dumps(results,indent=2),encoding='utf8')


if __name__=='__main__':
    main()
