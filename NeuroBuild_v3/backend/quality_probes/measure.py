"""Guest only. Appended to Phase 2's frozen mesh/normalization helpers."""

from collections import Counter
from itertools import combinations
from math import cos, pi, radians, sin
import zlib

from shapely.geometry import Polygon
from shapely.ops import unary_union


def matrix(obj, model):
    result = placement.get_local_placement(obj.ObjectPlacement)
    result[:3, 3] *= unit.calculate_unit_scale(model)
    return result


def closed_mesh(shape):
    # Work in SI, welding duplicate boundary vertices across tessellation seams.
    vertices = np.round(shape.triangles, 7)
    edges = Counter()
    for tri in vertices:
        for k in range(3):
            edge = tuple(sorted((tuple(tri[k]), tuple(tri[k - 1]))))
            if edge[0] != edge[1]:
                edges[edge] += 1
    return bool(edges) and all(count == 2 for count in edges.values())


def same_world_points(a, b):
    if a.shape != b.shape:
        return False
    def order(points):
        rounded_points = np.round(points, 6)
        return rounded_points[np.lexsort(rounded_points.T[::-1])]
    return near(order(a), order(b), 0.001)


def transform(original, candidate, selected, rule):
    before = by_guid(original, "IfcRoot")
    after = by_guid(candidate, "IfcRoot")
    count = rule.get("count", 1)
    check("selection", len(set(selected)) == len(selected) == count and set(selected) <= before.keys())
    if not checks["selection"]:
        return
    check("same_all_identifiers", before.keys() == after.keys())
    if not checks["same_all_identifiers"]:
        return
    delta = np.array(rule.get("delta", [0, 0, 0]), dtype=float)
    angle = radians(rule.get("rotation_deg", 0))
    rename = rule.get("rename")
    rotation = np.array([[cos(angle), -sin(angle), 0], [sin(angle), cos(angle), 0], [0, 0, 1]])
    changes = []
    measurements["changes"] = changes
    for i, guid in enumerate(selected):
        old, new = before[guid], after[guid]
        obj_type = rule.get("ifc_class")
        check(f"selected_{i}_class", old.is_a("IfcElement") and old.is_a() == new.is_a()
              and (not obj_type or old.is_a(obj_type)))
        old_matrix, new_matrix = matrix(old, original), matrix(new, candidate)
        origin = old_matrix[:3, 3]
        actual = new_matrix[:3, 3] - origin
        expected_axes = rotation @ old_matrix[:3, :3]
        expected_points = (Mesh(old).points - origin) @ rotation.T + origin + delta
        changes.append({"guid": guid, "ifc_class": old.is_a(), "translation_m": rounded(actual),
                        "orientation": rounded(new_matrix[:3, :3]), "name": str(new.Name)[:120]})
        check(f"selected_{i}_world_translation", near(actual, delta, 0.0001))
        check(f"selected_{i}_world_orientation", near(new_matrix[:3, :3], expected_axes, 1e-6))
        check(f"selected_{i}_world_vertices", same_world_points(expected_points, Mesh(new).points))
        if rename is not None:
            check(f"selected_{i}_name", old.Name != rename and new.Name == rename)
            # Substitute the baseline name only in the checker's private in-memory
            # copy before checking every other attribute. Output remains byte-exact.
            new.Name = old.Name
        if not rename and near(delta, [0, 0, 0], 1e-8) and near(rotation, np.eye(3), 1e-8):
            check("nonzero_change", False)
        # All placements and meshes were measured in world coordinates. Restoring
        # this one reference in the private comparison would require cross-file
        # pointers, so the scope check explicitly skips only this attribute.
    check("attributes_and_other_objects_preserved", all(
        old.is_a() == after[guid].is_a() and all(
            (guid in selected and old.attribute_name(i) == "ObjectPlacement") or
            normalized(value) == normalized(after[guid][i])
            for i, value in enumerate(old))
        for guid, old in before.items()))


def solid_volume_and_outline(shape, spec):
    sx, sy, sz = spec["size"]
    if not closed_mesh(shape):
        return False
    kind = spec.get("shape", "box")
    if kind == "circle":
        radius = sx / 2
        hull = MultiPoint(shape.points[:, :2]).convex_hull
        distances = np.linalg.norm(np.array(hull.exterior.coords) - shape.center[:2], axis=1)
        if not (len(distances) > 12 and near(distances, radius, min(0.01, radius * 0.03))
                and near(hull.area, pi * radius ** 2, pi * radius ** 2 * 0.03)):
            return False
        expected = pi * radius ** 2 * sz
    elif kind == "polygon":
        target = Polygon(spec["outline"])
        parts = [Polygon(triangle[:, :2]) for triangle in shape.triangles]
        footprint = unary_union([part for part in parts if part.area > 1e-10])
        if target.symmetric_difference(footprint).area > target.area * 0.015:
            return False
        expected = target.area * sz
    elif kind == "box":
        expected = sx * sy * sz
    else:
        return False
    return near(shape.volume, expected, expected * 0.03)


