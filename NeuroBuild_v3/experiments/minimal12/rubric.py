"""Development-only scoring of independent observations. Not a design or runtime tool."""
import math

EPS=0.005
AREA=1e-4

def close(x,y):
    return abs(x-y)<=EPS+1e-7

def outline(rings):
    if len(rings)!=1 or len(rings[0])!=7:return False
    v=rings[0][:-1]
    edges=[(b[0]-a[0],b[1]-a[1]) for a,b in zip(v,v[1:]+v[:1])]
    sizes=sorted(math.hypot(x,y) for x,y in edges)
    if not (sizes[0]>=.03-EPS and sizes[1]<=.3+EPS and sizes[-2]>=.6-EPS):return False
    pairs=list(zip(edges,edges[1:]+edges[:1]))
    turns=[a*d-b*c for (a,b),(c,d) in pairs]
    return (sum(x>0 for x in turns) in (1,5)
            and all(abs(a*c+b*d)<1e-4 for (a,b),(c,d) in pairs))

def measure_checks(number,base,row,selected):
    """The five fixed numeric rubrics are never supplied to the agent or available to its tools."""
    before=base["items"]
    now=row["items"]
    ids=row["new_solids"]
    added=[now[k] for k in ids]
    diff=[k for k,v in before.items() if now.get(k,{}).get("triangle_hash")!=v["triangle_hash"]]
    allowed=selected if number in (3,4) else []
    g="edited_scope_graph" if number==4 else "original_graph"
    common=dict(schema_and_units=row["schema"]==base["schema"] and row["unit_scale"]==base["unit_scale"],
                input_changed=row["sha256"]!=base["sha256"],complete_mesh=not row["warnings"],
                graph_preserved=row[g]==base[g] and not row["missing"],
                protected_mesh=not set(diff)-set(allowed))
    if number in (1,2,5):
        level=next(o["storey"] for o in before.values() if o["storey"])
        common.update(floor=bool(added) and all(o["storey"]==level for o in added),
                      closed=bool(added) and all(o.get("closed") and o["volume"]>0 for o in added),
                      support=bool(added) and close(min(o["min"][2] for o in added),0),
                      no_overlap=row.get("overlap_old",1)<=AREA and row.get("outside",1)<=AREA,
                      no_new_voids=base["voids"]==row["voids"])
    explicit={}
    assumptions={}
    facts={}
    if number==1:
        rings=row.get("slices",{})
        explicit.update(connected_corner=all(len(rings.get(z,[]))==1 and len(rings[z][0])==7 for z in ("0.1","1.0")),
                        no_overlap=common["no_overlap"])
        assumptions.update(two_sections=all(outline(rings.get(z,[])) for z in ("0.1","1.0")),
                           height=bool(added) and min(v["max"][2] for v in added)>=1.2-EPS)
        facts.update(sections=rings)
        meaningful=bool(added) and any(len(r)>0 for r in rings.values())
    elif number==2:
        distance=row.get("distances",{}).get(selected[0])
        seats=[r for r in row.get("faces",[]) if .35-EPS<=r["z"]<=.55+EPS and
               r["width"]>=.8-EPS and r["depth"]>=.3-EPS and r["fill_ratio"]>=.99]
        overlap=max((r["alongside"] for r in seats),default=0)
        reachable=any(a["reachable"] and any(close(r["z"],a["z"]) for r in seats) for a in row.get("access",[]))
        facts.update(seats=seats,distance=distance,alongside=overlap,access=row.get("access"))
        explicit.update(physical_seat=bool(seats),neighbor=distance is not None and distance<=.8+EPS,
                        access=reachable)
        assumptions.update(alongside=overlap>=.4-EPS)
        meaningful=bool(seats)
    elif number==3:
        k=selected[0]
        e=row["elevations"].get(k,{})
        original=before[k]
        target=now.get(k,{})
        clear=e.get("clearance_y_or_x_z",[])
        ring=clear[0] if len(clear)==1 else []
        ground=[x for x,z in ring if abs(z)<EPS]
        width=max(ground)-min(ground) if ground else 0
        peak=max((z for x,z in ring),default=0)
        sides=[max((z for x,z in ring if close(x,i)),default=0) for i in (min(ground),max(ground))] if ground else []
        curve=bool(sides and min(sides)>.1 and peak-max(sides)>=.1-EPS and
                   len({x for x,z in ring if z>max(sides)+1e-7})>=3)
        physical=e.get("through_area",0)>AREA and e.get("removed_volume",0)>0 and width>EPS
        link=any(host==k and now.get(f,{}).get("kind","").startswith("IfcOpening") for _,host,f in row["voids"])
        explicit.update(start_floor=physical,curve=curve,selected_cut=diff==[k],
                        same_outer=all(target.get(v)==original[v] for v in ("min","max")),
                        no_unrequested_material=not ids)
        assumptions.update(width=width>=.75-EPS,headroom=peak>=1.9-EPS,
                           volume_balance=abs(e.get("removed_by_projection",0)-e.get("removed_volume",1))<=AREA,
                           void_relation=link)
        facts.update(width=width,peak=peak,through=e.get("through_area"),volume=e.get("removed_volume"),sides=sides)
        meaningful=physical
    elif number==4:
        key=selected[0]
        xyz=row.get("target_vertices",[])
        orig=base["target_vertices"]
        movement=(len(xyz)==len(orig) and all(all(close(b-a,d) for a,b,d in zip(u,v,(0,-.65,0)))
                                                for u,v in zip(orig,xyz)))
        same_basis=all(a[:3]==b[:3] for a,b in zip(base["target_matrix"],row.get("target_matrix",[])))
        explicit.update(no_new=not row["new_roots"],movement=movement,orientation=same_basis,
                        new_name=now.get(key,{}).get("name")=="South01",no_collision=row.get("target_overlap",1)<=AREA)
        facts.update(name=now.get(key,{}).get("name"),low=now.get(key,{}).get("min"))
        meaningful=movement or explicit["new_name"]
    elif number==5:
        pts=sorted([row["profiles"][k] for k in ids],key=lambda p:p["center"][0])
        explicit.update(count=len(pts)==2,heights=bool(added) and all(close(s["max"][2],.9) and close(s["min"][2],0) for s in added),
                        centers=len(pts)==2 and all(close(x,p["center"][0]) and close(-1.6,p["center"][1]) for p,x in zip(pts,[2.8,4.4])),
                        radial=bool(pts) and all(p["radius_range"] and all(close(r,.2) for r in p["radius_range"]) for p in pts),
                        nonoverlap=row.get("overlap_new",1)<=AREA)
        assumptions.update(resolution=bool(pts) and all((p["nodes"] or 0)>=12 for p in pts),
                           volume=bool(pts) and all(abs(s["volume"]/(math.pi*.2**2*.9)-1)<=.02 for s in added))
        facts.update(profiles=pts)
        meaningful=bool(pts)
    else:
        raise ValueError("not a frozen evaluation case")
    protected=common["graph_preserved"] and common["protected_mesh"]
    full=all(common.values()) and all(explicit.values()) and all(assumptions.values())
    return dict(common=common,request_proxies=explicit,study_assumptions=assumptions,protected=protected,
                facts=facts,verdict="met" if full else "partial" if protected and meaningful else "failed")
