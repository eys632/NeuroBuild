"""Guest-verified documentation and linking of an immutable workspace library."""
from pathlib import Path
import json

from . import sandbox_runner as sandbox
from .code_agent import digest


LIBRARY = Path(__file__).with_name("agent_probes").joinpath("bimkit.py").read_text(encoding="utf-8")
LIBRARY_HASH = digest(LIBRARY.encode())
PROBE = '''
from pathlib import Path
import inspect
import json
from bimkit import Scene, pose
data = Path("/job/input.ifc").read_bytes()
model = ifcopenshell.open("/job/input.ifc", readonly=True)
scene = Scene(model)
members = {"pose":pose,"Scene":Scene}
members.update({"Scene."+k:v for k,v in vars(Scene).items() if not k.startswith("_")})
api = {key:str(inspect.signature(val))+" "+str(inspect.getdoc(val) or val.__init__.__doc__)
       for key,val in members.items()}
objects = []
scene_corners = []
elements = model.by_type("IfcElement")
for obj in elements[:max_elements]:
    if not obj.Representation:
        continue
    low, high = scene.bounds(obj)
    corners = np.array([[x,y,z,1.] for x in [low[0],high[0]] for y in [low[1],high[1]] for z in [low[2],high[2]]])
    if survey:
        start, end = scene.bounds(obj, world=True)
        scene_corners.extend((start, end))
    else:
        scene_corners.extend((corners @ scene.world(obj).T)[:, :3])
    objects.append({"id":obj.GlobalId, "type":obj.is_a(), "local_min":low.round(6).tolist(),
        "local_max":high.round(6).tolist(), "world":scene.world(obj).round(7).tolist(),
        "openings":len(getattr(obj,"HasOpenings",()))})
    if survey:
        objects[-1].update(world_min=start.round(6).tolist(),world_max=end.round(6).tolist())
schema = ifcopenshell.ifcopenshell_wrapper.schema_by_name(model.schema)
entities = {}
for key in requested:
    try:
        decl = schema.declaration_by_name(key)
        entities[key] = [a.name() for a in decl.all_attributes()][:24]
    except (RuntimeError,AttributeError):
        entities[key] = None
extent = None
if scene_corners:
    extent = dict(world_min=np.min(scene_corners,axis=0).round(6).tolist(),
                  world_max=np.max(scene_corners,axis=0).round(6).tolist(),
                  partial=len(elements) > max_elements or (survey and len(objects)!=len(elements)))
catalogue = {"api":api,"objects":objects,"attributes":entities,"version":ifcopenshell.version,
             "aggregate_bounds_m":extent}
if survey:
    def concrete(decl):
        if not decl.is_abstract():
            yield decl.name()
        for child in decl.subtypes():
            yield from concrete(child)
    catalogue["occurrences"] = sorted(concrete(schema.declaration_by_name("IfcElement")))
print(json.dumps(catalogue, allow_nan=False,separators=(",",":")))
Path("/work/candidate.ifc").write_bytes(data)
'''


def inspect(case, classes, *, survey=False):
    import re
    names = sorted(set(classes))
    if len(names)>16 or not all(re.fullmatch("Ifc[A-Za-z0-9]{1,70}", s) for s in names):
        raise ValueError("Invalid introspection scope")
    limit = 48 if survey else 12
    source = (LIBRARY + "\nrequested = " + repr(names) +
              f"\nsurvey = {survey!r}\nmax_elements = {limit}\n" + PROBE)
    run = sandbox.run_code(source,case["input_ifc"])
    if run["status"] != "succeeded" or run["verification"]["status"] != "passed":
        raise RuntimeError((run["stderr"] or run["error"] or run["status"])[-700:])
    if sandbox.read_artifact(run["job_id"],"candidate.ifc") != case["input_ifc"]:
        raise ValueError("Guest catalogue did not preserve input")
    data = json.loads(run["stdout"])
    if (data.get("version")!="0.8.4" or len(data["objects"])>limit or set(data["attributes"])!=set(names)
            or not all(isinstance(v,str) and len(v)<480 for v in data["api"].values())):
        raise ValueError("Malformed guest reference")
    return dict(data,probe=run["job_id"],library_sha256=LIBRARY_HASH)


GUIDE = """
The worker links a documented local library in front of your independent program. Use:
import ifcopenshell
import numpy as np
from bimkit import Scene, pose
model = ifcopenshell.open('/job/input.ifc')
s = Scene(model)
These are isolated API examples, not a script. Compose your own calls.
- model.by_guid(global_id) -> existing product. model.by_type(ifc_class) -> list.
- s.box(dx,dy,dz) -> shape with MIN corner at origin. s.extrude(s.disk(radius),height) -> shape on Z axis.
- s.product(ifc_class,name,shape,pose(x,y,z)) -> a new placed product. Furniture can be IfcFurniture.
- pose(x,y,z) is ALREADY an absolute WORLD position. Never premultiply a world pose by a level or project transform.
- s.world(obj) @ pose(x,y,z) is ONLY for offsets relative to an object's LOCAL axes. For a world displacement use matrix[:3,3] += delta.
- Prefer s.rotated(matrix, angle_deg) and s.translated(matrix, dx, dy, dz) on an existing pose. Both return new matrices for s.place.
- Incremental motions preserve existing placement. Never replace the translation by the displacement or add the old angle to a rotation increment.
- Storey membership does not follow elevation. With named levels pass container=s.level(name) explicitly.
- Keep one existing occurrence for an edit. Change a simple attribute directly on that entity; never clone or replace it.
- Use s.set_property ONLY for Pset fields; Name and Description are native entity attributes.
- For world XY vertices prefer the two outputs: shape, matrix = s.prism(xy, z_min, z_max). Use that matrix unchanged in product.
- For a local profile extruded upwards, Z translation is the BOTTOM (no half height). Only use polygon for LOCAL points. Never add XY twice.
- Collect members in a normal Python list before making any group. Finish with s.group(label, members) once. Never append to an IFC entity.
- s.property(obj,'Pset_WallCommon','IsExternal') is bool or None. Read typed properties, not strings.
- For a rotated host compute lo,hi=s.bounds(host) in its LOCAL frame. Extents=hi-lo. Never mix a world bounding box with host-local offsets.
- A box starts at its MINIMUM, never its centre. To align centres on any axis, start at (lo+hi-size)/2.
- For a through cut, along the thickness axis the negative solid must span [lo-eps,hi+eps], eps=0.01 m.
  Check start < lo AND start+size > hi. Use the local host frame for these intervals, then transform the pose to world once.
- Place each product independently with the appropriate axes and dimensions. Use a separate representation per product.
- IFC terminology: a floor plate is IfcSlab. A building level is IfcBuildingStorey. The level has no solid; use s.world(s.storey) for elevation.
- For unspecified locations choose a clear XY footprint. The observed site extents are input data only.
  A level's occupied bounds are NOT the floor limits. Explicit available space and specified positions take priority.
  Use obj.GlobalId as a string attribute. A gap between products is measured from edge to edge.
  Respect explicit placement, containment, contact and host-feature requirements. Never move existing products to make room.
- Numeric sizes are metres here. Guaranteed functions are in api, not hypothetical extensions. No manual IFC placement entities needed.
Choose suitable IFC classes and meaningful names; don't invent schema attributes. Use model.write('/work/candidate.ifc') at the end.
Check placement against actual local vertices. Only a zero-based unrotated box has minimum XYZ equal to pose translation.
When editing existing objects use s.place on the SAME entity and assign its native attributes directly. Never recreate a product for a pose or label change.
"""
