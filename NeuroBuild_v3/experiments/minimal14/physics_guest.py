"""VM-only extension to the unchanged experiment 12 paired geometry probe.

Injected *before* opening a single read-only input. Never import on the host.
"""
from shapely.geometry.polygon import orient
from shapely.errors import GEOSException
import math

# Mesh XY polygons have already been rounded to 1e-7 m in the inherited probe.
EPS = 1e-7
_LIMIT = 8
_GEOM = (ValueError, GEOSException, ArithmeticError)
_pair12, _query12 = pair, query


def pair(a,b):
    # Distance to an empty projection is undefined, not contact.
    if projection(a).is_empty or projection(b).is_empty:
        return dict(a=a,b=b,method="empty projection",distance_xy=None,intersection_m3=None)
    return _pair12(a,b)


def query(q):
    r = _query12(q)
    if q["op"]=="pair" and r.get("distance_xy") is None:
        raise ValueError("undefined distance to an empty projection")
    if q["op"]=="projection" and not r["regions"]:
        raise ValueError("no measurable projected region")
    if q["op"]=="path":
        if not all(r["endpoint_access"]):
            r.update(connected=None, limitation="invalid endpoints")
        elif q["start"]==q["end"]:
            r.update(connected=None, limitation="identical endpoints")
    return r


def parts(g):
    if g.is_empty:
        return []
    if g.geom_type=="Polygon":
        return [g]
    return [p for p in getattr(g,"geoms",[]) if p.geom_type=="Polygon" and not p.is_empty]


def xy_summary(plane):
    pieces=parts(plane.simplify(2*EPS))
    if not pieces:
        raise ValueError("empty XY projection")
    corners=reflex=holes=0
    radial=[]
    centroid=plane.centroid
    for p in pieces:
        pts=np.asarray(orient(p,sign=1.).exterior.coords)[:-1]
        v=pts-np.roll(pts,1,axis=0)
        w=np.roll(v,-1,axis=0)
        turn=v[:,0]*w[:,1]-v[:,1]*w[:,0]
        tol=EPS*(np.linalg.norm(v,axis=1)+np.linalg.norm(w,axis=1))
        useful=np.abs(turn)>tol
        corners+=int(useful.sum())
        reflex+=int((turn < -tol).sum())
        holes+=len(p.interiors)
        radial.extend(np.linalg.norm(pts[useful]-[centroid.x,centroid.y],axis=1))
    return dict(xy_regions=len(pieces),xy_corners=corners,xy_reflex=reflex,
                xy_area_m2=plane.area,xy_holes=holes,
                xy_center_m=[centroid.x,centroid.y],
                radial_range_m=[float(min(radial)),float(max(radial))] if radial else None,
                compactness=4*math.pi*plane.area/plane.length**2)


def no_motion_hash(k):
    g=meshes[k]
    return fingerprint(sorted(sorted(np.round(t-g.center,6).tolist()) for t in g.triangles))


def prior_frame(k):
    """Choose a horizontal orthonormal frame from the *original* footprint."""
    g=meshes[k]
    rec=projection(k).minimum_rotated_rectangle
    if rec.geom_type!="Polygon" or rec.is_empty or not items[k].get("closed"):
        return None
    points=np.array(rec.exterior.coords)
    edges=np.diff(points,axis=0)
    lengths=np.linalg.norm(edges,axis=1)
    u=edges[int(lengths.argmax())]/max(lengths)
    if u[int(np.abs(u).argmax())]<0:
        u=-u
    n=np.array([u[1],-u[0]])
    depth=g.points[:,:2]@n
    bounds=rounded([min(depth),max(depth)])
    p=(g.triangles[:,:,:2]@u)
    uv=np.stack([p,g.triangles[:,:,2]],axis=2)
    shape=union(Polygon(ring) for ring in np.round(uv,7))
    # Only make a depth assertion for a closed solid demonstrably filling its prism.
    box_volume=(bounds[1]-bounds[0])*shape.area
    if box_volume<=0 or not math.isclose(g.volume,box_volume,rel_tol=1e-6):
        return None
    rings=[[rounded(p.exterior.coords)]+[rounded(x.coords) for x in p.interiors]
           for p in parts(shape)]
    if len(json.dumps(rings))>2000:
        return None
    return dict(span=u.tolist(),normal=n.tolist(),bounds=bounds,rings=rings,
                bottom=float(g.low[2]),volume=g.volume)


