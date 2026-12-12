"""Versioned geometry primitives, linked into a single unprivileged VM program."""
import math
import sys
import types

import ifcopenshell
import ifcopenshell.api.feature as _feature
import ifcopenshell.api.geometry as _geometry
import ifcopenshell.api.group as _group
import ifcopenshell.api.pset as _pset
import ifcopenshell.api.root as _root
import ifcopenshell.api.spatial as _spatial
import ifcopenshell.geom
import ifcopenshell.util.element as _element
import ifcopenshell.util.placement as _placement
import ifcopenshell.util.representation as _representation
import ifcopenshell.util.unit as _unit
import numpy as np


def _oriented_shell(vertices, faces):
    """Orient one connected closed manifold without changing its vertices or joining boundaries.

    Preserve the caller's winding for open surfaces and multi-shell inputs (including voids).
    No assumption of convexity. The independent checker must still measure the written IFC.
    """
    rings = [list(face) for face in faces]
    if not rings:
        return rings
    edges = {}
    for i, loop in enumerate(rings):
        if len(loop)<3 or len(set(loop))!=len(loop):
            return rings
        for a,b in zip(loop,loop[1:]+loop[:1]):
            edges.setdefault((min(a,b),max(a,b)),[]).append((i,a<b))
    adjacency = [[] for _ in rings]
    for links in edges.values():
        if len(links)!=2:
            return rings
        (i,x),(j,y) = links
        adjacency[i].append((j,x==y))
        adjacency[j].append((i,x==y))
    flip, todo = {0:False}, [0]
    while todo:
        i = todo.pop()
        for j, same in adjacency[i]:
            invert = flip[i] ^ same
            if j in flip and flip[j]!=invert:
                raise ValueError("Inconsistent orientation of closed shell")
            if j not in flip:
                flip[j]=invert
                todo.append(j)
    if len(flip)!=len(rings):
        return rings
    oriented = [loop[::-1] if flip[i] else loop for i,loop in enumerate(rings)]
    points = np.asarray(vertices,dtype=float)
    points = points - points.mean(axis=0)
    signed = math.fsum(float(np.dot(points[loop[0]], np.cross(points[a],points[b])))
                       for loop in oriented for a,b in zip(loop[1:-1],loop[2:]))
    if not math.isfinite(signed) or abs(signed)<1e-12:
        raise ValueError("Closed shell has zero or invalid signed volume")
    return [loop[::-1] for loop in oriented] if signed<0 else oriented


def pose(x=0., y=0., z=0., angle_deg=0.):
    """Return 4x4 translation in metres with a right-handed rotation about Z."""
    t = math.radians(angle_deg)
    c, s = math.cos(t), math.sin(t)
    return np.array([[c, -s, 0, x], [s, c, 0, y], [0, 0, 1, z], [0, 0, 0, 1]], float)


