"""Guest-only, paired measurement of a protected IFC graph and an actual change set.

The host prepends the production prism helpers in constraints.py. There are no
experiment or case selectors here. The original and result use different jobs.
"""
from collections import Counter
from hashlib import sha256
import json
from math import cos, pi, radians, sin
from pathlib import Path

import ifcopenshell
import ifcopenshell.geom
import ifcopenshell.util.placement as placement
import ifcopenshell.util.unit as unit
import numpy as np
from shapely.geometry import Polygon
from shapely.ops import unary_union


def fingerprint(value):
    return sha256(json.dumps(value, allow_nan=False, ensure_ascii=False, separators=(",", ":"),
                             sort_keys=True).encode()).hexdigest()


def near(a, b, tol):
    return bool(np.allclose(a, b, atol=tol, rtol=0))


def rounded(points):
    return np.round(points, 8).tolist()


class Mesh:
    """World-space SI coordinates, independent of the application's render mesh."""
    def __init__(self, product):
        settings = ifcopenshell.geom.settings()
        settings.set("use-world-coords", True)
        shape = ifcopenshell.geom.create_shape(settings, product)
        self.points = np.array(shape.geometry.verts, dtype=float).reshape(-1, 3)
        faces = np.array(shape.geometry.faces, dtype=int).reshape(-1, 3)
        if (not 3 <= len(self.points) <= 50000 or not 1 <= len(faces) <= 50000
                or not np.isfinite(self.points).all() or faces.min() < 0 or faces.max() >= len(self.points)):
            raise ValueError("Invalid independent mesh")
        self.triangles = self.points[faces]
        self.low, self.high = self.points.min(axis=0), self.points.max(axis=0)
        self.size, self.center = self.high - self.low, (self.low + self.high) / 2
        a, b, c = (self.triangles - self.center).transpose((1, 0, 2))
        self.volume = float(abs(np.einsum("ij,ij->i", a, np.cross(b, c)).sum() / 6))


def closed_mesh(mesh):
    edges = Counter()
    for tri in np.round(mesh.triangles, 7):
        for i in range(3):
            a, b = tuple(tri[i - 1]), tuple(tri[i])
            if a == b:
                return False
            edges[a, b] += 1
    return bool(edges) and all(n == 1 and edges[b, a] == 1 for (a, b), n in edges.items())


def moving(spec):
    return bool(any(spec["delta"]) or spec["rotation_deg"] % 360)


def protected_graph(model, omit, edits):
    """Hash every rooted attribute tree except the exact authorized differences.

    Internal STEP line numbers are immaterial. Reordering containment is legal.
    When a relation has no surviving members, it can disappear with its products.
    Other relationships and their endpoints must survive unchanged.
    """
    memo = {}

    def value(x, depth=0):
        if depth > 100:
            raise ValueError("IFC value recursion limit")
        if isinstance(x, tuple):
            return tuple(value(i, depth + 1) for i in x)
        if not isinstance(x, ifcopenshell.entity_instance):
            return x
        if x.is_a("IfcRoot"):
            return x.is_a(), x.GlobalId
        key = x.id()
        if key and key in memo:
            return memo[key]
        digest = fingerprint((x.is_a(), tuple(value(i, depth + 1) for i in x)))
        if key:
            memo[key] = digest
        return digest

    roots = {}
    seen = set()
    for obj in model.by_type("IfcRoot"):
        guid = obj.GlobalId
        if guid in seen:
            raise ValueError("Duplicate rooted identity")
        seen.add(guid)
        if guid in omit:
            continue
        edit = edits.get(guid)
        attrs = {}
        for i, raw in enumerate(obj):
            key = obj.attribute_name(i)
            if edit and ((key == "Name" and "name" in edit) or (key == "ObjectPlacement" and moving(edit))):
                continue
            if key == "RelatedElements" and obj.is_a("IfcRelContainedInSpatialStructure"):
                members = sorted(value(p) for p in raw if p.GlobalId not in omit)
                if not members:
                    break
                attrs[key] = members
            else:
                attrs[key] = value(raw)
        else:
            roots[guid] = fingerprint((obj.is_a(), attrs))
    # A few non-root resources have inverse-only links not seen from products.
    resources = sorted(value(o) for o in model if o.is_a() in {
        "IfcStyledItem", "IfcPresentationLayerAssignment", "IfcPresentationLayerWithStyle",
        "IfcMapConversion", "IfcMapConversionScaled", "IfcRigidOperation",
        "IfcMaterialDefinitionRepresentation", "IfcExternalReferenceRelationship",
    })
    return fingerprint((roots, resources))


