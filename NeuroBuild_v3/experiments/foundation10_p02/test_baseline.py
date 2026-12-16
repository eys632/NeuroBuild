"""Synthetic p01 evidence only. No worker, model, device or live journal."""

from collections import Counter
from pathlib import Path
import unittest
from unittest.mock import patch

import baseline


class Baseline(unittest.TestCase):
    def setUp(self):
        self.root = Path("fixture/phase2/calibration")
        self.limits = dict(landlock=4, seccomp=True, cpu_seconds=25, cap_mib=2560, file_bytes=32 << 20)

    def inventory(self, rows, changed=None):
        # Reconstruct the sorted, path-bound subset of the old archive manifest.
        entries = {self.root / name: raw for name, raw in rows.items()}
        expected = "".join(baseline.sha(rows[name]) + "  phase2/calibration/" + name + "\n"
                           for name in sorted(rows))
        if changed:
            changed(entries)
        with (patch.object(baseline, "CALIBRATION_INDEX", baseline.sha(expected.encode())),
              patch.object(baseline.evidence_zip, "walk", return_value=entries),
              patch.object(baseline.evidence_zip, "payload", side_effect=entries.__getitem__)):
            return baseline._calibration_files(self.root)

    def test_index_binds_contents_names_and_file_set(self):
        rows = {"sample/start/x.brep": b"cad", "evidence/sample.json": b"{}"}
        self.assertEqual(self.inventory(rows)[0], 2)
        body = self.root / "sample/start/x.brep"
        for alter in (lambda files: files.pop(body), lambda files: files.update({body: b"new"}),
                      lambda files: files.update({body.with_name("y.brep"): files.pop(body)})):
            with self.assertRaisesRegex(ValueError, "archive index"):
                self.inventory(rows, alter)

    def test_writer_and_reader_versions(self):
        for name in ("engine-log.json", "observation.json"):
            self.inventory({name: baseline.encode(dict(version=baseline.cad10.VERSION))})
            with self.assertRaisesRegex(ValueError, "CAD version"):
                self.inventory({name: b'{"version":[]}'})

    def test_sandbox_drift(self):
        self.inventory({"limits.json": baseline.encode(self.limits)})
        for key in self.limits:
            with self.subTest(key=key), self.assertRaisesRegex(ValueError, "isolation"):
                self.inventory({"limits.json": baseline.encode(dict(self.limits, **{key: 0}))})

    def test_reject_cad_overrides_before_access(self):
        with patch.dict(baseline.os.environ, NB09_CAD_PYTHON="fixture"), \
             patch.object(baseline.guard10, "_read") as read:
            with self.assertRaisesRegex(ValueError, "override"):
                baseline._environment({})
            read.assert_not_called()

    def test_no_credit_for_incomplete_calibration(self):
        controls = [dict(stage="pass" if n < 24 else "edit", counts={"ok": 15}) for n in range(33)]
        controls[0]["counts"] = dict(guard=14, unreached=1)
        controls[1]["counts"] = dict(guard=14, unreached=1)
        for n in range(2, 5):
            controls[n]["counts"] = dict(guard=12, ok=3)
        counts = Counter({"engine-log.json": 493, "state.json": 493, "observation.json": 429,
                          "next.json": 429, "job.json": 922, "access.json": 922, "limits.json": 922})
        self.assertEqual(baseline._summary(controls, 10647, counts)["assigned"], 495)
        for name in counts:
            with self.subTest(name=name), self.assertRaisesRegex(ValueError, "incomplete"):
                baseline._summary(controls, 10647, counts - Counter({name: 1}))
