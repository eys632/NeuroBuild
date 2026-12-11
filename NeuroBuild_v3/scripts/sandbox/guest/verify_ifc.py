"""Independent IFC schema/geometry check run by a separate guest service account."""

import json
import re
import sys
from pathlib import Path

import ifcopenshell
import ifcopenshell.geom
import ifcopenshell.validate
import numpy as np


MAX_IFC = 16 * 1024 * 1024
MAX_OBJECTS = 300
MAX_COORDINATES = 450_000
MAX_INDICES = 300_000
GLOBAL_ID = re.compile(r"^[0-3][0-9A-Za-z_$]{21}$")
CLASSES = (
    ("IfcWall", "wall", "#c9d2d9"),
    ("IfcSlab", "floor", "#d8ddde"),
    ("IfcFurnishingElement", "furniture", "#748f80"),
    ("IfcWindow", "window", "#56b2d6"),
)


def inspect_ifc(path):
    if not 0 < path.stat().st_size <= MAX_IFC:
        raise ValueError("IFC size is outside the verification limit")
    source = path.read_bytes().removeprefix(b"\xef\xbb\xbf").strip()
    if not source.startswith(b"ISO-10303-21;") or not source.endswith(b"END-ISO-10303-21;"):
        raise ValueError("Candidate is not a complete IFC STEP document")

    logger = ifcopenshell.validate.json_logger()
    ifcopenshell.validate.validate(str(path), logger)
    issues = [
        entry["message"] for entry in logger.statements
        if entry["level"].lower() in {"error", "critical", "fatal"}
    ]
    if issues:
        raise ValueError(f"IFC validation found {len(issues)} error(s): {issues[0][:360]}")
    model = ifcopenshell.open(str(path), readonly=True)
    if len(model.by_type("IfcProject")) != 1:
        raise ValueError("The candidate must contain one IfcProject")
    seen = set()
    for item in model.by_type("IfcRoot"):
        identifier = item.GlobalId
        if not isinstance(identifier, str) or not GLOBAL_ID.fullmatch(identifier) or identifier in seen:
            raise ValueError("IFC root objects must have valid, unique GlobalIds")
        seen.add(identifier)

    settings = ifcopenshell.geom.settings()
    settings.set("use-world-coords", True)
    products = [
        product for product in model.by_type("IfcProduct")
        if product.Representation and not product.is_a("IfcFeatureElement")
        and not product.is_a("IfcVirtualElement") and not product.is_a("IfcSpatialElement")
    ]
    if not 0 < len(products) <= MAX_OBJECTS:
        raise ValueError("Viewer verification requires between 1 and 300 represented products")

    objects = []
    coordinates = 0
    index_count = 0
    skipped = 0
    for product in products:
        try:
            shape = ifcopenshell.geom.create_shape(settings, product)
            vertices = np.asarray(shape.geometry.verts, dtype=float).reshape(-1, 3)
            indices = list(shape.geometry.faces)
        except (RuntimeError, ValueError):
            skipped += 1
            continue
        if not len(vertices) or len(indices) < 3:
            skipped += 1
            continue
        if (
            not np.all(np.isfinite(vertices)) or np.max(np.abs(vertices)) > 1e8
            or len(indices) % 3 or min(indices) < 0 or max(indices) >= len(vertices)
        ):
            raise ValueError("A candidate mesh has invalid coordinates or triangle indices")
        coordinates += vertices.size
        index_count += len(indices)
        if coordinates > MAX_COORDINATES or index_count > MAX_INDICES:
            raise ValueError("Candidate exceeds the bounded viewer scene size")
        low, high = vertices.min(axis=0), vertices.max(axis=0)
        center = np.array(((low[0] + high[0]) / 2, (low[1] + high[1]) / 2, low[2]))
        kind, color = next(
            ((kind, color) for entity, kind, color in CLASSES if product.is_a(entity)),
            ("element", "#a7b2be"),
        )
        name = "".join(character for character in (product.Name or product.is_a()) if character.isprintable())
        x, y, z = center.tolist()
        width, depth, height = (high - low).tolist()
        objects.append({
            "id": product.GlobalId,
            "name": name[:160] or product.is_a(),
            "kind": kind,
            "x": x,
            "y": y,
            "z": z,
            "width": width,
            "depth": depth,
            "height": height,
            "rotation": 0,
            "color": color,
            "movable": False,
            "mesh": {"vertices": (vertices - center).round(6).ravel().tolist(), "indices": indices},
        })
    if not objects:
        raise ValueError("No renderable triangle mesh could be verified")
    warnings = [f"{skipped} represented product(s) could not be tessellated."] if skipped else []
    return {"objects": objects, "warnings": warnings}


if __name__ == "__main__":
    try:
        view = inspect_ifc(Path(sys.argv[1]))
        print(json.dumps(view, ensure_ascii=False, allow_nan=False, separators=(",", ":")))
    except (IndexError, OSError, RuntimeError, ValueError) as error:
        print(str(error)[:1000], file=sys.stderr)
        sys.exit(1)
