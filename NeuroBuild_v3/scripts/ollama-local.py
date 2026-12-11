"""Run the workspace's portable Ollama CLI with project-local data."""

import os
from pathlib import Path
import subprocess
import sys


def main() -> int:
    root = Path(__file__).resolve().parents[1]
    executable = root / ".tools" / "ollama-v0.40.21" / "ollama.exe"
    if not executable.is_file():
        print("Portable Ollama executable is missing from .tools/ollama-v0.40.21.", file=sys.stderr)
        return 1

    runtime = root / "runtime" / "ollama"
    models, profile, temporary = (runtime / name for name in ("models", "profile", "temp"))
    cuda_cache = temporary / "cuda-cache"
    for directory in (models, profile, cuda_cache):
        directory.mkdir(parents=True, exist_ok=True)

    # Go uses USERPROFILE for its Windows home directory. Scope these paths to the CLI child.
    child_environment = os.environ | {
        "USERPROFILE": str(profile),
        "TMP": str(temporary),
        "TEMP": str(temporary),
        "CUDA_CACHE_PATH": str(cuda_cache),
        "OLLAMA_HOST": "127.0.0.1:11434",
        "OLLAMA_MODELS": str(models),
        "OLLAMA_NO_CLOUD": "1",
        "OLLAMA_DEBUG_LOG_REQUESTS": "0",
        "OLLAMA_CONTEXT_LENGTH": "4096",
        "OLLAMA_MAX_LOADED_MODELS": "1",
        "OLLAMA_NUM_PARALLEL": "1",
    }
    arguments = sys.argv[1:] or ["serve"]
    return subprocess.run([str(executable), *arguments], cwd=runtime, env=child_environment).returncode


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except KeyboardInterrupt:
        raise SystemExit(130) from None
