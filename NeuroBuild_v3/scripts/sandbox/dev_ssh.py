"""Windows developer client for exactly one isolated Ubuntu VM."""

import argparse
import base64
import hashlib
import json
import os
from pathlib import Path
import re
import shlex
import socket
import stat
import subprocess
import sys
import tempfile


PROJECT = Path(__file__).resolve().parents[2]
ROOT = PROJECT / "runtime/sandbox/dev-ssh"
IDENTITY = ROOT / "identity"
KEY = IDENTITY / "id_ed25519"
KNOWN = IDENTITY / "known_hosts"
SSH = Path(os.environ.get("SystemRoot", "C:/Windows")) / "System32/OpenSSH"
HOST = "192.168.247.2"
SOURCE = "192.168.247.1"
ACCOUNT = "nb-dev@" + HOST


def safe_path(path):
    for entry in (path, *path.parents):
        if entry.exists() and entry.lstat().st_file_attributes & stat.FILE_ATTRIBUTE_REPARSE_POINT:
            raise ValueError(f"Reparse point in development SSH path: {entry}")


def public_parts(data):
    parts = data.strip().split()
    if len(parts) < 2 or parts[0] != b"ssh-ed25519":
        raise ValueError("Expected an Ed25519 public key")
    blob = base64.b64decode(parts[1], validate=True)
    if len(blob) != 51 or not blob.startswith(b"\x00\x00\x00\x0bssh-ed25519\x00\x00\x00\x20"):
        raise ValueError("Invalid Ed25519 public key encoding")
    fp = base64.b64encode(hashlib.sha256(blob).digest()).rstrip(b"=").decode("ascii")
    return b" ".join(parts[:2]), "SHA256:" + fp


def keygen():
    # The caller creates and checks the Windows owner-only directory before generation.
    public = KEY.with_suffix(".pub")
    if not IDENTITY.is_dir():
        raise ValueError("Run Initialize-NeuroBuildDevKey.ps1 first.")
    if not (KEY.exists() or public.exists()):
        subprocess.run([SSH / "ssh-keygen.exe", "-q", "-t", "ed25519", "-N", "",
                        "-C", "NeuroBuild-temporary-dev", "-f", KEY], check=True, stdin=subprocess.DEVNULL)
    if not (KEY.is_file() and public.is_file()):
        raise ValueError("Incomplete development keypair; inspect the identity directory.")
    derived = subprocess.check_output([SSH / "ssh-keygen.exe", "-y", "-P", "", "-f", KEY],
                                      stdin=subprocess.DEVNULL)
    pub, fingerprint = public_parts(public.read_bytes())
    if public_parts(derived)[0] != pub:
        raise ValueError("Public key differs from the existing private key.")
    print("Development client public key", fingerprint)


def pin(expected):
    if not re.fullmatch(r"SHA256:[A-Za-z0-9+/]{43}", expected):
        raise ValueError("Use the full SHA256 fingerprint printed by the Ubuntu console.")
    # Windows ssh-keyscan can select a KEX it cannot run. Collect only the
    # server's public key using ssh itself. No user credential is offered.
    with tempfile.TemporaryDirectory(prefix="hostkey-", dir=IDENTITY) as work:
        candidate = Path(work) / "candidate"
        subprocess.run([SSH / "ssh.exe", "-4", "-F", "none", "-b", SOURCE, "-T", "-N",
                        "-o", "BatchMode=yes", "-o", "ConnectTimeout=6",
                        "-o", "StrictHostKeyChecking=accept-new", "-o", "HashKnownHosts=no",
                        "-o", f'UserKnownHostsFile="{candidate.as_posix()}"',
                        "-o", "GlobalKnownHostsFile=none", "-o", "HostKeyAlgorithms=ssh-ed25519",
                        "-o", "KexAlgorithms=curve25519-sha256", "-o", "PreferredAuthentications=none",
                        "-o", "PubkeyAuthentication=no", "-o", "IdentityAgent=none",
                        "-o", "ClearAllForwardings=yes", ACCOUNT], stdin=subprocess.DEVNULL,
                       capture_output=True, timeout=10)
        if not candidate.is_file():
            raise ValueError("The guest did not present an Ed25519 host key.")
        lines = candidate.read_bytes().splitlines()
        if len(lines) != 1 or not lines[0].startswith(HOST.encode() + b" "):
            raise ValueError("Unexpected host address or key count in SSH handshake.")
        pub, actual = public_parts(lines[0].split(b" ", 1)[1])
    if actual != expected:
        raise ValueError("Guest host fingerprint did not match the console. No trust record written.")
    content = HOST.encode() + b" " + pub + b"\n"
    safe_path(KNOWN)
    if KNOWN.exists():
        if KNOWN.read_bytes() != content:
            raise ValueError("Existing pin differs. Inspect the previous development session.")
    else:
        with KNOWN.open("xb") as file:
            file.write(content)
    print("Verified guest host key", actual)


