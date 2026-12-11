import os
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import patch

import ifcopenshell
import ifcopenshell.geom
import ifcopenshell.util.shape
import ifcopenshell.util.unit
from fastapi import FastAPI
from fastapi.testclient import TestClient

from backend import bim, ifc
from backend.store import ROOT


class BimRevisionTests(unittest.TestCase):
    def setUp(self):
        runtime_parent = ROOT / "runtime"
        runtime_parent.mkdir(exist_ok=True)
        directory = self.enterContext(tempfile.TemporaryDirectory(dir=runtime_parent))
        self.enterContext(patch.dict(os.environ, {"NEUROBUILD_RUNTIME_DIR": directory}))
        bim.initialize()
        app = FastAPI()
        app.include_router(bim.router)
        self.client = self.enterContext(TestClient(app))

    def get_project(self, project_id="demo"):
        response = self.client.get(f"/api/projects/{project_id}")
        self.assertEqual(response.status_code, 200)
        return response.json()

    def download(self, project_id, revision):
        response = self.client.get(f"/api/projects/{project_id}/revisions/{revision}/ifc")
        self.assertEqual(response.status_code, 200)
        self.assertIn("attachment", response.headers["content-disposition"])
        return response.content

    def test_preview_then_move_persists_and_download_matches(self):
        project = self.get_project()
        target = next(obj for obj in project["objects"] if obj["movable"])
        original = self.download("demo", 1)
        change = {
            "base_revision": 1,
            "command": {"type": "move", "object_id": target["id"], "dx": 1.25, "dy": -0.4},
        }
        preview = self.client.post("/api/projects/demo/preview", json=change)
        self.assertEqual(preview.status_code, 200, preview.text)
        self.assertEqual(self.get_project(), project)
        saved = self.client.post("/api/projects/demo/commit", json=change)
        self.assertEqual(saved.status_code, 200, saved.text)
        self.assertEqual(saved.json()["objects"], preview.json()["objects"])
        bim.initialize()
        self.assertEqual(self.get_project(), saved.json())
        self.assertEqual(self.download("demo", 1), original)
        current_ifc = self.download("demo", 2)
        objects, warnings = ifc.extract(current_ifc)
        moved = next(obj for obj in objects if obj["id"] == target["id"])
        self.assertFalse(warnings)
        self.assertAlmostEqual(moved["x"], target["x"] + 1.25)
        self.assertAlmostEqual(moved["y"], target["y"] - 0.4)
        self.assertEqual(self.client.post("/api/projects/demo/commit", json=change).status_code, 409)

    def test_import_keeps_source_and_exposes_geometry(self):
        model = ifcopenshell.file.from_string(self.download("demo", 1).decode("utf-8"))
        millimetre_model = ifcopenshell.util.unit.convert_file_length_units(model, "MILLIMETER")
        self.assertEqual(ifcopenshell.util.unit.calculate_unit_scale(millimetre_model), 0.001)
        original = millimetre_model.to_string().encode("utf-8")
        created = self.client.post("/api/projects", json={"name": "IFC 가져오기"})
        self.assertEqual(created.status_code, 201, created.text)
        project_id = created.json()["id"]
        endpoint = f"/api/projects/{project_id}/import"
        params = {"filename": "실측.ifc", "base_revision": 1}
        invalid = self.client.post(endpoint, content=b"not IFC", params=params)
        self.assertEqual(invalid.status_code, 422, invalid.text)
        imported = self.client.post(endpoint, content=original, params=params)
        self.assertEqual(imported.status_code, 200, imported.text)
        objects = imported.json()["objects"]
        self.assertEqual(len(objects), len(self.get_project()["objects"]))
        self.assertTrue(all(obj["mesh"]["indices"] for obj in objects))
        self.assertAlmostEqual(next(obj for obj in objects if obj["kind"] == "floor")["width"], 12)
        self.assertEqual(self.download(project_id, 2), original)
        self.assertEqual(self.client.post(endpoint, content=original, params=params).status_code, 409)
        target = next(obj for obj in objects if obj["movable"])
        moved = self.client.post(f"/api/projects/{project_id}/commit", json={
            "base_revision": 2,
            "command": {"type": "move", "object_id": target["id"], "dx": -0.5, "dy": 1},
        })
        self.assertEqual(moved.status_code, 200, moved.text)
        revised_objects, warnings = ifc.extract(self.download(project_id, 3))
        revised_target = next(obj for obj in revised_objects if obj["id"] == target["id"])
        self.assertFalse(warnings)
        self.assertAlmostEqual(revised_target["x"], target["x"] - 0.5)
        self.assertAlmostEqual(revised_target["y"], target["y"] + 1)
        self.assertEqual(self.download(project_id, 2), original)

    def test_generated_layout_uses_same_ids_in_preview_and_commit(self):
        change = {"base_revision": 1, "command": {"type": "create_layout", "width": 15, "depth": 7}}
        preview = self.client.post("/api/projects/demo/preview", json=change)
        self.assertEqual(preview.status_code, 200, preview.text)
        saved = self.client.post("/api/projects/demo/commit", json=change)
        self.assertEqual(saved.status_code, 200, saved.text)
        self.assertEqual(saved.json()["objects"], preview.json()["objects"])
        objects, warnings = ifc.extract(self.download("demo", 2))
        floor = next(obj for obj in objects if obj["kind"] == "floor")
        self.assertFalse(warnings)
        self.assertAlmostEqual(floor["width"], 15)
        self.assertAlmostEqual(floor["depth"], 7)

    def test_exterior_windows_create_real_ifc_openings_and_preserve_old_revision(self):
        original = self.download("demo", 1)
        before = self.get_project()
        host_ids = {obj["id"] for obj in before["objects"] if "외벽" in obj["name"]}
        change = {"base_revision": 1, "command": {"type": "add_exterior_windows"}}
        preview = self.client.post("/api/projects/demo/preview", json=change)
        self.assertEqual(preview.status_code, 200, preview.text)
        self.assertEqual(self.get_project(), before)
        objects = preview.json()["objects"]
        windows = [obj for obj in objects if obj["kind"] == "window"]
        self.assertEqual(len(windows), 5)
        self.assertEqual({obj["host_id"] for obj in windows}, host_ids)
        self.assertTrue(all(obj["mesh"]["indices"] for obj in windows))
        self.assertTrue(all(obj["mesh"]["indices"] for obj in objects if obj["id"] in host_ids))

        saved = self.client.post("/api/projects/demo/commit", json=change)
        self.assertEqual(saved.status_code, 200, saved.text)
        self.assertEqual(saved.json()["objects"], objects)
        self.assertEqual(self.get_project()["revision"], 2)
        self.assertEqual(self.download("demo", 1), original)
        model = ifcopenshell.file.from_string(self.download("demo", 2).decode("utf-8"))
        original_model = ifcopenshell.file.from_string(original.decode("utf-8"))
        self.assertEqual(len(model.by_type("IfcWindow")), 5)
        self.assertEqual(len(model.by_type("IfcOpeningElement")), 5)
        self.assertEqual(len(model.by_type("IfcRelFillsElement")), 5)
        self.assertEqual({relation.RelatingBuildingElement.GlobalId for relation in model.by_type("IfcRelVoidsElement")}, host_ids)
        settings = ifcopenshell.geom.settings()
        for window in model.by_type("IfcWindow"):
            self.assertAlmostEqual(window.OverallWidth, 1.2)
            self.assertAlmostEqual(window.OverallHeight, 1.0)
            self.assertNotEqual(window.Representation, None)
        for host_id in host_ids:
            before_shape = ifcopenshell.geom.create_shape(settings, original_model.by_guid(host_id))
            after_shape = ifcopenshell.geom.create_shape(settings, model.by_guid(host_id))
            volume_removed = ifcopenshell.util.shape.get_volume(before_shape.geometry) - ifcopenshell.util.shape.get_volume(after_shape.geometry)
            self.assertAlmostEqual(volume_removed, 1.2 * 1.0 * 0.18, places=5)
        duplicate = self.client.post("/api/projects/demo/commit", json=change | {"base_revision": 2})
        self.assertEqual(duplicate.status_code, 422, duplicate.text)
        self.assertEqual(self.get_project()["revision"], 2)

    def test_exterior_window_change_rejects_imported_floor_geometry(self):
        self.client.post("/api/projects/demo/import", content=self.download("demo", 1))
        response = self.client.post(
            "/api/projects/demo/preview", json={"base_revision": 2, "command": {"type": "add_exterior_windows"}},
        )
        self.assertEqual(response.status_code, 422, response.text)
        self.assertIn("생성한 단층 개념 배치", response.json()["detail"])

    def test_two_writers_from_one_base_create_one_revision(self):
        target = next(obj for obj in self.get_project()["objects"] if obj["movable"])

        def commit(dx):
            return self.client.post("/api/projects/demo/commit", json={
                "base_revision": 1,
                "command": {"type": "move", "object_id": target["id"], "dx": dx, "dy": 0},
            })

        with ThreadPoolExecutor(max_workers=2) as pool:
            responses = list(pool.map(commit, (1, 2)))
        self.assertEqual(sorted(response.status_code for response in responses), [200, 409])
        self.assertEqual([item["revision"] for item in self.get_project()["revisions"]], [2, 1])
