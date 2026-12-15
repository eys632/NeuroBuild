import tempfile
import unittest
from pathlib import Path
import zipfile

import evidence_zip as pack


class EvidenceArchive(unittest.TestCase):
    def test_deliberate_exclusions(self):
        for name in ("../input.json", "/a.json", "a/home/k.json", "x/tmp/log.json", "a/db.sqlite",
                     "x/empty/extra.csv", "candidate.zip", "a/cache/a.py", "a//b.csv", "id_ed25519"):
            self.assertFalse(pack.eligible(name))
        self.assertTrue(pack.eligible("phase2/anchor/live/pilot/heads.sha256"))

    def test_no_overwrite_and_source_comparison(self):
        with tempfile.TemporaryDirectory(dir=pack.st.private_folder(pack.st.LAB)) as tmp:
            path = Path(tmp) / "fixture.zip"
            data = Path(tmp) / "data.csv"
            data.write_bytes(b"draft")
            files = {"test/data.csv": data}
            pack.create(path, files)
            self.assertEqual(pack.verify(path, files), 1)
            with self.assertRaises(FileExistsError):
                pack.create(path, files)
            data.write_bytes(b"changed")
            with self.assertRaises(ValueError):
                pack.verify(path, files)
            with zipfile.ZipFile(path, "a") as modified:
                modified.writestr("extra.csv", "extra")
            with self.assertRaisesRegex(ValueError, "member list"):
                pack.verify(path, files)
