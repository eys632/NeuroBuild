"""Extract the development SSH package delta from the verified local Ubuntu ISO."""

import gzip
import hashlib
import os
import stat
import subprocess
from email import message_from_bytes
from pathlib import Path

from prepare_guest_media import check_contents, check_local, stage_file


SCRIPTS = Path(__file__).resolve().parent
SANDBOX = SCRIPTS.parents[1] / "runtime/sandbox"
ISO = SANDBOX / "media/ubuntu-24.04.5-live-server-amd64.iso"
STAGE = SANDBOX / "dev-ssh/stage/debs"
SYSTEM32 = Path(os.environ["SystemRoot"]) / "System32"
INDEX = "main/binary-amd64/Packages.gz"
PACKAGES = {
    "libwrap0": "7.6.q-33",
    "openssh-server": "1:9.6p1-3ubuntu13.19",
    "openssh-sftp-server": "1:9.6p1-3ubuntu13.19",
}


def read_iso_entry(name: str) -> bytes:
    return subprocess.check_output([SYSTEM32 / "tar.exe", "-xOf", ISO, name])


def check_hash(data: bytes, expected_size: str, expected_hash: str, name: str) -> None:
    if len(data) != int(expected_size) or hashlib.sha256(data).hexdigest() != expected_hash:
        raise ValueError(f"Ubuntu media size or SHA-256 did not match for {name}")


def main() -> None:
    # Offline authentication of Canonical's detached checksum signature, pinned
    # signing-key fingerprint, 4 GB ISO size and full image digest. Its signed
    # image contains the Release file, so no separate archive key is needed.
    subprocess.run([
        SYSTEM32 / "WindowsPowerShell/v1.0/powershell.exe", "-NoProfile", "-ExecutionPolicy", "RemoteSigned",
        "-File", SCRIPTS / "Get-NeuroBuildUbuntuIso.ps1", "-VerifyOnly",
    ], check=True)
    release = message_from_bytes(read_iso_entry("dists/noble/Release"))
    if release["Codename"] != "noble":
        raise ValueError("Expected the Ubuntu Noble archive")
    (index_sha, size, _), = [line.split() for line in release["SHA256"].splitlines()
                             if line.split()[-1:] == [INDEX]]
    compressed = read_iso_entry("dists/noble/" + INDEX)
    check_hash(compressed, size, index_sha, INDEX)
    staged = {}
    hashes = []
    for paragraph in gzip.decompress(compressed).strip().split(b"\n\n"):
        entry = message_from_bytes(paragraph)
        name = entry["Package"]
        if name not in PACKAGES:
            continue
        version = PACKAGES[name]
        if entry["Version"] != version or entry["Architecture"] != "amd64":
            raise ValueError(f"Unexpected package version or architecture for {name}")
        file_name = f"{name}_{version.split(':')[-1]}_amd64.deb"
        if file_name in staged:
            raise ValueError(f"Duplicate package in ISO index: {name}")
        data = read_iso_entry(entry["Filename"])
        check_hash(data, entry["Size"], entry["SHA256"], entry["Filename"])
        staged[file_name] = data
        hashes.append(f"{entry['SHA256']}  {file_name}\n")
    if len(staged) != len(PACKAGES):
        raise ValueError("The Ubuntu ISO does not contain the complete offline package delta")
    byte_count = sum(map(len, staged.values()))
    staged["SHA256SUMS"] = "".join(sorted(hashes)).encode("ascii")
    for directory in (SANDBOX.parents[1], SANDBOX.parent, SANDBOX, STAGE.parents[1], STAGE.parent, STAGE):
        directory.mkdir(exist_ok=True)
        check_local(directory, stat.S_IFDIR)
    check_contents(STAGE, set(staged))
    for name, data in staged.items():
        stage_file(STAGE / name, data)
    print(f"Staged {len(PACKAGES)} verified packages, {byte_count:,} bytes, under {STAGE}")


if __name__ == "__main__":
    main()
