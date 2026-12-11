from collections import Counter
from math import cos, sin
from typing import Any
from uuid import NAMESPACE_URL, uuid5

import ifcopenshell
import ifcopenshell.api.aggregate
import ifcopenshell.api.context
import ifcopenshell.api.feature
import ifcopenshell.api.geometry
import ifcopenshell.api.project
import ifcopenshell.api.root
import ifcopenshell.api.spatial
import ifcopenshell.api.unit
import ifcopenshell.geom
import ifcopenshell.guid
import ifcopenshell.util.element
import ifcopenshell.util.placement
import ifcopenshell.util.representation
import ifcopenshell.util.unit
import numpy as np


COLORS = {
    "floor": "#d8ddde",
    "wall": "#c9d2d9",
    "furniture": "#748f80",
    "window": "#56b2d6",
    "element": "#a7b2be",
}
IFC_CLASSES = {"floor": "IfcSlab", "wall": "IfcWall", "furniture": "IfcFurniture"}
MAX_IMPORT_ELEMENTS = 300
MAX_IMPORT_COORDINATES = 450_000
MAX_IMPORT_INDICES = 300_000


def generate(name: str, objects: list[dict[str, Any]]) -> bytes:
    model = ifcopenshell.api.project.create_file(version="IFC4")
    project = ifcopenshell.api.root.create_entity(model, ifc_class="IfcProject", name=name)
    length = ifcopenshell.api.unit.add_si_unit(model, unit_type="LENGTHUNIT")
    area = ifcopenshell.api.unit.add_si_unit(model, unit_type="AREAUNIT")
    volume = ifcopenshell.api.unit.add_si_unit(model, unit_type="VOLUMEUNIT")
    ifcopenshell.api.unit.assign_unit(model, units=[length, area, volume])
    context = ifcopenshell.api.context.add_context(model, context_type="Model")
    body = ifcopenshell.api.context.add_context(
        model, context_type="Model", context_identifier="Body", target_view="MODEL_VIEW", parent=context
    )
    storey = project
    for ifc_class, label in (("IfcSite", "Site"), ("IfcBuilding", name), ("IfcBuildingStorey", "Level 01")):
        parent = storey
        storey = ifcopenshell.api.root.create_entity(model, ifc_class=ifc_class, name=label)
        ifcopenshell.api.aggregate.assign_object(model, products=[storey], relating_object=parent)
        ifcopenshell.api.geometry.edit_object_placement(model, product=storey)

    for obj in objects:
        element = ifcopenshell.api.root.create_entity(model, ifc_class=IFC_CLASSES[obj["kind"]], name=obj["name"])
        element.GlobalId = obj["id"]
        ifcopenshell.api.spatial.assign_container(model, products=[element], relating_structure=storey)
        placement = np.eye(4)
        width, depth, height = obj["width"], obj["depth"], obj["height"]
        placement[:3, 3] = (obj["x"] - width / 2, obj["y"] - depth / 2, obj["z"])
        ifcopenshell.api.geometry.edit_object_placement(model, product=element, matrix=placement, is_si=True)
        # All concept objects have simple rectangular solids, including the placeholder furniture.
        representation = ifcopenshell.api.geometry.add_wall_representation(
            model, context=body, length=width, thickness=depth, height=height
        )
        ifcopenshell.api.geometry.assign_representation(model, product=element, representation=representation)
    return model.to_string().encode("utf-8")


def _parse(content: bytes) -> ifcopenshell.file:
    try:
        source = content.decode("utf-8-sig").lstrip()
        if not source.startswith("ISO-10303-21;"):
            raise ValueError("STEP 헤더가 없습니다.")
        model = ifcopenshell.file.from_string(source)
        if not model.by_type("IfcProject"):
            raise ValueError("IfcProject가 없습니다.")
        return model
    except (UnicodeError, RuntimeError, ValueError) as error:
        raise ValueError("지원되는 STEP IFC 파일을 읽을 수 없습니다.") from error


