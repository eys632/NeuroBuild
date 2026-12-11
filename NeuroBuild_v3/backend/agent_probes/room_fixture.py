"""Reviewed synthetic input builder. Executed inside the Phase 1 VM only."""

from uuid import NAMESPACE_URL, uuid5

import ifcopenshell.api.aggregate as aggregate
import ifcopenshell.api.context as context
import ifcopenshell.api.geometry as geometry
import ifcopenshell.api.project as project
import ifcopenshell.api.pset as pset
import ifcopenshell.api.root as root
import ifcopenshell.api.spatial as spatial
import ifcopenshell.api.unit as unit
import ifcopenshell.guid
import numpy as np


model = project.create_file(version="IFC4")
parent = root.create_entity(model, ifc_class="IfcProject", name="Synthetic evaluation room")
unit.assign_unit(model, units=[unit.add_si_unit(model, unit_type=t)
                               for t in ("LENGTHUNIT", "AREAUNIT", "VOLUMEUNIT")])
ctx = context.add_context(model, context_type="Model")
body = context.add_context(model, context_type="Model", context_identifier="Body",
                           target_view="MODEL_VIEW", parent=ctx)
for cls, name in (("IfcSite", "Test site"), ("IfcBuilding", "Test building"), ("IfcBuildingStorey", "Ground")):
    element = root.create_entity(model, ifc_class=cls, name=name)
    aggregate.assign_object(model, products=[element], relating_object=parent)
    geometry.edit_object_placement(model, product=element)
    parent = element
storey = parent


def solid(cls, name, origin, vx, length, depth, height):
    obj = root.create_entity(model, ifc_class=cls, name=name)
    spatial.assign_container(model, products=[obj], relating_structure=storey)
    matrix = np.eye(4)
    matrix[:2, 0] = vx
    matrix[:2, 1] = [-vx[1], vx[0]]
    matrix[:3, 3] = origin
    geometry.edit_object_placement(model, product=obj, matrix=matrix, is_si=True)
    rep = geometry.add_wall_representation(model, context=body, length=length, thickness=depth, height=height)
    geometry.assign_representation(model, product=obj, representation=rep)
    return obj


solid("IfcSlab", "Room footprint", (0, 0, -0.2), (1, 0), 10, 8, 0.2)
for name, origin, vx, length, external in (
    ("South", (0, 0, 0), (1, 0), 10, True),
    ("East", (10, 0.2, 0), (0, 1), 7.6, True),
    ("North", (10, 8, 0), (-1, 0), 10, True),
    ("West", (0, 7.8, 0), (0, -1), 7.6, True),
    ("Partition", (1, 7.0, 0), (1, 0), 8, False),
):
    wall = solid("IfcWall", name, origin, vx, length, 0.2, 3)
    properties = pset.add_pset(model, product=wall, name="Pset_WallCommon")
    pset.edit_pset(model, pset=properties, properties={"IsExternal": external})

# Stable IDs and set ordering let the same revision be reconstructed offline.
for entity in model.by_type("IfcRoot"):
    entity.GlobalId = ifcopenshell.guid.compress(uuid5(NAMESPACE_URL, f"urn:neurobuild:eval-room:1:{entity.id()}").hex)
for relation in model.by_type("IfcRelContainedInSpatialStructure"):
    relation.RelatedElements = sorted(relation.RelatedElements, key=lambda e: e.id())
for assignment in model.by_type("IfcUnitAssignment"):
    assignment.Units = sorted(assignment.Units, key=lambda e: e.id())
model.header.file_name.time_stamp = "2026-12-12T00:00:00Z"
model.write("/work/candidate.ifc")