def matches(product, shape, spec):
    if not product.is_a(spec["ifc_class"]):
        return False
    if not near(shape.size, spec["size"], np.minimum(0.01, np.array(spec["size"]) * 0.02)):
        return False
    if "low" in spec and not near(shape.low, spec["low"], 0.005):
        return False
    if "name" in spec and product.Name != spec["name"]:
        return False
    if "external" in spec and element.get_pset(product, "Pset_WallCommon", "IsExternal") is not spec["external"]:
        return False
    return solid_volume_and_outline(shape, spec)


def scope(original, candidate, products, rule):
    """Permit only the requested products, their containment and required relations."""
    before, after = by_guid(original, "IfcRoot"), by_guid(candidate, "IfcRoot")
    ids = set(products.keys())
    levels = original.by_type("IfcBuildingStorey")
    level_name = rule.get("storey")
    eligible = [l.GlobalId for l in levels if not level_name or l.Name == level_name]
    check("unique_storey", len(eligible) == 1)
    if len(eligible) != 1:
        return
    check("assigned_to_requested_storey", all(len(obj.ContainedInStructure) == 1 and
          obj.ContainedInStructure[0].RelatingStructure.GlobalId == eligible[0] for obj in products.values()))
    check("all_prior_rooted_objects_preserved", preserved(original, candidate))
    allowed = set(ids)
    for relation in candidate.by_type("IfcRelContainedInSpatialStructure"):
        new_ids = {p.GlobalId for p in relation.RelatedElements}
        previously = before.get(relation.GlobalId)
        old_ids = {p.GlobalId for p in previously.RelatedElements} if previously else set()
        if not (new_ids - old_ids <= ids):
            check("unrequested_reassignment", False)
        allowed.add(relation.GlobalId)
    if "group" in rule:
        added_groups = [g for g in candidate.by_type("IfcGroup") if g.GlobalId not in before]
        group_ok = len(added_groups) == 1 and added_groups[0].Name == rule["group"]
        if group_ok:
            group = added_groups[0]
            allowed.add(group.GlobalId)
            members = set()
            for edge in group.IsGroupedBy:
                allowed.add(edge.GlobalId)
                members.update(p.GlobalId for p in edge.RelatedObjects)
            group_ok = members == ids
        check("one_new_group_and_exact_members", group_ok)
    if any("external" in item for item in rule["products"]):
        for relation in candidate.by_type("IfcRelDefinesByProperties"):
            pset = relation.RelatingPropertyDefinition
            if (relation.GlobalId not in before and pset.GlobalId not in before and
                    pset.Name == "Pset_WallCommon" and {p.GlobalId for p in relation.RelatedObjects} <= ids):
                allowed.update((relation.GlobalId, pset.GlobalId))
    check("new_rooted_entities_are_in_scope", set(after) - set(before) <= allowed)


def addition(original, candidate, rule):
    old, new = by_guid(original, "IfcElement"), by_guid(candidate, "IfcElement")
    products = {key: obj for key, obj in new.items() if key not in old}
    specs = rule["products"]
    measurements["new_element_count"] = len(products)
    check("exact_new_element_count", len(products) == len(specs) > 0)
    if not checks["exact_new_element_count"]:
        return
    scope(original, candidate, products, rule)
    rows = []
    measurements["new_objects"] = rows
    shapes = []
    remaining = list(specs)
    for obj in products.values():
        shape = Mesh(obj)
        shapes.append(shape)
        rows.append({"guid": obj.GlobalId, "ifc_class": obj.is_a(), "name": str(obj.Name)[:100],
                     "size_m": rounded(shape.size), "min_m": rounded(shape.low),
                     "volume_m3": round(float(shape.volume), 6)})
        spec = next((item for item in remaining if matches(obj, shape, item)), None)
        if spec:
            remaining.remove(spec)
    check("one_to_one_class_dimension_shape_position_match", not remaining)
    if len(shapes) > 1:
        check("new_envelopes_do_not_overlap", all(
            np.any(np.minimum(a.high, b.high) - np.maximum(a.low, b.low) <= 1e-6)
            for a, b in combinations(shapes, 2)))


def measure(payload):
    data = Path("/job/input.ifc").read_bytes()
    base = zlib.decompress(b64decode(payload["original"], validate=True))
    try:
        original = ifcopenshell.file.from_string(base.decode("utf-8-sig"))
        candidate = ifcopenshell.open("/job/input.ifc")
        rule = payload["rule"]
        check("changed_bytes", data != base)
        check("schema_preserved", original.schema_identifier == candidate.schema_identifier)
        measurements["length_unit_to_m"] = unit.calculate_unit_scale(candidate)
        check("units_preserved", near(unit.calculate_unit_scale(original), measurements["length_unit_to_m"], 1e-12))
        if rule["action"] == "add":
            addition(original, candidate, rule)
        elif rule["action"] == "transform":
            transform(original, candidate, payload["selected"], rule)
        else:
            check("supported_comparison", False)
    except (ValueError, TypeError, RuntimeError, AttributeError, IndexError, KeyError, OverflowError) as exc:
        check("measurable_requirements", False)
        measurements["diagnostic"] = str(exc)[:240]
    print(json.dumps({"checks": checks, "measurements": measurements,
                      "input_sha256": sha256(base).hexdigest(), "candidate_sha256": sha256(data).hexdigest()},
                     allow_nan=False, separators=(",", ":")))
    Path("/work/candidate.ifc").write_bytes(data)
