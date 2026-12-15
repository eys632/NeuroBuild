"""Clone only the already installed dependency closure into a clean private venv.

No pip, remote package resolution, .pth hooks or modification of the source
environment. Debian's three pure support packages have no wheel RECORD.
"""

import base64
import hashlib
import importlib.metadata as metadata
import json
import os
from pathlib import Path
import site
import stat
import sys
import venv

from packaging.requirements import Requirement
from packaging.utils import canonicalize_name

BASE = Path(__file__).resolve().parents[2] / "runtime/implementation_gpu"


def needed():
    todo = ["torch", "numpy", "transformers", "accelerate", "safetensors", "peft", "packaging"]
    result = {}
    while todo:
        name = canonicalize_name(todo.pop())
        if name in result:
            continue
        package = result[name] = metadata.distribution(name)
        for value in package.requires or []:
            dep = Requirement(value)
            if not dep.marker or dep.marker.evaluate():
                todo.append(dep.name)
    return result


def copy_files(target, packages):
    roots = {Path(path) for path in [site.getusersitepackages(), *site.getsitepackages()]}
    hashes = {}
    for name, pkg in sorted(packages.items()):
        prefix = Path(pkg.locate_file(""))
        if prefix not in roots or prefix.resolve(strict=True) != prefix:
            raise ValueError("unexpected package location " + name)
        if pkg.files:
            files = pkg.files
        elif name in ("certifi", "idna", "markupsafe"):
            files = []
            for sub in (prefix / name, Path(pkg._path)):
                if sub.resolve(strict=True) != sub or sub.parent != prefix:
                    raise ValueError("unexpected system package path")
                files.extend(f.relative_to(prefix) for f in sub.rglob("*") if f.is_file())
        else:
            raise ValueError("no installed file list for " + name)
        for item in files:
            rel = Path(str(item))
            if rel.is_absolute() or ".." in rel.parts or "__pycache__" in rel.parts or rel.suffix == ".pyc":
                continue
            if name == "cuda-bindings" and rel.name == "_cuda_bindings_redirector.pth":
                continue  # omit optional CUDA package redirection at interpreter startup
            if rel.suffix == ".pth" or rel.name in ("sitecustomize.py", "usercustomize.py"):
                raise ValueError("startup hooks not supported")
            source, dest = prefix / rel, target / rel
            if source.resolve(strict=True) != source or not source.is_file():
                raise ValueError("expected a regular file: " + str(rel))
            key = str(rel)
            dest.parent.mkdir(parents=True, exist_ok=True)
            digest = hashlib.sha256()
            if key in hashes:
                if hashlib.sha256(source.read_bytes()).hexdigest() != hashes[key]:
                    raise ValueError("conflicting namespace files")
                continue
            with source.open("rb") as src, dest.open("xb") as dst:
                for block in iter(lambda: src.read(2**20), b""):
                    digest.update(block)
                    dst.write(block)
            recorded = getattr(item, "hash", None)
            if recorded and (
                recorded.mode != "sha256"
                or base64.urlsafe_b64encode(digest.digest()).decode().rstrip("=") != recorded.value
            ):
                raise ValueError("installation differs from RECORD: " + key)
            if source.stat().st_mode & stat.S_IXUSR:
                dest.chmod(0o700)
            hashes[key] = digest.hexdigest()
    return hashes


def main():
    os.umask(0o077)
    if BASE.resolve(strict=True) != BASE or BASE.stat().st_uid != os.getuid():
        raise ValueError("private root")
    packages = needed()
    dest = BASE / "venv"
    if dest.exists() or dest.is_symlink():
        raise FileExistsError("existing environment is never replaced")
    stage = BASE / "venv-building"
    stage.mkdir(mode=0o700)
    venv.EnvBuilder(symlinks=False, with_pip=False).create(stage)
    lib = stage / f"lib/python{sys.version_info.major}.{sys.version_info.minor}/site-packages"
    if lib.resolve(strict=True) != lib:
        raise ValueError("unexpected venv")
    manifest = copy_files(lib, packages)
    record = dict(versions={n: p.version for n, p in packages.items()}, files=manifest)
    (stage / "installed.json").write_text(json.dumps(record, sort_keys=True))
    # The venv is used via its absolute executable. Keep activation scripts valid as well.
    for f in (stage / "bin").glob("activate*"):
        if f.is_file():
            f.write_text(f.read_text().replace(str(stage), str(dest)))
    if dest.exists() or dest.is_symlink():
        raise FileExistsError("unexpected environment")
    stage.rename(dest)
    print("copied", len(packages), "installed distributions,", len(manifest), "files")


if __name__ == "__main__":
    main()
