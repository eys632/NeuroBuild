"""Actual IFC tessellation and immutable revision/GlobalId/GLB mapping."""

from decimal import Decimal
from hashlib import sha256
import json
from pathlib import Path
import struct
import tempfile
import unittest
from uuid import uuid4

import numpy as np

from ifc_fixtures import build_fixture
from neurobuild.domain.contracts import ArtifactRef, Revision, Target, MoveFurniture, Length, LengthUnit
from neurobuild.domain.errors import DomainError
from neurobuild.infrastructure.artifacts import LocalArtifactStore
from neurobuild.infrastructure.ifc_engine import IfcEngine
from neurobuild.infrastructure.viewer import ViewerBuilder


class ViewerTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory(prefix="nb_viewer_")
        self.addCleanup(temporary.cleanup)
        self.viewer = ViewerBuilder(LocalArtifactStore(Path(temporary.name) / "glb", suffix=".glb"))

    def revision(self, source, project=None, parent=None):
        artifact_id = uuid4()
        return Revision(uuid4(), project or uuid4(), 1 if parent else 0,
            ArtifactRef(artifact_id, sha256(source).hexdigest(), len(source), f"objects/{artifact_id}.ifc"), parent)

    def test_glb_binary_objects_and_revision_match_actual_geometry(self):
        fixture = build_fixture(unit="mm", storey_angle_degrees=45)
        revision = self.revision(fixture.source())
        ref, objects = self.viewer.build(revision, fixture.source())
        content = self.viewer.artifacts.read_bytes(ref)
        magic, version, length = struct.unpack_from("<4sII", content)
        self.assertEqual((magic, version, length), (b"glTF", 2, len(content)))
        size, kind = struct.unpack_from("<I4s", content, 12)
        self.assertEqual(kind, b"JSON")
        doc = json.loads(content[20:20+size])
        self.assertEqual(doc["extras"]["revision_id"], str(revision.revision_id))
        self.assertEqual(doc["extras"]["source_sha256"], revision.artifact.sha256)
        self.assertEqual({item["global_id"] for item in objects}, {fixture.target_id, fixture.other_id})
        self.assertEqual([node["extras"] for node in doc["nodes"]], objects)
        self.assertTrue(all(item["selectable"] for item in objects))
        repeated, second = self.viewer.build(revision, fixture.source())
        self.assertEqual((ref, objects), (repeated, second))

    def test_rotated_ifc_world_movement_preserves_other_object_in_both_viewers(self):
        fixture = build_fixture(storey_angle_degrees=90)
        original = fixture.source()
        engine = IfcEngine()
        output = engine.move_furniture(original, Target(fixture.target_id, fixture.storey_id),
            MoveFurniture(Length(Decimal("1"), LengthUnit.M), Length(Decimal("0"), LengthUnit.M)))
        first = self.revision(original)
        second = self.revision(output, first.project_id, first.revision_id)
        _, before = self.viewer.build(first, original)
        _, after = self.viewer.build(second, output)
        for left, right in zip(before, after):
            self.assertNotEqual(left["revision_id"], right["revision_id"])
            delta = np.asarray(right["world_bounds_m"]) - np.asarray(left["world_bounds_m"])
            expected = [[1, 0, 0], [1, 0, 0]] if left["global_id"] == fixture.target_id else [[0, 0, 0], [0, 0, 0]]
            np.testing.assert_allclose(delta, expected, atol=1e-5)

    def test_foreign_source_and_unsafe_glb_reference_are_rejected(self):
        fixture = build_fixture()
        revision = self.revision(fixture.source())
        with self.assertRaises(DomainError):
            self.viewer.build(revision, b"foreign IFC")
        ref, _ = self.viewer.build(revision, fixture.source())
        with self.assertRaises(DomainError):
            self.viewer.read({"artifact_id": str(ref.artifact_id), "sha256": ref.sha256,
                              "size_bytes": ref.size_bytes, "storage_key": "../foreign.glb"})