def _kind(entity: Any) -> str:
    if entity.is_a("IfcWall"):
        return "wall"
    if entity.is_a("IfcSlab"):
        return "floor"
    if entity.is_a("IfcFurnishingElement"):
        return "furniture"
    if entity.is_a("IfcWindow"):
        return "window"
    return "element"


def _movable(entity: Any) -> bool:
    placement = entity.ObjectPlacement
    return bool(
        entity.is_a("IfcFurnishingElement")
        and placement
        and placement.is_a("IfcLocalPlacement")
        and not placement.ReferencedByPlacements
        and not entity.IsDecomposedBy
        and not getattr(entity, "IsNestedBy", ())
        and not getattr(entity, "HasOpenings", ())
    )


def _triangles(settings, entity: Any) -> tuple[np.ndarray, list[int]]:
    shape = ifcopenshell.geom.create_shape(settings, entity)
    vertices = np.asarray(shape.geometry.verts, dtype=float).reshape(-1, 3)
    indices = list(shape.geometry.faces)
    if not len(vertices) or not indices or not np.all(np.isfinite(vertices)):
        raise ValueError("표시 가능한 삼각형 형상이 없습니다.")
    return vertices, indices


def extract(content: bytes) -> tuple[list[dict[str, Any]], list[str]]:
    model = _parse(content)
    settings = ifcopenshell.geom.settings()
    settings.set("use-world-coords", True)
    products = [
        entity for entity in model.by_type("IfcElement")
        if entity.Representation and not entity.is_a("IfcFeatureElement") and not entity.is_a("IfcVirtualElement")
    ]
    if len(products) > MAX_IMPORT_ELEMENTS:
        raise ValueError(f"초기 뷰어에서는 형상이 있는 IFC 요소를 최대 {MAX_IMPORT_ELEMENTS}개까지 불러올 수 있습니다.")
    objects = []
    total_coordinates = total_indices = skipped = 0
    ids = Counter(entity.GlobalId for entity in model.by_type("IfcRoot"))
    for entity in products:
        try:
            vertices, indices = _triangles(settings, entity)
        except (RuntimeError, ValueError):
            skipped += 1
            continue
        if not entity.GlobalId or ids[entity.GlobalId] != 1:
            raise ValueError("누락되었거나 중복된 IFC 객체 GlobalId가 있습니다.")
        total_coordinates += vertices.size
        total_indices += len(indices)
        if total_coordinates > MAX_IMPORT_COORDINATES or total_indices > MAX_IMPORT_INDICES:
            raise ValueError("IFC 도면이 초기 뷰어의 형상 처리 한도를 초과합니다.")
        low, high = vertices.min(axis=0), vertices.max(axis=0)
        width, depth, height = (high - low).tolist()
        center = np.array([(low[0] + high[0]) / 2, (low[1] + high[1]) / 2, low[2]])
        kind = _kind(entity)
        objects.append({
            "id": entity.GlobalId, "name": entity.Name or entity.is_a(), "kind": kind,
            "x": float(center[0]), "y": float(center[1]), "z": float(center[2]),
            "width": width, "depth": depth, "height": height, "rotation": 0,
            "color": COLORS[kind], "movable": _movable(entity),
            "mesh": {"vertices": (vertices - center).round(6).ravel().tolist(), "indices": indices},
        })
    if products and not objects:
        raise ValueError("뷰어에서 표시할 수 있는 IFC 요소가 없습니다.")
    warnings = [f"뷰어에서 변환하지 못한 IFC 요소 {skipped}개가 있습니다. 다운로드 파일에는 유지됩니다."] if skipped else []
    return objects, warnings


def move(content: bytes, object_id: str, dx: float, dy: float) -> bytes:
    model = _parse(content)
    try:
        entity = model.by_guid(object_id)
    except RuntimeError as error:
        raise ValueError("IFC에서 이동할 객체를 찾을 수 없습니다.") from error
    if not entity or not _movable(entity):
        raise ValueError("이 IFC 객체의 배치는 이동할 수 없습니다.")
    placement = ifcopenshell.util.placement.get_local_placement(entity.ObjectPlacement)
    placement[:3, 3] *= ifcopenshell.util.unit.calculate_unit_scale(model)
    placement[:2, 3] += (dx, dy)
    ifcopenshell.api.geometry.edit_object_placement(model, product=entity, matrix=placement, is_si=True)
    return model.to_string().encode("utf-8")


