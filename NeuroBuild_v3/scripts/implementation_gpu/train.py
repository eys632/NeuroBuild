"""GPU-only child of gpu.py. This module does not import CUDA or read data at import time."""

import argparse
import ctypes
import fcntl
import hashlib
import importlib.metadata as metadata
import json
import math
import os
from pathlib import Path
import re
import stat
import sys
import time
import uuid

BASE = Path(__file__).resolve().parents[2] / "runtime/implementation_gpu"
MIB = 1 << 20
LIMIT = 128
RANK = 8
ALPHA = 16
SUPPORTED = {"llama": "LlamaForCausalLM", "qwen2": "Qwen2ForCausalLM", "qwen3": "Qwen3ForCausalLM"}


class Refused(Exception):
    """Stable, non-secret diagnostic code, never the underlying exception text."""


def require(condition, reason):
    if not condition:
        raise Refused(reason)


def rooted(value, directory=False, base=BASE, private=False):
    """No external traversal, symlinks or links to mutable originals."""
    path = Path(value).absolute()
    require(path.is_relative_to(base) and path != base and ".." not in path.parts, "outside_training_root")
    cursor = base.parent
    for segment in path.relative_to(cursor).parts:
        cursor /= segment
        require(not cursor.is_symlink(), "linked_path")
    info = path.stat()
    require(info.st_uid == os.getuid(), "unknown_owner")
    require(
        stat.S_ISDIR(info.st_mode) if directory else stat.S_ISREG(info.st_mode) and info.st_nlink == 1,
        "unexpected_file_type",
    )
    require(not private or not info.st_mode & 0o077, "private_directory_required")
    return path