def opening_section(k,old):
    """Difference of all projected triangles of a stable closed prism.

    Each missing ray along the original depth was formerly filled and now
    intersects no host triangles. Other products intersecting this depth
    are conservatively projected in full before reporting a free area.
    """
    if old is None or not items[k].get("closed"):
        raise ValueError("requires a closed prismatic baseline and closed candidate")
    n=np.array(old["normal"])
    u=np.array(old["span"])
    low,high=old["bounds"]
    before=union(Polygon(r[0],r[1:]) for r in old["rings"])

    def plane(key):
        tri=meshes[key].triangles
        coords=np.stack([tri[:,:,:2]@u,tri[:,:,2]],axis=2)
        return union(Polygon(ring) for ring in np.round(coords,7))

    depths=meshes[k].points[:,:2]@n
    new=plane(k)
    if new.is_empty or new.difference(before).area>EPS or not near([min(depths),max(depths)],[low,high],EPS):
        raise ValueError("prism extent changed or projection missing")
    rays=before.difference(new)
    loss=old["volume"]-meshes[k].volume
    depth=high-low
    # Volume balance detects additional recesses without a full penetration.
    balance=math.isclose(loss,rays.area*depth,rel_tol=1e-5,abs_tol=1e-8)
    row=dict(host=k,normal=[*old["normal"],0.],through_m2=rays.area,
             depth_m=depth,volume_delta_m3=loss,unobstructed_m2=None,
             full_depth=bool(balance and rays.area>EPS**2),regions=len(parts(rays)),
             bottom_gap_m=None,width_m=None,height_m=None,profile_vertices=None,
             profile_tops_m=None,volume_balanced=balance)
    if not parts(rays):
        row["unobstructed_m2"]=0.
        return row
    pieces=parts(rays)
    profile=max(pieces,key=lambda p:p.area).simplify(2*EPS)
    x0,z0,x1,z1=profile.bounds
    heights=[]
    for x in np.linspace(x0,x1,9):
        crossing=LineString([(x,z0-1),(x,z1+1)]).intersection(profile)
        heights.append(None if crossing.is_empty else crossing.bounds[3]-z0)
    row.update(bottom_gap_m=z0-old["bottom"],width_m=x1-x0,height_m=z1-z0,
               profile_vertices=len(profile.exterior.coords)-1,profile_tops_m=heights)
    other=[]
    for a in meshes:
        if a==k or a in features:
            continue
        d=meshes[a].points[:,:2]@n
        if max(d)<=low+EPS or min(d)>=high-EPS:
            continue
        other.append(plane(a))
    row["unobstructed_m2"]=rays.difference(union(other)).area
    return row