def _rotation(angle: float) -> np.ndarray:
    return np.asarray(((cos(angle), -sin(angle), 0), (sin(angle), cos(angle), 0), (0, 0, 1)))


def _window_placement(model, entity, window: dict[str, Any], depth: float) -> None:
    placement = np.eye(4)
    placement[:3, :3] = _rotation(window["rotation"])
    center = np.array((window["x"], window["y"], window["z"]))
    placement[:3, 3] = center - placement[:3, :3] @ (window["width"] / 2, depth / 2, 0)
    ifcopenshell.api.geometry.edit_object_placement(model, product=entity, matrix=placement, is_si=True)


def add_windows(
    content: bytes, wall_windows: list[tuple[dict[str, Any], dict[str, Any]]],
) -> tuple[bytes, dict[str, dict]]:
    model = _parse(content)
    body = ifcopenshell.util.representation.get_context(model, "Model", "Body", "MODEL_VIEW")
    if not body or model.schema != "IFC4":
        raise ValueError("창문을 추가할 IFC4 본체 형상 컨텍스트가 없습니다.")
    unit_scale = ifcopenshell.util.unit.calculate_unit_scale(model)
    settings = ifcopenshell.geom.settings()
    settings.set("use-world-coords", True)
    meshes = {}
    for wall_data, window_data in wall_windows:
        wall = model.by_guid(wall_data["id"])
        if not wall or not wall.is_a("IfcWall") or wall.HasOpenings:
            raise ValueError("개구부가 없는 외벽을 확인할 수 없습니다.")
        storey = ifcopenshell.util.element.get_container(wall)
        if storey is None:
            raise ValueError("외벽이 속한 층을 확인할 수 없습니다.")
        width, height, depth = (window_data[key] for key in ("width", "height", "depth"))
        cutting_depth = min(wall_data["width"], wall_data["depth"]) + 0.02
        opening = ifcopenshell.api.root.create_entity(
            model, ifc_class="IfcOpeningElement", predefined_type="OPENING", name=window_data["name"] + " 개구부",
        )
        opening.GlobalId = ifcopenshell.guid.compress(uuid5(NAMESPACE_URL, window_data["id"] + "/opening").hex)
        cut = ifcopenshell.api.geometry.add_wall_representation(
            model, context=body, length=width, height=height, thickness=cutting_depth,
        )
        ifcopenshell.api.geometry.assign_representation(model, product=opening, representation=cut)
        _window_placement(model, opening, window_data, cutting_depth)
        ifcopenshell.api.feature.add_feature(model, feature=opening, element=wall)

        window = ifcopenshell.api.root.create_entity(
            model, ifc_class="IfcWindow", predefined_type="WINDOW", name=window_data["name"],
        )
        window.GlobalId = window_data["id"]
        window.OverallWidth = width / unit_scale
        window.OverallHeight = height / unit_scale
        window.PartitioningType = "SINGLE_PANEL"
        ifcopenshell.api.spatial.assign_container(model, products=[window], relating_structure=storey)
        window_shape = ifcopenshell.api.geometry.add_window_representation(
            model, context=body, overall_width=window.OverallWidth, overall_height=window.OverallHeight,
            lining_properties={"LiningDepth": depth / unit_scale, "LiningOffset": 0},
        )
        ifcopenshell.api.geometry.assign_representation(model, product=window, representation=window_shape)
        ifcopenshell.api.feature.add_filling(model, opening=opening, element=window)
        _window_placement(model, window, window_data, depth)

        for product, obj in ((wall, wall_data), (window, window_data)):
            vertices, indices = _triangles(settings, product)
            center = (obj["x"], obj["y"], obj["z"])
            local_vertices = (vertices - center) @ _rotation(obj.get("rotation", 0))
            meshes[obj["id"]] = {"vertices": local_vertices.round(6).ravel().tolist(), "indices": indices}
    return model.to_string().encode("utf-8"), meshes
