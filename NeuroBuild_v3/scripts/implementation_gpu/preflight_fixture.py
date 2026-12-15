"""Make tiny, random, local safetensors for offline adapter preflight. No training."""

import json
import os
from pathlib import Path
import sys
import uuid

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parent))

import local as loc
from device import require


def main():
    os.umask(0o077)
    base = loc.safe(loc.BASE, True, True)
    require(Path(sys.prefix) == base / "venv", "dedicated_venv_required")
    name = "synthetic-" + uuid.uuid4().hex
    model = loc.safe(base / "training/models", True, True) / name
    data = loc.safe(base / "training/data", True, True) / (name + ".jsonl")
    work = loc.directory(base / "tmp")
    os.environ.clear()
    os.environ.update(
        HOME=str(work),
        PATH="/usr/bin:/bin",
        TMPDIR=str(work),
        XDG_CACHE_HOME=str(work),
        HF_HOME=str(work),
        CUDA_VISIBLE_DEVICES="",
        HF_HUB_OFFLINE="1",
        TRANSFORMERS_OFFLINE="1",
        OMP_NUM_THREADS="1",
        MKL_NUM_THREADS="1",
        OPENBLAS_NUM_THREADS="1",
        TOKENIZERS_PARALLELISM="false",
    )
    import torch
    from safetensors.torch import save_file
    from tokenizers import Tokenizer, models, pre_tokenizers
    from transformers import LlamaConfig, LlamaForCausalLM

    torch.manual_seed(7321)
    cfg = LlamaConfig(
        vocab_size=128,
        hidden_size=64,
        intermediate_size=128,
        num_hidden_layers=2,
        num_attention_heads=4,
        num_key_value_heads=2,
        max_position_embeddings=256,
        tie_word_embeddings=False,
        architectures=["LlamaForCausalLM"],
    )
    with torch.device("cpu"):
        net = LlamaForCausalLM(cfg)
    require(not torch.cuda.is_initialized(), "unexpected_cuda")
    tokenizer = Tokenizer(models.WordLevel({f"t{i}": i for i in range(128)}, unk_token="t0"))
    tokenizer.pre_tokenizer = pre_tokenizers.Whitespace()
    model.mkdir(mode=0o700)
    cfg.to_json_file(model / "config.json", use_diff=False)
    tokenizer.save(str(model / "tokenizer.json"))
    save_file(net.state_dict(), str(model / "model.safetensors"), metadata={"format": "pt"})
    with data.open("x") as f:
        for n in (1, 7):
            print(json.dumps({"text": " ".join(f"t{i}" for i in range(n, n + 32))}), file=f)
    print(name)


if __name__ == "__main__":
    main()
