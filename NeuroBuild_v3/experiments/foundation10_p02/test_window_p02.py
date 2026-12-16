"""Entry and release checks with synthetic windows. No device, socket, service or CAD."""
from contextlib import nullcontext
from datetime import datetime, timedelta
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import run_p02 as app
import local
import window


def args(**overrides):
    values = dict(execute=True, exclusive_now=True, seal="fixture", until_kst=None,
                  exclusive_through_release=True)
    return SimpleNamespace(**{**values, **overrides})


class Entry(unittest.TestCase):
    def test_fresh_window_required(self):
        now = datetime(2001, 2, 3, tzinfo=window.ZONE)
        for case in (args(execute=False), args(exclusive_now=False), args(exclusive_through_release=False),
                     args(until_kst=now), args(until_kst=now - timedelta(seconds=1)),
                     args(until_kst=datetime(2002, 1, 1))):
            with self.assertRaises(ValueError):
                window.authorization(case, now)
        window.authorization(args(until_kst=now+timedelta(seconds=1), exclusive_through_release=False), now)
        window.authorization(args(), now)

    def test_wrong_or_used_seal_never_reaches_lock(self):
        for pristine, seal in ((False, "fixture"), (True, "other")):
            with (patch.object(local, "gpu_lock") as lock,
                  patch.object(app.freeze, "inspect", return_value=(dict(pristine=pristine, seal=seal), {})),
                  self.assertRaisesRegex(ValueError, "spent or wrong")):
                app.start(args())
            lock.assert_not_called()

    def test_cleanup_on_collection_failure(self):
        with TemporaryDirectory(dir=local.BASE / "tmp") as folder:
            root = Path(folder)
            with (patch.object(app.st, "LAB", root), patch.object(app.freeze, "LIVE", root),
                  patch.object(app.freeze, "inspect", return_value=(dict(pristine=True, seal="fixture"), {})),
                  patch.object(local, "gpu_lock", return_value=nullcontext()),
                  patch.object(local, "config", return_value={}), patch.object(window, "inventory_module"),
                  patch.object(window, "before", return_value={}), patch.object(app, "execute",
                        side_effect=ValueError("held pilot")),
                  patch.object(window, "finish", return_value=dict(handoff="mock", returned=True)) as finish,
                  patch("builtins.print"), self.assertRaisesRegex(ValueError, "held pilot")):
                app.start(args())
            finish.assert_called_once()
            self.assertTrue((root / "window/interrupted.json").is_file())
            self.assertTrue((root / "window/end.json").is_file())
            self.assertFalse((root / "completed.json").exists())

    def test_single_service_record_and_final_memory(self):
        before = dict(kst="start", uid="mine", processes=dict(service=[], cad=[]), listener=None,
                      cad_free=[True, True],
                      devices={k: dict(mib=15, compute={}, graphics=[]) for k in ("mine", "other")})
        with TemporaryDirectory(dir=local.BASE / "tmp") as temp:
            root = Path(temp)
            (root / "service").mkdir()
            doc = dict(pids=[], returned=True, monitor_ok=True, samples=10, pending=None)
            (root / "service/released.json").write_text(json.dumps(doc))
            for extra, expected in [(0, True), (1, False)]:
                devices = {k: dict(v) for k, v in before["devices"].items()}
                devices["mine"]["mib"] += extra
                with patch.object(window, "snapshot", return_value=dict(before, devices=devices)):
                    outcome = window.finish(root / "window", {}, None, before)
                self.assertIs(outcome["returned"], expected)
                self.assertTrue(outcome["monitor_ok"])

    def test_failed_release_cannot_score(self):
        import live_gpu
        with (patch.object(live_gpu, "Live") as live, patch.object(app.ledger, "send"),
              patch.object(app.scoring, "finish") as assess):
            live.return_value.__exit__.side_effect = RuntimeError("release failed")
            with self.assertRaisesRegex(RuntimeError, "release failed"):
                app.execute(None, None, {}, lambda: True)
            assess.assert_not_called()

    def test_real_collection_must_release_before_read_or_cad(self):
        import live_gpu
        events = []
        with TemporaryDirectory(dir=local.BASE / "tmp") as tmp:
            root = Path(tmp)
            with (patch.object(app.st, "LAB", root), patch.object(live_gpu, "Live") as live,
                  patch.object(app.ledger, "send", side_effect=lambda *a, **k: events.append("send")),
                  patch.object(app.ledger, "read_complete", side_effect=lambda *a, **k: events.append("read")),
                  patch.object(app.scoring, "finish", side_effect=lambda *a, **k: events.append("score"))):
                live.return_value.__exit__.side_effect = lambda *a: events.append("released")
                app.execute(root, "fake", {}, lambda: True)
        self.assertEqual(events, ["send", "released", "read", "score"])

    def test_completion_binds_release_after_scoring(self):
        state = dict(pristine=True, seal="fixture", history=dict(p01={"hold": True}, technical={"synthetic": 3}))
        release = dict(handoff="mock", returned=True, monitor_ok=True)
        with TemporaryDirectory(dir=local.BASE / "tmp") as folder:
            root = Path(folder)
            with (patch.object(app.st, "LAB", root), patch.object(app.freeze, "LIVE", root),
                  patch.object(app.freeze, "inspect", return_value=(state, {})),
                  patch.object(local, "gpu_lock", return_value=nullcontext()),
                  patch.object(local, "config", return_value={}), patch.object(window, "inventory_module"),
                  patch.object(window, "before", return_value={}),
                  patch.object(app, "execute", return_value={"replayed": 96}),
                  patch.object(window, "finish", return_value=release), patch("builtins.print"),
                  patch.object(app.ledger, "status", return_value={"hold": []})):
                final = app.start(args())
            self.assertEqual(json.loads((root / "completed.json").read_bytes()), final)
            self.assertEqual(final["release_sha256"], app.st.sha((root / "window/end.json").read_bytes()))
            self.assertEqual(final["result"]["replayed"], 96)
            self.assertTrue(final["previous"]["hold"])