class Scene:
    def __init__(self, model):
        """Wrap an open ifcopenshell.file. Attributes model, storey (first), body, scale."""
        self.model = model
        self.scale = _unit.calculate_unit_scale(model)
        self.body = _representation.get_context(model, "Model", "Body", "MODEL_VIEW")
        self.storey = next(iter(model.by_type("IfcBuildingStorey")), None)

    def world(self, obj):
        """Read a product's absolute 4x4 matrix as a NumPy array in metres."""
        m = _placement.get_local_placement(obj.ObjectPlacement)
        m[:3, 3] *= self.scale
        return m

    def level(self, name):
        """Return the unique IfcBuildingStorey by exact Name. Pass as container= in product."""
        found = [s for s in self.model.by_type("IfcBuildingStorey") if s.Name == name]
        if len(found) != 1:
            raise ValueError("Missing or ambiguous storey name")
        return found[0]

    def translated(self, matrix, dx=0., dy=0., dz=0.):
        """Pure transform. Add a WORLD displacement in metres to a 4x4 pose, preserving rotation. Return new matrix."""
        result = np.array(matrix, dtype=float, copy=True)
        result[:3,3] += [dx,dy,dz]
        return result

    def rotated(self, matrix, angle_deg):
        """Pure transform. Increment rotation about world +Z through current origin. CCW positive, CW negative. Return new matrix."""
        result = np.array(matrix, dtype=float, copy=True)
        result[:3,:3] = pose(angle_deg=angle_deg)[:3,:3] @ result[:3,:3]
        return result

    def place(self, obj, matrix):
        """Set an absolute 4x4 rigid transform. Translation in metres is matrix[:3,3], never the last row."""
        transform = np.array(matrix, float)
        if (transform.shape != (4,4) or not np.isfinite(transform).all()
                or not np.allclose(transform[3], [0,0,0,1], atol=1e-8, rtol=0)):
            raise ValueError("Invalid pose. Translation must be in matrix[:3,3]. Keep last row [0,0,0,1].")
        rotation = transform[:3,:3]
        if not np.allclose(rotation.T @ rotation, np.eye(3), atol=1e-6) or np.linalg.det(rotation) <= 0:
            raise ValueError("Use an orthonormal right-handed 3x3 rotation. Set dimensions in the geometry.")
        _geometry.edit_object_placement(self.model, product=obj, matrix=transform, is_si=True)

    def bounds(self, obj, world=False):
        """Min/max XYZ in local metres or world metres. A spatial container returns occupied child bounds, NOT room dimensions."""
        if obj.is_a("IfcSpatialStructureElement") and not getattr(obj, "Representation", None):
            # Spatial containment is not a geometric representation. Measure actual descendant vertices.
            parts = [item for item in _element.get_decomposition(obj)
                     if item.is_a("IfcElement") and not item.is_a("IfcFeatureElement") and item.Representation]
            if not parts or len(parts) > 64:
                raise ValueError("No measurable contents or too many descendants. Use s.world(obj) for the level origin.")
            opts = ifcopenshell.geom.settings()
            opts.set("use-world-coords", True)
            transform = np.eye(4) if world else np.linalg.inv(self.world(obj))
            lower = np.full(3,np.inf)
            upper = -lower
            for part in parts:
                shape = ifcopenshell.geom.create_shape(opts,part)
                points = np.asarray(shape.geometry.verts).reshape((-1,3))
                local = points @ transform[:3,:3].T + transform[:3,3]
                lower = np.minimum(lower, local.min(axis=0))
                upper = np.maximum(upper, local.max(axis=0))
            return lower, upper
        if not getattr(obj, "Representation", None):
            raise ValueError("No physical representation. Use s.world(obj) for placement, not s.bounds.")
        opts = ifcopenshell.geom.settings()
        opts.set("use-world-coords", bool(world))
        shape = ifcopenshell.geom.create_shape(opts, obj)
        pts = np.asarray(shape.geometry.verts).reshape((-1, 3))
        return pts.min(axis=0), pts.max(axis=0)

    def property(self, obj, pset, key):
        """Read only. Return a typed value or None. Use set_property to write."""
        return _element.get_pset(obj, pset, key)

    def set_property(self, obj, pset, key, value):
        """Write one bool, number or string to an occurrence property set. Preserves other fields."""
        if type(value) not in (bool, int, float, str):
            raise TypeError("Expected typed scalar property")
        props = _element.get_pset(obj, pset, should_inherit=False)
        definition = (self.model.by_id(props["id"]) if props else
                      _pset.add_pset(self.model, product=obj, name=pset))
        if props and len(_element.get_elements_by_pset(definition)) != 1:
            raise ValueError("Cannot edit a shared property set in place")
        _pset.edit_pset(self.model, pset=definition, properties={key:value})

    def group(self, name, products):
        """Call once AFTER all members exist. Pass a populated Python list. The returned IfcGroup is not a list."""
        products = list(products)
        if not products:
            raise ValueError("First collect finished products in a Python list; then call group(name, products) once at the end.")
        group = _group.add_group(self.model, name=name)
        _group.assign_group(self.model, products=products, group=group)
        return group

    def box(self, dx, dy, dz):
        """Create a solid representation from local (0,0,0) to (dx,dy,dz) in metres."""
        return _geometry.add_wall_representation(self.model, context=self.body,
            length=float(dx), thickness=float(dy), height=float(dz))

    def disk(self, radius):
        """Return an IFC circular area profile centred at local origin, radius in metres."""
        return self.model.create_entity("IfcCircleProfileDef", ProfileType="AREA", Radius=float(radius)/self.scale)

    def polygon(self, xy):
        """Create profile preserving XY exactly. World XY vertices require pose(0,0,z), no second XY translation."""
        points = [self.model.create_entity("IfcCartesianPoint", Coordinates=[float(v)/self.scale for v in p]) for p in xy]
        if points[0].Coordinates != points[-1].Coordinates:
            points.append(points[0])
        curve = self.model.create_entity("IfcPolyline", Points=points)
        return self.model.create_entity("IfcArbitraryClosedProfileDef", ProfileType="AREA", OuterCurve=curve)

    def extrude(self, profile, height):
        """Extrude an IFC profile along local +Z in metres, returning the body representation."""
        if not profile.is_a("IfcProfileDef"):
            raise TypeError("extrude requires a profile. box already returns a complete representation.")
        return _geometry.add_profile_representation(self.model, context=self.body, profile=profile,
                                                    depth=float(height), cardinal_point=None)

    def prism(self, xy, z_min, z_max):
        """World polygon vertices in metres -> (representation, absolute placement) for a vertical prism."""
        points = np.asarray(xy,dtype=float)
        if (points.ndim != 2 or points.shape[1] != 2 or len(points)<3
                or not np.isfinite(points).all() or not z_max>z_min):
            raise ValueError("Need a planar XY polygon and increasing Z limits")
        x,y = points.min(axis=0)
        profile = self.polygon(points - [x,y])
        return self.extrude(profile,z_max-z_min), pose(x,y,z_min)

    def mesh(self, vertices, faces):
        """Mesh from local XYZ metres and zero-based face loops. Orients a single closed shell outward."""
        xyz = [[float(v) for v in p] for p in vertices]
        faces = _oriented_shell(xyz, faces)
        return _geometry.add_mesh_representation(self.model, context=self.body, vertices=[xyz], faces=[faces])

    def align_min(self, obj, world_min):
        """Translate any represented product to given world bounding minimum XYZ, preserving rotation."""
        target = np.asarray(world_min,dtype=float)
        if target.shape!=(3,) or not np.isfinite(target).all():
            raise ValueError("world_min must be a finite XYZ in metres")
        low, _ = self.bounds(obj,world=True)
        diff = target-low
        # Keep sub-millimetre tessellation noise from nudging an already precise analytic placement.
        diff[np.abs(diff)<1e-6]=0.
        if np.any(diff):
            self.place(obj, self.translated(self.world(obj), *diff))
        return obj

    def product(self, ifc_class, name, representation, matrix=None, container=None, *, world_min=None):
        """Create at a world pose or use world_min=XYZ to align any body's lower bounds. container is membership only."""
        if matrix is None:
            if world_min is None:
                raise ValueError("Provide a world pose or world_min")
            matrix = pose()
        item = _root.create_entity(self.model, ifc_class=ifc_class, name=name)
        if not item.is_a("IfcElement"):
            raise ValueError("Use a physical IfcElement class with containment or use the native IFC API")
        if not item.is_a("IfcFeatureElement"):
            _spatial.assign_container(self.model, products=[item], relating_structure=container or self.storey)
        _geometry.assign_representation(self.model, product=item, representation=representation)
        self.place(item, matrix)
        if world_min is not None:
            self.align_min(item, world_min)
        return item

    def feature(self, host, feature):
        """Attach a feature to a host. An IfcOpeningElement intersecting a host creates a void."""
        return _feature.add_feature(self.model, feature=feature, element=host)

    def fill(self, opening, filling):
        """Link a filling product to a void, preserving the filling world placement."""
        return _feature.add_filling(self.model, opening=opening, element=filling)


_module = types.ModuleType("bimkit")
_module.Scene = Scene
_module.pose = pose
sys.modules["bimkit"] = _module
