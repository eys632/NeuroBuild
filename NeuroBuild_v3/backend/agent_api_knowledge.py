"""Single-operation examples for the Phase 2 guest. All signatures come from that guest."""

from dataclasses import dataclass


@dataclass(frozen=True)
class Entry:
    name: str
    keywords: str
    usage: str
    example: str


ENTRIES = [
    Entry("ifcopenshell.open", "read load open input IFC 열기",
          "Read a STEP file into an editable IFC file object.", "model = ifcopenshell.open('/job/input.ifc')"),
    Entry("ifcopenshell.file.write", "save output candidate IFC 저장",
          "Serialize this file instance to a path. Returns None.", "model.write('/work/candidate.ifc')"),
    Entry("ifcopenshell.file.by_type", "class filter search entities lookup 종류 조회",
          "Return a list of instances; includes subtypes by default.", "items = model.by_type('IfcElement')"),
    Entry("ifcopenshell.file.by_guid", "id selection lookup GlobalId selected 선택",
          "Look up one IfcRoot by GlobalId in this file.", "item = model.by_guid(guid)"),
    Entry("ifcopenshell.file.create_entity", "primitive arbitrary IFC profile circle cylinder radius 원기둥 단면",
          "Create an entity by schema class and attributes; IFC length attributes use project units.",
          "profile = model.create_entity('IfcCircleProfileDef', ProfileType='AREA', Radius=radius_in_model_units)"),
    Entry("ifcopenshell.api.root.create_entity", "create classify product object furniture slab window wall IFC 객체 생성",
          "Create an IfcRoot subtype with GlobalId and schema defaults. Returns the new entity.",
          "element = ifcopenshell.api.root.create_entity(model, ifc_class=class_name, name=label)"),
    Entry("ifcopenshell.api.spatial.assign_container", "contain level storey spatial relationship 층 공간 관계",
          "Contain a list of physical products in an existing spatial structure. Returns the relationship or None.",
          "rel = ifcopenshell.api.spatial.assign_container(model, products=[element], relating_structure=storey)"),
    Entry("ifcopenshell.api.aggregate.assign_object", "aggregate decompose building spatial hierarchy 집합",
          "Aggregate parts under their parent. Returns the relationship or None.",
          "rel = ifcopenshell.api.aggregate.assign_object(model, products=[part], relating_object=whole)"),
    Entry("ifcopenshell.util.representation.get_context", "body model context representation geometry 문맥",
          "Find an existing representation context; returns a context or None.",
          "body = ifcopenshell.util.representation.get_context(model, 'Model', 'Body', 'MODEL_VIEW')"),
    Entry("ifcopenshell.api.geometry.assign_representation", "attach assign geometry mesh solid shape 표현 형상",
          "Associate an existing shape representation with a product. Returns None.",
          "ifcopenshell.api.geometry.assign_representation(model, product=element, representation=rep)"),
    Entry("ifcopenshell.api.geometry.add_wall_representation", "box cuboid rectangular solid prism wall 직육면체 벽체",
          "Make a rectangular extruded body with length along X, thickness along Y and height along Z, in metres.",
          "rep = ifcopenshell.api.geometry.add_wall_representation(model, context=body, length=dx, thickness=dy, height=dz)"),
    Entry("ifcopenshell.api.geometry.add_slab_representation", "polygon slab floor depth footprint polyline 바닥",
          "Extrude a 2D footprint in metres. Use a closed polyline and depth; returns a shape representation.",
          "rep = ifcopenshell.api.geometry.add_slab_representation(model, context=body, depth=h, polyline=closed_xy)"),
    Entry("ifcopenshell.api.geometry.add_profile_representation", "circle profile cylinder extrude round solid depth 원형 압출",
          "Extrude an existing IFC profile to depth in metres. Returns a shape representation.",
          "rep = ifcopenshell.api.geometry.add_profile_representation(model, context=body, profile=profile, depth=h)"),
    Entry("ifcopenshell.api.geometry.add_mesh_representation", "mesh vertices faces polyhedron triangles polygon 메시",
          "Provide vertices in metres and faces as indices, each nested per mesh item. Returns a shape representation.",
          "rep = ifcopenshell.api.geometry.add_mesh_representation(model, context=body, vertices=[points_xyz], faces=[face_loops])"),
    Entry("ifcopenshell.api.geometry.edit_object_placement", "position translate move rotate transform world matrix 이동 배치 회전",
          "Set an absolute project-world 4x4 transform. Rotation axes are columns; translation in metres if is_si=True.",
          "ifcopenshell.api.geometry.edit_object_placement(model, product=element, matrix=world_matrix, is_si=True)"),
    Entry("ifcopenshell.util.placement.get_local_placement", "existing transform world position location matrix placement 회전",
          "Read the composed 4x4 project-world placement; translation is in project units.",
          "matrix = ifcopenshell.util.placement.get_local_placement(element.ObjectPlacement)"),
    Entry("ifcopenshell.util.unit.calculate_unit_scale", "units metre millimetre convert 길이 단위",
          "Multiply a native IFC length by this factor to obtain metres.", "scale = ifcopenshell.util.unit.calculate_unit_scale(model)"),
    Entry("ifcopenshell.util.element.get_psets", "property IsExternal external wall interior evidence 외벽 내벽",
          "Read assigned property sets and values, including inherited ones by default. Returns a mapping.",
          "properties = ifcopenshell.util.element.get_psets(element, psets_only=True)"),
    Entry("ifcopenshell.api.feature.add_feature", "subtract cut void opening boolean feature relationship 개구부 뚫기",
          "Relate an existing feature to an existing element; a subtraction feature voids the host. Returns a relationship.",
          "rel = ifcopenshell.api.feature.add_feature(model, feature=feature, element=host)"),
    Entry("ifcopenshell.api.feature.add_filling", "fill opening window door relationship 창문 채움",
          "Assign an existing filling product to an opening. Returns IfcRelFillsElement.",
          "rel = ifcopenshell.api.feature.add_filling(model, opening=opening, element=filling)"),
    Entry("numpy.eye", "identity matrix transform 4x4 numpy 행렬",
          "Return a new identity matrix.", "matrix = numpy.eye(4)"),
    Entry("numpy.linspace", "sample range coordinates numpy points 배열",
          "Return evenly spaced samples.", "positions = numpy.linspace(start, stop, num=count)"),
    Entry("shapely.Point", "point planar geometry shapely 점",
          "Construct a planar point from coordinates.", "point = shapely.Point(x, y)"),
    Entry("shapely.buffer", "polygon planar offset collision footprint 원 버퍼",
          "Return a planar buffered geometry at distance in the same units as the input.",
          "buffered = shapely.buffer(geometry, distance)"),
    Entry("math.radians", "angle degrees radians 표준 각도",
          "Convert degrees to radians.", "angle = math.radians(degrees)"),
    Entry("math.cos", "cosine radians standard library 삼각함수",
          "Return cosine of an angle in radians.", "component = math.cos(angle)"),
]


def module_for(name: str) -> str:
    if name.startswith("ifcopenshell.file."):
        return "ifcopenshell"
    return name.rsplit(".", 1)[0]


def documentation(name: str) -> str:
    if name.startswith("ifcopenshell.api.") or name.startswith("ifcopenshell.util."):
        path = name.replace(".", "/") if name.startswith("ifcopenshell.api.") else module_for(name).replace(".", "/")
        return f"https://docs.ifcopenshell.org/autoapi/{path}/index.html"
    if name.startswith("ifcopenshell"):
        return "https://docs.ifcopenshell.org/autoapi/ifcopenshell/index.html"
    if name.startswith("numpy"):
        return f"https://numpy.org/doc/2.2/reference/generated/{name}.html"
    if name.startswith("shapely"):
        return f"https://shapely.readthedocs.io/en/2.1.2/reference/{name}.html"
    return "https://docs.python.org/3.12/library/math.html#" + name
