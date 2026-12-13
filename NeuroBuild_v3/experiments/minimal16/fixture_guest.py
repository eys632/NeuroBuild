"""Guest-only evidence for controlled comparisons. Insert after the independent mesh pass."""
# All geometry below is measured from the actual output of a separate generation job.
# POSE, world coordinates, watertightness, volumes and a graph digest are supplied
# by the frozen open_delta and transfer probe prefixes. No defect labels here.
from itertools import combinations
from shapely.geometry import box as rect

def flat(mesh, axes):
    polygons = [Polygon(t[:, axes]) for t in mesh.triangles]
    return unary_union([p for p in polygons if p.area > 1e-11])


def is_box(g):
    # AABB alone cannot exclude a hollow/trimmed body or excessive overlap.
    full = abs(g.volume - float(np.prod(g.size))) < 1e-7
    skin = all(any(np.max(np.abs(t[:, i] - x)) < 1e-7
                   for i in range(3) for x in (g.low[i], g.high[i])) for t in g.triangles)
    return bool(full and skin and closed_mesh(g))


def pair_facts(a, b):
    top = min(a.high[2], b.high[2])
    low = max(a.low[2], b.low[2])
    za = flat(a, [0, 1])
    zb = flat(b, [0, 1])
    intersection = za.intersection(zb)
    merged = za.union(zb).simplify(1e-7, preserve_topology=True)
    connected = merged.geom_type == 'Polygon' and not len(merged.interiors)
    return dict(volume_m3=float(intersection.area*max(0., top-low)),
                shared_face_m2=float(za.boundary.intersection(zb.boundary).length*max(0., top-low)),
                one_region=connected, corners=len(merged.exterior.coords)-1 if connected else None,
                distance_m=za.distance(zb))


def gap_facts(k, mesh):
    y0 = max(anchor.low[1], mesh.low[1])
    y1 = min(anchor.high[1], mesh.high[1])
    x0, x1 = anchor.high[0], mesh.low[0]
    area = 0.
    if y1 > y0 and x1 > x0:
        corridor = rect(x0, y0, x1, y1)
        # This finite rectangle is an obstacle check, not a pedestrian-route claim.
        for uid, obstacle in geo.items():
            if uid not in {k, options['anchor'], options['floor']} and obstacle.high[2] > floor.high[2]+1e-7:
                area += corridor.intersection(flat(obstacle, [0, 1])).area
    return dict(signed_gap_m=float(x1-x0), facing_m=float(max(0., y1-y0)), blocked_m2=area)


def void_facts(relation):
    host_id = relation.RelatingBuildingElement.GlobalId
    opening_id = relation.RelatedOpeningElement.GlobalId
    wall, cutter = geo[host_id], geo[opening_id]
    # This fixture is perpendicular to the world X axis. A point in the union of
    # all projected material triangles is NOT clear on a ray through the wall.
    silhouette = flat(wall, [1, 2])
    extent = rect(wall.low[1], wall.low[2], wall.high[1], wall.high[2])
    window = rect(cutter.low[1], cutter.low[2], cutter.high[1], cutter.high[2]).intersection(extent)
    through = extent.difference(silhouette)
    overlap = max(0., min(wall.high[0], cutter.high[0]) - max(wall.low[0], cutter.low[0]))
    # Confine every new cut face to the rectangular feature. The volume test
    # alone would also accept an unrelated hole elsewhere in the host.
    faces = []
    for t in wall.triangles:
        if any(np.max(np.abs(t[:, i]-x)) < 1e-7 for i in range(3) for x in (wall.low[i], wall.high[i])):
            continue
        faces.append(bool(np.all(t >= cutter.low-1e-6) and np.all(t <= cutter.high+1e-6) and
                          any(np.max(np.abs(t[:, i]-x)) < 1e-7 for i in range(3)
                              for x in (cutter.low[i], cutter.high[i]))))
    return dict(host=host_id, feature=opening_id, relation=relation.GlobalId,
                clear_m2=window.intersection(through).area,
                unwanted_m2=through.difference(window).area,
                region_m2=window.area, depth_m=float(overlap), width_m=float(wall.size[0]),
                sill_m=float(window.bounds[1]-wall.low[2]),
                exact_cut_faces=bool(faces and all(faces)),
                through=bool(window.area > 0 and window.difference(through).area < 1e-7))


geo = {k:Mesh(x) for k, x in products.items()}
anchor = geo[options['anchor']]
floor = geo[options['floor']]
additions = sorted(k for k in extra if k in geo and items[k]['element'])
for k, mesh in geo.items():
    items[k].update(
        centre=rounded(mesh.center), size=rounded(mesh.size), box=is_box(mesh),
        triangles=fingerprint(sorted(sorted(np.round(t, 7).tolist()) for t in mesh.triangles)))
    if k in additions:
        over = flat(mesh, [0, 1])
        floor_shape = flat(floor, [0, 1])
        items[k].update(gap=gap_facts(k, mesh), footprint_m2=over.area,
                        outside_m2=over.difference(floor_shape).area,
                        floor_dz_m=float(mesh.low[2]-floor.high[2]))
new_pairs = [dict(ids=[a, b], **pair_facts(geo[a], geo[b])) for a, b in combinations(additions, 2)]
# Exact prism intersection only for the independently checked axis-aligned boxes.
overlaps = []
for a, b in combinations(sorted(geo), 2):
    if not items[a]['element'] or not items[b]['element']:
        continue
    if np.all(np.minimum(geo[a].high, geo[b].high)-np.maximum(geo[a].low, geo[b].low) > 1e-7):
        overlaps.append([a,b])
voids = [void_facts(rel) for rel in model.by_type('IfcRelVoidsElement')]
# An equality check on the original graph in addition to the mask for both
# furniture placements, with the Name of only one item eligible for change.
details = dict(voids=voids, new_pairs=new_pairs, overlaps=overlaps,
               unmasked_graph=protected_graph(model, extra, {}))
