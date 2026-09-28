"""Owned process identity and RTX child configuration, with CUDA hidden."""

import os
from pathlib import Path
import signal
import socket
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from scripts.internal import identity, run, signal_owned
from scripts.bounded_log import BoundedLogPipe, MARKER
from scripts.gpu_preflight import PreflightError
from scripts.model_server import LaunchConfig
from scripts.rtx_model_server import RtxRuntime


class InternalServiceTests(unittest.TestCase):
    def test_model_dispatch_sets_gpu1_before_guard_preflight(self):
        def guard():
            self.assertEqual(os.environ["CUDA_VISIBLE_DEVICES"], "1")
            return 0
        with patch.dict(os.environ, {"CUDA_VISIBLE_DEVICES": ""}, clear=True), \
             patch("scripts.internal.context", return_value=({"profile": "rtx5090"}, Path("var"), None, None, None)), \
             patch("scripts.rtx_model_server.main", side_effect=guard), self.assertRaises(SystemExit) as result:
            run("model")
        self.assertEqual(result.exception.code, 0)

    def test_bounded_log_drains_large_output_without_overwriting_existing_bytes(self):
        with tempfile.TemporaryFile() as output:
            output.write(b"existing evidence\n")
            output.flush()
            pipe = BoundedLogPipe(output, limit=512)
            child = subprocess.Popen([sys.executable, "-c", "import os; os.write(1, b'x'*1048576)"], stdout=pipe)
            pipe.close_writer()
            self.assertEqual(child.wait(timeout=5), 0)
            pipe.finish()
            self.assertFalse(pipe.thread.is_alive())
            output.seek(0)
            logged = output.read()
            self.assertEqual(len(logged), 512)
            self.assertTrue(logged.startswith(b"existing evidence\n"))
            self.assertTrue(logged.endswith(MARKER))

    def test_occupied_endpoint_refuses_model_launch_before_gpu_work(self):
        with tempfile.TemporaryDirectory(prefix="nb_model_endpoint_") as temporary, socket.socket() as listener:
            root = Path(temporary)
            model = root / "var/models/pinned"
            model.mkdir(parents=True)
            (model / "config.json").write_text("{}")
            runtime_python = root / ".conda-vllm/bin/python"
            runtime_python.parent.mkdir(parents=True)
            runtime_python.touch()
            listener.bind(("127.0.0.1", 0))
            listener.listen()
            config = LaunchConfig("rtx5090", model, "bfloat16", 16000,
                root / "var/logs/model.log", root / "var/reports/model.json", port=listener.getsockname()[1])
            with self.assertRaises(PreflightError) as caught:
                RtxRuntime().validate(config, root, model)
            self.assertEqual(caught.exception.code, "MODEL_ENDPOINT_IN_USE")

    def test_mismatched_identity_cannot_signal_then_owned_child_stops(self):
        child = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(20)"], env=dict(os.environ, CUDA_VISIBLE_DEVICES=""))
        self.addCleanup(lambda: child.poll() is None and child.kill())
        ticks = identity(child.pid)
        self.assertIsInstance(ticks, int)
        signal_owned({"pid": child.pid, "start_ticks": ticks+1})
        self.assertIsNone(child.poll())
        signal_owned({"pid": child.pid, "start_ticks": ticks})
        self.assertEqual(child.wait(timeout=5), -signal.SIGTERM)
        self.assertIsNone(identity(child.pid))

    def test_rtx_adapter_uses_only_gpu1_local_libraries_and_modern_protocol(self):
        with tempfile.TemporaryDirectory(prefix="nb_runtime_config_") as temporary:
            root = Path(temporary)
            model = root / "var/models/pinned"
            model.mkdir(parents=True)
            config = LaunchConfig("rtx5090", model, "bfloat16", 16000,
                root / "var/logs/model.log", root / "var/reports/model.json", torch_memory_fraction=None)
            runtime = RtxRuntime()
            env = runtime.environment(config, root, {})
            self.assertEqual(env["CUDA_VISIBLE_DEVICES"], "1")
            self.assertEqual(env["LD_LIBRARY_PATH"], str(root / ".conda-vllm/lib"))
            self.assertEqual(env["VLLM_HOST_IP"], "127.0.0.1")
            self.assertEqual(env["GLOO_SOCKET_IFNAME"], "lo")
            self.assertEqual(env["VLLM_USE_FLASHINFER_SAMPLER"], "0")
            self.assertNotIn("VLLM_USE_V1", env)
            command = runtime.prepare(config, root, {})
            self.assertEqual(command[command.index("--host")+1], "127.0.0.1")
            self.assertIn("--structured-outputs-config.backend", command)
            self.assertNotIn("--guided-decoding-backend", command)
