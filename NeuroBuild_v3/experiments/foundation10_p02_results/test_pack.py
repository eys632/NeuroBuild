"""Small synthetic evidence only. TMPDIR must be a private project runtime folder."""
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
import zipfile

import pack


class Archive(unittest.TestCase):
    def setUp(self):
        base = Path(os.environ.get("TMPDIR", ""))
        if not base.is_relative_to(pack.ROOT / "runtime") or not base.is_dir():
            self.skipTest("use a private project TMPDIR")
        pack.directory(base)
        self.assertFalse(base.stat().st_mode & 0o077)
        tmp = TemporaryDirectory(dir=base)
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.old, self.run = self.root / "prior", self.root / "run"
        change = patch.multiple(pack, ROOT=self.root, OLD=self.old, RUN=self.run)
        change.start()
        self.addCleanup(change.stop)
        self.fixture = pack.Evidence()
        self.control = self.old / "phase2/calibration/a.json"
        self.payload = self.run / "pilot/001.response"
        self.store(self.control, b"{}")
        self.store(self.payload, b"raw bytes\n")
        self.cal = dict(files=1, index_sha256=pack.sha(pack.index({"phase2/calibration/a.json": pack.sha(b"{}")})))
        self.fixture.tree(self.old)
        self.fixture.tree(self.run)
        self.pins = self.fixture.pins

    @staticmethod
    def store(path, data):
        path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        path.write_bytes(data if isinstance(data, bytes) else json.dumps(data).encode())

    def save(self, create=True):
        return pack.archive(self.root, self.pins, self.cal, create)

    def test_reproducible_crc_and_no_overwrite(self):
        summary = self.save()
        self.assertEqual(self.save(False), summary)
        second = self.root / "second"
        second.mkdir()
        self.assertEqual(pack.archive(second, self.pins, self.cal, True), summary)
        path = self.root / pack.NAME
        self.assertEqual(path.read_bytes(), (second / pack.NAME).read_bytes())
        self.assertEqual(path.stat().st_mode & 0o777, 0o600)
        with zipfile.ZipFile(path) as archive:
            self.assertIsNone(archive.testzip())
            self.assertEqual(archive.read("SHA256SUMS"), pack.index(self.pins))
        with self.assertRaisesRegex(ValueError, "already archived"):
            self.save()

    def test_corrupt_sidecar_and_changed_file(self):
        self.save()
        (self.root / (pack.NAME+".sha256")).write_bytes(b"wrong")
        with self.assertRaisesRegex(ValueError, "sidecar"):
            self.save(False)
        self.payload.write_bytes(b"new bytes\n")
        with self.assertRaisesRegex(ValueError, "changed archive"):
            self.save(False)

    def test_unknown_member_and_bad_index(self):
        self.save()
        target = self.root / pack.NAME
        with zipfile.ZipFile(target, "w") as z:
            for name in sorted(self.pins):
                z.writestr(name, (self.root / name).read_bytes())
            z.writestr("SHA256SUMS", b"")
        with self.assertRaisesRegex(ValueError, "SHA256SUMS"):
            self.save(False)
        with zipfile.ZipFile(target, "a") as z:
            z.writestr("../x.json", b"{}")
        with self.assertRaisesRegex(ValueError, "unexpected"):
            self.save(False)

    def test_wrong_pin_and_missing_calibration_never_publish(self):
        self.pins["run/pilot/001.response"] = "f"*64
        with self.assertRaisesRegex(ValueError, "changed evidence"):
            self.save()
        self.pins["run/pilot/001.response"] = None
        self.cal["files"] = 2
        with self.assertRaisesRegex(ValueError, "calibration inventory"):
            self.save()
        self.assertFalse((self.root / pack.NAME).exists())
        self.assertFalse((self.root / (pack.NAME+".sha256")).exists())

    def test_no_credentials_caches_or_linked_sources(self):
        for name in ("../x.json", "/absolute.json", "a//b.json", "x/./y.json",
                     "cache/x.json", "data/credentials.json", "home/config.json", "private/session.log",
                     "pack-test/output.csv", ".git/HEAD", "model.gguf", "models/data.txt", "file.zip"):
            self.assertFalse(pack.safe_name(name), name)
        self.store(self.run / "home/credentials.json", b"secret")
        self.assertEqual(list(pack.files(self.run)), [self.payload])
        (self.run / "bad").symlink_to(self.old, target_is_directory=True)
        with self.assertRaises(ValueError):
            list(pack.files(self.run))
        with self.assertRaises(ValueError):
            pack.read(self.run / "bad/phase2/calibration/a.json")
        os.link(self.payload, self.run / "duplicate.response")
        with self.assertRaisesRegex(ValueError, "unsafe"):
            self.save()

    def test_cad_writer_and_independent_reader_are_bound(self):
        w, r = "a"*32, "b"*32
        wd, rd = [self.run / "work" / k for k in (w, r)]
        shapes = {"o.brep": pack.sha(b"display"), "u.brep": pack.sha(b"protected")}
        data = json.dumps(dict(objects={k[0]: dict(sha256=v) for k, v in shapes.items()})).encode()
        self.store(self.run / "state.json", dict(writer=w, reader=r, files=shapes, observation=pack.sha(data)))
        self.store(rd / "observation.json", data)
        common = dict(code=0, unchanged=True, access_ok=True)
        self.store(wd / "job.json", dict(common, pid=9, files={}, outputs=shapes, script="worker.py"))
        reader = dict(common, pid=10, files=shapes, outputs={"observation.json": pack.sha(data)}, script="observe.py")
        self.store(rd / "job.json", reader)
        pack.Evidence().cad(self.run, saved=True)
        reader["files"]["o.brep"] = pack.sha(b"substituted")
        self.store(rd / "job.json", reader)
        with self.assertRaisesRegex(ValueError, "BREP writer/reader"):
            pack.Evidence().cad(self.run, saved=True)

    def test_incomplete_run_cannot_be_presented_as_final(self):
        self.store(self.run / "phase2/completed.json",
                   dict(seal=pack.SEAL, result=dict(mode="live"), p02=dict(hold=["pilot"])))
        with self.assertRaisesRegex(ValueError, "incomplete"):
            pack.Evidence().completed({})


if __name__ == "__main__":
    unittest.main()