def require_lock():
    require(os.environ.get("NB_GPU_MANAGED") == "1", "launcher_required")
    require(os.environ.get("NB_GPU_LOCK_FD", "").isdigit(), "missing_lock")
    fd = int(os.environ["NB_GPU_LOCK_FD"])
    lock = rooted(BASE / "gpu.lock")
    require(fd >= 3 and os.path.samestat(os.fstat(fd), lock.stat()), "wrong_lock")
    # Check another open description first. Reassertion on the inherited FD succeeds
    # only when that description owns the lock.
    with lock.open("rb") as probe:
        try:
            fcntl.flock(probe, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            return
        raise Refused("unlocked")


def checked_uuid(value):
    require(
        isinstance(value, str)
        and re.fullmatch(r"GPU-[a-fA-F0-9]{8}(?:-[a-fA-F0-9]{4}){3}-[a-fA-F0-9]{12}", value),
        "one_visible_uuid_required",
    )
    return "GPU-" + str(uuid.UUID(value[4:]))


def driver_uuid():
    """Query the UUID of logical ordinal zero in this child, independently of torch."""
    cuda = ctypes.CDLL("libcuda.so.1")
    count, device = ctypes.c_int(), ctypes.c_int()
    require(
        cuda.cuInit(0) == 0 and cuda.cuDeviceGetCount(ctypes.byref(count)) == 0 and count.value == 1,
        "driver_device_count",
    )
    require(cuda.cuDeviceGet(ctypes.byref(device), 0) == 0, "driver_ordinal")
    raw = (ctypes.c_ubyte * 16)()
    get_uuid = getattr(cuda, "cuDeviceGetUuid_v2", None) or cuda.cuDeviceGetUuid
    require(get_uuid(ctypes.byref(raw), device) == 0, "driver_uuid_unavailable")
    return "GPU-" + str(uuid.UUID(bytes=bytes(raw)))


def packages():
    result = {}
    for name in ("torch", "safetensors", "tokenizers", "accelerate", "transformers", "bitsandbytes"):
        try:
            result[name] = metadata.version(name)
        except metadata.PackageNotFoundError:
            result[name] = None
    return result


def start_cuda(result):
    expected = checked_uuid(os.getenv("CUDA_VISIBLE_DEVICES"))
    require(
        os.getenv("WORLD_SIZE", "1") == "1"
        and not any(v in os.environ for v in ("RANK", "LOCAL_RANK", "MASTER_ADDR", "MASTER_PORT")),
        "distributed_forbidden",
    )
    require(driver_uuid() == expected, "driver_uuid_mismatch")
    require(result["versions"]["torch"], "missing_torch")
    import torch

    torch.set_num_threads(1)
    require(torch.cuda.is_available() and torch.cuda.device_count() == 1, "pytorch_device_count")
    torch.cuda.set_device(0)
    require(torch.cuda.current_device() == 0, "pytorch_ordinal")
    attrs = torch.cuda.get_device_properties(0)
    raw_id = getattr(attrs, "uuid", None)
    if raw_id is not None:
        actual = (
            str(uuid.UUID(bytes=raw_id)) if isinstance(raw_id, bytes) else str(raw_id).removeprefix("GPU-")
        )
        require(str(uuid.UUID(actual)) == expected[4:], "pytorch_uuid_mismatch")
    require(
        not (torch.distributed.is_available() and torch.distributed.is_initialized()),
        "distributed_forbidden",
    )
    torch.cuda.reset_peak_memory_stats(0)
    tensor = torch.arange(32, dtype=torch.float32, device="cuda:0")
    require(tensor.device == torch.device("cuda:0") and tensor.sum().item() == 496, "gpu_tensor_check")
    torch.cuda.synchronize()
    free, total = torch.cuda.mem_get_info(0)
    result.update(
        gpu_uuid=expected,
        logical_device="cuda:0",
        device_count=torch.cuda.device_count(),
        device_name=attrs.name,
        torch_cuda=torch.version.cuda,
        driver_uuid_checked=True,
        torch_uuid_checked=raw_id is not None,
        tensor_device=str(tensor.device),
        free_bytes=free,
        total_bytes=total,
    )
    memory(torch, result)
    return torch


def memory(torch, result):
    result.update(
        allocated_bytes=torch.cuda.memory_allocated(0),
        peak_allocated_bytes=torch.cuda.max_memory_allocated(0),
        peak_reserved_bytes=torch.cuda.max_memory_reserved(0),
    )
    require(result["peak_allocated_bytes"] > 0, "no_cuda_memory")


def verify_devices(torch, model):
    devices = {str(t.device) for t in (*model.parameters(), *model.buffers())}
    require(devices == {"cuda:0"} and torch.cuda.current_device() == 0, "parameter_or_buffer_off_device")


def interval_start(torch):
    torch.cuda.synchronize(0)
    return dict(start_wall_ns=time.time_ns(), start_mono_ns=time.monotonic_ns())


def interval_end(torch, record, result, count):
    torch.cuda.synchronize(0)
    record.update(end_mono_ns=time.monotonic_ns(), end_wall_ns=time.time_ns())
    require(
        record["start_mono_ns"] < record["end_mono_ns"] and record["start_wall_ns"] < record["end_wall_ns"],
        "invalid_clock_interval",
    )
    result["intervals"].append(record)
    result["completed"] += count


def check_update(torch, optimizer, loss, tracked):
    require(
        loss.device == torch.device("cuda:0") and torch.isfinite(loss.detach()).item(), "nonfinite_loss"
    )
    loss.backward()
    grads = [p.grad for group in optimizer.param_groups for p in group["params"] if p.requires_grad]
    require(grads and all(g is not None and str(g.device) == "cuda:0" for g in grads), "missing_gradient")
    finite = torch.stack([torch.isfinite(g).all() for g in grads]).all()
    require(finite.item(), "nonfinite_gradient")
    # A causal first-token prediction may have no q-projection gradient. In
    # adapter runs check all trainable factors and require at least one change.
    params = tracked if isinstance(tracked, list) else [tracked]
    before = [p.detach().clone() for p in params]
    optimizer.step()
    changed = torch.stack([(p.detach() != old).any() for p, old in zip(params, before, strict=True)])
    require(changed.any().item(), "unchanged_parameter")
    require(
        torch.stack([torch.isfinite(p.detach()).all() for p in params]).all().item(), "nonfinite_parameter"
    )
    return float(loss.detach().item())


def checkpoint(torch, path, model, optimizer):
    with path.open("xb") as stream:
        torch.save(
            dict(version=1, step=1, model=model.state_dict(), optimizer=optimizer.state_dict()), stream
        )
        stream.flush()
        os.fsync(stream.fileno())
    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    saved = torch.load(path, weights_only=True, map_location="cuda:0")
    require(
        saved["version"] == 1
        and saved["step"] == 1
        and hashlib.sha256(path.read_bytes()).hexdigest() == digest,
        "checkpoint_identity",
    )
    return digest, saved


def budget(stop_wall_ns):
    if stop_wall_ns is None:
        return None
    delta = stop_wall_ns - time.time_ns()
    require(0 < delta <= 90_000_000_000, "invalid_slot_time")
    return time.monotonic_ns() + delta


def synthetic(torch, out, result, stop_wall_ns):
    """Train entirely on locally generated next-token targets."""
    deadline = budget(stop_wall_ns)
    device = torch.device("cuda:0")
    nn = torch.nn
    torch.manual_seed(7321)
    vocab, size, seq = 257, 128, 96

    class Tiny(nn.Module):
        def __init__(self):
            super().__init__()
            self.embed = nn.Embedding(vocab, size, device=device)
            self.position = nn.Embedding(seq, size, device=device)
            block = nn.TransformerEncoderLayer(size, 4, 256, dropout=0.0, batch_first=True, device=device)
            self.encoder = nn.TransformerEncoder(block, 2, enable_nested_tensor=False)
            self.readout = nn.Linear(size, vocab, device=device)
            self.register_buffer("mask", torch.ones((seq, seq), dtype=torch.bool, device=device).triu(1))

        def forward(self, tokens):
            h = self.embed(tokens) + self.position(torch.arange(seq, device=device))
            return self.readout(self.encoder(h, mask=self.mask, is_causal=True))

    def fresh():
        net = Tiny().train()
        verify_devices(torch, net)
        return net, torch.optim.SGD(net.parameters(), lr=0.025, momentum=0.9)

    net, opt = fresh()
    result.update(
        kind="synthetic",
        parameter_device="cuda:0",
        parameters=sum(p.numel() for p in net.parameters()),
        seed=7321,
        layers=2,
        batch=8,
        sequence=seq,
        random_initialization=True,
    )

    def step():
        tokens = torch.randint(vocab, (8, seq + 1), device=device)
        opt.zero_grad(set_to_none=True)
        logits = net(tokens[:, :-1])
        loss = nn.functional.cross_entropy(logits.flatten(0, 1), tokens[:, 1:].reshape(-1))
        return check_update(torch, opt, loss, net.readout.weight)

    def room():
        return deadline is None or (
            time.monotonic_ns() < deadline - 500_000_000 and time.time_ns() < stop_wall_ns - 500_000_000
        )

    require(room(), "slot_too_short")
    record = interval_start(torch)
    result["first_loss"] = step()
    interval_end(torch, record, result, 1)
    digest, saved = checkpoint(torch, out / "synthetic-step1.pt", net, opt)
    previous = net.state_dict()
    net, opt = fresh()
    net.load_state_dict(saved["model"], strict=True)
    opt.load_state_dict(saved["optimizer"])
    verify_devices(torch, net)
    require(
        all(torch.equal(p, previous[k]) for k, p in net.state_dict().items()), "parameter_reload_failed"
    )
    require(
        len(opt.state) == len(saved["optimizer"]["state"]) > 0
        and all(
            torch.equal(s["momentum_buffer"], saved["optimizer"]["state"][i]["momentum_buffer"])
            for i, s in opt.state_dict()["state"].items()
        ),
        "optimizer_reload_failed",
    )
    result.update(checkpoint_sha256=digest, checkpoint_reopened=True, optimizer_reopened=True)
    require(room(), "slot_too_short")
    # No artificial residency delay. Run a bounded block of real GPU steps after the restart.
    # Very short bursts may finish before the first non-zero NVML observation.
    # Use a fixed workload, never extend it based on the measured outcome.
    max_steps = 50_000 if deadline else 1024
    while result["completed"] < max_steps and room():
        record = interval_start(torch)
        n = 0
        for _ in range(min(64, max_steps - result["completed"])):
            if not room():
                break
            loss = step()
            if result["completed"] == 1 and n == 0:
                result["first_resumed_loss"] = loss
            result["last_loss"] = loss
            n += 1
        if n:
            interval_end(torch, record, result, n)
        else:
            break
    require(result["completed"] >= 2, "missing_resumed_step")
    result.update(
        loss_finite=True,
        gradients_finite=True,
        parameter_changed=True,
        resumed_steps=result["completed"] - 1,
    )
    if stop_wall_ns:
        require(result["intervals"][-1]["end_wall_ns"] <= stop_wall_ns, "slot_overrun")


def parser():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--mode", required=True, choices=("check", "synthetic", "preflight", "finetune"))
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--stop-wall-ns", type=int)
    p.add_argument("--model", type=Path)
    p.add_argument("--data", type=Path)
    p.add_argument("--method", choices=("lora", "qlora"), default="lora")
    p.add_argument("--steps", type=int, default=1)
    return p


def run(args, out, result):
    require_lock()
    require(Path(sys.prefix).absolute() == BASE / "venv", "dedicated_venv_required")
    require(args.stop_wall_ns is None or args.mode == "synthetic", "slot_requires_synthetic")
    require(1 <= args.steps <= 128, "invalid_step_budget")
    if args.mode == "finetune":
        require(os.getenv("NB_GPU_CONFIRM_TRAINING") == "1", "training_confirmation_required")
    for name in ("HF_HUB_OFFLINE", "TRANSFORMERS_OFFLINE", "HF_DATASETS_OFFLINE"):
        os.environ[name] = "1"
    os.environ["TOKENIZERS_PARALLELISM"] = "false"
    result["versions"] = packages()
    torch = start_cuda(result)
    if args.mode == "synthetic":
        synthetic(torch, out, result, args.stop_wall_ns)
    elif args.mode in ("preflight", "finetune"):
        adapters(torch, args, out, result)
    memory(torch, result)
    require_lock()
    require(driver_uuid() == result["gpu_uuid"], "device_changed")


def main(argv=None):
    args = parser().parse_args(argv)
    os.umask(0o077)
    out = rooted(args.out, directory=True, private=True)
    require(out.parent == BASE / "runs" and re.fullmatch(r"[0-9a-f]{32}", out.name), "invalid_run")
    result = dict(
        ok=False, error_code=None, completed=0, pid=os.getpid(), gpu_uuid=None, intervals=[], mode=args.mode
    )
    output = out / "train-result.json"
    require(not output.exists() and not output.is_symlink(), "existing_result")
    try:
        run(args, out, result)
        result["ok"] = True
    except Refused as exc:
        result["error_code"] = str(exc)
    except Exception as exc:
        if "outofmemory" in type(exc).__name__.lower() or "out of memory" in str(exc).lower():
            result["error_code"] = "oom"
        else:
            result["error_code"] = "worker_" + type(exc).__name__
    with output.open("x", encoding="utf-8") as f:
        json.dump(result, f, ensure_ascii=False, allow_nan=False)
        f.flush()
        os.fsync(f.fileno())
    return 0 if result["ok"] else 2


def strict_object(pairs):
    mapping = dict(pairs)
    require(len(mapping) == len(pairs), "duplicate_json_key")
    return mapping


def local_json(path, limit):
    path = rooted(path)
    require(0 < path.stat().st_size <= limit, "metadata_size")
    value = json.loads(path.read_bytes(), object_pairs_hook=strict_object)
    require(type(value) is dict, "expected_json_object")
    return value


def check_config(cfg):
    kind = cfg.get("model_type")
    require(
        type(kind) is str and kind in SUPPORTED and cfg.get("architectures") == [SUPPORTED[kind]],
        "unsupported_architecture",
    )
    require(
        "auto_map" not in cfg
        and "quantization_config" not in cfg
        and "text_config" not in cfg
        and "custom_pipelines" not in cfg,
        "custom_or_prequantized_model",
    )
    for name, maximum in (
        ("hidden_size", 16384),
        ("num_hidden_layers", 128),
        ("vocab_size", 512000),
        ("num_attention_heads", 256),
        ("intermediate_size", 131072),
        ("max_position_embeddings", 2097152),
    ):
        n = cfg.get(name)
        require(type(n) is int and 1 <= n <= maximum, "invalid_dimensions")
    require(cfg["max_position_embeddings"] >= LIMIT, "short_context")
    return kind


def weight_files(folder):
    index = folder / "model.safetensors.index.json"
    single = folder / "model.safetensors"
    require(single.exists() != index.exists(), "expected_safetensors")
    mapping = None
    if index.exists():
        mapping = local_json(index, 16 * MIB).get("weight_map")
        require(
            type(mapping) is dict
            and mapping
            and all(
                isinstance(n, str) and re.fullmatch(r"model-\d{5}-of-\d{5}\.safetensors", n)
                for n in mapping.values()
            ),
            "unsafe_shard_index",
        )
        names = sorted(set(mapping.values()))
    else:
        names = [single.name]
    require(
        1 <= len(names) <= 256 and set(names) == {f.name for f in folder.glob("*.safetensors")},
        "unexpected_shards",
    )
    tensors, checkpoints, sizes = {}, {}, {}
    for name in names:
        path = rooted(folder / name)
        info = path.stat()
        checkpoints[name] = [info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns]
        with path.open("rb") as f:
            length = int.from_bytes(f.read(8), "little")
            require(0 < length <= 32 * MIB, "invalid_safetensors_header")
            items = json.loads(f.read(length), object_pairs_hook=strict_object)
        require(type(items) is dict, "invalid_safetensors_header")
        ranges = []
        for key, item in items.items():
            if key == "__metadata__":
                continue
            require(
                key not in tensors and (mapping is None or mapping.get(key) == name), "invalid_tensor_index"
            )
            shape, offsets, dtype = item["shape"], item["data_offsets"], item["dtype"]
            require(
                type(shape) is list
                and 0 < len(shape) <= 2
                and all(type(d) is int and 0 < d <= 524288 for d in shape),
                "invalid_tensor_shape",
            )
            require(dtype in ("F16", "BF16", "F32"), "unsupported_weight_type")
            require(
                type(offsets) is list and len(offsets) == 2 and all(type(x) is int for x in offsets),
                "invalid_offsets",
            )
            left, right = offsets
            sizes[key] = math.prod(shape) * (4 if dtype == "F32" else 2)
            require(right - left == sizes[key], "tensor_length")
            ranges.append((left, right))
            tensors[key] = tuple(shape)
        cursor = 0
        for left, right in sorted(ranges):
            require(left == cursor, "noncontiguous_tensor")
            cursor = right
        require(cursor > 0 and cursor + 8 + length == info.st_size, "truncated_weights")
    require(mapping is None or set(tensors) == set(mapping), "incomplete_tensor_index")
    return tensors, checkpoints, sum(sizes.values())


def estimate(cfg, shapes, method):
    """Conservative capacity filter, no performance or allocation guarantee."""
    n = sum(map(math.prod, shapes.values()))
    projections = [
        shape
        for k, shape in shapes.items()
        if k.endswith((".self_attn.q_proj.weight", ".self_attn.v_proj.weight"))
    ]
    require(
        len(projections) == 2 * cfg["num_hidden_layers"] and all(len(t) == 2 for t in projections),
        "unsupported_target_modules",
    )
    adapter = sum(map(sum, projections)) * RANK
    # Budget one byte per potentially quantized element including scales. Keep
    # embeddings, output and all vectors at two bytes. Include a loading reserve.
    dense = sum(
        math.prod(t)
        for k, t in shapes.items()
        if len(t) != 2 or k.endswith(("embed_tokens.weight", "lm_head.weight"))
    )
    base = n * 2 if method == "lora" else (n + dense)
    activations = LIMIT * (
        cfg["hidden_size"] * cfg["num_hidden_layers"] * 16
        + cfg["vocab_size"] * 12
        + cfg["intermediate_size"] * 16
    )
    reserve = max(2048 * MIB, max(map(math.prod, shapes.values())) * 4)
    return dict(
        parameters=n,
        adapter_parameters=adapter,
        base_bytes=base,
        estimated_bytes=base + adapter * 24 + activations + reserve,
        reserve_bytes=reserve,
    )


def examples(path, tokenizer, vocab):
    """One bounded, local, plain-text JSONL training set. No templates or evaluation."""
    require(path.suffix == ".jsonl" and 0 < path.stat().st_size <= 4 * MIB, "need_jsonl_under_4mib")
    tokenizer.no_padding()
    tokenizer.enable_truncation(max_length=LIMIT)
    tokens = []
    with path.open("rb") as f:
        for raw in f:
            require(len(tokens) < 128 and len(raw) <= 65536, "training_data_limit")
            row = json.loads(raw, object_pairs_hook=strict_object)
            require(
                type(row) is dict
                and set(row) == {"text"}
                and type(row["text"]) is str
                and row["text"].strip(),
                "expected_text",
            )
            ids = tokenizer.encode(row["text"], add_special_tokens=False).ids
            require(2 <= len(ids) <= LIMIT and all(0 <= i < vocab for i in ids), "invalid_tokens")
            tokens.append(ids)
    require(tokens, "empty_examples")
    return tokens


def adapter_inputs(args):
    require(args.model is not None and args.data is not None, "local_model_and_data_required")
    expected = BASE / "training"
    require(
        args.model.absolute().parent == expected / "models"
        and args.data.absolute().parent == expected / "data",
        "wrong_input_directory",
    )
    try:
        folder = rooted(args.model, directory=True)
    except FileNotFoundError as exc:
        raise Refused("training_model_missing") from exc
    try:
        data = rooted(args.data)
    except FileNotFoundError as exc:
        raise Refused("training_data_missing") from exc
    for path in folder.iterdir():
        require(
            not path.is_symlink()
            and path.is_file()
            and path.suffix in (".md", ".txt", ".json", ".safetensors", ".model")
            and not path.name.startswith("adapter"),
            "unsafe_model_directory",
        )
        rooted(path)
    return folder, data


def adapters(torch, args, out, result):
    method = args.method
    result["method"] = method
    folder, path = adapter_inputs(args)
    require((folder / "config.json").is_file(), "model_config_missing")
    require((folder / "tokenizer.json").is_file(), "tokenizer_json_missing")
    cfg = local_json(folder / "config.json", 2 * MIB)
    kind = check_config(cfg)
    shapes, identities, nbytes = weight_files(folder)
    result.update(architecture=kind, source_weight_bytes=nbytes, **estimate(cfg, shapes, method))
    require(result["estimated_bytes"] <= result["free_bytes"] * 0.85, "vram_budget")
    require(torch.cuda.is_bf16_supported(including_emulation=False), "bf16_required")
    for package in ("transformers", "tokenizers", "safetensors", "accelerate"):
        require(result["versions"][package], "missing_" + package)
    if method == "qlora":
        require(result["versions"]["bitsandbytes"], "missing_bitsandbytes")
        import bitsandbytes as bnb

        require(
            hasattr(bnb.nn, "Linear4bit") and "cuda" in getattr(bnb, "supported_torch_devices", set()),
            "missing_nf4",
        )
        # Exercise the installed CUDA kernel on generated values before touching weights.
        sample = torch.linspace(-1.0, 1.0, 4096, dtype=torch.bfloat16, device="cuda:0")
        packed, state = bnb.functional.quantize_4bit(sample, quant_type="nf4", compress_statistics=True)
        restored = bnb.functional.dequantize_4bit(packed, quant_state=state)
        require(
            packed.device == restored.device == sample.device
            and restored.shape == sample.shape
            and torch.isfinite(restored).all().item()
            and (sample - restored).abs().mean().item() < 0.15,
            "nf4_kernel_check",
        )
        result["nf4_cuda_checked"] = True
    from tokenizers import Tokenizer
    import transformers as hf
    from safetensors.torch import load_file, save_file
    import accelerate

    require(accelerate.__version__, "missing_accelerate")
    tokenizer_path = rooted(folder / "tokenizer.json")
    require(0 < tokenizer_path.stat().st_size <= 64 * MIB, "tokenizer_size")
    tokenizer = Tokenizer.from_file(str(tokenizer_path))
    require(0 < tokenizer.get_vocab_size() <= cfg["vocab_size"], "tokenizer_vocab")
    tokens = examples(path, tokenizer, cfg["vocab_size"])
    # Explicit built-in classes prevent dynamic model code and PEFT autoload.
    cls = getattr(hf, SUPPORTED[kind], None)
    require(cls is not None, "unsupported_transformers_version")
    config = cls.config_class.from_dict(cfg)
    config.use_cache = False
    config._attn_implementation = "eager"
    with torch.device("meta"):
        probe = cls(config)
    expected = {k: tuple(t.shape) for k, t in probe.state_dict().items()}
    if config.tie_word_embeddings and "lm_head.weight" not in shapes:
        expected.pop("lm_head.weight", None)
    require(expected == shapes, "weight_schema_mismatch")
    del probe
    result.update(
        preflight=True,
        samples=len(tokens),
        format="safetensors",
        tokenizer="tokenizer.json",
        weight_schema_checked=True,
    )
    if args.mode != "finetune":
        return
    require(os.getenv("NB_GPU_CONFIRM_TRAINING") == "1", "training_confirmation_required")
    require(weight_files(folder)[1] == identities, "weight_identity_changed")
    kwargs = dict(
        local_files_only=True,
        config=config,
        use_safetensors=True,
        token=False,
        device_map={"": 0},
        dtype=torch.bfloat16,
    )
    if method == "qlora":
        kwargs["quantization_config"] = hf.BitsAndBytesConfig(
            load_in_4bit=True,
            bnb_4bit_quant_type="nf4",
            bnb_4bit_use_double_quant=True,
            bnb_4bit_compute_dtype=torch.bfloat16,
            llm_int8_enable_fp32_cpu_offload=False,
        )
    model = cls.from_pretrained(str(folder), **kwargs)
    require(weight_files(folder)[1] == identities, "weight_identity_changed")
    if method == "qlora":
        require(getattr(model, "is_loaded_in_4bit", False), "missing_nf4")
    model.requires_grad_(False)
    verify_devices(torch, model)
    parameters = wrap(torch, model, method, result["adapter_parameters"])
    model.gradient_checkpointing_enable(gradient_checkpointing_kwargs={"use_reentrant": False})
    model.train()
    verify_devices(torch, model)
    optimizer = torch.optim.AdamW(parameters, lr=1e-4, fused=True)
    for step in range(args.steps):
        x = torch.tensor([tokens[step % len(tokens)]], dtype=torch.long, device="cuda:0")
        optimizer.zero_grad(set_to_none=True)
        start = interval_start(torch)
        loss = model(input_ids=x, labels=x, use_cache=False).loss
        result["last_loss"] = check_update(torch, optimizer, loss, parameters)
        interval_end(torch, start, result, 1)
    verify_devices(torch, model)
    target = out / "adapter"
    target.mkdir(mode=0o700)
    state = {k: v.detach().cpu().contiguous() for k, v in model.named_parameters() if v.requires_grad}
    save_file(state, str(target / "delta.safetensors"))
    readback = load_file(str(target / "delta.safetensors"))
    require(
        state.keys() == readback.keys() and all(torch.equal(v, readback[k]) for k, v in state.items()),
        "adapter_readback",
    )
    with (target / "delta.json").open("x") as file:
        json.dump(
            dict(
                format="linear-delta-v1",
                alpha=ALPHA,
                rank=RANK,
                method=method,
                architecture=kind,
                config_sha256=hashlib.sha256((folder / "config.json").read_bytes()).hexdigest(),
                targets=["q_proj", "v_proj"],
            ),
            file,
        )
    result.update(
        adapter_saved=True,
        adapter_readback=True,
        parameter_changed=True,
        gradients_finite=True,
        loss_finite=True,
    )


def wrap(torch, model, method, expected):
    nn = torch.nn

    class Projection(nn.Module):
        def __init__(self, base):
            super().__init__()
            self.base = base
            self.lora_A = nn.Linear(base.in_features, RANK, bias=False, device="cuda:0")
            self.lora_B = nn.Linear(RANK, base.out_features, bias=False, device="cuda:0")
            nn.init.zeros_(self.lora_B.weight)

        def forward(self, x):
            frozen = self.base(x)
            delta = self.lora_B(self.lora_A(x.float())) * (ALPHA / RANK)
            return frozen + delta.to(frozen.dtype)

    parameters = []
    for name, module in list(model.named_modules()):
        if not name.endswith((".self_attn.q_proj", ".self_attn.v_proj")):
            continue
        require(isinstance(module, nn.Linear), "unsupported_projection")
        if method == "qlora":
            require(type(module).__name__ == "Linear4bit", "projection_not_quantized")
        parent, field = name.rsplit(".", 1)
        transform = Projection(module)
        setattr(model.get_submodule(parent), field, transform)
        parameters.extend((transform.lora_A.weight, transform.lora_B.weight))
    require(
        sum(p.numel() for p in parameters) == expected
        and {id(p) for p in model.parameters() if p.requires_grad} == {id(p) for p in parameters},
        "trainable_parameters",
    )
    return parameters


if __name__ == "__main__":
    sys.exit(main())
