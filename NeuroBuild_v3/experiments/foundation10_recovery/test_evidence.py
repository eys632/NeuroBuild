"""Authenticate only the original synthetic interruption. No host or service access."""
import bootstrap

from contextlib import ExitStack
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase, main
from unittest.mock import patch

import evidence
import incident
import stage10 as st
from stage10 import encode, sha
from test_incident import fixture


class InitialEvidence(TestCase):
    def setUp(self):
        stack = ExitStack()
        self.addCleanup(stack.close)
        for name in ("socket.socket", "subprocess.Popen", "cad10.run", "guard10.Live.__enter__",
                     "guard10._devices", "guard10._equipment"):
            stack.enter_context(patch(name, side_effect=AssertionError("offline only")))
        lab = Path(stack.enter_context(TemporaryDirectory(dir=st.private_folder(st.LAB),
                                                        prefix="synthetic-evidence-")))
        stack.enter_context(patch.object(incident, "LAB", lab))
        stack.enter_context(patch.object(evidence, "HOST", lab / "host"))
        stack.enter_context(patch.object(evidence, "COMMITMENT", None))
        self.run_dir = lab / "s10-00000000-p00"
        self.phase = self.run_dir / "phase2"
        self.service = self.phase / "service" / ("a" * 32)
        self.window = self.phase / "windows" / ("b" * 32)
        self.op = self.run_dir / "operations"
        self.index = self.op / "pre-dispatch-evidence.json"
        inputs = self.run_dir / "phase1"
        for folder in (inputs, evidence.HOST, self.op, self.service, self.window):
            folder.mkdir(parents=True)
        (inputs / "files.sha256").write_bytes(b"synthetic list")
        (inputs / "provisional.json").write_bytes(b"{}")
        (evidence.HOST / "session_host.py").write_bytes(b"# synthetic")
        self.verify = stack.enter_context(patch.object(st, "verify", return_value=sha(b"{}")))

        docs = fixture()
        end = json.loads(docs["end.json"])
        end.update(status="returned", services=[dict(returned=True, monitor_ok=False, samples=3,
                                                     pending=None, remaining=[])])
        docs["end.json"] = encode(end)
        for directory, names in ((self.service, incident.SERVICE_FILES),
                                 (self.window, incident.WINDOW_FILES), (self.op, {"start-01.log"})):
            for name in names:
                (directory / name).write_bytes(docs[name])

        controls = []
        folder = self.phase / "calibration"
        (folder / "evidence").mkdir(parents=True)
        for n in range(33):
            key = f"case-{n}"
            (folder / key).mkdir()
            failure = "edit-02" if n >= 24 else None
            row = dict(key=key, stage="synthetic")
            states = {f"edit-{i:02}": dict(passed=f"edit-{i:02}" != failure) for i in range(15)}
            proof = encode(dict(row=row, first=failure, states=states))
            (folder / "evidence" / (key + ".json")).write_bytes(proof)
            controls.append(dict(**row, expected_first=failure, proof=sha(proof)))
        inventory = dict(sha256=sha(b"# synthetic"))
        final = json.loads(docs["final.json"])
        final.update(calibration=controls, parent=st.PARENT, requirements=st.REQUIREMENTS,
                     provisional=sha(b"{}"), environment=dict(inventory=inventory))
        (self.phase / "final.json").write_bytes(encode(final))
        (self.phase / "provisional.sha256").write_text(final["provisional"])
        (self.phase / "final.sha256").write_text(sha(encode(final)))
        self.history = dict(service_folder=self.service.name, window=self.window.name,
                            before_request=True, confirmed=0, unresolved=0, returned=True,
                            monitor_status="failed", active_monitor_samples=3, release_time=end["end_kst"],
                            error=json.loads(docs["monitor-failure.json"]))
        self.seal_fixture()

    def seal_fixture(self, **changes):
        """Pin each logical contradiction too, so it cannot fail merely on a stale digest."""
        hashes = {p.relative_to(self.phase).as_posix(): sha(p.read_bytes())
                  for p in self.phase.rglob("*") if p.is_file()}
        self.assertEqual(len(hashes), 44)
        index = dict(self.history, sha256=hashes, final=hashes["final.json"])
        index.update(changes)
        self.index.write_bytes(encode(index))
        evidence.COMMITMENT = sha(encode(evidence.pins(self.run_dir)))

    def original(self, pristine=True):
        return evidence.original(self.run_dir, pristine=pristine)

    def test_verified_return_never_grants_authorization(self):
        def snapshot():
            return {p: p.read_bytes() for p in self.run_dir.rglob("*") if p.is_file()}

        before = snapshot()
        result = self.original()
        self.assertEqual(result, self.original(False))
        self.assertEqual(before, snapshot())
        self.assertEqual((result["files"], result["calibration"]), (44, 33))
        self.assertEqual(result["limits"], dict(pilot_limit=1, natural=72, diagnostic=24))
        self.assertEqual(result["original_reservations"], 0)
        self.assertIsNone(result["original_pending"])
        self.assertIs(result["original_returned"], True)
        self.assertIs(result["original_monitor_ok"], False)
        self.assertIs(result["authorization"], False)

    def test_receipts_and_other_index_contradictions(self):
        for field, value in (("before_request", False), ("confirmed", 1), ("unresolved", 1),
                             ("returned", False), ("monitor_status", "ok"), ("error", {}),
                             ("active_monitor_samples", 2), ("release_time", "other")):
            self.seal_fixture(**{field: value})
            for pristine in (True, False):
                with self.subTest(field=field, pristine=pristine), self.assertRaises(ValueError):
                    self.original(pristine)

    def test_first_attempt_forbids_any_ledger_or_request_artifact(self):
        for file in (self.phase / "journal", self.phase / "anchor", self.phase / "gate.json",
                     self.service / "pilot-before.json", self.service / "pilot-after.json"):
            file.write_bytes(b"{}")
            with self.subTest(file=file.name), self.assertRaises(ValueError):
                self.original()
            file.unlink()

    def test_pending_response_and_failed_release(self):
        path = self.service / "released.json"
        initial = json.loads(path.read_bytes())
        for field, value in (("pending", "pilot"), ("pilot_sha256", sha(b"response")),
                             ("returned", False), ("monitor_ok", True)):
            path.write_bytes(encode(dict(initial, **{field: value})))
            self.seal_fixture()
            with self.subTest(field=field), self.assertRaisesRegex(ValueError, "release or monitor"):
                self.original()

    def test_window_reservations_or_residue_block_release(self):
        path = self.window / "end.json"
        end = json.loads(path.read_bytes())
        service, = end["services"]
        for change in (dict(pending="pilot"), dict(remaining=["other"]), dict(returned=False)):
            path.write_bytes(encode(dict(end, services=[dict(service, **change)])))
            self.seal_fixture()
            with self.subTest(change=change), self.assertRaisesRegex(ValueError, "cleanup or reservation"):
                self.original()

    def test_monitor_failure_alone_is_not_the_original_incident(self):
        path = self.service / "monitor-failure.json"
        error = dict(wall_ns=5, error="device sample gap")
        path.write_bytes(encode(error))
        self.seal_fixture(error=error)
        with self.assertRaisesRegex(ValueError, "different failure"):
            self.original()

    def test_service_post_load_and_dispatch_markers(self):
        for path, markers in ((self.service / "serve.log", (b"POST /api/chat", b"POST /other",
                                                            b"/api/generate", b"offloaded 1")),
                              (self.op / "start-01.log", (b"[pilot]", b"[natural]", b"[diagnostic]"))):
            old = path.read_bytes()
            for marker in markers:
                path.write_bytes(old + b"\n" + marker)
                self.seal_fixture()
                with self.subTest(marker=marker), self.assertRaisesRegex(ValueError, "request or load"):
                    self.original()
            path.write_bytes(old)

    def test_changed_or_missing_historical_proofs(self):
        for path in (self.phase / "calibration/evidence/case-24.json", self.window / "begin.json",
                     self.service / "monitor.jsonl", self.op / "start-01.log"):
            old = path.read_bytes()
            path.write_bytes(old + b" ")
            for pristine in (True, False):
                with self.subTest(path=path.name, pristine=pristine), self.assertRaises(ValueError):
                    self.original(pristine)
            path.unlink()
            with self.assertRaises((ValueError, FileNotFoundError)):
                self.original(False)
            path.write_bytes(old)

    def test_wrong_first_failed_state_despite_valid_file_hashes(self):
        path = self.phase / "final.json"
        final = json.loads(path.read_bytes())
        final["calibration"][-1]["expected_first"] = "edit-04"
        path.write_bytes(encode(final))
        (self.phase / "final.sha256").write_text(sha(encode(final)))
        self.seal_fixture()
        with self.assertRaisesRegex(ValueError, "calibration mismatch"):
            self.original()

    def test_new_attempt_cannot_replace_original(self):
        later = self.service.with_name("c" * 32)
        later.mkdir()
        (later / "serve.log").write_bytes(b"POST /api/chat")
        self.window.with_name("d" * 32).mkdir()
        (self.phase / "journal").mkdir()
        with self.assertRaisesRegex(ValueError, "one original attempt"):
            self.original()
        self.assertEqual(self.original(False)["service"], self.service.name)
        (self.service / "serve.log").write_bytes(b"POST /api/chat")
        with self.assertRaises(ValueError):
            self.original(False)

    def test_changed_run_identity_is_rejected_before_verification(self):
        self.run_dir = self.run_dir.rename(self.run_dir.with_name("s10-00000000-p01"))
        with self.assertRaisesRegex(ValueError, "wrong run"):
            self.original()
        self.verify.assert_not_called()

    def test_host_or_provisional_drift(self):
        self.verify.return_value = sha(b"changed")
        with self.assertRaisesRegex(ValueError, "changed provisional"):
            self.original()
        self.verify.return_value = sha(b"{}")
        (evidence.HOST / "session_host.py").write_bytes(b"# other")
        with self.assertRaisesRegex(ValueError, "wrong run"):
            self.original()

    def test_malformed_index_cannot_select_another_directory(self):
        for field in ("service_folder", "window"):
            self.seal_fixture(**{field: ".."})
            with self.subTest(field=field), self.assertRaisesRegex(ValueError, "unsafe identity"):
                self.original(False)


if __name__ == "__main__":
    main()
