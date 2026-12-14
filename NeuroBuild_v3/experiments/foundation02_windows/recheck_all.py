"""Second, read-only pass with canonical edge interpolation. Keeps original results."""
from pathlib import Path
import json,os,datetime
import FreeCAD as App
import numpy as np
import verify,reference,extra,transfer
from worker import sha,write


def stable(tris,axis,q):
    z=tris[:,:,axis]
    cross=tris[(z.min(axis=1)<=q)&(z.max(axis=1)>q)]
    if not len(cross):
        return verify.sh.Polygon()
    v=cross.reshape(-1,3)
    w=np.roll(cross,-1,axis=1).reshape(-1,3)
    mask=(v[:,axis]<=q)!=(w[:,axis]<=q)
    v,w=v[mask],w[mask]
    # Always interpolate from below on both incident facets of a shared edge.
    order=(v[:,axis]<=q)[:,None]
    v,w=np.where(order,v,w),np.where(order,w,v)
    pts=v+((q-v[:,axis])/(w[:,axis]-v[:,axis]))[:,None]*(w-v)
    seg=np.delete(pts,axis,axis=1).reshape(-1,2,2).round(5)
    return verify.sh.build_area(verify.sh.multilinestrings(seg))


def read(file):
    return json.loads(file.read_bytes())


def main():
    out=extra.LAB/('recheck-'+datetime.datetime.now().strftime('%Y%m%d-%H%M%S-%f'))
    out.mkdir()
    print(out)
    verify.section=stable
    rows={}
    for mode in ['main','transfer','negative','ablate','extra']:
        folder,=extra.LAB.glob(mode+'-20*')
        for key,old in read(folder/'all.json').items():
            if not old['saved']:
                continue
            task=old['config']
            name,p,arm=task['id'],task['p'],task['arm']
            if mode=='extra':
                ref,_=extra.task(name,p,arm,task['variant'],None)
            elif mode=='transfer':
                ref=transfer.goal(name,p)
            else:
                ref=reference.target(name,p)
            path=folder/key/('final.obj' if arm=='D' else 'final.brep')
            assert sha(path)==old['sha256']
            new=verify.audit(path,ref)
            del new['mesh']
            assert sha(path)==old['sha256']
            if key=='trapezoid-C-base':
                s=verify.Part.read(str(path))
                new['occt_section_area']=[s.common(verify.Part.makePlane(4000,4000,App.Vector(-2000,-2000,z))).Area
                                          for z,shape in ref['planes']]
            if new['passed']!=old['passed']:
                print('change',key,old['passed'],new['passed'],new['area_pct'],new['hd_mm'])
            rows[mode+'/'+key]=dict(old=old['passed'],new=new,hash=old['sha256'])
    write(out/'rechecked.json',rows)
    print(len(rows))


if __name__=='__main__':
    main()