def object_metrics(k):
    g=meshes[k]
    p=projection(k)
    old=options["prior"].get(k,{})
    row=dict(level=items[k]["storey"],axis_extent_m=rounded(g.size),
             closed=items[k]["closed"],vertical_prism=items[k]["vertical_prism"],
             rigid_translation=(no_motion_hash(k)==old["centered"]) if "centered" in old else None,
             floor=None,base_gap_m=None,support_m2=None,outside_m2=None,
             near_selected_m=None,selected_overlap_axes_m=None,free_regions=None,free_boundary_m=None)
    row.update(xy_summary(p))
    sel=[x for x in options["selected"] if x!=k and x in meshes and not projection(x).is_empty]
    if sel:
        ref=min(sel,key=lambda other:p.distance(projection(other)))
        h=meshes[ref]
        row.update(reference=ref,near_selected_m=p.distance(projection(ref)),
                   selected_overlap_axes_m=rounded((np.minimum(g.high,h.high)-np.maximum(g.low,h.low))[:2]))
    floor=observations.get(k,{}).get("slab_projection")
    if floor:
        a=floor["base"]
        row.update(floor=a,base_gap_m=floor["z_above_top"],outside_m2=floor["outside_m2"])
        b=projection(a)
        if items[a]["vertical_prism"] and items[k]["vertical_prism"]:
            row["support_m2"]=p.intersection(b).area if abs(row["base_gap_m"])<=EPS else 0.
        if not b.is_empty:
            obstacles=[projection(key) for key,v in meshes.items()
                       if key!=a and key not in features and v.high[2]>meshes[a].high[2]+EPS]
            space=b.difference(union(obstacles))
            rooms=parts(space)
            row["free_regions"]=len(rooms)
            row["free_boundary_m"]=p.boundary.intersection(space.boundary).length
    return row


def summarize_assembly(ids):
    if not ids:
        return dict(ids=[])
    if len(ids)>_LIMIT or any(projection(k).is_empty for k in ids):
        raise ValueError("too many objects or no projection")
    polygons=[projection(a) for a in ids]
    merged=union(polygons)
    joins=sum(p.boundary.intersection(q.boundary).length for i,p in enumerate(polygons) for q in polygons[:i])
    row=dict(ids=ids,joined_m=joins,
             overlap_m2=max(0.,sum(p.area for p in polygons)-merged.area),
             all_vertical_prisms=all(items[k]["vertical_prism"] for k in ids),
             slices=[],**xy_summary(merged))
    bottom=max(meshes[k].low[2] for k in ids)
    top=min(meshes[k].high[2] for k in ids)
    if top>bottom+EPS and sum(len(meshes[k].triangles) for k in ids)<=4096:
        for fraction in (1/3,2/3):
            z=float(bottom+fraction*(top-bottom))
            try:
                section=union(slice_at(k,2,z) for k in ids)
                row["slices"].append(dict(z_m=z,**xy_summary(section)))
            except _GEOM as e:
                row["slices"].append(dict(z_m=z,unknown=str(e)[:80]))
    return row


def augment():
    edits={k:dict(delta=[True],rotation_deg=0,name=True) for k in options["selected"]}
    scope=protected_graph(model,set(roots)-before,edits)
    if options["roots"] is None:
        prior={}
        for k in options["selected"][:_LIMIT]:
            if k not in meshes:
                continue
            try:
                prior[k]=dict(centered=no_motion_hash(k),frame=prior_frame(k))
            except _GEOM:
                prior[k]=dict(centered=no_motion_hash(k),frame=None)
        return dict(prior=prior,scope=scope)
    changed={k for k in meshes if options["old_mesh"].get(k)!=items[k]["mesh"]}
    hosts={link["host"] for link in voids if link["feature"] in changed}
    result=dict(objects={},assembly={},cuts=[],unknown=[],scope=scope)
    for k in sorted((changed|set(options["selected"]))&set(meshes))[:_LIMIT]:
        try:
            result["objects"][k]=object_metrics(k)
        except _GEOM as e:
            result["unknown"].append(k+" "+str(e)[:100])
    if len(changed | set(options["selected"]))>_LIMIT:
        result["unknown"].append("object metrics truncated")
    try:
        result["assembly"]=summarize_assembly(sorted((added-features)&set(meshes)))
    except _GEOM as e:
        result["unknown"].append("assembly "+str(e)[:100])
    for k in sorted((changed|hosts)&before&set(meshes))[:_LIMIT]:
        old=options["prior"].get(k,{})
        if k not in hosts and (not old or no_motion_hash(k)==old["centered"]):
            continue
        try:
            result["cuts"].append(opening_section(k,old.get("frame")))
        except _GEOM as e:
            result["unknown"].append("through "+k+" "+str(e)[:100])
    return result
