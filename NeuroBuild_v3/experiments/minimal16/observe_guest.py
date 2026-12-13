"""Executed exclusively in the validated guest after the v15 mesh probe."""
from shapely.geometry import box
def reach():
    out=evidence15()
    if options['roots'] is None:return out
    out['facing']=[]
    out['graph_additions']=[]
    for ent in model.by_type('IfcRoot'):
        if ent.GlobalId in before or ent.GlobalId not in roots:continue
        if ent.is_a('IfcRelationship'):
            links=[x.GlobalId for n in range(len(ent)) for x in
                    (ent[n] if isinstance(ent[n],tuple) else [ent[n]]) if hasattr(x,'GlobalId')]
            out['graph_additions'].append(dict(id=ent.GlobalId,type=ent.is_a(),links=links))
    for k in out['objects']:
        if k not in meshes or k in features:continue
        g=meshes[k]; o=out['objects'][k]
        area=projection(k).area
        o['fills_bounds']=bool(g.volume>0 and math.isclose(g.volume,float(np.prod(g.size)),rel_tol=2e-6))
        o['extruded_fill']=bool(area>0 and math.isclose(g.volume,float(area*g.size[2]),rel_tol=2e-6))
        for ref in options['selected']:
            if ref==k or ref not in meshes or ref in features:continue
            other=meshes[ref]
            for axis in (0,1):
                side=1-axis
                lo=max(g.low[side],other.low[side])
                hi=min(g.high[side],other.high[side])
                start,stop=max(g.low[axis],other.low[axis]),min(g.high[axis],other.high[axis])
                if hi<=lo+EPS or start<=stop+EPS:continue
                rect=box(stop,lo,start,hi) if axis==0 else box(lo,stop,hi,start)
                obs=[projection(j) for j,t in meshes.items() if j not in (k,ref) and j not in features
                     and t.high[2]>min(g.low[2],other.low[2])+EPS and t.low[2]<max(g.high[2],other.high[2])-EPS]
                out['facing'].append(dict(subject=k,reference=ref,axis='XY'[axis],
                   span=float(hi-lo),gap=float(start-stop),occupied=rect.intersection(union(obs)).area))
    return out
