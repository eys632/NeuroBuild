"""Offline tests, no imports of CUDA or torch. Temporary fixtures use project-only paths."""

import argparse
import fcntl
from importlib.util import module_from_spec, spec_from_file_location
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

spec = spec_from_file_location("training_worker", Path(__file__).with_name("train.py"))
t = module_from_spec(spec)
spec.loader.exec_module(t)


class Rules(unittest.TestCase):
    def test_uuid(self):
        synthetic = "GPU-" + str(t.uuid.UUID(int=123))
        self.assertEqual(t.checked_uuid(synthetic), synthetic)
        for invalid in (None, "", "0", "cuda:0", synthetic + "," + synthetic):
            with self.assertRaises(t.Refused):
                t.checked_uuid(invalid)

    def test_distributed_denied_before_initialization(self):
        with patch.dict(
            os.environ, {"WORLD_SIZE": "2", "CUDA_VISIBLE_DEVICES": "GPU-" + str(t.uuid.UUID(int=123))}
        ):
            with patch.object(t, "driver_uuid", side_effect=AssertionError):
                with self.assertRaisesRegex(t.Refused, "distributed_forbidden"):
                    t.start_cuda({})

    def test_launcher_required(self):
        with patch.dict(os.environ, {}, clear=True):
            with self.assertRaisesRegex(t.Refused, "launcher_required"):
                t.require_lock()

    def test_architecture(self):
        cfg = dict(
            model_type="qwen3",
            architectures=["Qwen3ForCausalLM"],
            hidden_size=32,
            num_hidden_layers=1,
            vocab_size=128,
            num_attention_heads=2,
            intermediate_size=64,
            max_position_embeddings=1024,
        )
        self.assertEqual(t.check_config(cfg), "qwen3")
        for bad in (
            dict(auto_map={}),
            dict(architectures=["Custom"]),
            dict(quantization_config={}),
            dict(model_type="qwen3_5"),
            dict(hidden_size=0),
            dict(max_position_embeddings=64),
        ):
            with self.assertRaises(t.Refused):
                t.check_config({**cfg, **bad})

    def test_size_estimate(self):
        cfg = dict(hidden_size=1024, num_hidden_layers=1, vocab_size=1000, intermediate_size=2048)
        shapes = {"model.layers.0.self_attn." + k + ".weight": (1024, 1024) for k in ["q_proj", "v_proj"]}
        a = t.estimate(cfg, shapes, "lora")
        b = t.estimate(cfg, shapes, "qlora")
        self.assertEqual(a["adapter_parameters"], 4096 * t.RANK)
        self.assertGreater(a["estimated_bytes"], b["estimated_bytes"])
        self.assertGreater(b["estimated_bytes"], 2 * 1024**3)
        with self.assertRaisesRegex(t.Refused, "unsupported_target_modules"):
            t.estimate(cfg, {}, "lora")

    def test_budget(self):
        self.assertIsNone(t.budget(None))
        with (
            patch.object(t.time, "time_ns", return_value=500),
            patch.object(t.time, "monotonic_ns", return_value=800),
        ):
            self.assertEqual(t.budget(1000), 1300)
            for when in (499, 500, 91_000_000_000):
                with self.assertRaisesRegex(t.Refused, "invalid_slot_time"):
                    t.budget(when)

    def test_false_training_confirmation(self):
        args = argparse.Namespace(mode="finetune", steps=1, stop_wall_ns=None)
        with (
            patch.dict(os.environ, {}, clear=True),
            patch.object(t, "require_lock"),
            patch.object(t.sys, "prefix", str(t.BASE / "venv")),
            patch.object(t, "start_cuda", side_effect=AssertionError),
        ):
            with self.assertRaisesRegex(t.Refused, "training_confirmation_required"):
                t.run(args, None, {})

    def test_manager_device_only(self):
        class Fake:
            def __init__(self, device):
                self.device = device

            def parameters(self):
                return [self]

            def buffers(self):
                return []

        with self.assertRaisesRegex(t.Refused, "parameter_or_buffer_off_device"):
            t.verify_devices(None, Fake("cpu"))

    def test_missing_inputs(self):
        with self.assertRaisesRegex(t.Refused, "local_model_and_data_required"):
            t.adapter_inputs(argparse.Namespace(model=None, data=None))


