"""Guest-only extension to the frozen geometry and transformation checker."""

from shapely.geometry import Point, box


BOUND = 0.0001


class NeedReference(ValueError):
    """No unique measurement can be made from the original revision."""


def expected_plan(spec):
    x, y, _ = spec["min"]
    w, d, _ = spec["size"]
    if spec["shape"] == "box":
        return box(x, y, x + w, y + d)
    if spec["shape"] == "circle":
        return Point(x + w / 2, y + d / 2).buffer(w / 2, quad_segs=128)
    outline = Polygon([(x + u*w, y + v*d) for u, v in spec["profile"]])
    if not outline.is_valid or outline.is_empty or outline.area <= 1e-10:
        raise NeedReference("명세의 단면이 자기 교차하거나 면적이 없습니다.")
    return outline


def project_xy(triangles):
    uv = triangles[:, :, :2]
    ab = uv[:, 1] - uv[:, 0]
    ac = uv[:, 2] - uv[:, 0]
    doubled = np.abs(ab[:, 0] * ac[:, 1] - ab[:, 1] * ac[:, 0])
    return unary_union([Polygon(p) for p in uv[doubled > 1e-12]])


def cap(mesh, height):
    plane = np.abs(mesh.triangles[:, :, 2] - height) <= 1e-7
    return project_xy(mesh.triangles[plane.all(axis=1)])


def centroid(mesh):
    # Integrate signed tetrahedra in coordinates relative to the mesh bounds.
    # This is a volume centroid, including for concave and asymmetric profiles.
    local = mesh.triangles - mesh.center
    weighted = np.einsum("ij,ij->i", local[:, 0], np.cross(local[:, 1], local[:, 2]))
    if abs(weighted.sum()) < 1e-12:
        raise ValueError("Degenerate volume")
    return mesh.center + (local.sum(axis=1) * weighted[:, None]).sum(axis=0) / (4 * weighted.sum())


def prism(mesh):
    plan = project_xy(mesh.triangles)
    base, top = cap(mesh, mesh.low[2]), cap(mesh, mesh.high[2])
    edges = mesh.triangles[:, 1:] - mesh.triangles[:, :1]
    normals = np.cross(edges[:, 0], edges[:, 1])
    lengths = np.linalg.norm(normals, axis=1)
    # Every face must be a horizontal cap or a vertical side. An equal bounding
    # box, shadow and volume alone cannot prove a straight extrusion.
    horizontal = np.abs(normals[:, 2]) > lengths * 1e-7
    planes = mesh.triangles[horizontal, :, 2]
    on_end = np.logical_or(np.max(abs(planes - mesh.low[2]), axis=1) < 1e-7,
                           np.max(abs(planes - mesh.high[2]), axis=1) < 1e-7)
    valid = (plan.geom_type == "Polygon" and not plan.interiors and plan.area > 1e-10
             and closed_mesh(mesh) and np.all(lengths > 1e-12) and np.all(on_end)
             and base.symmetric_difference(plan).area <= plan.area * 1e-6
             and top.symmetric_difference(plan).area <= plan.area * 1e-6
             and abs(mesh.volume - mesh.size[2] * plan.area) <= mesh.volume * 1e-5)
    return plan, bool(valid)


def reference(model, level, kind, field):
    try:
        objects = model.by_type(kind)
    except RuntimeError:
        objects = []
    if not objects or len(objects) > 64 or (field != "above" and len(objects) != 1):
        raise NeedReference("기준 종류가 없거나 기준 형상을 하나로 정할 수 없습니다.")
    plans, tops, heights = [], [], []
    for item in objects:
        if (not item.is_a("IfcElement") or not item.Representation or len(item.ContainedInStructure) != 1
                or item.ContainedInStructure[0].RelatingStructure.GlobalId != level.GlobalId):
            raise NeedReference("기준 요소의 형상 또는 층 관계를 확인할 수 없습니다.")
        mesh = Mesh(item)
        plan = project_xy(mesh.triangles)
        if plan.geom_type != "Polygon" or not plan.is_valid or plan.area <= 1e-10 or not closed_mesh(mesh):
            raise NeedReference("기준 요소의 폐합 형상 또는 평면 외곽이 불명확합니다.")
        plans.append(plan)
        if field == "above":
            top = cap(mesh, mesh.high[2])
            if top.area <= 1e-10:
                raise NeedReference("기준 요소의 수평 상단 접촉면을 확인할 수 없습니다.")
            tops.append(top)
            heights.append(float(mesh.high[2]))
    if field != "above":
        return plans[0]
    if max(heights) - min(heights) > BOUND:
        raise NeedReference("기준 요소들의 상단 높이가 서로 달라 하나의 기준면을 정할 수 없습니다.")
    return max(heights), unary_union(tops), unary_union(plans), len(heights)


