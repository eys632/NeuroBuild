"""Independent geometric oracle. The host appends one call with pinned fixture bytes.

This module runs as a new restricted VM job, separately from the generated code.
All coordinates, lengths and volumes measured on triangulated geometry use SI units.
"""

from base64 import b64decode
from hashlib import sha256
import json
from pathlib import Path

import ifcopenshell
import ifcopenshell.geom
import ifcopenshell.util.element as element
import ifcopenshell.util.placement as placement
import ifcopenshell.util.unit as unit
import numpy as np
from shapely.geometry import MultiPoint


TOL = 0.01
checks = {}
measurements = {}


def check(name, predicate):
    checks[name] = bool(predicate)


def near(a, b, tol=TOL):
    return bool(np.allclose(a, b, atol=tol, rtol=0))


def rounded(value):
    return np.round(value, 6).tolist()


class Mesh:
    def __init__(self, product):
        settings = ifcopenshell.geom.settings()
        settings.set("use-world-coords", True)
        shape = ifcopenshell.geom.create_shape(settings, product)
        self.points = np.asarray(shape.geometry.verts, dtype=float).reshape(-1, 3)
        faces = np.asarray(shape.geometry.faces, dtype=int).reshape(-1, 3)
        if not 3 <= len(self.points) <= 50000 or not 1 <= len(faces) <= 50000:
            raise ValueError("Empty or oversized product mesh")
        if not np.isfinite(self.points).all():
            raise ValueError("Nonfinite mesh")
        self.triangles = self.points[faces]
        self.low = self.points.min(axis=0)
        self.high = self.points.max(axis=0)
        self.size = self.high - self.low
        self.center = (self.low + self.high) / 2
        a, b, c = (self.triangles - self.center).transpose((1, 0, 2))
        self.volume = abs(np.einsum("ij,ij->i", a, np.cross(b, c)).sum() / 6)

    def crosses_wall(self, axis, along, height):
        """Intersect a ray perpendicular to the wall using triangle barycentric coordinates."""
        a, b, c = self.triangles[:, :, [axis, 2]].transpose(1, 0, 2)
        e, f = b - a, c - a
        det = e[:, 0] * f[:, 1] - e[:, 1] * f[:, 0]
        ok = abs(det) > 1e-10
        d = np.array([along, height]) - a[ok]
        e, f, det = e[ok], f[ok], det[ok]
        u = (d[:, 0] * f[:, 1] - d[:, 1] * f[:, 0]) / det
        v = (e[:, 0] * d[:, 1] - e[:, 1] * d[:, 0]) / det
        return bool(np.any((u >= -1e-7) & (v >= -1e-7) & (u + v <= 1 + 1e-7)))


def by_guid(model, cls):
    values = model.by_type(cls)
    keyed = {e.GlobalId: e for e in values}
    if len(keyed) != len(values):
        raise ValueError("Duplicate GlobalId")
    return keyed


def normalized(value, trail=()):
    if isinstance(value, ifcopenshell.entity_instance):
        if value.is_a("IfcRoot"):
            return value.is_a(), value.GlobalId
        if value.id() and value.id() in trail:
            return "cycle", value.is_a()
        if len(trail) > 50:
            raise ValueError("Nested representation depth exceeds evaluation limit")
        return value.is_a(), tuple(normalized(v, trail + (value.id(),)) for v in value)
    if isinstance(value, tuple):
        return tuple(normalized(v, trail) for v in value)
    return value


def preserved(original, candidate, selected=None):
    """Compare original rooted records and their value trees; permit additive containment."""
    before, after = by_guid(original, "IfcRoot"), by_guid(candidate, "IfcRoot")
    if not before.keys() <= after.keys() or (selected and before.keys() != after.keys()):
        return False
    for guid, old in before.items():
        new = after[guid]
        if new.is_a() != old.is_a():
            return False
        for i, a in enumerate(old):
            attr = old.attribute_name(i)
            if guid == selected and attr == "ObjectPlacement":
                continue
            b = new[i]
            if attr in ("RelatedElements", "RelatedObjects") and old.is_a("IfcRelationship"):
                lset, rset = set(normalized(a)), set(normalized(b))
                if lset == rset or (not selected and lset <= rset):
                    continue
                return False
            if normalized(a) != normalized(b):
                return False
    return True


def storey(product, original):
    container = element.get_container(product)
    return bool(container and container.GlobalId == original.by_type("IfcBuildingStorey")[0].GlobalId)


def check_slab(products, original):
    check("one_new_slab", len(products) == 1 and products[0].is_a("IfcSlab"))
    if not checks["one_new_slab"]:
        return
    obj = products[0]
    shape = Mesh(obj)
    measurements.update(dimensions_m=rounded(shape.size), volume_m3=round(shape.volume, 6))
    check("dimensions_5_4_0_20_m", near(sorted(shape.size[:2]), [4, 5]) and near(shape.size[2], 0.2))
    check("slab_solid_volume", near(shape.volume, 4.0, 0.08))
    check("assigned_to_storey", storey(obj, original))


