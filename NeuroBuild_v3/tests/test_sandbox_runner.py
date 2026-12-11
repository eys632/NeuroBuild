import base64
import json
import struct
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from uuid import UUID

from backend import sandbox_runner as runner


VM_ID = UUID("f0ad86f9-94f7-4000-82bc-a885dbd2165e")
INPUT_IFC = b"ISO-10303-21;\nEND-ISO-10303-21;"
RETURNED_IFC = b"ISO-10303-21;\nHEADER;\nENDSEC;\nEND-ISO-10303-21;"


def successful_result(job_id, indices=None):
    return {
        "version": 1, "job_id": job_id, "status": "succeeded", "duration_ms": 9,
        "stdout": "created", "stderr": "", "error": None, "resource_violation": None,
        "verification": {"status": "passed", "detail": "verified in the test stub"},
        "ifc_base64": base64.b64encode(RETURNED_IFC).decode("ascii"),
        "objects": [{
            "id": "synthetic-1", "kind": "wall", "name": "Synthetic wall",
            "x": 0, "y": 0, "z": 0, "width": 1, "depth": 1, "height": 1, "color": "#011233",
            "mesh": {"vertices": [0, 0, 0, 1, 0, 0, 0, 1, 0], "indices": indices if indices is not None else [0, 1, 2]},
        }],
        "warnings": [],
    }


class MockConnection:
    def __init__(self, response):
        self.response = response
        self.sent = b""

    def __enter__(self):
        return self

    def __exit__(self, *_args):
        return False

    def settimeout(self, timeout):
        if timeout <= 0:
            raise TimeoutError

    def sendall(self, data):
        self.sent += data

    def recv(self, length):
        chunk = self.response[:min(length, 3)]
        self.response = self.response[len(chunk):]
        return chunk


class SandboxRunnerTests(unittest.TestCase):
    def setUp(self):
        test_root = runner.SANDBOX_ROOT.parent
        test_root.mkdir(exist_ok=True)
        temporary = self.enterContext(tempfile.TemporaryDirectory(prefix="phase1-host-test-", dir=test_root))
        self.root = Path(temporary) / "sandbox"
        self.root.mkdir()
        self.enterContext(patch.object(runner, "SANDBOX_ROOT", self.root))
        self.enterContext(patch.dict("os.environ", {runner.VM_ID_VARIABLE: ""}))
        (self.root / "vm-id.txt").write_text(str(VM_ID), encoding="utf-8-sig")

    def test_verified_result_publishes_exact_ifc_and_read_only_scene(self):
        def exchange(vm_id, request, timeout):
            self.assertEqual(vm_id, VM_ID)
            self.assertEqual(request["code"], "reviewed fixture")
            self.assertEqual(base64.b64decode(request["input_ifc"]), INPUT_IFC)
            self.assertEqual(request["limits"]["cpu_percent"], 100)
            self.assertGreater(timeout, 30)
            self.assertEqual(runner.get_job(request["job_id"])["status"], "running")
            return successful_result(request["job_id"])

        with patch.object(runner, "_exchange", side_effect=exchange):
            metadata = runner.run_code("reviewed fixture", INPUT_IFC)

        job_id = metadata["job_id"]
        self.assertEqual(metadata["status"], "succeeded")
        self.assertTrue(metadata["artifact_available"])
        self.assertEqual(runner.get_job(job_id), metadata)
        self.assertEqual(runner.read_artifact(job_id, "candidate.ifc"), RETURNED_IFC)
        scene = json.loads(runner.read_artifact(job_id, "scene.json"))
        self.assertEqual(scene["objects"][0]["mesh"]["indices"], [0, 1, 2])
        self.assertFalse(scene["objects"][0]["movable"])

        (self.root / "runs" / job_id / "candidate.ifc").write_bytes(b"tampered")
        with self.assertRaises(FileNotFoundError):
            runner.read_artifact(job_id, "candidate.ifc")
        with self.assertRaises(FileNotFoundError):
            runner.read_artifact(job_id, "../result.json")

    def test_wrong_mesh_index_prevents_artifact_publication(self):
        def exchange(_vm_id, request, _timeout):
            return successful_result(request["job_id"], [0, 2, 3])

        with patch.object(runner, "_exchange", side_effect=exchange):
            metadata = runner.run_code("fixture")
        self.assertEqual(metadata["status"], "failed")
        self.assertIn("index", metadata["error"])
        self.assertFalse(metadata["artifact_available"])
        self.assertEqual(list((self.root / "runs" / metadata["job_id"]).iterdir()), [
            self.root / "runs" / metadata["job_id"] / "result.json",
        ])

    def test_verified_flag_is_required_even_when_guest_status_is_success(self):
        def exchange(_vm_id, request, _timeout):
            return successful_result(request["job_id"]) | {"verification": {"status": "failed", "detail": "invalid"}}

        with patch.object(runner, "_exchange", side_effect=exchange):
            metadata = runner.run_code("fixture")
        self.assertEqual(metadata["status"], "failed")
        self.assertFalse(metadata["artifact_available"])

    def test_readiness_tracks_real_exchange_and_never_uses_wildcard(self):
        with patch.object(runner, "_exchange", return_value={"version": 1, "status": "ready"}) as exchange:
            self.assertEqual(runner.sandbox_status()["status"], "ready")
        exchange.assert_called_once_with(VM_ID, {"version": 1, "operation": "status"}, runner.STATUS_TIMEOUT)

        with patch.dict("os.environ", {runner.VM_ID_VARIABLE: "a42e7cda-d03f-480c-9cc2-a4de20abb878"}):
            with patch.object(runner, "_exchange") as exchange:
                status = runner.sandbox_status()
        self.assertEqual(status["status"], "unavailable")
        exchange.assert_not_called()

    def test_frame_reader_accepts_split_reads_and_rejects_oversize_before_body(self):
        request = {"version": 1, "operation": "status"}
        payload = b'{"version":1,"status":"ready"}'
        channel = MockConnection(struct.pack("!I", len(payload)) + payload)
        with patch.object(runner, "_connect", return_value=channel):
            self.assertEqual(runner._exchange(VM_ID, request, 1), {"version": 1, "status": "ready"})
        self.assertEqual(struct.unpack("!I", channel.sent[:4])[0], len(channel.sent) - 4)
        self.assertEqual(json.loads(channel.sent[4:]), request)

        with patch.object(runner, "_connect", return_value=MockConnection(struct.pack("!I", runner.MAX_FRAME + 1))):
            with self.assertRaisesRegex(runner.SandboxError, "size"):
                runner._exchange(VM_ID, request, 1)

    def test_invalid_run_limits_keep_the_job_and_transport_untouched(self):
        with patch.object(runner, "_exchange") as exchange:
            with self.assertRaisesRegex(ValueError, "memory_mib"):
                runner.run_code("fixture", limits=runner.RunLimits(memory_mib=8192))
        exchange.assert_not_called()
        self.assertFalse((self.root / "runs").exists())


if __name__ == "__main__":
    unittest.main()

