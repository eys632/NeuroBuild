# Appended inside the guest's measured IFC job. Full-height extrusions in these
# scenes have parallel caps. Prove them before using overlap of projected solids.
footprints={}
for uid,obj in products.items():
    g=Mesh(obj)
    footprints[uid]=unary_union([Polygon(t[:,:2]) for t in g.triangles if Polygon(t[:,:2]).area>1e-12])
    if uid in extra:
        base_cap=cap(g,g.low[2])
        top_cap=cap(g,g.high[2])
        if base_cap.geom_type=="Polygon" and len(base_cap.exterior.coords)<=256:
            items[uid]["outline"]=np.round(np.asarray(base_cap.exterior.coords),8).tolist()
            items[uid]["equal_projection"]=bool(base_cap.symmetric_difference(footprints[uid]).area<=1e-7
                and base_cap.symmetric_difference(top_cap).area<=1e-7 and not len(base_cap.interiors))
for uid,obj in items.items():
    obj["intrusion"]=[other for other,p in footprints.items() if other!=uid and
        min(obj["max"][2],items[other]["max"][2])-max(obj["min"][2],items[other]["min"][2])>1e-5
        and footprints[uid].intersection(p).area>1e-7]