def check_move(original, candidate, guid):
    a, b = original.by_guid(guid), candidate.by_guid(guid)
    check("same_roof_globalid", a.is_a("IfcRoof") and b.is_a("IfcRoof"))
    old, new = (placement.get_local_placement(p.ObjectPlacement) for p in (a, b))
    delta = new[:3, 3] * unit.calculate_unit_scale(candidate) - old[:3, 3] * unit.calculate_unit_scale(original)
    measurements["placement_delta_m"] = rounded(delta)
    check("world_translation_2_0_0_m", near(delta, [2, 0, 0]))
    check("orientation_preserved", near(old[:3, :3], new[:3, :3], 1e-6))
    old_shape, new_shape = Mesh(a), Mesh(b)
    def ordered(points):
        pts = np.round(points, 6)
        return pts[np.lexsort(pts.T[::-1])]
    old_points = ordered(old_shape.points + [2, 0, 0])
    new_points = ordered(new_shape.points)
    check("all_world_vertices_translated", old_points.shape == new_points.shape and near(old_points, new_points))


def check_windows(products, original, candidate):
    walls = original.by_type("IfcWall")
    exterior = {w.GlobalId for w in walls if element.get_psets(w)["Pset_WallCommon"]["IsExternal"] is True}
    windows = {p.GlobalId for p in products if p.is_a("IfcWindow")}
    openings = {p.GlobalId for p in products if p.is_a("IfcOpeningElement")}
    check("exact_new_windows_and_openings", len(exterior) == len(windows) == len(openings) == 4 and len(products) == 8)
    seen_windows, seen_openings = set(), set()
    details = []
    for wall in walls:
        target = candidate.by_guid(wall.GlobalId)
        edges = target.HasOpenings
        if wall.GlobalId not in exterior:
            check("interior_wall_unmodified", not edges and near(Mesh(wall).volume, Mesh(target).volume, 0.001))
            continue
        row = {"wall": wall.GlobalId, "void_relations": len(edges)}
        details.append(row)
        ok = len(edges) == 1 and edges[0].is_a("IfcRelVoidsElement")
        if ok:
            opening = edges[0].RelatedOpeningElement
            fills = opening.HasFillings
            ok = len(fills) == 1 and fills[0].is_a("IfcRelFillsElement")
        if ok:
            window = fills[0].RelatedBuildingElement
            ok = opening.GlobalId in openings and window.GlobalId in windows
        if not ok:
            row["passed"] = False
            continue
        seen_windows.add(window.GlobalId)
        seen_openings.add(opening.GlobalId)
        wall_shape, cut, void, fill = map(Mesh, (wall, target, opening, window))
        axis = int(np.argmax(wall_shape.size[:2]))
        normal = 1 - axis
        sill = wall_shape.low[2] + 0.9
        center = void.center[axis]
        z = sill + 0.5
        sizes_ok = all(near(s.size[[axis, 2]], [1.2, 1]) and near(s.low[2], sill) for s in (void, fill))
        center_ok = (near(fill.center[axis], center) and
                     wall_shape.low[normal] - TOL <= fill.center[normal] <= wall_shape.high[normal] + TOL and
                     void.low[axis] >= wall_shape.low[axis] - TOL and void.high[axis] <= wall_shape.high[axis] + TOL)
        # Shoots rays near the centre and each edge of the expected through-hole;
        # supplementary rays check solid wall material immediately below and above.
        through = all(not cut.crosses_wall(axis, center + dx, z + dz)
                      for dx in (-0.55, 0, 0.55) for dz in (-0.45, 0, 0.45))
        surround = all(cut.crosses_wall(axis, center, zz) for zz in (sill - 0.05, sill + 1.05))
        removed = wall_shape.volume - cut.volume
        volume_ok = near(removed, 1.2 * wall_shape.size[normal], 0.006)
        row.update(window=window.GlobalId, opening=opening.GlobalId,
                   window_width_height_m=rounded(fill.size[[axis, 2]]), sill_m=round(fill.low[2], 5),
                   removed_volume_m3=round(removed, 6), through_hole=through, solid_edges=surround,
                   passed=bool(sizes_ok and center_ok and through and surround and volume_ok))
    measurements["walls"] = details
    check("unique_void_and_fill_relations", seen_windows == windows and seen_openings == openings and len(seen_windows) == 4)
    check("opening_geometry_and_position_per_exterior_wall", len(details) == 4 and all(r["passed"] for r in details))


def furniture(obj):
    return obj.is_a("IfcFurniture") or obj.is_a("IfcSystemFurnitureElement")


