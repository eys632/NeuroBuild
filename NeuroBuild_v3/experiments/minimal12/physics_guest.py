"""Guest-only geometry facts. The host binds a JSON request and frozen mesh helpers."""
import ifcopenshell.util.element as util
from functools import lru_cache
from shapely.geometry import Point, LineString
from shapely.ops import polygonize_full


def union(polygons):
    return unary_union([p for p in polygons if p.area > 1e-12])


def describe(poly):
    # Keep ring counts and all areas even when a detailed outline will not fit.
    shape = poly.simplify(1e-6)
    polygons = [shape] if shape.geom_type == "Polygon" else list(getattr(shape, "geoms", []))
    parts = [p for p in polygons if p.geom_type == "Polygon" and not p.is_empty]
    return dict(area=poly.area, holes=sum(len(p.interiors) for p in parts), regions=len(parts),
                corners=[len(p.exterior.coords)-1 for p in parts[:8]],
                outline=[rounded(list(p.exterior.coords)) if len(p.exterior.coords) <= 13 else []
                         for p in parts[:3]])


@lru_cache(maxsize=128)
def projection(key, axis=2):
    axes = [n for n in range(3) if n != axis]
    return union(Polygon(ring) for ring in np.round(meshes[key].triangles[:, :, axes], 7))


def slice_at(key, axis, at):
    g = meshes[key]
    if not items[key]["closed"]:
        raise ValueError("open surface")
    if np.any(np.abs(g.points[:, axis]-at) < 1e-8):
        raise ValueError("section at a vertex; query an offset plane")
    lines = []
    for tri in g.triangles:
        points = []
        for a, b in zip(tri, np.roll(tri, 1, axis=0)):
            if (a[axis] < at) != (b[axis] < at):
                pts = a + (b-a)*((at-a[axis])/(b[axis]-a[axis]))
                points.append(np.round(np.delete(pts, axis), 8))
        if len(points) == 2 and np.linalg.norm(points[0]-points[1]) > 1e-8:
            lines.append(LineString(points))
    rings, cuts, dangling, invalid = polygonize_full(lines)
    if not all(p.is_empty for p in [cuts, dangling, invalid]):
        raise ValueError("ambiguous contour")
    # Polygonization returns nested interior polygons as well. Even-odd shells
    # preserve holes and nested islands, unlike simple union of filled rings.
    shape = Polygon()
    for polygon in rings.geoms:
        shape = shape.symmetric_difference(Polygon(polygon.exterior))
    return shape


def object_record(key, product):
    level = util.get_container(product)
    attrs = dict(kind=product.is_a(), storey=level.GlobalId if level else None,
                 name=str(product.Name or "")[:72], feature=product.is_a("IfcFeatureElement"))
    # Restrict header-level comparisons to stable primitive attributes. Full
    # rooted attribute and relationship fingerprints are kept separately.
    attrs["attributes"]=fingerprint({product.attribute_name(i):v for i,v in enumerate(product)
                                    if type(v) in (str,int,float,bool) or v is None})
    attrs["property_links"]=sorted(r.RelatingPropertyDefinition.GlobalId
             for r in getattr(product,"IsDefinedBy",()) if r.is_a("IfcRelDefinesByProperties")
             and getattr(r.RelatingPropertyDefinition,"GlobalId",None))
    if key not in meshes:
        return attrs
    mesh = meshes[key]
    tri = mesh.triangles
    polys = [projection(key, i) for i in range(3)]
    area = np.linalg.norm(np.cross(tri[:, 1]-tri[:, 0], tri[:, 2]-tri[:, 0]), axis=1).sum()/2
    closed = closed_mesh(mesh)
    attrs.update(min=rounded(mesh.low), max=rounded(mesh.high), closed=closed,
                 surface_m2=area, volume_m3=mesh.volume if closed else None,
                 projection_m2=rounded([p.area for p in polys]),
                 projected_gaps_m2=rounded([p.envelope.area-p.area for p in polys]),
                 mesh=fingerprint(sorted(sorted(np.round(t, 6).tolist()) for t in tri)))
    # A closed vertical prism fills its entire plan on every height interval.
    full = polys[2].area*float(mesh.size[2])
    attrs["vertical_prism"] = bool(closed and full > 1e-10 and abs(full-mesh.volume) < 1e-7*full)
    return attrs


def pair(a, b):
    if a == b:
        raise ValueError("need distinct objects")
    x, y = meshes[a], meshes[b]
    p, q = projection(a), projection(b)
    gap = p.distance(q)
    vertical = float(min(x.high[2], y.high[2])-max(x.low[2], y.low[2]))
    overlap = p.intersection(q).area
    prisms = items[a]["vertical_prism"] and items[b]["vertical_prism"]
    out = dict(a=a, b=b, delta_centers_a_to_b=rounded(y.center-x.center),
               overlap_xyz_intervals=rounded(np.minimum(x.high, y.high)-np.maximum(x.low, y.low)),
               distance_xy=gap, z_gap=max(0., -vertical), overlap_xy_m2=overlap,
               distance_3d_lower_bound=float(np.hypot(gap, min(vertical, 0))),
               exact_distance_for_prisms=prisms, a_in_b_xy=q.buffer(1e-7).covers(p))
    if overlap < 1e-12 or vertical <= 0:
        out.update(intersection_m3=0., method="nonoverlap")
    elif prisms:
        out.update(intersection_m3=overlap*vertical, method="vertical_prisms")
    else:
        out.update(intersection_m3=None, method="unknown")
        if len(x.triangles)+len(y.triangles) <= 2048:
            low = max(x.low[2], y.low[2])
            try:
                at = low + (np.arange(9)+.5)*vertical/9
                areas = [slice_at(a, 2, z).intersection(slice_at(b, 2, z)).area for z in at]
                out.update(estimated_m3=float(np.mean(areas)*vertical), method="approx_9_sections")
            except ValueError:
                pass
    return out


