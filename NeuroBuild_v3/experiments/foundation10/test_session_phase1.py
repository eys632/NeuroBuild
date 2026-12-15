"""Only fake sources and in-memory device decisions. No live authorization."""
from pathlib import Path
import os
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import dispatch10
import session10 as app
from stage10 import sha, encode


class Admission(unittest.TestCase):
    def test_held_or_invalid_pilot_is_never_reused(self):
        for row in (dict(state="reserved"), dict(state="confirmed", hold=True),
                    dict(state="confirmed", hold=False, stage="truncated")):
            with self.assertRaisesRegex(ValueError, "incomplete pilot"):
                app.verified_pilot(row, None)

    def test_held_stops_before_service(self):
        rows = {"pilot": dict(hold=True)}
        with patch.object(app, "plans", return_value=([], [])), patch.object(app, "lane", return_value=rows), \
             patch.object(app.guard10, "Live", side_effect=AssertionError("service")):
            with self.assertRaises(dispatch10.Hold):
                app.collect(None, "a"*64, lambda: False)

    def test_resume_requires_current_approval(self):
        import datetime as dt
        with patch.object(app, "LAB", Path("/never-called")), patch.object(app.st, "validate_run"), \
             patch.object(app.st, "exclusive"), patch.object(app.st, "verify", return_value="a"*64), \
             patch.object(app, "run_live", side_effect=AssertionError("not authorized")), \
             patch("builtins.print"), patch("os.umask"):
            name = "s10-"+"0"*8+"-p00"
            with self.assertRaisesRegex(ValueError, "exclusive KST"):
                app.main(["resume", name, "--seal", "a"*64])
            with self.assertRaisesRegex(ValueError, "explicit provisional"):
                app.main(["start", name, "--authorized-exclusive-until", "2001-01-01T01:00:00+09:00"])
        with patch("release10.capture", side_effect=AssertionError("no equipment")):
            with self.assertRaisesRegex(ValueError, "no current window"):
                app.run_live(Path("."), "a"*64, dt.datetime(2001, 1, 1, tzinfo=app.ZONE), False)

    def test_response_digest_and_probe_both_required(self):
        digest = sha(app.guard10.pilot_bytes())
        r = dict(state="confirmed", hold=False, stage="ok", text="synthetic evidence",
                 request_sha=digest, response_sha="a"*64)
        def check(**change):
            proof = encode(dict(dict(request_sha256=digest, response_sha256="a"*64,
                                     proof=dict(positive=1)), **change))
            with patch.object(app, "source", return_value=proof), patch.object(app, "read", return_value=sha(proof)):
                self.assertEqual(app.verified_pilot(r, Path(".")), sha(proof))
        check()
        for bad in (dict(response_sha256="b"*64), dict(proof={"positive": 0})):
            with self.assertRaisesRegex(ValueError, "pilot and receipt"):
                check(**bad)

    def test_complete_collection_skips_service(self):
        pilot = {"pilot": dict(hold=False, state="confirmed", receipt_sha="receipt")}
        data = {"key": dict(hold=False, state="confirmed")}
        folder = Path("offline-session")
        with patch.object(app, "plans", return_value=([], [])), \
             patch.object(app, "lane", side_effect=[pilot, data]), \
             patch.object(app, "private_folder", return_value=folder), \
             patch.object(Path, "iterdir", return_value=[folder/"s"]), \
             patch.object(Path, "resolve", lambda x: x), patch.object(Path, "is_dir", return_value=True), \
             patch.object(Path, "exists", return_value=True), \
             patch.object(app, "read", side_effect=[dict(returned=True, pending=None, monitor_ok=True,
                                                        pilot_sha256="digest"),
                                                   dict(pilot_sha256="digest"),
                                                   dict(seal="digest", pilot="digest", receipt="receipt")]), \
             patch.object(app, "check_observations"), \
             patch.object(app, "verified_pilot", return_value="digest"), \
             patch.object(app.guard10, "Live", side_effect=AssertionError("no reloading")):
            self.assertEqual(app.collect(folder, "digest", lambda: False), data)


class Checkpoints(unittest.TestCase):
    def setUp(self):
        tmp = Path(os.environ.get("TMPDIR", ""))
        if not tmp.is_absolute() or not tmp.is_relative_to(app.LAB) or tmp.resolve() != tmp:
            self.skipTest("private temporary directory required")
        work = TemporaryDirectory(dir=tmp)
        self.addCleanup(work.cleanup)
        self.folder = Path(work.name)

    def test_unexpected_checkpoint_blocks_instead_of_replacing(self):
        p = self.folder/"evidence"
        app.preserve(p, b"first")
        app.preserve(p, b"first")
        with self.assertRaisesRegex(ValueError, "changed checkpoint"):
            app.preserve(p, b"different")
        self.assertEqual(p.read_bytes(), b"first")

    def test_missing_anchor_not_a_fresh_lane(self):
        (self.folder/"journal/live/pilot").mkdir(parents=True)
        with self.assertRaises((ValueError, FileNotFoundError)):
            app.lane(self.folder, [("pilot", b"synthetic")], "b"*64, True)

    def test_guard_evidence_is_bound_to_receipt(self):
        point = self.folder/"service/attempt"
        app.preserve(point/"slot-before.json", encode(dict(posts=4)))
        app.preserve(point/"slot-after.json", encode(dict(posts=5, request_sha256="r", response_sha256="s",
                     sample=dict(loaded=True, runner=dict(pid=3)))))
        rows = {"slot": dict(state="confirmed", request_sha="r", response_sha="s")}
        app.check_observations(self.folder, rows)
        rows["slot"]["response_sha"] = "wrong"
        with self.assertRaisesRegex(ValueError, "guard receipt"):
            app.check_observations(self.folder, rows)

    def test_independent_result_pin(self):
        key, doc = "demo", {"row": {"stage": "pass"}}
        stamp = app.checkpoint(self.folder/"primary", key, doc)
        result = dict(proofs={key: stamp})
        app.preserve(self.folder/"primary.json", encode(result))
        self.assertEqual(app.saved_report(self.folder, "primary"), result)
        (self.folder/"primary/evidence/demo.json").write_bytes(b"{}")
        with self.assertRaisesRegex(ValueError, "evidence drift"):
            app.saved_report(self.folder, "primary")
