"""One private, pinned project configuration. Never fall back to other paths."""

import fcntl
import hashlib
import json
import os
from contextlib import contextmanager
from pathlib import Path
import re
import stat
import subprocess
import uuid

from device import require, Stop

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
BASE = ROOT / "runtime/implementation_gpu"
MODEL = "qwen3.5:27b"
PIN = "64ae5b1d651fb2709d5928ccb8dcfb4bb2cc9c2c8001ac34497e36a6cf905b59"
HOST = "127.0.0.1"
PORT = 11506
URL = f"http://{HOST}:{PORT}"
MANIFEST = "manifests/registry.ollama.ai/library/qwen3.5/27b"


def safe(path, folder=False, private=False):
    path = Path(path)
    require(path.is_absolute() and path.is_relative_to(ROOT) and ".." not in path.parts, "outside_project")
    for p in [*reversed(path.parents), path]:
        require(not p.is_symlink(), "linked_path")
    s = path.stat()
    require(
        (stat.S_ISDIR if folder else stat.S_ISREG)(s.st_mode) and s.st_uid == os.getuid(), "unsafe_path"
    )
    require(not private or (not s.st_mode & 0o077 and (folder or s.st_nlink == 1)), "not_private")
    return path


def save(path, doc):
    safe(path.parent, True, True)
    with path.open("x", encoding="utf8") as f:
        json.dump(doc, f, ensure_ascii=False, allow_nan=False, indent=2)
        f.flush()
        os.fsync(f.fileno())


def read(path):
    return json.loads(safe(path, private=True).read_bytes())


def config():
    safe(BASE, True, True)
    data = read(BASE / "config/local.json")
    for key in ("gpu_uuid", "peer_uuid"):
        value = data[key]
        require(value == "GPU-" + str(uuid.UUID(value[4:])), "invalid_uuid")
    require(
        data["gpu_uuid"] != data["peer_uuid"]
        and data["endpoint"] == URL
        and data["model"] == MODEL
        and data["digest"] == PIN
        and data["version"] == "0.40.21",
        "wrong_configuration",
    )
    for key in ("tools", "models"):
        data[key] = ROOT / data[key]
    require(
        data["models"] == ROOT / "runtime/foundations/09/models"
        and data["tools"] == ROOT / "runtime/foundations/09/tools/ollama",
        "wrong_store",
    )
    return data


def digest(path):
    h = hashlib.sha256()
    with safe(path).open("rb") as stream:
        for chunk in iter(lambda: stream.read(2**20), b""):
            h.update(chunk)
    return h.hexdigest()


def signature(path):
    s = safe(path).stat()
    require(s.st_nlink == 1, "multiple_links")
    return [s.st_dev, s.st_ino, s.st_nlink, s.st_size, s.st_mtime_ns, s.st_ctime_ns]


def model_check(cfg, full=False):
    model = safe(cfg["models"], True)
    manifest = safe(model / MANIFEST)
    require(manifest.stat().st_size < 4 * 2**20, "oversized_manifest")
    raw = manifest.read_bytes()
    require(hashlib.sha256(raw).hexdigest() == PIN, "manifest_mismatch")
    doc = json.loads(raw)
    files, sizes = {MANIFEST: signature(manifest)}, {}
    for entry in [doc["config"], *doc["layers"]]:
        value = entry["digest"]
        require(re.fullmatch("sha256:[0-9a-f]{64}", value), "invalid_digest")
        key = "blobs/" + value.replace(":", "-")
        path = model / key
        before = signature(path)
        require(before[3] == entry["size"], "size_mismatch")
        if full and key not in files:
            require(digest(path) == value[7:], "blob_mismatch")
        require(before == signature(path), "file_changed")
        files[key], sizes[key] = before, entry["size"]
    require(signature(manifest) == files[MANIFEST], "file_changed")
    return dict(files=files, blob_count=len(sizes), total_bytes=sum(sizes.values()), sha256=PIN, full=full)


def verified_store(cfg):
    data = model_check(cfg)
    seal = read(BASE / "config/store.json")
    require(
        seal["full"] is True and seal["files"] == data["files"] and seal["sha256"] == PIN, "store_changed"
    )
    return data