def pose_and_vertices(item, scale):
    m = placement.get_local_placement(item.ObjectPlacement)
    m[:3, 3] *= scale
    if (not np.isfinite(m).all() or not near(m[:3, :3].T @ m[:3, :3], np.eye(3), 1e-7)
            or not near(np.linalg.det(m[:3, :3]), 1, 1e-7)):
        raise ValueError("Unsupported coordinate transform")
    # Rigid motion preserves every world vertex after removing measured placement.
    local = (Mesh(item).points - m[:3, 3]) @ m[:3, :3]
    vertices = np.rint(local * 1e6).astype(np.int64)
    return m, fingerprint(vertices[np.lexsort(vertices.T[::-1])].tolist())


def target_before(product, spec, scale):
    info = dict(ifc_class=product.is_a(), name=str(product.Name or "")[:120])
    if spec["op"] == "edit":
        matrix, vertex_hash = pose_and_vertices(product, scale)
        info.update(matrix=matrix.tolist(), vertex_hash=vertex_hash)
    return info


def edit_evidence(old, new, spec, scale):
    details = dict(original_name=old["name"])
    facts = {"class": old["ifc_class"] == spec["ifc_class"]}
    if spec["op"] == "delete":
        facts["removed"] = new is None
        return facts, dict(details, name=old["name"])
    if new is None:
        return dict(facts, exists=False), details
    original = np.asarray(old["matrix"])
    actual, vertex_hash = pose_and_vertices(new, scale)
    translation = actual[:3, 3] - original[:3, 3]
    angle = radians(spec["rotation_deg"])
    rotation = np.array([[cos(angle), -sin(angle), 0], [sin(angle), cos(angle), 0], [0, 0, 1]])
    facts["class"] &= new.is_a() == spec["ifc_class"]
    facts.update(translation=near(translation, spec["delta"], 1e-4),
                 orientation=near(actual[:3, :3], rotation @ original[:3, :3], 1e-6),
                 vertices=vertex_hash == old["vertex_hash"])
    if "name" in spec:
        facts["name"] = new.Name == spec["name"] and (moving(spec) or new.Name != old["name"])
    relative = actual[:3, :3] @ original[:3, :3].T
    details.update(name=str(new.Name or "")[:120], translation_m=rounded(translation),
                   rotation_delta_z_deg=round(float(np.degrees(np.arctan2(relative[1, 0], relative[0, 0]))), 7),
                   origin_m=rounded(actual[:3, 3]),
                   orientation=rounded(actual[:3, :3]))
    return facts, details


def describe_solid(mesh, plan, straight):
    """Report observable proportions without guessing purpose from a class or label.

    Holes are those visible through the entire XY projection. End caps measure
    only the horizontal faces at the extreme heights, not sloped contact areas.
    """
    outline = plan.simplify(1e-7, preserve_topology=True)
    parts = [outline] if outline.geom_type == "Polygon" else list(getattr(outline, "geoms", ()))
    regions = [p for p in parts if p.geom_type == "Polygon"]
    xyz=np.unique(np.round(mesh.points,7),axis=0)
    return dict(vertical_simple_prism=bool(straight),
                tessellated_vertices=len(xyz),
                lowest_vertices=int(np.sum(np.abs(xyz[:,2]-mesh.low[2])<1e-6)),
                highest_vertices=int(np.sum(np.abs(xyz[:,2]-mesh.high[2])<1e-6)),
                vertices_m=rounded(xyz) if len(xyz)<=12 else [],
                box_volume_ratio=round(mesh.volume / float(np.prod(mesh.size)), 7),
                xy_regions=len(regions), xy_outer_vertices=sum(len(p.exterior.coords) - 1 for p in regions),
                xy_through_holes=sum(len(p.interiors) for p in regions),
                low_cap_m2=round(cap(mesh, mesh.low[2]).area, 8),
                high_cap_m2=round(cap(mesh, mesh.high[2]).area, 8))


