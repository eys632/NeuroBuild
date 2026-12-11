"""Assemble a new UDF source directory using only explicitly public inputs."""

import hashlib
from pathlib import Path
import shutil
import stat
import sys

from dev_ssh import IDENTITY, ROOT, public_parts, safe_path
from prepare_guest_media import GUEST_FILES, STAGE, WHEELS


def main():
    build = Path(sys.argv[1]).absolute()
    safe_path(build)
    if build.parent != ROOT or not build.name.startswith("build-") or not build.is_dir() or any(build.iterdir()):
        raise ValueError("Expected a new empty dev-ssh/build-* directory.")
    src = Path(__file__).resolve().with_name("dev-ssh")
    entries = {}
    for name in ("setup.sh", "cleanup.sh", "network-up.sh", "arm-offline.sh", "finish-offline.sh",
                 "check-rootfs.sh", "probe_geos.py"):
        entries["dev/" + name] = src / name
    entries["dev/authorized_key.pub"] = IDENTITY / "id_ed25519.pub"
    public_parts(entries["dev/authorized_key.pub"].read_bytes())
    for name in GUEST_FILES:
        entries["guest/" + name] = STAGE / "guest" / name
    for name in [item[1] for item in WHEELS] + ["requirements.txt", "SHA256SUMS"]:
        entries["wheelhouse/" + name] = STAGE / "wheelhouse" / name
    debs = ROOT / "stage/debs"
    for name in ("openssh-server_9.6p1-3ubuntu13.19_amd64.deb", "openssh-sftp-server_9.6p1-3ubuntu13.19_amd64.deb",
                 "libwrap0_7.6.q-33_amd64.deb", "SHA256SUMS"):
        entries["debs/" + name] = debs / name
    manifest = []
    for dest, path in sorted(entries.items()):
        safe_path(path)
        if not stat.S_ISREG(path.lstat().st_mode):
            raise ValueError(f"Unexpected input: {path}")
        target = build / dest
        target.parent.mkdir(exist_ok=True)
        if path.suffix == ".sh":
            target.write_bytes(path.read_bytes().replace(b"\r\n", b"\n"))
        else:
            shutil.copyfile(path, target)
        with target.open("rb") as stream:
            digest = hashlib.file_digest(stream, "sha256").hexdigest()
        manifest.append(f"{digest}  {dest}\n")
    (build / "SHA256SUMS").write_bytes("".join(manifest).encode("ascii"))
    print(f"Staged {len(entries)} allowlisted public files plus the DVD manifest.")


if __name__ == "__main__":
    main()