def path(q, floor):
    # One-level clearance envelope. Corridor continuity is inside the inset
    # walkable polygon. Overhangs count conservatively as projected obstacles.
    if floor not in meshes or floor in features or not items[floor]["vertical_prism"]:
        raise ValueError("need a horizontal prismatic walking surface")
    z = meshes[floor].high[2]
    top = z+q["headroom"] if "headroom" in q else np.inf
    obstacles = [projection(k) for k,g in meshes.items()
                 if k != floor and k not in features and g.high[2] > z + 1e-6 and g.low[2] < top]
    free = projection(floor).difference(union(obstacles)).buffer(-q["width"]/2, quad_segs=32)
    spaces = [free] if free.geom_type=="Polygon" else list(free.geoms)
    points = [Point(q[k]) for k in ("start","end")]
    return dict(floor=floor, width=q["width"], method="plan_inset_approx",
                endpoint_access=[free.covers(p) for p in points], area_m2=free.area,
                connected=any(all(s.covers(p) for p in points) for s in spaces))


def resolve(k):
    if k == "selected":
        k, = options["selected"]
    elif k == "new":
        k, = sorted(added-features)
    elif k == "floor":
        k, = [i for i in meshes if elements[i].is_a("IfcSlab")]
    if k not in meshes:
        raise ValueError("absent or unrepresented ID")
    return k


def query(q):
    op = q["op"]
    if op=="path":
        return path(q, resolve(q["floor"]))
    a=resolve(q["a"])
    if op=="pair":
        return pair(a, resolve(q["b"]))
    axis = "xyz".index(q["axis"])
    plane = projection(a, axis) if op=="projection" else slice_at(a, axis, q["at"])
    return dict(a=a, normal=q["axis"], **describe(plane))


def inspect():
    requests=[]
    for q in options["queries"]:
        try:
            requests.append(dict(query=q, result=query(q)))
        except (KeyError,ValueError) as exc:
            requests.append(dict(query=q, unknown=str(exc)[:80]))
    touched={k for k in meshes if options["old_mesh"].get(k)!=items[k]["mesh"]}
    observations={k:dict(xy=describe(projection(k))) for k in sorted(touched)}
    near=[]
    # Measure the closest and selected references, without promoting them to
    # supports or imposing a mandatory distance, axis, floor or classification.
    for a in sorted(touched-features)[:8]:
        targets=[b for b in meshes if b not in features and b!=a]
        def solid_overlap(b):
            low=np.maximum(meshes[a].low,meshes[b].low)
            high=np.minimum(meshes[a].high,meshes[b].high)
            return bool(np.min(high-low)>1e-7 and
                        projection(a).intersection(projection(b)).area>1e-10)
        targets.sort(key=lambda b:(b not in options["selected"],
                        not solid_overlap(b),
                        projection(a).distance(projection(b)), b))
        for b in targets[:3]:
            near.append(pair(a,b))
        slabs=[b for b in targets if elements[b].is_a("IfcSlab") and b not in added]
        level=[b for b in slabs if abs(meshes[b].high[2]-meshes[a].low[2])<1e-5]
        if len(slabs)==1 or len(level)==1:
            b=(level or slabs)[0]
            observations[a]["slab_projection"]=dict(base=b, outside_m2=projection(a).difference(
                projection(b)).area, z_above_top=float(meshes[a].low[2]-meshes[b].high[2]))
    return requests,near,observations


raw=Path("/job/input.ifc").read_bytes()
model=ifcopenshell.open("/job/input.ifc", readonly=True)
roots={r.GlobalId:r.is_a() for r in model.by_type("IfcRoot")}
before=set(options["roots"]) if options["roots"] is not None else set(roots)
elements={e.GlobalId:e for e in model.by_type("IfcElement")}
if len(elements)>32 or len(roots)>180:
    raise ValueError("measurement scope exceeds bounded scene")
features={k for k,e in elements.items() if e.is_a("IfcFeatureElement")}
added=set(elements)-before
meshes={k:Mesh(e) for k,e in elements.items() if e.Representation}
if sum(len(g.triangles) for g in meshes.values())>30000:
    raise ValueError("triangle budget")
items={k:object_record(k,e) for k,e in elements.items()}
voids=[]
for r in model.by_type("IfcRelVoidsElement"):
    h=r.RelatingBuildingElement.GlobalId
    k=r.RelatedOpeningElement.GlobalId
    record=dict(relation=r.GlobalId,host=h,feature=k)
    if h in meshes and k in meshes:
        record["aabb_overlap"]=rounded(np.minimum(meshes[h].high,meshes[k].high)-
                                       np.maximum(meshes[h].low,meshes[k].low))
    voids.append(record)
questions,pairs,observations=inspect() if options["roots"] is not None else ([],[],{})
output=dict(sha256=sha256(raw).hexdigest(),schema=model.schema,scale=unit.calculate_unit_scale(model),
            roots=roots,graph=protected_graph(model,set(roots)-before,{}),
            items=items,voids=voids,queries=questions,pairs=pairs,observations=observations)
print(json.dumps(output,separators=(",",":"),ensure_ascii=True,allow_nan=False))
Path("/work/candidate.ifc").write_bytes(raw)
