#!/usr/bin/env python3
"""Install a pinned, project-local Node binary; never change system Node/Python."""

import hashlib
from pathlib import Path
import shutil
import tarfile
import urllib.request

ROOT = Path(__file__).resolve().parents[1]
VERSION = "22.20.0"
SHA256 = "00bbd05e306ea68b6e13e17360d0e2f680b493ef95f2fea1c4296ff7437530bc"


def main():
    tools = ROOT / "var" / "tools"
    destination = tools / f"node-v{VERSION}-linux-x64"
    if (destination / "bin" / "node").is_file():
        print("Project Node already installed")
        return
    tools.mkdir(parents=True, exist_ok=True)
    if shutil.disk_usage(tools).free < 2 * 1024**3:
        raise RuntimeError("Keep at least 2 GiB free before installing the web toolchain")
    archive = tools / f"node-v{VERSION}-linux-x64.tar.xz"
    if not archive.exists():
        with urllib.request.urlopen(f"https://nodejs.org/dist/v{VERSION}/{archive.name}", timeout=60) as response:
            with archive.open("xb") as stream:
                shutil.copyfileobj(response, stream)
    with archive.open("rb") as stream:
        if hashlib.file_digest(stream, "sha256").hexdigest() != SHA256:
            raise RuntimeError("Node archive checksum mismatch; no extraction performed")
    with tarfile.open(archive, "r:xz") as stream:
        stream.extractall(tools, filter="data")
    print("Project Node installed and checksum verified")


if __name__ == "__main__":
    main()
