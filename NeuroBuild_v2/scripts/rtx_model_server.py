#!/usr/bin/env python3
"""RTX V1 adapter for the existing owned-child/GPU-budget guard (GPU1 only)."""

import json
import os
from pathlib import Path
import signal
import socket
import subprocess
import threading

try:
    from .bounded_log import BoundedLogPipe
    from .model_guard import require, run_lifecycle
    from .model_server import LaunchConfig, PARENT_DEATH_BOOTSTRAP, _VllmRuntime, child_environment
    from .verify_model_listeners import verify_listeners
except ImportError:
    from bounded_log import BoundedLogPipe
    from model_guard import require, run_lifecycle
    from model_server import LaunchConfig, PARENT_DEATH_BOOTSTRAP, _VllmRuntime, child_environment
    from verify_model_listeners import verify_listeners

ROOT = Path(__file__).resolve().parents[1]
BOOTSTRAP = PARENT_DEATH_BOOTSTRAP + """
import json, runpy, subprocess
import torch
expected = subprocess.run(['nvidia-smi','-i','1','--query-gpu=uuid','--format=csv,noheader'],
                          check=True,capture_output=True,text=True,timeout=5).stdout.strip()
if torch.cuda.device_count() != 1 or str(torch.cuda.get_device_properties(0).uuid).lower().removeprefix('gpu-') != expected.lower().removeprefix('gpu-'):
    raise SystemExit('GPU_IDENTITY_MISMATCH')
print(json.dumps({'event':'GPU_IDENTITY_VERIFIED','physical_gpu_index':1,'logical_device':0}),flush=True)
runpy.run_module('vllm.entrypoints.openai.api_server',run_name='__main__')
"""


class RtxRuntime(_VllmRuntime):
    allowed_profiles = ("rtx5090",)

    def output_options(self, log):
        self.log_pipe = BoundedLogPipe(log)
        return {"stdout": self.log_pipe, "stderr": subprocess.STDOUT}

    def after_spawn(self, child):
        self.log_pipe.close_writer()

    def cleanup(self, report, safe_to_release):
        super().cleanup(report, safe_to_release)
        if hasattr(self, "log_pipe"):
            self.log_pipe.finish()

    def initial_fields(self, config):
        return {"runtime": "vllm0.29.0-cu129", "model_quality": "NOT_HUMAN_VERIFIED"}

    def validate(self, config, root, model):
        super().validate(config, root, model)
        with socket.socket() as probe:
            probe.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            try:
                probe.bind(("127.0.0.1", config.port))
            except OSError:
                require(False, "MODEL_ENDPOINT_IN_USE", "Refusing a duplicate model launch on an occupied loopback endpoint")

    def environment(self, config, root, environ):
        child = child_environment(config, root, environ)
        for obsolete in ("VLLM_USE_V1", "VLLM_ATTENTION_BACKEND", "VLLM_FLASH_ATTN_VERSION"):
            child.pop(obsolete, None)
        child.update(CUDA_VISIBLE_DEVICES="1", VLLM_WORKER_MULTIPROC_METHOD="spawn",
                     VLLM_ENABLE_V1_MULTIPROCESSING="1", VLLM_LOGGING_LEVEL="INFO",
                     VLLM_USE_FLASHINFER_SAMPLER="0")
        # Torch may load the system libstdc++ before Conda's SQLite/ICU.
        # Keep the newer ABI in this child environment, never change system libs.
        child["LD_LIBRARY_PATH"] = str(root / ".conda-vllm/lib")
        return child

    def prepare(self, config, root, report):
        report["rendezvous"] = {"kind": "VLLM_UNI_FILE_STORE", "world_size": 1, "gloo_interface": "lo"}
        self.last_check = 0
        return [str(root / ".conda-vllm/bin/python"), "-c", BOOTSTRAP, str(os.getpid()),
                "--model", str(config.model_path), "--served-model-name", config.served_model_name,
                "--host", "127.0.0.1", "--port", str(config.port), "--tensor-parallel-size", "1",
                "--distributed-executor-backend", "uni", "--enforce-eager", "--dtype", "bfloat16",
                "--max-model-len", "4096", "--max-num-seqs", "1", "--max-num-batched-tokens", "4096",
                "--gpu-memory-utilization", str(config.gpu_memory_utilization),
                "--structured-outputs-config.backend", "xgrammar", "--disable-log-stats",
                "--disable-uvicorn-access-log"]

    def observe(self, child, report):
        # Traverse this owned child's descendants only, never enumerate other
        # users/process command lines. Listeners may appear after startup.
        import time
        if time.monotonic() - self.last_check < 5:
            return
        self.last_check = time.monotonic()
        pending, checked = [child.pid], []
        while pending:
            pid = pending.pop()
            path = Path(f"/proc/{pid}")
            try:
                require(path.stat().st_uid == os.getuid(), "FOREIGN_PROCESS", "Unexpected child ownership")
                pending.extend(int(value) for value in (path / "task" / str(pid) / "children").read_text().split())
            except FileNotFoundError:
                continue
            result = verify_listeners(pid)
            require("NON_LOOPBACK_LISTENER" not in result["reason_codes"], "NON_LOOPBACK_LISTENER", "Owned model listener was not loopback")
            if result["snapshot_complete"]:
                checked.append({"pid": pid, "listeners": result["listeners"], "all_loopback": result["all_loopback"]})
        report["owned_listener_snapshots"] = checked


def main():
    manifest = json.loads((ROOT / "runtime/models/qwen3-4b-instruct-2507.json").read_text())
    model = ROOT / "var/models" / manifest["model_id"].replace("/", "--") / manifest["revision"]
    config = LaunchConfig("rtx5090", model, "bfloat16", 16000,
        ROOT / "var/logs/rtx-model.log", ROOT / "var/reports/rtx-model.json",
        max_seconds=43200, gpu_memory_utilization=0.45, torch_memory_fraction=None)
    stop = threading.Event()
    for sig in (signal.SIGTERM, signal.SIGINT):
        signal.signal(sig, lambda *_: stop.set())
    result = run_lifecycle(config, RtxRuntime(), stop_requested=stop.is_set)
    print(json.dumps({key: result.get(key) for key in ("state", "reason", "child_exit_code")}), flush=True)
    return 0 if result.get("reason") in ("STOP_REQUESTED", "TIME_LIMIT") else 1


if __name__ == "__main__":
    raise SystemExit(main())
