"""Shared surface checks. This module has no access to the geometry recipes."""
import math
import numpy as np
from scipy.sparse import coo_matrix
from scipy.sparse.csgraph import connected_components
from vtkmodules.vtkCommonCore import vtkPoints
from vtkmodules.vtkCommonDataModel import vtkCellArray, vtkPolyData
from vtkmodules.vtkFiltersCore import vtkImplicitPolyDataDistance
from vtkmodules.util.numpy_support import numpy_to_vtk, numpy_to_vtkIdTypeArray
from . import oracle

MM=2.
PCT=.2


def reference(parts):
    pts=[]; normals=[]
    count=0
    vol=0.
    rays=[]
    for part in parts:
        k,p=part['key'],part['p']
        target,n=oracle.probes(k,p)
        a=math.radians(part.get('zdeg',0))
        c,s=math.cos(a),math.sin(a)
        rot=np.array([[c,s,0],[-s,c,0],[0,0,1.]])
        shift=part.get('move',[0,0,0])
        pts.append(target@rot+shift)
        # Supplement after negative control: traverse the full wall, including
        # the skins. Each line lies strictly inside the intended opening.
        if k in ('arch','oculus'):
            for t in np.linspace(-.9,.9,9):
                dx=t*p['R']
                dz=math.sqrt(p['R']**2-dx**2)
                bottom=0. if k=='arch' else p['h']-dz
                top=p['h']+dz
                for z in np.linspace(bottom+5,top-5,9):
                    rays.append(np.array([[dx,-5,z],[dx,p['T']+5,z]])@rot+shift)
        normals.append(n@rot)
        count+=p['N'] if k=='stairs' else 1
        vol+=oracle.volume(k,p)
    return np.concatenate(pts),np.concatenate(normals),count,vol,rays


def topology(v,f):
    if v.ndim!=2 or v.shape[1]!=3 or f.ndim!=2 or f.shape[1]!=3 or len(f)==0:
        raise ValueError('invalid dimensions')
    if not np.isfinite(v).all() or f.min()<0 or f.max()>=len(v):
        raise ValueError('invalid vertices')
    a,b,c=v[f].transpose(1,0,2)
    if np.min(np.linalg.norm(np.cross(b-a,c-a),axis=1))<1e-10:
        raise ValueError('degenerate triangle')
    edges=np.concatenate((f[:,[0,1]],f[:,[1,2]],f[:,[2,0]]))
    i,j=edges.T
    coded=np.sort(i*len(v)+j)
    if np.any(coded[1:]==coded[:-1]) or not np.array_equal(coded,np.sort(j*len(v)+i)):
        raise ValueError('unpaired or inconsistent triangle edges')
    graph=coo_matrix((np.ones(len(i),dtype=np.int8),(i,j)),shape=(len(v),len(v)))
    comps,ids=connected_components(graph,directed=False)
    signed=np.einsum('ij,ij->i',a,np.cross(b,c))/6.
    volumes=np.bincount(ids[f[:,0]],weights=signed,minlength=comps)
    if min(volumes)<=0:
        raise ValueError('unreferenced or inverted component')
    return int(comps),float(volumes.sum())


def signed_distance(v,f):
    pts=vtkPoints()
    pts.SetData(numpy_to_vtk(v,deep=True))
    tris=vtkCellArray()
    tris.SetData(numpy_to_vtkIdTypeArray(np.arange(0,f.size+1,3,dtype=np.int64),deep=True),
                 numpy_to_vtkIdTypeArray(f.ravel(),deep=True))
    geo=vtkPolyData()
    geo.SetPoints(pts)
    geo.SetPolys(tris)
    dist=vtkImplicitPolyDataDistance()
    dist.SetInput(geo)
    return lambda p: np.array([dist.EvaluateFunction(point) for point in p])


def crossings(v,f,rays):
    """Count blocked segments through the opening using direct intersections."""
    if not rays:
        return 0
    a,b,c=v[f].transpose(1,0,2)
    u,w=b-a,c-a
    blocked=0
    for start,end in rays:
        d=end-start
        h=np.cross(d,w)
        denom=np.einsum('ij,ij->i',u,h)
        valid=np.abs(denom)>1e-10
        inv=np.divide(1.,denom,out=np.zeros_like(denom),where=valid)
        delta=start-a
        q=np.cross(delta,u)
        x=inv*np.einsum('ij,ij->i',delta,h)
        y=inv*np.einsum('ij,j->i',q,d)
        t=inv*np.einsum('ij,ij->i',w,q)
        eps=1.e-9
        hit=valid & (x>=-eps) & (y>=-eps) & (x+y<=1+eps) & (t>=-eps) & (t<=1+eps)
        blocked+=int(hit.any())
    return blocked


def check(vertices,faces,ref,solid_volume=None,solid_count=None):
    xyz,n,target_count,target_volume,rays=ref
    v=np.asarray(vertices,dtype=np.float64)
    f=np.asarray(faces,dtype=np.int64)
    comps,mv=topology(v,f)
    actual=solid_volume if solid_volume is not None else mv
    delta=100*abs(actual/target_volume-1.)
    distance=signed_distance(v,f)
    residual=np.abs(distance(xyz))
    errors=np.count_nonzero(distance(xyz-MM*n)>=0)+np.count_nonzero(distance(xyz+MM*n)<=0)
    blocked=crossings(v,f,rays)
    passed={'passage':blocked==0,'components': (comps==target_count and (solid_count is None or solid_count==target_count)),
            'volume':bool(delta<=PCT),'surface':bool(residual.max()<=MM),'sides':bool(errors==0)}
    return dict(paths=len(rays),blocked=blocked,checks=passed,passed=all(passed.values()),volume_pct=delta,measured_mm3=actual,
                reference_mm3=target_volume,tri_mm3=mv,components=comps,triangles=len(f),
                probes=len(xyz),error_mm=float(residual.max()),p95_mm=float(np.percentile(residual,95)),
                worst_at_mm=xyz[residual.argmax()].tolist(),wrong_sides=int(errors))