def cuda_only(cfg):
    lib = safe(cfg["tools"] / "lib/ollama", True)
    require(
        {p.name for p in lib.iterdir() if not p.is_symlink() and p.is_dir()} == {"cuda_v12", "cuda_v13"},
        "unexpected_backend",
    )
    for p in lib.rglob("*"):
        require("vulkan" not in p.name.lower(), "vulkan_plugin")
        if p.is_symlink():
            # Only in-library soname links from the pinned layout are valid.
            link = Path(os.readlink(p))
            require(
                len(link.parts) == 1
                and not link.is_absolute()
                and link.name.startswith("lib")
                and "vulkan" not in link.name.lower(),
                "external_library",
            )
    exe = safe(cfg["tools"] / "bin/ollama")
    runner = safe(lib / "llama-server")
    require(digest(exe) == cfg["ollama_sha256"] and digest(runner) == cfg["runner_sha256"], "tool_changed")
    return exe, runner


@contextmanager
def gpu_lock():
    safe(BASE, True, True)
    path = BASE / "gpu.lock"
    fd = os.open(path, os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW | os.O_NONBLOCK, 0o600)
    try:
        require(os.path.samestat(os.fstat(fd), safe(path, private=True).stat()), "changed_lock")
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise Stop("gpu_busy") from None
        yield fd
    finally:
        os.close(fd)


def listener():
    output = subprocess.check_output(
        ["/usr/bin/ss", "-H", "-lntp", f"sport = :{PORT}"], text=True, timeout=3
    )
    return parse_listener(output)


def parse_listener(output):
    if not output.strip():
        return None
    lines = output.splitlines()
    pids = re.findall(r"pid=(\d+)", output)
    require(len(lines) == len(pids) == 1 and lines[0].split()[3] == f"{HOST}:{PORT}", "unowned_listener")
    return int(pids[0])


def directory(base):
    path = safe(base, True, True) / uuid.uuid4().hex
    path.mkdir(mode=0o700)
    return path


def environment(out, cfg, index, service):
    for name in ("home", "cache", "tmp", "empty"):
        (out / name).mkdir(mode=0o700)
    env = dict(
        HOME=str(out / "home"),
        TMPDIR=str(out / "tmp"),
        XDG_CACHE_HOME=str(out / "cache"),
        CUDA_CACHE_PATH=str(out / "cache"),
        LANG="C.UTF-8",
        PATH="/usr/bin:/bin",
        CUDA_VISIBLE_DEVICES=cfg["gpu_uuid"],
        NEUROBUILD_GPU_INDEX=str(index),
        NEUROBUILD_OLLAMA_URL=URL,
    )
    if service:
        cache = safe(BASE / "cache", True, True) / "ollama-cuda"
        cache.mkdir(mode=0o700, exist_ok=True)
        env.update(
            CUDA_CACHE_PATH=str(safe(cache, True, True)),
            OLLAMA_MODELS=str(cfg["models"]),
            OLLAMA_HOST=f"{HOST}:{PORT}",
            OLLAMA_CONTEXT_LENGTH="16384",
            OLLAMA_NUM_PARALLEL="1",
            OLLAMA_MAX_LOADED_MODELS="1",
            OLLAMA_NO_CLOUD="1",
            OLLAMA_NOPRUNE="1",
            OLLAMA_VULKAN="0",
            VK_DRIVER_FILES=str(out / "empty"),
        )
    else:
        env.update(
            HF_HUB_OFFLINE="1",
            TRANSFORMERS_OFFLINE="1",
            HF_DATASETS_OFFLINE="1",
            HF_HOME=str(out / "cache/hf"),
            TORCH_HOME=str(out / "cache/torch"),
            HF_HUB_DISABLE_TELEMETRY="1",
            TOKENIZERS_PARALLELISM="false",
            OMP_NUM_THREADS="1",
            OPENBLAS_NUM_THREADS="1",
            MKL_NUM_THREADS="1",
            WORLD_SIZE="1",
        )
    return env
