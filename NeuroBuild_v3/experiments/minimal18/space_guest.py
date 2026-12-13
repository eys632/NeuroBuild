"""Experiment 18. Link into a disposable VM task only, after the existing BIM library."""
import json as _json18
import time as _clock18
import numpy as _n18
import ifcopenshell.geom as _geom18
from shapely.geometry import Polygon as _poly18
from shapely.ops import unary_union as _union18

_E18=1e-6
_AX18=_n18.eye(3)


def _need18(ok,why):
    if not ok:raise ValueError('space: '+why)


def _num18(x):
    _need18(isinstance(x,(int,float,_n18.integer,_n18.floating)) and not isinstance(x,bool)
            and _n18.isfinite(x) and abs(x)<=1.e8,'finite scalar expected')
    return float(x)


def _xyz18(v):
    _need18(isinstance(v,(tuple,list,_n18.ndarray)) and len(v) in (2,3),'expected 2 or 3 coordinates')
    return [None if x is None else _num18(x) for x in v]


def _axes18(v):
    _need18(isinstance(v,str) and all(x in 'XYZ' for x in v.upper()) and len(v)==len(set(v.upper())),
            'axes are a subset of XYZ')
    return ['XYZ'.index(x) for x in v.upper()]


def _round18(v):
    return _n18.asarray(v,dtype=float).round(9).tolist()


def _projection18(tris,basis):
    faces=[]
    for tri in tris@basis:
        p=_poly18(tri)
        if p.area>1.e-12:faces.append(p)
    if not faces:return _poly18()
    return _union18(faces)


class _Shape18:
    """SI world triangles from actual product shape, with holes and parent placements."""
    def __init__(self,entity):
        settings=_geom18.settings()
        settings.set('use-world-coords',True)
        shape=_geom18.create_shape(settings,entity)
        points=_n18.asarray(shape.geometry.verts,dtype=float).reshape(-1,3)
        faces=_n18.asarray(shape.geometry.faces,dtype=int).reshape(-1,3)
        _need18(3<len(points)<=16384 and 3<len(faces)<=32768 and _n18.isfinite(points).all(),
                'invalid or large product')
        self.tris=points[faces]
        self.low=points.min(axis=0)
        self.high=points.max(axis=0)
        self.planes={}
        self._xy=None

    def plane(self,frame,axis,sign):
        """An actual positive-area extreme face, not a corner of a rotated world envelope."""
        key=(tuple(frame.ravel()),axis,sign)
        if key not in self.planes:
            co=self.tris@frame[:,axis]
            plane=co.min() if sign<0 else co.max()
            sel=self.tris[_n18.all(abs(co-plane)<_E18,axis=1)]
            axes=[i for i in range(3) if i!=axis]
            region=_projection18(sel,frame[:,axes])
            _need18(region.is_valid and region.area>1.e-10,'no measurable plane in requested direction')
            self.planes[key]=(float(plane),region)
        return self.planes[key]

    def bottom(self):
        level,p=self.plane(_AX18,2,-1)
        c=p.centroid
        return _n18.array([c.x,c.y,level])

    def silhouette(self):
        if self._xy is None:self._xy=_projection18(self.tris,_AX18[:,:2])
        return self._xy


