# Offline evidence only, runs as a new job on each IFC copy. No results go to A/B/C.
# Prefix = Mesh, protected_graph and imports from the frozen paired checker.
from shapely.geometry import Point, box, LineString
from shapely.ops import polygonize
import ifcopenshell.util.element as element

raw = Path("/job/input.ifc").read_bytes()
m = ifcopenshell.open("/job/input.ifc", readonly=True)
roots={e.GlobalId: e.is_a() for e in m.by_type("IfcRoot")}
initial=set(original or roots)
keys=set(roots)-initial
graph=protected_graph(m,keys,{})
elements={e.GlobalId:e for e in m.by_type("IfcElement")}
meshes={k:Mesh(v) for k,v in elements.items() if v.Representation}
features={k for k,v in elements.items() if v.is_a("IfcFeatureElement")}
solids={k:g for k,g in meshes.items() if k not in features}
added=set(solids)&keys
old=set(solids)&initial

def area(polys):
    return unary_union([p for p in polys if p.area>1e-10])

def project(tris,axes):
    return area(Polygon(np.round(t[:,axes],7)) for t in tris)

def coords(p):
    if p.is_empty:return []
    if p.geom_type=="Polygon":
        return [np.round(np.asarray(p.simplify(0.00001).exterior.coords),6).tolist()]
    return [part for pp in getattr(p,"geoms",()) for part in coords(pp)]

def section(g,z):
    lines=[]
    for tri in g.triangles:
        pts=[]
        for a,b in zip(tri,np.roll(tri,1,axis=0)):
            if (a[2]<z)!=(b[2]<z):
                pts.append(a[:2]+((z-a[2])/(b[2]-a[2]))*(b[:2]-a[:2]))
        if len(pts)==2 and np.linalg.norm(pts[0]-pts[1])>1e-7:
            lines.append(LineString(np.round(pts,7)))
    return area(polygonize(lines))

def compact_mesh(g):
    tri=sorted(sorted(np.round(t,6).tolist()) for t in g.triangles)
    return dict(min=rounded(g.low),max=rounded(g.high),volume=g.volume,closed=closed_mesh(g),
                triangle_hash=fingerprint(tri))

items={}
for k,e in elements.items():
    level=element.get_container(e)
    items[k]=dict(name=e.Name,kind=e.is_a(),storey=level.GlobalId if level else None,
                  **(compact_mesh(meshes[k]) if k in meshes else {}))

relations=[(r.GlobalId,r.RelatingBuildingElement.GlobalId,r.RelatedOpeningElement.GlobalId)
           for r in m.by_type("IfcRelVoidsElement")]
floor_ids=[k for k in old if elements[k].is_a("IfcSlab")]
floor,=floor_ids
plan={k:project(g.triangles,[0,1]) for k,g in solids.items()}
base_obs=area(plan[k] for k in old if k!=floor)
new=area(plan[k] for k in added)
summary={"roots":roots,"original_graph":graph,"missing":sorted(initial-set(roots)),
         "new_roots":{k:roots[k] for k in sorted(keys)},"new_solids":sorted(added),
         "items":items,"voids":relations,"schema":m.schema,"unit_scale":unit.calculate_unit_scale(m),
         "sha256":sha256(raw).hexdigest()}
if added:
    horizontal={}
    for k in added:
        for t in solids[k].triangles:
            if np.ptp(t[:,2])<1e-6 and np.cross(t[1]-t[0],t[2]-t[0])[2]>1e-9:
                horizontal.setdefault(round(float(t[0,2]),6),[]).append(Polygon(t[:,:2]))
    slabs={z:area(p) for z,p in horizontal.items()}
    summary.update(plan=coords(new),new_area=new.area,overlap_old=base_obs.intersection(new).area,
                   outside=new.difference(plan[floor]).area,
                   overlap_new=sum(plan[k].area for k in added)-new.area,
                   slices={str(z):coords(area(section(solids[k],z) for k in added)) for z in (0.1,1.)},
                   upward={str(z):dict(area=poly.area,outline=coords(poly)) for z,poly in slabs.items()})
    # Measure circulation on this particular study floor. Coordinates are in world metres.
    free=plan[floor].difference(base_obs.union(new)).buffer(-0.40)
    region=next((p for p in getattr(free,"geoms",[free]) if p.covers(Point(0,-3.55))),None)
    sizes=[]
    for z,surface in slabs.items():
        a,b,c,d=surface.bounds
        u,v=(a+c)/2,(b+d)/2
        goals=([(u,b-t) for t in (.41,.6,.8)]+[(u,d+t) for t in (.41,.6,.8)] if c-a>=d-b else
               [(a-t,v) for t in (.41,.6,.8)]+[(c+t,v) for t in (.41,.6,.8)])
        sizes.append(dict(z=z,reachable=[xy for xy in goals if region and region.covers(Point(xy))]))
    summary.update(access=sizes,distances={k:plan[k].distance(new) for k in old if k!=floor})
# Cross-wall clearance is the complement of the projection of all actual wall triangles.
# This removes blind recesses from the apparent hole; independently check the removed volume.
cross={}
for k in sorted(old):
    if not elements[k].is_a("IfcWall"):continue
    g=solids[k]
    axes=[int(g.size[1]>g.size[0]),2]
    face=project(g.triangles,axes)
    full=box(*g.low[axes],*g.high[axes])
    clear=full.difference(face)
    cross[k]=dict(face_area=face.area,through_area=clear.area,
                  clearance_y_or_x_z=coords(clear),removed_by_projection=clear.area*min(g.size[:2]),
                  removed_volume=float(np.prod(g.size)-g.volume))
summary.update(elevations=cross)
print(json.dumps(summary,ensure_ascii=True,separators=(",",":"),allow_nan=False))
Path("/work/candidate.ifc").write_bytes(raw)
