"""Reopen the artifact, measure its material and distances, without generator inputs as observations."""
from collections import Counter
from pathlib import Path
import numpy as np
import shapely as sh
from scipy.spatial import cKDTree
import Mesh, MeshPart, Part
from reference import target


def topology(mesh):
    points, faces=mesh.Topology
    return (np.array([tuple(v) for v in points],dtype=float),np.array(faces,dtype=int))


def triangulate(shape):
    return MeshPart.meshFromShape(Shape=shape,LinearDeflection=.25,AngularDeflection=.065,Relative=False)


def display(v,f):
    return dict(v=v.round(5).tolist(),f=f.tolist())


def section(tris,axis,q):
    # Half open crossings avoid duplicate ownership of an edge on the plane.
    z=tris[:,:,axis]
    cross=tris[(z.min(axis=1)<=q)&(z.max(axis=1)>q)]
    if not len(cross):
        return sh.Polygon()
    v=cross.reshape(-1,3)
    w=np.roll(cross,-1,axis=1).reshape(-1,3)
    mask=(v[:,axis]<=q)!=(w[:,axis]<=q)
    v=v[mask]
    w=w[mask]
    pts=v+((q-v[:,axis])/(w[:,axis]-v[:,axis]))[:,None]*(w-v)
    seg=np.delete(pts,axis,axis=1).reshape(-1,2,2).round(5)
    return sh.build_area(sh.multilinestrings(seg))


def passages(tris, probes):
    # Orthogonal projection of every surface triangle: even a sub-mm film blocks the ray.
    if not probes:
        return []
    proj=tris[:,:,[0,2]]
    polygons=sh.polygons(proj)
    screen=sh.union_all(polygons[sh.area(polygons)>1e-9])
    return [p for p in probes if screen.intersects(sh.Point(p))]


def dot(a,b):
    return np.einsum('ij,ij->i',a,b)


def nearest(samples,v,tri):
    # The closest vertex is a distance upper bound. Box pruning cannot remove a closer facet.
    upper=cKDTree(v).query(samples)[0]
    low=tri.min(axis=1)
    high=tri.max(axis=1)
    for start in range(0,len(samples),48):
        pts=samples[start:start+48]
        radius=upper[start:start+48,None]+1e-7
        keep=np.ones((len(pts),len(tri)),dtype=bool)
        for j in range(3):
            keep &= (pts[:,j,None]-radius<=high[:,j])&(pts[:,j,None]+radius>=low[:,j])
        row,col=keep.nonzero()
        p=pts[row]
        a,b,c=tri[col].transpose(1,0,2)
        normal=np.cross(b-a,c-a)
        inside=np.ones(len(a),dtype=bool)
        best=np.full(len(a),np.inf)
        for origin,end in [(a,b),(b,c),(c,a)]:
            e=end-origin
            v0=p-origin
            inside &= dot(np.cross(e,v0),normal)>=0
            t=dot(v0,e)/np.maximum(dot(e,e),1e-30)
            d=v0-e*np.clip(t,0,1)[:,None]
            best=np.minimum(best,dot(d,d))
        nn=dot(normal,normal)
        above=inside&(nn>1e-18)
        best[above]=np.minimum(best[above],dot(p-a,normal)[above]**2/nn[above])
        np.minimum.at(upper,row+start,np.sqrt(best))
    return upper


def measure(v,f,volume,valid,parts,ref):
    tri=v[f]
    axis=ref['axis']
    lo=np.concatenate((v.min(0),v.max(0)))
    limits=np.abs(lo-np.array(ref['limit']))
    vol=abs(volume/ref['volume']-1)*100
    samples=[]
    slices=[]
    for pos,outline in ref['planes']:
        actual=section(tri,axis,pos)
        hd=sh.hausdorff_distance(sh.segmentize(outline.boundary,10.),sh.segmentize(actual.boundary,10.))
        delta=actual.symmetric_difference(outline).area/outline.area*100
        slices.append(dict(axis=axis,q=pos,area=actual.area,goal=outline.area,delta=delta,
                           hausdorff=float(hd) if np.isfinite(hd) else None))
        for ring in sh.get_parts(outline.boundary):
            points=sh.line_interpolate_point(ring,(np.arange(64)+.31)/64,normalized=True)
            samples.extend(np.insert(sh.get_coordinates(points),axis,pos,axis=1))
    pts=np.array(samples)
    distances=nearest(pts,v,tri)
    idx=np.argsort(-distances)[:16]
    marks=[dict(p=pts[i].round(4).tolist(),error=round(float(distances[i]),5)) for i in idx if distances[i]>.001]
    blocked=passages(tri,ref['holes'])
    if blocked:
        marks=[dict(p=[x,float(lo[1]),z],error=round(float(lo[4]-lo[1]),3)) for x,z in blocked[:6]]+marks
    area=max(s['delta'] for s in slices)
    border=None if any(s['hausdorff'] is None for s in slices) else max(s['hausdorff'] for s in slices)
    tests={'유효성':bool(valid),'성분':parts==ref['parts'],'외곽':float(limits.max())<=3.,
           '체적':vol<=1.,'단면적':area<=2.5,'경계':border is not None and border<=6,
           '표면':float(max(distances))<=3,'관통':not blocked}
    return dict(passed=all(tests.values()),valid=bool(valid),parts=parts,tests=tests,limits=lo.tolist(),
                bounds_mm=float(max(limits)),volume=volume,volume_ref=ref['volume'],volume_pct=vol,
                area_pct=area,hd_mm=border,surface_mm=float(max(distances)),samples=len(samples),
                blocked=len(blocked),rays=len(ref['holes']),slices=slices,markers=marks)


def audit(path,ref):
    if path.suffix=='.brep':
        shape=Part.read(str(path))
        solids=shape.Solids
        valid=shape.isValid() and bool(solids) and all(s.isClosed() and s.Volume>0 for s in solids)
        volume=shape.Volume
        parts=len(solids)
        mesh=triangulate(shape)
        checks=dict(faces=len(shape.Faces),solids=parts,occt_valid=valid)
    else:
        mesh=Mesh.Mesh(str(path))
        parts=mesh.countComponents()
    v,f=topology(mesh)
    if path.suffix!='.brep':
        edges=Counter((int(a),int(b)) for face in f for a,b in zip(face,face[[1,2,0]]))
        a,b,c=v[f].transpose(1,0,2)
        volume=float(dot(a,np.cross(b,c)).sum()/6)
        checks=dict(paired=all(n==1 and edges[(j,i)]==1 for (i,j),n in edges.items()),
                    area=bool(np.all(np.linalg.norm(np.cross(b-a,c-a),axis=1)>1e-8)),
                    closed=mesh.isSolid(),positive=volume>0,intersection_free=not mesh.hasSelfIntersections())
        valid=all(checks.values())
    return dict(mesh=display(v,f),nvert=len(v),ntri=len(f),integrity=checks,
                **measure(v,f,volume,valid,parts,ref))