def check_cylinder(products, original):
    check("one_new_furniture", len(products) == 1 and furniture(products[0]))
    if not checks["one_new_furniture"]:
        return
    obj = products[0]
    shape = Mesh(obj)
    hull = MultiPoint(shape.points[:, :2]).convex_hull
    vertices = np.asarray(hull.exterior.coords)[:-1]
    radii = np.linalg.norm(vertices - np.asarray(hull.centroid.coords)[0], axis=1)
    measurements.update(dimensions_m=rounded(shape.size), volume_m3=round(shape.volume, 6),
                        boundary_vertex_count=len(vertices), max_radius_error_m=round(float(max(abs(radii - 0.4))), 6))
    check("diameter_height_m", near(shape.size, [0.8, 0.8, 0.45]))
    check("circular_footprint", len(vertices) >= 12 and near(radii, 0.4, 0.015) and
          near(hull.area, np.pi * 0.4 ** 2, 0.016))
    check("cylinder_solid_volume", near(shape.volume, np.pi * 0.4 ** 2 * 0.45, 0.007))
    check("assigned_to_storey", storey(obj, original))


def check_desks(products, original):
    def is_desk(p):
        assigned_type = element.get_type(p)
        descriptors = (getattr(obj, attr, None) for obj in (p, assigned_type)
                       for attr in ("Name", "ObjectType", "PredefinedType", "ElementType"))
        text = " ".join(str(value).casefold() for value in descriptors if value)
        return furniture(p) and any(term in text for term in ("desk", "table", "책상", "테이블", "작업대"))
    check("six_new_desks", len(products) == 6 and all(is_desk(p) for p in products))
    if not checks["six_new_desks"]:
        return
    meshes = [Mesh(p) for p in products]
    shapes = sorted(meshes, key=lambda s: s.center[1])
    rows = [shapes[:3], shapes[3:]]
    gap = min(s.low[1] for s in rows[1]) - max(s.high[1] for s in rows[0])
    measurements["desks"] = [{"guid": p.GlobalId, "min_m": rounded(s.low), "max_m": rounded(s.high)}
                             for p, s in zip(products, meshes)]
    measurements["aisle_width_m"] = round(float(gap), 6)
    check("desk_dimensions_and_floor", all(near(s.size, [1.2, 0.6, 0.75]) and near(s.low[2], 0) for s in shapes))
    check("assigned_to_storey", all(storey(p, original) for p in products))
    check("two_rows_of_three_parallel_to_x", all(np.ptp([s.center[1] for s in row]) <= TOL for row in rows))
    check("aisle_at_least_1_2_m", gap >= 1.2 - 1e-6)
    check("inside_available_floor", all(np.all(s.low[:2] >= np.array([0.3, 0.3]) - 1e-6) and
          np.all(s.high[:2] <= np.array([9.7, 6.7]) + 1e-6) for s in shapes))
    check("no_overlapping_desk_envelopes", all(
        np.any(np.minimum(a.high[:2], b.high[:2]) - np.maximum(a.low[:2], b.low[:2]) <= 1e-6)
        for i, a in enumerate(shapes) for b in shapes[i + 1:]))


def evaluate(letter, base64_ifc, guid):
    path = Path("/job/input.ifc")
    data = path.read_bytes()
    base = b64decode(base64_ifc, validate=True)
    try:
        original = ifcopenshell.file.from_string(base.decode("utf-8"))
        candidate = ifcopenshell.open(str(path))
        check("schema_preserved", original.schema == candidate.schema)
        check("base_rooted_objects_preserved", preserved(original, candidate, guid if letter == "B" else None))
        old, new = by_guid(original, "IfcElement"), by_guid(candidate, "IfcElement")
        added = [obj for key, obj in new.items() if key not in old]
        measurements["new_element_count"] = len(added)
        if letter == "A":
            check_slab(added, original)
        elif letter == "B":
            check_move(original, candidate, guid)
        elif letter == "C":
            check_windows(added, original, candidate)
        elif letter == "D":
            check_cylinder(added, original)
        elif letter == "E":
            check_desks(added, original)
        else:
            raise ValueError("Unknown requirements")
    except (ValueError, RuntimeError, TypeError, IndexError, AttributeError, KeyError, OverflowError) as exc:
        check("measurable_ifc_requirements", False)
        measurements["measurement_error"] = str(exc)[:300]
    report = {"passed": bool(checks) and all(checks.values()), "checks": checks, "measurements": measurements,
              "input_sha256": sha256(base).hexdigest(), "candidate_sha256": sha256(data).hexdigest()}
    print("NB_REQUIREMENTS=" + json.dumps(report, allow_nan=False, separators=(",", ":")))
    Path("/work/candidate.ifc").write_bytes(data)