def require_developer_link():
    marker = ROOT / "network-state.json"
    safe_path(marker)
    if not marker.is_file():
        raise ValueError("The dedicated Hyper-V development link is not provisioned.")
    state = json.loads(marker.read_text(encoding="utf-8-sig"))
    vm_id = (ROOT.parent / "vm-id.txt").read_text(encoding="utf-8-sig").strip()
    if state.get("phase") != "ready" or state.get("vm_id") != vm_id:
        raise ValueError("The recorded developer link does not match the ready sandbox VM.")
    # Do not probe through the physical LAN when the temporary interface is absent.
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as test:
        test.bind((SOURCE, 0))


def options():
    for file in (KEY, KNOWN):
        safe_path(file)
        if not file.is_file():
            raise ValueError("Initialize the client identity and pin the Ubuntu console fingerprint first.")
    return ["-4", "-F", "none", "-b", SOURCE, "-i", str(KEY),
            "-o", "BatchMode=yes", "-o", "StrictHostKeyChecking=yes",
            "-o", 'UserKnownHostsFile="' + KNOWN.as_posix() + '"', "-o", "GlobalKnownHostsFile=none",
            "-o", "HostKeyAlgorithms=ssh-ed25519", "-o", "IdentitiesOnly=yes", "-o", "IdentityAgent=none",
            "-o", "UpdateHostKeys=no", "-o", "ForwardAgent=no", "-o", "ClearAllForwardings=yes",
            "-o", "ForwardX11=no", "-o", "PreferredAuthentications=publickey", "-o", "ConnectTimeout=6"]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="mode", required=True)
    sub.add_parser("keygen", help="called by the owner-only Windows key initialization script")
    sub.add_parser("retire", help="remove the local development identity after verified network removal")
    sub.add_parser("pin").add_argument("console_fingerprint")
    sub.add_parser("exec").add_argument("command", nargs=argparse.REMAINDER)
    args = parser.parse_args()
    if os.name != "nt":
        raise ValueError("This client runs on the Windows host.")
    safe_path(IDENTITY)
    if args.mode == "keygen":
        keygen()
    elif args.mode == "pin":
        require_developer_link()
        pin(args.console_fingerprint)
    elif args.mode == "retire":
        if (ROOT / "network-state.json").exists():
            raise ValueError("Remove the developer network before retiring its host-side credentials.")
        audits = sorted(ROOT.glob("network-audit-*.jsonl"), reverse=True)
        last_change = next((row for audit in audits for line in reversed(audit.read_text(encoding="utf-8-sig").splitlines())
                            if (row := json.loads(line)).get("mode") in {"Setup", "Remove"}), {})
        if last_change.get("outcome") != "removed; zero VM network adapters verified":
            raise ValueError("An elevated, successful -Mode Remove audit is required before retiring the identity.")
        for file in (KNOWN, KEY, KEY.with_suffix(".pub")):
            safe_path(file)
            file.unlink(missing_ok=True)
        print("Removed the project-specific host pin and development keypair.")
    else:
        if not args.command:
            parser.error("exec requires a guest command and its arguments")
        require_developer_link()
        return subprocess.call([SSH / "ssh.exe", *options(), "-T", ACCOUNT, shlex.join(args.command)])
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (OSError, ValueError, subprocess.SubprocessError) as exc:
        sys.exit(str(exc))
