"""Developer-owned query program. The host sends this source to the isolated worker."""

import ast
from collections import Counter
import hashlib
import importlib
import inspect
import json
import platform
from pathlib import Path

import ifcopenshell
import ifcopenshell.geom
import ifcopenshell.util.element as element_util
import ifcopenshell.util.placement as placement_util
import ifcopenshell.util.unit as unit_util
import numpy as np
import shapely


def label(value):
    if value is None:
        return None
    return "".join(c for c in str(value) if c.isprintable())[:120]


def ref(entity):
    return {"global_id": entity.GlobalId, "ifc_class": entity.is_a(), "name": label(entity.Name)}


def as_list(value):
    return np.round(np.asarray(value, dtype=float), 7).tolist()


def coordinates(axis, attr):
    direction = getattr(axis, attr, None)
    return as_list(direction.DirectionRatios) if direction else None


def summary(model, scale, selected):
    project = model.by_type("IfcProject")[0]
    units = [
        {"kind": label(getattr(u, "UnitType", None)), "type": u.is_a(), "name": label(getattr(u, "Name", None)),
         "prefix": label(getattr(u, "Prefix", None))}
        for u in getattr(project.UnitsInContext, "Units", ())[:24]
    ]
    contexts = []
    for ctx in (project.RepresentationContexts or ())[:8]:
        wcs = getattr(ctx, "WorldCoordinateSystem", None)
        north = getattr(ctx, "TrueNorth", None)
        contexts.append({"type": label(getattr(ctx, "ContextType", None)),
                         "origin_project_units": as_list(wcs.Location.Coordinates) if wcs else None,
                         "z_axis": coordinates(wcs, "Axis"), "x_axis": coordinates(wcs, "RefDirection"),
                         "true_north": as_list(north.DirectionRatios) if north else None})
    operations = []
    if model.schema != "IFC2X3":
        for op in model.by_type("IfcCoordinateOperation")[:8]:
            operations.append({"type": op.is_a(), "target_crs": label(getattr(op.TargetCRS, "Name", None)),
                               **{k: getattr(op, k, None) for k in
                                  ("Eastings", "Northings", "OrthogonalHeight", "XAxisAbscissa", "XAxisOrdinate", "Scale")}})
    levels = model.by_type("IfcBuildingStorey")
    chosen = []
    for guid in selected:
        selected_item = model.by_guid(guid)
        chosen.append(ref(selected_item))
    product_counts = Counter(e.is_a() for e in model.by_type("IfcProduct"))
    return {"schema": model.schema_identifier, "project": ref(project), "length_unit_to_m": scale,
            "units": units, "coordinate_contexts": contexts, "coordinate_operations": operations,
            "storey_count": len(levels), "storeys": [
                {**ref(s), "elevation_m": None if s.Elevation is None else s.Elevation * scale}
                for s in levels[:16]], "product_counts": dict(product_counts.most_common(64)),
            "selected": chosen}


def external_evidence(item):
    evidence = {}
    if item.is_a("IfcWall"):
        value = element_util.get_pset(item, "Pset_WallCommon", "IsExternal")
        if isinstance(value, bool):
            evidence["Pset_WallCommon.IsExternal"] = value
        boundaries = {str(b.InternalOrExternalBoundary) for b in getattr(item, "ProvidesBoundaries", ())
                      if b.InternalOrExternalBoundary}
        if boundaries:
            evidence["IfcRelSpaceBoundary.InternalOrExternalBoundary"] = sorted(boundaries)[:8]
    return evidence