def reference_mesh(elements, cache, guid):
    if guid not in cache:
        mesh = Mesh(elements[guid])
        if not closed_mesh(mesh):
            raise NeedReference("Reference is not a closed mesh")
        cache[guid] = mesh
    return cache[guid]


def addition_evidence(product, mesh, plan, straight, mass, spec, elements, cache):
    details = {}
    levels = product.ContainedInStructure
    container = levels[0].RelatingStructure if len(levels) == 1 else None
    details["storey"] = container.GlobalId if container else None
    if spec["shape"] == "open":
        tol = np.minimum(0.001, np.array(spec["size"]) * 0.01)
        facts = {"class": product.is_a() == spec["ifc_class"], "name": product.Name == spec["name"],
                 "min": near(mesh.low, spec["min"], tol), "size": near(mesh.size, spec["size"], tol),
                 "volume": mesh.volume > 1e-12 and closed_mesh(mesh)}
    else:
        facts, _ = compare(product, mesh, plan, straight, mass, spec, expected_plan(spec), {})
    facts["storey"] = bool(container and container.is_a("IfcBuildingStorey")
                           and container.GlobalId == spec["storey"])
    if "support" in spec:
        ref = reference_mesh(elements, cache, spec["support"])
        gap = float(mesh.low[2] - ref.high[2])
        surface = cap(ref, ref.high[2])
        area = cap(mesh, mesh.low[2]).intersection(surface).area
        facts["support"] = bool(abs(gap) <= BOUND and area > 1e-9)
        details.update(support=spec["support"], gap_m=round(gap, 8), support_top_m=round(float(ref.high[2]), 8),
                       xy_contact_m2=round(area, 8), support_top_m2=round(surface.area, 8))
    if "cover" in spec:
        ref = reference_mesh(elements, cache, spec["cover"])
        outline = project_xy(ref.triangles)
        facts["cover"] = bool(outline.area > 1e-9 and outline.buffer(BOUND).covers(plan)
                              and plan.buffer(BOUND).covers(outline)
                              and plan.boundary.hausdorff_distance(outline.boundary) <= BOUND)
        details.update(cover=spec["cover"], uncovered_m2=round(outline.difference(plan).area, 8),
                       overhang_m2=round(plan.difference(outline).area, 8))
    return facts, details


def representation_types(product):
    """Read schema type names from Body items, never IFC labels. A mesh is only a tessellation."""
    result=set()
    for representation in getattr(product.Representation,"Representations",()):
        if str(representation.RepresentationIdentifier).lower()!="body":
            continue
        for item in representation.Items:
            profile=getattr(item,"SweptArea",None)
            result.add((item.is_a(),profile.is_a() if profile is not None else ""))
    return [dict(geometry=kind,profile=profile) for kind,profile in sorted(result)[:12]]


