"""Guest-only transformation of a verified synthetic millimetre input. No proposal code."""
import ifcopenshell.api.geometry as geometry
model=ifcopenshell.open("/job/input.ifc")
scale=unit.calculate_unit_scale(model)
if scale != .001:
    raise ValueError("millimetre source required")
for key,(x,y,z) in layout.items():
    obj=model.by_guid(key)
    mesh=Mesh(obj)
    pose,_=pose_and_vertices(obj,scale)
    pose[:3,3]+=np.array([x,y,z])-np.array([*mesh.center[:2],mesh.low[2]])
    geometry.edit_object_placement(model,product=obj,matrix=pose,is_si=True)
model.write("/work/candidate.ifc")