def detail(item, scale):
    matrix = None
    placement = getattr(item, "ObjectPlacement", None)
    if placement and placement.is_a("IfcLocalPlacement"):
        matrix = placement_util.get_local_placement(placement)
        matrix[:3, 3] *= scale
    bounds = None
    mesh_status = "no_representation"
    if getattr(item, "Representation", None):
        settings = ifcopenshell.geom.settings()
        settings.set("use-world-coords", True)
        try:
            shape = ifcopenshell.geom.create_shape(settings, item)
            verts = np.asarray(shape.geometry.verts, dtype=float).reshape(-1, 3)
            low, high = verts.min(axis=0), verts.max(axis=0)
            bounds = {"min": as_list(low), "max": as_list(high), "size": as_list(high - low)}
            mesh_status = "computed"
        except (RuntimeError, ValueError):
            mesh_status = "unavailable"
    connections = []
    mappings = (("ContainedInStructure", "RelatingStructure"), ("Decomposes", "RelatingObject"),
                ("HasOpenings", "RelatedOpeningElement"), ("VoidsElements", "RelatingBuildingElement"),
                ("FillsVoids", "RelatingOpeningElement"), ("HasFillings", "RelatedBuildingElement"))
    relation_count = 0
    for inverse, other in mappings:
        relations = getattr(item, inverse, ())
        relation_count += len(relations)
        for rel in relations[:max(0, 24 - len(connections))]:
            connections.append({"relation": rel.is_a(), "relation_id": rel.GlobalId,
                                "other": ref(getattr(rel, other))})
    return {**ref(item), "predefined_type": label(getattr(item, "PredefinedType", None)),
            "external_evidence": external_evidence(item), "relationships": connections,
            "relationship_count": relation_count, "derived_world_matrix_m": as_list(matrix) if matrix is not None else None,
            "derived_bounds_m": bounds, "mesh_status": mesh_status}


def objects(model, args):
    cls, opt = args["ifc_class"], args["name_contains"].casefold()
    try:
        entities = model.by_type(cls)
    except RuntimeError:
        return {"total": 0, "objects": [], "class_exists": False, "next_offset": None}
    matches = [item for item in entities if item.is_a("IfcRoot") and
               (not opt or opt in str(getattr(item, "Name", "") or "").casefold())]
    offset, limit = args["offset"], args["limit"]
    rows = []
    for item in matches[offset:offset + limit]:
        row = ref(item)
        evidence = external_evidence(item)
        if evidence:
            row["external_evidence"] = evidence
        rows.append(row)
    return {"total": len(matches), "objects": rows, "class_exists": True,
            "next_offset": offset + limit if offset + limit < len(matches) else None}


def api_knowledge(entries):
    rows = {}
    for name, module, snippet in entries:
        # Only host-owned catalogue entries are supplied. A model query is never an import target.
        target = importlib.import_module(module)
        for attr in name[len(module) + 1:].split("."):
            target = getattr(target, attr)
        signature = inspect.signature(target)
        call_node = next(n for n in ast.walk(ast.parse(snippet)) if isinstance(n, ast.Call))
        args = [None] * len(call_node.args)
        if name.startswith("ifcopenshell.file."):
            args.insert(0, None)  # Method examples use a bound model instance.
        signature.bind(*args, **{k.arg: None for k in call_node.keywords})
        params = [p.replace(annotation=inspect.Parameter.empty) for p in signature.parameters.values()]
        # Annotations from the compiled bindings are too verbose for a small model's context window.
        rows[name] = str(signature.replace(parameters=params, return_annotation=inspect.Signature.empty))
    return {"versions": {"python": platform.python_version(), "ifcopenshell": ifcopenshell.version,
                         "numpy": np.__version__, "shapely": shapely.__version__}, "signatures": rows}


def execute(request):
    original = Path("/job/input.ifc").read_bytes()
    if hashlib.sha256(original).hexdigest() != request["input_sha256"]:
        raise ValueError("Input revision digest differs")
    name, args = request["name"], request["arguments"]
    if name == "api_knowledge":
        data = api_knowledge(args["entries"])
    else:
        model = ifcopenshell.open("/job/input.ifc", readonly=True)
        scale = unit_util.calculate_unit_scale(model)
        if name == "inspect_model":
            data = summary(model, scale, args["selected"])
        elif name == "query_objects":
            data = objects(model, args)
        elif name == "inspect_object":
            try:
                item = model.by_guid(args["global_id"])
            except RuntimeError:
                item = None
            data = {"found": bool(item), "object": detail(item, scale) if item else None}
        else:
            raise ValueError("Unrecognized inspection")
    Path("/work/candidate.ifc").write_bytes(original)
    print(json.dumps({"name": name, "input_sha256": request["input_sha256"], "data": data},
                     ensure_ascii=True, allow_nan=False, separators=(",", ":")))