class _Space18:
    """One bounded simultaneous translation per controlled object. Never generates a product."""
    def __init__(self,scene,source,link):
        self.s=scene
        self.token=dict(source=source,link=link)
        self.calls=0
        self.solved={}
        self.blocked=False
        self.before={}
        for ent in self.s.model.by_type('IfcProduct'):
            if getattr(ent,'ObjectPlacement',None):
                try:self.before[ent.GlobalId]=self.s.world(ent).copy()
                except Exception:pass

    def _event(self,state,**payload):
        print('\nNB18|'+_json18.dumps(dict(self.token,seq=self.calls,state=state,**payload),
              ensure_ascii=True,allow_nan=False,separators=(',',':')),flush=True)

    def _id(self,obj):
        key=getattr(obj,'GlobalId',None)
        _need18(key and obj.is_a('IfcProduct') and self.s.model.by_guid(key)==obj,'use an IFC entity from this scene')
        return key

    def _frame(self,v,target):
        f=_n18.eye(4)
        if v is not None and not (isinstance(v,str) and v.lower()=='world'):
            guid=target if isinstance(v,str) and v.lower()=='local' else self._id(v)
            _need18(guid in self.before,'frame requires an original placement')
            f=self.before[guid]
        r=f[:3,:3]
        _need18(_n18.isfinite(f).all() and _n18.allclose(r.T@r,_AX18,atol=1.e-8,rtol=0)
                and _n18.linalg.det(r)>0,'invalid frame')
        return r,f[:3,3]

    def _build(self,obj, *, bottom=None,ref=None,offset=None,align='',gap=None,support=None,
               shift=None,frame=None,axes='XYZ',unit='m'):
        key=self._id(obj)
        _need18(obj.is_a('IfcElement') and not obj.is_a('IfcFeatureElement'),'requires a represented element')
        r,origin=self._frame(frame,key)
        allowed=_axes18(axes)
        _need18(bool(allowed),'no controlled axis')
        _need18(unit in ('m','mm'),'units m or mm')
        factor=1 if unit=='m' else .001
        item=self._shape(key)
        base=item.bottom()
        request=dict(id=key,axes=axes,unit=unit,frame='world' if frame is None else
                     (frame if isinstance(frame,str) else self._id(frame)),initial_basis=_round18(r),
                     initial_origin_m=_round18(origin),before_bottom_m=_round18(base))
        def bind(i,delta,kind,refkey=None):
            self.system.append((key,r[:,i],delta,kind,refkey))
        for i in range(3):
            if i not in allowed:bind(i,0,'fixed')
        if bottom is not None:
            request['bottom']=_xyz18(bottom)
            for i,x in enumerate(request['bottom']):
                if x is not None:bind(i,x*factor-(base-origin)@r[:,i],'absolute_bottom')
        if shift is not None:
            _need18(key in self.before,'shift is from original pose only')
            request['shift']=_xyz18(shift)
            original=self.before[key][:3,3]
            now=self.s.world(obj)[:3,3]
            for i,x in enumerate(request['shift']):
                if x is not None:bind(i,x*factor+(original-now)@r[:,i],'initial_displacement')
        if ref is not None:
            refkey=self._id(ref)
            _need18(refkey!=key and (offset is not None or align or gap is not None),'invalid or unused reference')
            request['ref']=refkey
            other=self._shape(refkey)
            center=other.bottom()
            if offset is not None:
                request['offset']=_xyz18(offset)
                for i,x in enumerate(request['offset']):
                    if x is not None:bind(i,x*factor+(center-base)@r[:,i],'relative_bottom',refkey)
            if align:
                request['align']=align
                for i in _axes18(align):
                    bind(i,(center-base)@r[:,i],'aligned_bottom',refkey)
            if gap is not None:
                _need18(isinstance(gap,(list,tuple)) and len(gap)==2 and isinstance(gap[0],str),'expected gap=(axis,signed_distance)')
                axis=gap[0].upper()
                _need18(axis in ('X','Y','-X','-Y','+X','+Y') and abs(r[2,2]-1)<1.e-8,
                        'gap needs a horizontal axis')
                i='XY'.index(axis[-1])
                d=_num18(gap[1])
                _need18(len(axis)==1 or d>=0,'specify sign once')
                sign=-1 if axis[0]=='-' or d<0 else 1
                _need18(d!=0 or len(axis)==2,'zero gap needs an explicit signed axis')
                amount=abs(d)*factor
                request['gap']=[axis,d]
                lo=item.plane(r,i,-sign)[0]
                hi=other.plane(r,i,sign)[0]
                bind(i,(hi-lo)+amount*sign,'facing_gap',refkey)
                self.gaps.append((key,refkey,r,i,sign,amount))
        else:_need18(offset is None and gap is None and not align,'missing ref')
        if support is not None:
            src=self._id(support)
            _need18(src!=key,'self-support is invalid')
            request['support']=src
            h=self._shape(src).plane(_AX18,2,1)[0]
            self.system.append((key,_AX18[:,2],h-base[2],'support',src))
            self.bearing.append((key,src))
        self.current[key]=request

    def _shape(self,key):
        if key not in self.cache:
            _need18(len(self.cache)<64,'scene search limit')
            self.cache[key]=_Shape18(self.s.model.by_guid(key))
        return self.cache[key]

    def _solve(self,ids):
        a=[];b=[]
        cols={key:slice(3*i,3*i+3) for i,key in enumerate(ids)}
        for key,axis,amount,kind,anchor in self.system:
            row=_n18.zeros(3*len(ids))
            row[cols[key]]=axis
            if anchor in cols:row[cols[anchor]]=-axis
            a.append(row)
            b.append(amount)
        _need18(a,'no constraints')
        a,b=_n18.array(a),_n18.array(b)
        x,_,rank,_=_n18.linalg.lstsq(a,b,rcond=1.e-9)
        _need18(rank==len(x),'insufficient constraints: specify every allowed axis or restrict axes')
        _need18(_n18.isfinite(x).all() and max(abs(a@x-b))<_E18,'conflicting constraints')
        self.residual=[(key,axis.copy(),float(requested),kind,other)
                       for key,axis,requested,kind,other in self.system]
        return {k:x[col].copy() for k,col in cols.items()}

    def _others(self):
        result=[x.GlobalId for x in self.s.model.by_type('IfcElement')
                if x.Representation and not x.is_a('IfcFeatureElement')]
        _need18(len(result)<=64 and len(set(result))==len(result),'unsupported scene inventory')
        return result

    def _clear(self,targets,report):
        inventory=self._others()
        for key in targets:
            body=self._shape(key)
            for ref in inventory:
                if key==ref:continue
                shape=self._shape(ref)
                if _n18.any(_n18.minimum(body.high,shape.high)-_n18.maximum(body.low,shape.low)<=_E18):
                    continue
                # Conservative obstruction test. Stronger than necessary for non-prismatic solids.
                area=float(body.silhouette().intersection(shape.silhouette()).area)
                _need18(area<=1.e-9,'possible interference with '+ref)
        for key,ref in self.bearing:
            upper=self._shape(key).plane(_AX18,2,-1)
            lower=self._shape(ref).plane(_AX18,2,1)
            area=upper[1].intersection(lower[1]).area
            _need18(abs(upper[0]-lower[0])<_E18 and area>1.e-10 and abs(upper[1].area-area)<1.e-8,
                    'insufficient planar support')
            report[key]['contact_m2']=area
        for key,ref,r,i,sign,amount in self.gaps:
            near,far=self._shape(key).plane(r,i,-sign)
            edge,face=self._shape(ref).plane(r,i,sign)
            common=face.intersection(far)
            _need18(abs((near-edge)*sign-amount)<_E18 and common.area>1.e-9,
                    'no shared clear facing area')
            # Obstruction is conservatively tested in the plane perpendicular to the gap.
            if amount>_E18:
                for blocker in inventory:
                    if blocker in (key,ref):continue
                    tris=self._shape(blocker).tris
                    co=tris@r[:,i]
                    if co.min()>=max(near,edge)-_E18 or co.max()<=min(near,edge)+_E18:continue
                    mask=((co.min(axis=1)<max(near,edge)-_E18)&(co.max(axis=1)>min(near,edge)+_E18))
                    # A product can span the whole gap. Project its envelope of triangles in
                    # this plane rather than claiming a clear line through an unmeasured interior.
                    if not mask.any():continue
                    shadow=_projection18(tris,r[:,[1-i,2]])
                    _need18(common.intersection(shadow).area<=1.e-9,'possible gap obstruction '+blocker)
            report[key]['facing_m2']=float(common.area)
            report[key]['measured_gap_m']=float(near-edge)

    def _snapshot(self,key):
        body=self._shape(key)
        return (self.s.world(self.s.model.by_guid(key)).copy(),body.bottom())

    def _preserved(self):
        self.cache={}
        for k,(pose,base) in self.solved.items():
            cur,b=self._snapshot(k)
            _need18(_n18.allclose(cur,pose,atol=_E18,rtol=0) and _n18.allclose(b,base,atol=_E18,rtol=0),
                    'earlier placement or reference changed; use one simultaneous solve')

    def _run(self,requests):
        _need18(isinstance(requests,(list,tuple)) and 0<len(requests)<=8,'expected 1..8 requests')
        self._preserved()
        self.current={}
        self.system=[]
        self.gaps=[]
        self.bearing=[]
        for req in requests:
            _need18(isinstance(req,dict),'expected list of dictionaries')
            key=self._id(req.get('obj'))
            _need18(key not in self.current and key not in self.solved,'duplicate target or moving an earlier reference')
            self._build(**req)
        ids=list(self.current)
        delta=self._solve(ids)
        touched=set(ids)|{x[-1] for x in self.system if x[-1]}
        _need18(len(touched|self.solved.keys())<=24,'too many constrained products')
        initial={k:self._snapshot(k) for k in sorted(touched)}
        for key,step in delta.items():
            if max(abs(step))>=1.e-9:
                self.s.place(self.s.model.by_guid(key),self.s.translated(initial[key][0],*step))
        self.cache={}
        moved={}
        for k,(pose,base) in initial.items():
            new=self._snapshot(k)
            moved[k]=new[1]-base
            expected=self.s.translated(pose,*delta.get(k,(0.,0.,0.)))
            _need18(_n18.allclose(new[0],expected,atol=_E18,rtol=0) and
                    _n18.allclose(moved[k],delta.get(k,0),atol=_E18,rtol=0),'unexpected transform or changed parent')
            if k in self.current:
                self.current[k].update(world_correction_m=_round18(moved[k]),after_bottom_m=_round18(new[1]),
                                       rotation_preserved=True)
        for key,axis,amount,kind,other in self.residual:
            step=moved[key]-moved[other] if other else moved[key]
            _need18(abs(step@axis-amount)<_E18,'unsatisfied '+kind)
        self._clear(ids,self.current)
        self.plans.append((ids,self.bearing,self.gaps))
        for k in initial:self.solved[k]=self._snapshot(k)
        return [self.s.model.by_guid(k) for k in ids]

    def place(self,obj,**kwargs):
        return self.solve([dict(obj=obj,**kwargs)])[0]

    def solve(self,requests):
        _need18(hasattr(self,'s') and not self.blocked,'submission already refused')
        if self.calls>=8:
            self.blocked=True
            self._event('invalidated',error='space: call limit')
            raise ValueError('space: call limit')
        self.calls+=1
        begin=_clock18.monotonic()
        self._event('invoked')
        try:
            if not hasattr(self,'plans'):self.plans=[]
            objects=self._run(requests)
            self._event('accepted',results=list(self.current.values()),ms=round((_clock18.monotonic()-begin)*1000))
            return objects
        except Exception as exc:
            self.blocked=True
            self._event('refused',error=str(exc)[:320],ms=round((_clock18.monotonic()-begin)*1000))
            raise

    def finalize(self):
        if not self.calls:return
        _need18(not self.blocked,'submission contains a refused placement')
        try:
            self._preserved()
            for ids,bearing,gaps in self.plans:
                self.bearing,self.gaps=bearing,gaps
                self._clear(ids,{x:{} for x in ids})
        except Exception as exc:
            self._event('invalidated',error=str(exc)[:320])
            raise
        self._event('closed')
