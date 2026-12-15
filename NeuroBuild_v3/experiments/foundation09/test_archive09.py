"""Artificial fixtures only. Never inspect the operating run or its logs."""
from hashlib import sha256
from io import BytesIO
import json
import os
from pathlib import Path
import stat
import tempfile
import unittest
from unittest.mock import patch
from zipfile import ZipFile, ZipInfo, ZIP_DEFLATED

import archive09 as arc


RID = "fixture-09"


def encoded(data):
    return json.dumps(data, sort_keys=True).encode()


class SyntheticBundle(unittest.TestCase):
    def setUp(self):
        sandbox = arc.ROOT / arc.LAB / "review-data-dev"
        self.assertEqual(sandbox.resolve(), sandbox)
        sandbox.mkdir(mode=0o700, parents=True, exist_ok=True)
        fixture = tempfile.TemporaryDirectory(prefix="archive-test-", dir=sandbox)
        self.addCleanup(fixture.cleanup)
        self.root = Path(fixture.name)
        replacement = patch.object(arc, "ROOT", self.root)
        replacement.start()
        self.addCleanup(replacement.stop)
        self.archive = self.root / arc.OUT / (RID + ".zip")
        self.sidecar = self.archive.with_suffix(".zip.sha256")
        for name in arc._required(RID):
            self.put(name, b"synthetic " + name.encode())
        self.frozen = {name: sha256((self.root / name).read_bytes()).hexdigest() for name in arc.FROZEN}
        self.seal()
        for name in ("ops/operator.json", "ops/stats.jsonl", "ops/notes.md", "ops/command.py",
                     "pilot/smoke/serve.log", "calibration/ref01/case/work/id/observe.py",
                     "calibration/ref01/case/work/id/o.brep", "review/검증 결과.csv",
                     "runs/" + RID + "/collector/000.receipt",
                     "runs/" + RID + "/primary/design/work/worker.py",
                     "runs/" + RID + "/replay/design/work/u.brep",
                     "suite1.log", "calibration-check.log"):
            self.put(arc.LAB + "/" + name)
        self.put(arc.SRC + "/viewer09.mjs")

    def put(self, rel, data=b"fixture"):
        path = self.root / rel
        path.parent.mkdir(parents=True, mode=0o700, exist_ok=True)
        path.write_bytes(data)
        return path

    def seal(self):
        payload = encoded(dict(id=RID, source=self.frozen))
        self.put(arc.LAB + "/freeze/prepared.json", payload)
        self.put(arc.LAB + "/freeze/prepared.sha256", sha256(payload).hexdigest().encode() + b"\n")

    def test_roundtrip_without_extraction_or_overwrite(self):
        with patch.object(ZipFile, "extract", side_effect=AssertionError), \
             patch.object(ZipFile, "extractall", side_effect=AssertionError):
            before, plan = arc.inventory(RID)
            self.assertEqual(plan["frozen"], 46)
            result = arc.create(RID)
            self.assertEqual(arc.verify(RID), result)
            self.assertEqual(result["files"], len(before))
            self.assertEqual(self.archive.stat().st_mode & 0o777, 0o600)
            self.assertEqual(self.sidecar.stat().st_mode & 0o777, 0o600)
            with ZipFile(self.archive) as bundle:
                self.assertEqual(bundle.namelist(), sorted(before) + ["SHA256SUMS"])
                expected = "".join(sha256((self.root / name).read_bytes()).hexdigest()
                                   + "  " + name + "\n" for name in sorted(before))
                self.assertEqual(bundle.read("SHA256SUMS").decode(), expected)
            snapshot = self.archive.read_bytes()
            self.assertEqual(result["sha256"], sha256(snapshot).hexdigest())
            with self.assertRaises(ValueError):
                arc.create(RID)
            self.assertEqual(self.archive.read_bytes(), snapshot)

    def test_select_only_the_approved_trees(self):
        expected = arc.inventory(RID)[0]
        for name in ("tools/installer.bin", "models/blob", "database.db", "runs/other/collector/id.json",
                     "ops/screen/socket", "ops/.env", "ops/id_ed25519", "ops/key.pem", "ops/cache/a.json",
                     "review/user-profile/metadata.json", "review/private-key.txt", "review/archive.zip",
                     "review/data.sqlite3", "review/backup/old.log", "review/model.gguf",
                     "pilot/cookies.json", "calibration/ref01/case/work/id/private/index.json"):
            self.put(arc.LAB + "/" + name)
        self.assertEqual(arc.inventory(RID)[0], expected)
        other = self.put(arc.LAB + "/review/new.xyz")
        self.assertEqual(arc.inventory(RID)[1]["unknown"], {"review/.xyz": 1})
        with self.assertRaises(ValueError):
            arc.create(RID)
        self.assertFalse(self.archive.exists())
        other.unlink()
        (self.root / arc.LAB / "review/index.html").unlink()
        self.assertTrue(arc.inventory(RID)[1]["missing"])
        with self.assertRaises(ValueError):
            arc.create(RID)

    def test_saved_audit_jobs_and_pre_correction_sources(self):
        names = {"audit08/probe/" + leaf for leaf in
                 ("worker.py", "engine.py", "language.py", "observe.py", "o.brep", "console.log")}
        names.update({"calibration/ref01/original-reader9.py", "calibration/ref01/original-calibrate09.py"})
        for name in names:
            self.put(arc.LAB + "/" + name)
        files, report = arc.inventory(RID)
        self.assertFalse(report["unknown"])
        self.assertTrue({arc.LAB + "/" + name for name in names} <= files.keys())
        self.assertEqual(arc.create(RID), arc.verify(RID))
        self.put(arc.LAB + "/audit08/probe/original-reader9.py")
        self.put(arc.LAB + "/calibration/ref01/unlisted.py")
        self.put(arc.LAB + "/runs/" + RID + "/original-calibrate09.py")
        self.assertEqual(arc.inventory(RID)[1]["unknown"],
                         {"audit08/.py": 1, "calibration/.py": 1, "runs/.py": 1})

    def test_unsafe_paths_and_links(self):
        for name in ("/abs", "C:/root", "x/../a", "./x", "x//y", "x\\foo", "a/CON.txt", "x\nq"):
            with self.assertRaises(ValueError):
                arc._parts(name)
        for rid in ("..", "../bad", "/", "a/b", "a\\b", ""):
            with self.assertRaises(ValueError):
                arc.create(rid)
        p = self.root / arc.LAB / "review/linked.log"
        p.symlink_to(self.root / "AGENTS.md")
        with self.assertRaises(ValueError):
            arc.inventory(RID)
        p.unlink()
        os.link(self.root / "AGENTS.md", p)
        with self.assertRaises(ValueError):
            arc.inventory(RID)
        p.unlink()
        p.symlink_to(self.root, target_is_directory=True)
        with self.assertRaises(ValueError):
            arc.inventory(RID)

    def test_detached_checksum_and_in_zip_payload_tampering(self):
        arc.create(RID)
        self.sidecar.write_bytes(b"changed")
        with self.assertRaisesRegex(ValueError, "detached checksum"):
            arc.verify(RID)
        out = BytesIO()
        with ZipFile(self.archive) as src, ZipFile(out, "w", compression=ZIP_DEFLATED) as dest:
            for name in src.namelist():
                dest.writestr(name, b"changed" if name == "AGENTS.md" else src.read(name))
        self.archive.write_bytes(out.getvalue())
        self.sidecar.write_bytes(arc._line(sha256(out.getvalue()).hexdigest(), self.archive.name))
        with self.assertRaisesRegex(ValueError, "payload digest"):
            arc.verify(RID)

    def test_reject_unsafe_zip_entries(self):
        for name, kind in (("/abs", stat.S_IFREG), ("../bad", stat.S_IFREG),
                           ("AGENTS.md", stat.S_IFLNK), (arc.LAB + "/ops/screen/socket", stat.S_IFREG),
                           (arc.LAB + "/runs/other/collector/checkpoint.json", stat.S_IFREG)):
            stream = BytesIO()
            with ZipFile(stream, "w", compression=ZIP_DEFLATED) as out:
                entry = ZipInfo(name)
                entry.compress_type = ZIP_DEFLATED
                entry.external_attr = (kind | 0o600) << 16
                out.writestr(entry, b"fixture")
                out.writestr(arc.MANIFEST, b"not a manifest")
            with self.assertRaises(ValueError):
                arc._verify_members(stream, RID)

    def test_refuse_changed_snapshot_and_foreign_source(self):
        original = arc._write
        def mutate(out, files):
            manifest = original(out, files)
            self.put(arc.LAB + "/review/added.log")
            return manifest
        with patch.object(arc, "_write", mutate), self.assertRaisesRegex(ValueError, "selection changed"):
            arc.create(RID)
        self.assertFalse(self.archive.exists() or self.sidecar.exists())
        self.put(next(iter(self.frozen)), b"drift")
        with self.assertRaisesRegex(ValueError, "frozen source drift"):
            arc.inventory(RID)
        self.frozen["../not-selected.py"] = "0" * 64
        self.seal()
        with self.assertRaisesRegex(ValueError, "source inventory"):
            arc.inventory(RID)

    def test_masked_binary_and_credentials_block_publication(self):
        for example in (b"GGUF" + bytes(15), b"SQLite format 3", b"PK\x03\x04", b"blocked\x00",
                        b"-----BEGIN " + b"OPENSSH PRIVATE KEY-----", b"Authorization: " + b"Bearer " + b"X" * 32,
                        b"synthetic" + b"@example.invalid"):
            self.put(arc.LAB + "/ops/test.log", example)
            with self.assertRaises(ValueError):
                arc.create(RID)
            self.assertFalse(self.archive.exists() or self.sidecar.exists())

    def test_preserve_existing_detached_checksum(self):
        self.put(arc.OUT + "/" + RID + ".zip.sha256", b"other record")
        with self.assertRaises(ValueError):
            arc.create(RID)
        self.assertFalse(self.archive.exists())
        self.assertEqual(self.sidecar.read_bytes(), b"other record")


if __name__ == "__main__":
    unittest.main()
