"""Headless IFC tessellation to glTF 2.0 GLB and revision-bound object metadata.

Coordinates are metres. IFC (X,Y,Z) becomes glTF (X,Z,-Y), a rigid transform.
Nothing in this adapter changes IFC or publishes the project head.
"""

from hashlib import sha256
import json
import struct
from uuid import UUID, uuid5

import ifcopenshell.geom
import numpy as np

from neurobuild.domain.contracts import ArtifactRef
from neurobuild.domain.errors import DomainError
from .ifc_engine import IfcEngine


class ViewerBuilder:
    def __init__(self, artifacts):
        if artifacts.suffix != ".glb":
            raise ValueError("Viewer derivatives require a dedicated GLB store")
        self.artifacts = artifacts

    def read(self, value):
        item = dict(value)
        item["artifact_id"] = UUID(item["artifact_id"])
        return self.artifacts.read_bytes(ArtifactRef(**item))

    def build(self, revision, source):
        if sha256(source).hexdigest() != revision.artifact.sha256:
            raise DomainError("ARTIFACT_CORRUPT", "Viewer source differs from its revision")
        engine = IfcEngine()
        inventory = {item.target.global_id: item for item in engine.inventory(source)}
        model = engine._load(source)
        settings = ifcopenshell.geom.settings()
        settings.set(settings.USE_WORLD_COORDS, True)
        binary = bytearray()
        doc = {"asset": {"version": "2.0", "generator": "NeuroBuild IFC derivative v1"},
               "scene": 0, "scenes": [{"nodes": []}], "nodes": [], "meshes": [],
               "buffers": [], "bufferViews": [], "accessors": [],
               "materials": [{"doubleSided": True, "pbrMetallicRoughness": {
                   "baseColorFactor": [0.31, 0.55, 0.72, 1], "metallicFactor": 0, "roughnessFactor": 0.8}}],
               "extras": {"revision_id": str(revision.revision_id), "source_sha256": revision.artifact.sha256,
                          "ifc_to_gltf": "(x,y,z)->(x,z,-y)", "unit": "metre"}}
        objects = []

        def accessor(array, component, kind, target, bounds=False):
            while len(binary) % 4:
                binary.append(0)
            offset = len(binary)
            binary.extend(array.tobytes())
            view = len(doc["bufferViews"])
            doc["bufferViews"].append({"buffer": 0, "byteOffset": offset, "byteLength": array.nbytes, "target": target})
            entry = {"bufferView": view, "componentType": component, "count": len(array), "type": kind}
            if bounds:
                entry.update(min=array.min(axis=0).tolist(), max=array.max(axis=0).tolist())
            result = len(doc["accessors"])
            doc["accessors"].append(entry)
            return result

        for product in sorted(model.by_type("IfcProduct"), key=lambda item: item.GlobalId):
            if not product.Representation:
                continue
            try:
                shape = ifcopenshell.geom.create_shape(settings, product)
                world = np.asarray(shape.geometry.verts, dtype="<f4").reshape((-1, 3))
                indices = np.asarray(shape.geometry.faces, dtype="<u4")
            except Exception:
                raise DomainError("VIEWER_GEOMETRY_FAILED", "A represented IFC object could not be tessellated") from None
            if not len(world) or not len(indices) or len(indices) % 3 or not np.isfinite(world).all() or int(indices.max()) >= len(world):
                raise DomainError("VIEWER_GEOMETRY_FAILED", "Invalid tessellation result")
            vertices = np.ascontiguousarray(world[:, [0, 2, 1]])
            vertices[:, 2] *= -1
            positions = accessor(vertices, 5126, "VEC3", 34962, True)
            faces = accessor(indices, 5125, "SCALAR", 34963)
            index = len(doc["nodes"])
            metadata = {"global_id": product.GlobalId, "revision_id": str(revision.revision_id),
                        "ifc_type": product.is_a(), "name": product.Name or "",
                        "selectable": product.GlobalId in inventory,
                        "storey_global_id": inventory[product.GlobalId].target.storey_global_id if product.GlobalId in inventory else None,
                        "world_bounds_m": [world.min(axis=0).tolist(), world.max(axis=0).tolist()]}
            objects.append(metadata)
            doc["scenes"][0]["nodes"].append(index)
            doc["nodes"].append({"name": product.GlobalId, "mesh": index, "extras": metadata})
            doc["meshes"].append({"primitives": [{"attributes": {"POSITION": positions}, "indices": faces, "material": 0}]})
            if len(binary) > 100 * 1024 * 1024:
                raise DomainError("VIEWER_TOO_LARGE", "Viewer geometry exceeds the internal size limit")
        if not objects or set(inventory) - {item["global_id"] for item in objects}:
            raise DomainError("VIEWER_GEOMETRY_MISSING", "Every selectable object needs visible geometry")
        doc["buffers"] = [{"byteLength": len(binary)}]
        encoded = json.dumps(doc, ensure_ascii=False, separators=(",", ":")).encode()
        encoded += b" " * (-len(encoded) % 4)
        binary.extend(b"\0" * (-len(binary) % 4))
        content = (struct.pack("<4sII", b"glTF", 2, 28 + len(encoded) + len(binary)) +
                   struct.pack("<I4s", len(encoded), b"JSON") + encoded +
                   struct.pack("<I4s", len(binary), b"BIN\0") + binary)
        artifact_id = uuid5(revision.revision_id, "viewer-v1")
        expected = ArtifactRef(artifact_id, sha256(content).hexdigest(), len(content), f"objects/{artifact_id}.glb")
        try:
            self.artifacts.put_bytes(content, artifact_id)
        except DomainError as error:
            if error.code != "ARTIFACT_EXISTS":
                raise
        self.artifacts.verify(expected)
        return expected, objects
