"""Synthetic oracle controls, never part of a model request or a user job."""

import ifcopenshell
import ifcopenshell.api.geometry as geom
import ifcopenshell.api.group as groups
import ifcopenshell.api.pset as props
import ifcopenshell.api.root as root
import ifcopenshell.api.spatial as spatial
import ifcopenshell.util.placement as placement
import ifcopenshell.util.representation as representation
import ifcopenshell.util.unit as unit
import numpy as np


def control(action):
    model = ifcopenshell.open("/job/input.ifc")
    scale = unit.calculate_unit_scale(model)
    floor = model.by_type("IfcBuildingStorey")[0]
    body = representation.get_context(model, "Model", "Body", "MODEL_VIEW")
    if action in ("pose", "unrelated", "unit_error"):
        obj = model.by_type("IfcColumn")[0]
        xyz = placement.get_local_placement(obj.ObjectPlacement)
        if action != "unit_error":
            xyz[:3, 3] *= scale
        xyz[:3, 3] += [0.25, 0.125, 0]
        xyz[:2, :2] = [[0, 1], [-1, 0]]
        geom.edit_object_placement(model, product=obj, matrix=xyz)
        obj.Name = "Test post"
        if action == "unrelated":
            model.by_type("IfcWall")[0].Name = "Unrequested side effect"
    else:
        items = []
        for index in range(2):
            obj = root.create_entity(model, ifc_class="IfcWall")
            spatial.assign_container(model, products=[obj], relating_structure=floor)
            xyz = np.eye(4)
            xyz[:3, 3] = [1.2, 2 + (0.05 if action == "overlap" else 1) * index, 0.5]
            geom.edit_object_placement(model, product=obj, matrix=xyz)
            if index == 0:
                shape = geom.add_slab_representation(model, context=body, depth=0.45,
                    polyline=[(0.0, 0.0), (0.6, 0.0), (0.3, 0.4), (0.0, 0.0)])
            else:
                circle = model.create_entity("IfcCircleProfileDef", ProfileType="AREA", Radius=0.3 / scale)
                shape = geom.add_profile_representation(model, context=body, profile=circle, depth=0.45)
            geom.assign_representation(model, product=obj, representation=shape)
            common = props.add_pset(model, product=obj, name="Pset_WallCommon")
            props.edit_pset(model, pset=common, properties={"IsExternal": False})
            items.append(obj)
        if action != "missing_group":
            group = groups.add_group(model, name="Calibration")
            groups.assign_group(model, products=items, group=group)
    model.write("/work/candidate.ifc")