class LocalFiles(unittest.TestCase):
    def setUp(self):
        temp = t.BASE / "tmp"
        self.assertTrue(temp.is_dir() and not temp.is_symlink())
        store = tempfile.TemporaryDirectory(dir=temp)
        self.addCleanup(store.cleanup)
        self.folder = Path(store.name)
        fake = patch.object(t, "BASE", self.folder)
        fake.start()
        self.addCleanup(fake.stop)

    def test_lock(self):
        with (self.folder / "gpu.lock").open("xb") as owner:
            env = {"NB_GPU_LOCK_FD": str(owner.fileno()), "NB_GPU_MANAGED": "1"}
            with patch.dict(os.environ, env):
                with self.assertRaisesRegex(t.Refused, "unlocked"):
                    t.require_lock()
                fcntl.flock(owner, fcntl.LOCK_EX)
                t.require_lock()

    def test_invalid_links(self):
        source = self.folder / "valid"
        source.write_bytes(b"test")
        self.assertEqual(t.rooted(source), source)
        (self.folder / "link").symlink_to("valid")
        with self.assertRaisesRegex(t.Refused, "linked_path"):
            t.rooted(self.folder / "link")
        os.link(source, self.folder / "hard")
        with self.assertRaisesRegex(t.Refused, "unexpected_file_type"):
            t.rooted(source)
        with self.assertRaisesRegex(t.Refused, "outside_training_root"):
            t.rooted(t.BASE / ".." / "../something")

    def test_safe_header(self):
        key = "model.layers.0.self_attn.q_proj.weight"
        header = json.dumps({key: dict(shape=[2, 4], dtype="F16", data_offsets=[0, 16])}).encode()
        weights = self.folder / "model.safetensors"
        weights.write_bytes(len(header).to_bytes(8, "little") + header + bytes(16))
        shapes, _, weight_bytes = t.weight_files(self.folder)
        self.assertEqual((shapes, weight_bytes), ({key: (2, 4)}, 16))
        weights.write_bytes(weights.read_bytes()[:-1])
        with self.assertRaisesRegex(t.Refused, "truncated_weights"):
            t.weight_files(self.folder)

    def test_shard_escape(self):
        index = self.folder / "model.safetensors.index.json"
        index.write_text(json.dumps({"weight_map": {"w": "../other.safetensors"}}))
        with self.assertRaisesRegex(t.Refused, "unsafe_shard_index"):
            t.weight_files(self.folder)

    def test_duplicate_key(self):
        path = self.folder / "data.json"
        path.write_text('{"model_type": "qwen3", "model_type": "llama"}')
        with self.assertRaisesRegex(t.Refused, "duplicate_json_key"):
            t.local_json(path, 512)

    def test_token_contract(self):
        class Tokenizer:
            def no_padding(self):
                pass

            def enable_truncation(self, max_length):
                self.limit = max_length

            def encode(self, text, add_special_tokens):
                return argparse.Namespace(ids=list(range(len(text))))

        data = self.folder / "test.jsonl"
        data.write_text('{"text":"alpha"}')
        self.assertEqual(t.examples(data, Tokenizer(), 10), [[0, 1, 2, 3, 4]])
        with self.assertRaisesRegex(t.Refused, "invalid_tokens"):
            t.examples(data, Tokenizer(), 3)
        data.write_text('{"text":"alpha","code":4}')
        with self.assertRaisesRegex(t.Refused, "expected_text"):
            t.examples(data, Tokenizer(), 10)


if __name__ == "__main__" and os.environ.get("NB_GPU_CPU_PREFLIGHT") == "1":

    class CpuPreflight(unittest.TestCase):
        """Real local tokenizer and meta model, fake free bytes and BF16 availability."""

        def test_tiny_schema(self):
            self.assertEqual(os.environ["CUDA_VISIBLE_DEVICES"], "")
            self.assertEqual(os.environ["HF_HUB_OFFLINE"], "1")
            self.assertTrue(Path(os.environ["HOME"]).is_relative_to(t.BASE / "tmp"))
            from tokenizers import Tokenizer
            from tokenizers.models import WordLevel
            from tokenizers.pre_tokenizers import Whitespace
            from safetensors.torch import save_file
            import torch
            import transformers as hf

            for kind, name in t.SUPPORTED.items():
                with self.subTest(arch=kind), tempfile.TemporaryDirectory(dir=t.BASE / "tmp") as d:
                    root = Path(d)
                    cls = getattr(hf, name)
                    cfg = cls.config_class(
                        hidden_size=32,
                        num_hidden_layers=1,
                        intermediate_size=64,
                        num_attention_heads=2,
                        num_key_value_heads=1,
                        vocab_size=8,
                        max_position_embeddings=128,
                        head_dim=16,
                        tie_word_embeddings=False,
                    )
                    folder = root / "training/models" / kind
                    data = root / "training/data" / (kind + ".jsonl")
                    folder.mkdir(parents=True)
                    data.parent.mkdir(parents=True)
                    data.write_text('{"text":"a b c d"}\n')
                    tok = Tokenizer(WordLevel(vocab={chr(97 + i): i for i in range(8)}))
                    tok.pre_tokenizer = Whitespace()
                    tok.save(str(folder / "tokenizer.json"))
                    with torch.device("meta"):
                        model = cls(cfg)
                    cfg.architectures = [name]
                    cfg.to_json_file(str(folder / "config.json"), use_diff=False)
                    save_file(
                        {k: torch.zeros_like(v, device="cpu") for k, v in model.state_dict().items()},
                        folder / "model.safetensors",
                    )
                    result = dict(versions=t.packages(), free_bytes=10 * 1024**3)
                    args = argparse.Namespace(mode="preflight", method="lora", model=folder, data=data)
                    with (
                        patch.object(t, "BASE", root),
                        patch.object(torch.cuda, "is_bf16_supported", return_value=True),
                    ):
                        t.adapters(torch, args, root, result)
                        self.assertTrue(result["preflight"])
                        self.assertEqual(result["adapter_parameters"], 896)
                        result["free_bytes"] = 1
                        with self.assertRaisesRegex(t.Refused, "vram_budget"):
                            t.adapters(torch, args, root, result)


if __name__ == "__main__":
    unittest.main()