def compare(item, shape, plan, closed, mass, spec, target, references):
    size, low = np.array(spec["size"]), np.array(spec["min"])
    middle = np.array([target.centroid.x, target.centroid.y, low[2] + size[2] / 2])
    tol = np.minimum(0.001, size * 0.01)
    circle = spec["shape"] == "circle"
    volume = (pi * (size[0] / 2)**2 if circle else target.area) * size[2]
    error = 0.015 if circle else 0.003
    correct_plan = (closed and target.symmetric_difference(plan).area <= target.area * error
                    and target.boundary.hausdorff_distance(plan.boundary) <= (0.0015 if circle else 0.001))
    if correct_plan and circle:
        hull = np.array(plan.convex_hull.exterior.coords)
        correct_plan = len(hull) > 12 and near(np.linalg.norm(hull - middle[:2], axis=1), size[0]/2, min(tol[:2]))
    facts = dict(**{"class": item.is_a() == spec["ifc_class"]}, size=near(shape.size, size, tol),
                 min=near(shape.low, low, tol), centroid=near(mass, middle, tol), prism=correct_plan,
                 volume=near(shape.volume, volume, volume * error))
    details = {}
    if "name" in spec:
        facts["name"] = item.Name == spec["name"]
    if "inside" in references:
        ref = references["inside"]
        facts["inside"] = ref.buffer(BOUND).covers(plan)
        details["outside_m2"] = round(plan.difference(ref).area, 8)
    if "footprint" in references:
        ref = references["footprint"]
        facts["footprint"] = (ref.buffer(BOUND).covers(plan) and plan.buffer(BOUND).covers(ref)
                              and ref.boundary.hausdorff_distance(plan.boundary) <= BOUND)
        details.update(uncovered_m2=round(ref.difference(plan).area, 8),
                       overhang_m2=round(plan.difference(ref).area, 8))
    if "above" in references:
        height, contact, projected, count = references["above"]
        gap = float(shape.low[2]) - height
        area = contact.intersection(plan).area
        facts["above"] = abs(gap) <= BOUND and area > 1e-9
        details.update(gap_m=round(gap, 7), support_top_m=round(height, 7),
                       support_count=count, xy_contact_m2=round(area, 8))
        if "footprint" in references:
            ref = references["footprint"]
            # Matching outer bounds is not a claim of continuous perimeter support.
            # Report unsupported edges and protruding supports separately.
            unsupported = ref.boundary.difference(contact.buffer(BOUND)).length
            details.update(unsupported_perimeter_m=round(unsupported, 7),
                           support_outside_m2=round(projected.difference(ref).area, 8),
                           support_bounds_m=rounded(np.array(projected.bounds)))
            facts["support_bounds"] = (near(projected.bounds, ref.bounds, BOUND)
                                       and near(contact.bounds, ref.bounds, BOUND)
                                       and ref.buffer(BOUND).covers(projected))
    return {k: bool(v) for k, v in facts.items()}, details


def protected_existing(original, candidate, new_ids):
    before, after = by_guid(original, "IfcRoot"), by_guid(candidate, "IfcRoot")
    if not before.keys() <= after.keys():
        return False
    for guid, old in before.items():
        new = after[guid]
        if old.is_a() != new.is_a():
            return False
        for i, value in enumerate(old):
            key = old.attribute_name(i)
            if old.is_a("IfcRelContainedInSpatialStructure") and key == "RelatedElements":
                old_ids = {elem.GlobalId for elem in value}
                current = {elem.GlobalId for elem in new[i]}
                if not old_ids <= current or not current - old_ids <= new_ids:
                    return False
            elif normalized(value) != normalized(new[i]):
                return False
    return True