def examine_additions(added, specs, elements, facts):
    """One-to-one matching, independent of STEP order. Keep failed pair diagnostics."""
    facts["exact_new_element_count"] = len(added) == len(specs)
    if len(added) != len(specs):
        return [dict(guid=o.GlobalId, ifc_class=o.is_a(), name=str(o.Name or "")[:60]) for o in added[:16]]
    rows, comparisons, cache = [], [], {}
    for product in added:
        mesh = Mesh(product)
        plan, straight = prism(mesh)
        mass = centroid(mesh)
        rows.append(dict(guid=product.GlobalId, ifc_class=product.is_a(), name=str(product.Name or "")[:60],
                         min_m=rounded(mesh.low), size_m=rounded(mesh.size), centroid_m=rounded(mass),
                         volume_m3=mesh.volume, projected_m2=round(plan.area, 8),
                         body_types=representation_types(product),
                         observed_shape=describe_solid(mesh, plan, straight)))
        comparisons.append({i: addition_evidence(product, mesh, plan, straight, mass, spec, elements, cache)
                            for i, spec in specs.items()})
    matches = {}

    def pair(i, visited):
        for row, table in enumerate(comparisons):
            if row in visited or not all(table[i][0].values()):
                continue
            visited.add(row)
            if row not in matches or pair(matches[row], visited):
                matches[row] = i
                return True
        return False

    for i in specs:
        pair(i, set())
    facts["one_to_one_additions"] = len(matches) == len(specs)
    for i in sorted(set(specs) - set(matches.values())):
        remaining = sorted(set(range(len(added))) - set(matches))
        matches[max(remaining, key=lambda k: sum(comparisons[k][i][0].values()))] = i
    for row, i in matches.items():
        criteria, details = comparisons[row][i]
        rows[row].update(product_index=i, **details)
        facts.update({f"item_{i}_{key}": bool(ok) for key, ok in criteria.items()})
    return rows


def measure_delta(model, items, previous):
    project, = model.by_type("IfcProject")
    scale = unit.calculate_unit_scale(model)
    if (not np.isfinite(scale) or scale <= 0 or
            sum(getattr(u, "UnitType", None) == "LENGTHUNIT" for u in project.UnitsInContext.Units) != 1):
        raise ValueError("Ambiguous length units")
    entities = {o.GlobalId: o for o in model.by_type("IfcElement")}
    visible = {g: o for g, o in entities.items() if o.Representation
               and not o.is_a("IfcFeatureElement") and not o.is_a("IfcVirtualElement")}
    specs = {i: item for i, item in enumerate(items) if item["op"] == "add"}
    edits = {s["guid"]: s for s in items if s["op"] == "edit"}
    removed = {s["guid"] for s in items if s["op"] == "delete"}
    meta = dict(schema=model.schema_identifier, unit=scale)
    if previous is None:
        targets = {s["guid"]: target_before(visible[s["guid"]], s, scale) for s in items if s["op"] != "add"}
        if any(s[k] not in visible for s in specs.values() for k in ("cover", "support") if k in s):
            raise NeedReference("Missing spatial reference")
        return dict(meta, protected=protected_graph(model, removed, edits),
                    targets=targets, visible=sorted(visible))
    new_ids = set(visible) - set(previous["visible"])
    facts, changes = {}, []
    after = {o.GlobalId: o for o in model.by_type("IfcRoot")}
    for i, spec in enumerate(items):
        if spec["op"] != "add":
            guid = spec["guid"]
            criteria, details = edit_evidence(previous["targets"][guid], after.get(guid), spec, scale)
            changes.append(dict(op=spec["op"], product_index=i, guid=guid,
                                ifc_class=previous["targets"][guid]["ifc_class"], **details))
            facts.update({f"item_{i}_{key}": bool(ok) for key, ok in criteria.items()})
    rows = examine_additions([visible[g] for g in sorted(new_ids)], specs, entities, facts)
    return dict(meta, protected=protected_graph(model, new_ids, edits), checks=facts,
                measurements=dict(new_element_count=len(new_ids), new_objects=rows, changes=changes))


def probe(spec_text, previous):
    source = Path("/job/input.ifc")
    data = source.read_bytes()
    result = dict(ifc_sha256=sha256(data).hexdigest(), rule_sha256=sha256(spec_text.encode()).hexdigest(),
                  previous_sha256=fingerprint(previous))
    try:
        model = ifcopenshell.open(str(source), readonly=True)
        result.update(measure_delta(model, json.loads(spec_text)["rule"]["items"], previous))
    except (ValueError, TypeError, RuntimeError, IndexError, KeyError, AttributeError, OverflowError) as exc:
        result["diagnostic"] = type(exc).__name__ + " " + str(exc)[:200]
    print(json.dumps(result, allow_nan=False, ensure_ascii=False, separators=(",", ":")))
    Path("/work/candidate.ifc").write_bytes(data)
