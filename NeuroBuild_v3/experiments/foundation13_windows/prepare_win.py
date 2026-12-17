"""Read a local distribution only. Prepare an isolated, pinned subset without running it."""
import argparse
import hashlib
import os
from pathlib import Path
import re
import shutil
import sys

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parent))

from storage import LAB, PIN, ROOT, decode, digest, encode, folder, read, require, safe, save, workspace

IMAGE = LAB / "image"
TAG = "manifests/registry.ollama.ai/library/qwen3.5/27b"
TOOLS = "036e25a4e317a8cb89abe612b0e43cc0903c9ec3ae64a698f5e3d8b81fd2da8d"


def file_hash(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def tools(root, original):
    result = {}
    for p in root.rglob("*"):
        safe(p, inside=not original)
        name = p.relative_to(root)
        if original and name.parts[:3] == ("lib", "ollama", "vulkan"):
            continue
        require("vulkan" not in name.as_posix().lower(), "Vulkan in runtime")
        if p.is_file():
            result[name.as_posix()] = file_hash(p)
    require(len(result) == 64 and digest(encode(result)) == TOOLS, "changed Windows CUDA distribution")
    return result


def blob(entry):
    require(re.fullmatch(r"sha256:[0-9a-f]{64}", entry["digest"]) and
            type(entry["size"]) is int and entry["size"] > 0, "bad blob reference")
    return "blobs/" + entry["digest"].replace(":", "-")


def check_blob(root, entry, original):
    name = blob(entry)
    p = safe(root / name, inside=not original)
    require(p.stat().st_size == entry["size"] and file_hash(p) == entry["digest"][7:],
            "model component mismatch")
    return p


def selected(raw):
    require(digest(raw) == PIN, "wrong distribution")
    doc = decode(raw)
    require(doc["runner"] == "llamacpp" and doc["format"] == "gguf", "wrong runner")
    return [doc["config"], *doc["layers"]]


def selection(store):
    wrapper = decode(safe(store / TAG, inside=False).read_bytes())
    extras = wrapper["layers"][-2:]
    listing, manifest = [check_blob(store, entry, True) for entry in extras]
    require(any(m["runner"] == "llamacpp" and m["format"] == "gguf"
                and m["digest"] == "sha256:" + PIN for m in decode(listing.read_bytes())["manifests"]),
            "missing selected distribution")
    raw = manifest.read_bytes()
    entries = selected(raw)
    require(entries == [wrapper["config"], *wrapper["layers"][:-2]], "tag changed")
    for e in entries:
        check_blob(store, e, True)
    return raw, entries


def materialize(src, dest):
    folder(dest.parent)
    with safe(src, inside=False).open("rb") as f, safe(dest).open("xb") as out:
        shutil.copyfileobj(f, out, 4 << 20)
        out.flush()
        os.fsync(out.fileno())


def stage(previous):
    require(previous.is_absolute() and not previous.is_relative_to(ROOT), "separate distribution required")
    dist = safe(previous / ".tools/ollama-v0.40.21", inside=False)
    store = safe(previous / "runtime/ollama/models", inside=False)
    require(not IMAGE.exists(), "existing or partial image: inspect only")
    names = tools(dist, True)
    raw, entries = selection(store)
    need = sum((dist / name).stat().st_size for name in names) + sum(e["size"] for e in entries)
    require(shutil.disk_usage(LAB).free > need + (1 << 30), "insufficient disk space")
    folder(IMAGE, new=True)
    for name in names:
        materialize(dist / name, IMAGE / "ollama" / name)
    for entry in entries:
        materialize(store / blob(entry), IMAGE / "models" / blob(entry))
    tag = IMAGE / "models" / TAG
    folder(tag.parent)
    save(tag, raw)
    result = verify()
    save(LAB / "image.json", encode(result))
    return result


def verify():
    dist = safe(IMAGE / "ollama")
    names = tools(dist, False)
    store = safe(IMAGE / "models")
    entries = selected(read(store / TAG))
    require({safe(f).relative_to(store).as_posix() for f in store.rglob("*") if f.is_file()}
            == {TAG, *(blob(e) for e in entries)}, "unexpected model inventory")
    for e in entries:
        check_blob(store, e, False)
    config = decode(read(store / blob(entries[0])))
    require(config["file_type"] == "Q4_K_M" and config["model_family"] == "qwen35", "wrong model")
    return dict(model=PIN, quantization=config["file_type"], cuda_files=len(names), cuda_sha=TOOLS,
                model_files=len(entries)+1, bytes=sum(p.stat().st_size for p in IMAGE.rglob("*") if p.is_file()),
                ollama=names["ollama.exe"], runner=names["lib/ollama/llama-server.exe"])


if __name__ == "__main__":
    workspace()
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--stage-from", type=Path, help="preserved root; omit to recheck prepared copy")
    args = parser.parse_args()
    print(encode(stage(args.stage_from) if args.stage_from else verify()).decode(), end="")