def compare_additions(original, candidate, specs):
    before, after = by_guid(original, "IfcRoot"), by_guid(candidate, "IfcRoot")
    extra = [obj for guid, obj in after.items() if guid not in before]
    added = [obj for obj in extra if obj.is_a("IfcElement")]
    new_ids = {obj.GlobalId for obj in added}
    measurements.update(new_element_count=len(added), new_objects=[])
    check("exact_new_element_count", len(added) == len(specs))
    check("all_prior_rooted_objects_preserved", protected_existing(original, candidate, new_ids))
    check("new_rooted_entities_are_in_scope", all(obj in added or (
        obj.is_a("IfcRelContainedInSpatialStructure") and {p.GlobalId for p in obj.RelatedElements} <= new_ids
    ) for obj in extra))
    levels = original.by_type("IfcBuildingStorey")
    if len(levels) != 1:
        raise NeedReference("직접 포함할 기준 층이 하나로 정해지지 않았습니다.")
    level = levels[0]
    check("assigned_to_requested_storey", all(len(obj.ContainedInStructure) == 1 and
          obj.ContainedInStructure[0].RelatingStructure.GlobalId == level.GlobalId for obj in added))
    if not checks["exact_new_element_count"]:
        return
    cache, references, targets = {}, [], []
    for spec in specs:
        refs = {}
        for field in ("footprint", "inside", "above"):
            if field in spec:
                key = (field, spec[field])
                if key not in cache:
                    cache[key] = reference(original, level, spec[field], field)
                refs[field] = cache[key]
        if "footprint" in refs and "above" in refs:
            ref = refs["footprint"]
            if not ref.equals(box(*ref.bounds)):
                raise NeedReference("두 기준의 사각 외곽 일치를 확인하기에는 기준 형상이 불규칙합니다.")
        references.append(refs)
        targets.append(expected_plan(spec))
    shapes, comparisons = [], []
    for item in added:
        mesh = Mesh(item)
        shapes.append(mesh)
        plan, closed = prism(mesh)
        mass = centroid(mesh)
        comparisons.append([compare(item, mesh, plan, closed, mass, spec, target, refs)
                            for spec, target, refs in zip(specs, targets, references)])
        measurements["new_objects"].append(dict(
            guid=item.GlobalId, ifc_class=item.is_a(), name=str(item.Name or "")[:60], min_m=rounded(mesh.low),
            size_m=rounded(mesh.size), centroid_m=rounded(mass), volume_m3=round(float(mesh.volume), 9)))
    # Find a true bijection even when several items share the same class and dimensions.
    assigned = {}
    def assign(index, visited):
        for row, choices in enumerate(comparisons):
            if row in visited or not all(choices[index][0].values()):
                continue
            visited.add(row)
            if row not in assigned or assign(assigned[row], visited):
                assigned[row] = index
                return True
        return False

    for index in range(len(specs)):
        assign(index, set())
    check("one_to_one_class_dimension_shape_position_match", len(assigned) == len(specs))
    # Closest mismatches are diagnostic only. They never repair a failed pairing.
    for index in sorted(set(range(len(specs))) - set(assigned.values())):
        row = max(set(range(len(added))) - assigned.keys(),
                  key=lambda r: sum(comparisons[r][index][0].values()))
        assigned[row] = index
    for row, index in assigned.items():
        facts, details = comparisons[row][index]
        for key, value in facts.items():
            check(f"product_{index}_{key}", value)
        measurements["new_objects"][row].update(product_index=index, **details)
    check("new_envelopes_do_not_overlap", all(
        np.any(np.minimum(a.high,b.high) - np.maximum(a.low,b.low) <= 1e-6) for a,b in combinations(shapes,2)))


def verify_contract(spec_text, compressed):
    data = Path("/job/input.ifc").read_bytes()
    base = zlib.decompress(b64decode(compressed, validate=True))
    payload = json.loads(spec_text)
    rule = payload["rule"]
    unknown = []
    try:
        original = ifcopenshell.file.from_string(base.decode("utf-8-sig"))
        candidate = ifcopenshell.open("/job/input.ifc")
        check("changed_bytes", data != base)
        check("schema_preserved", original.schema_identifier == candidate.schema_identifier)
        measurements["length_unit_to_m"] = unit.calculate_unit_scale(candidate)
        check("units_preserved", near(unit.calculate_unit_scale(original), measurements["length_unit_to_m"], 1e-12))
        if rule["action"] == "add":
            compare_additions(original, candidate, rule["products"])
        elif rule["action"] == "transform":
            transform(original, candidate, payload["selected"], rule)
            if checks.get("selected_0_class"):
                target = original.by_guid(payload["selected"][0])
                check("selected_0_class", target.is_a() == rule["ifc_class"])
        else:
            check("supported_rule", False)
    except NeedReference as exc:
        check("unique_reference", False)
        unknown.append(str(exc))
    except Exception as exc:
        check("measurable_requirements", False)
        measurements["diagnostic"] = type(exc).__name__
    print(json.dumps(dict(checks=checks, measurements=measurements, unverified=unknown,
                          input_sha256=sha256(base).hexdigest(), candidate_sha256=sha256(data).hexdigest(),
                          rule_sha256=sha256(spec_text.encode()).hexdigest()), allow_nan=False, separators=(",", ":")))
    Path("/work/candidate.ifc").write_bytes(data)
