"""Stage pinned Ubuntu guest wheels and the reviewed broker for a read-only DVD."""

import argparse
import hashlib
import stat
import sys
from pathlib import Path
from tempfile import NamedTemporaryFile
from urllib.request import urlopen


PROJECT = Path(__file__).resolve().parents[2]
MEDIA = PROJECT / "runtime" / "sandbox" / "media"
STAGE = MEDIA / "guest-bootstrap"
WHEELHOUSE = STAGE / "wheelhouse"
GUEST_SOURCE = Path(__file__).with_name("guest")
GUEST_FILES = ("broker.py", "verify_ifc.py", "install.sh", "neurobuild-sandbox.service")

# Canonical PyPI release metadata, restricted to Ubuntu x86-64 CPython 3.12.
WHEELS = (
    ("ifcopenshell==0.8.4", "ifcopenshell-0.8.4-py312-none-manylinux_2_31_x86_64.whl", 42603599,
     "7f601a566f4c167b8bc7e9e30c67037679fdf64a2e523b2c6311c29a268edfe8",
     "14/04/275c7b216ce3e7928c2d8d08486feebfa7af19d2049f30cc3b0c5484bd88"),
    ("numpy==2.2.6", "numpy-2.2.6-cp312-cp312-manylinux_2_17_x86_64.manylinux2014_x86_64.whl", 16527618,
     "fd83c01228a688733f1ded5201c678f0c53ecc1006ffbc404db9f7a899ac6249",
     "8c/3d/1e1db36cfd41f895d266b103df00ca5b3cbe965184df824dec5c08c6b803"),
    ("shapely==2.1.2", "shapely-2.1.2-cp312-cp312-manylinux2014_x86_64.manylinux_2_17_x86_64.whl", 3099844,
     "1e7d4d7ad262a48bb44277ca12c7c78cb1b0f56b32c10734ec9a1d30c0b0c54b",
     "b9/37/e781683abac55dde9771e086b790e554811a71ed0b2b8a1e789b7430dd44"),
    ("isodate==0.7.2", "isodate-0.7.2-py3-none-any.whl", 22320,
     "28009937d8031054830160fce6d409ed342816b543597cece116d966c6d99e15",
     "15/aa/0aca39a37d3c7eb941ba736ede56d689e7be91cab5d9ca846bde3999eba6"),
    ("lark==1.3.1", "lark-1.3.1-py3-none-any.whl", 113151,
     "c629b661023a014c37da873b4ff58a817398d12635d3bbb2c5a03be7fe5d1e12",
     "82/3d/14ce75ef66813643812f3093ab17e46d3a206942ce7376d31ec2d36229e7"),
    ("typing-extensions==4.15.0", "typing_extensions-4.15.0-py3-none-any.whl", 44614,
     "f0fa19c6845758ab08074a0cfa8b7aecb71c999ca73d62883bc25cc018c4e548",
     "18/67/36e9267722cc04a6b9f15c7f3441c2363321a3ea07da7ae0c0707beb2a9c"),
    ("python-dateutil==2.9.0.post0", "python_dateutil-2.9.0.post0-py2.py3-none-any.whl", 229892,
     "a8b2bc7bffae282281c8140a97d3aa9c14da0b136dfe83f850eea9a5f7470427",
     "ec/57/56b9bcc3c9c6a792fcbaf139543cee77261f3651ca9da0c93f5c1221264b"),
    ("six==1.17.0", "six-1.17.0-py2.py3-none-any.whl", 11050,
     "4721f391ed90541fddacab5acf947aa0d3dc7d27b2e1e8eda2be8970586c3274",
     "b7/ce/149a00dd41f10bc29e5921b496af8b574d8413afcd5e30dfa0ed46c2cc5e"),
    ("pip==25.3", "pip-25.3-py3-none-any.whl", 1778622,
     "9655943313a94722b7774661c21049070f6bbb0a1516bf02f7c8d5d9201514cd",
     "44/3c/d717024885424591d5376220b5e836c2d5293ce2011523c9de23ff7bf068"),
)


def check_local(path: Path, expected_type: int) -> None:
    info = path.lstat()
    reparse = getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT
    if reparse or stat.S_IFMT(info.st_mode) != expected_type:
        raise ValueError(f"Expected a regular local path: {path}")


def check_contents(path: Path, allowed: set[str]) -> None:
    unexpected = {entry.name for entry in path.iterdir()} - allowed
    if unexpected:
        raise ValueError(f"Unexpected entries in {path}: {', '.join(sorted(unexpected))}")


def verify(path: Path, size: int, expected: str) -> None:
    check_local(path, stat.S_IFREG)
    if path.stat().st_size != size:
        raise ValueError(f"Wheel size mismatch: {path.name}")
    with path.open("rb") as stream:
        if hashlib.file_digest(stream, "sha256").hexdigest() != expected:
            raise ValueError(f"Wheel SHA-256 mismatch: {path.name}")


def download(path: Path, size: int, digest: str, url_path: str) -> None:
    url = f"https://files.pythonhosted.org/packages/{url_path}/{path.name}"
    with NamedTemporaryFile(dir=path.parent, prefix=".wheel-", delete=False) as temporary:
        temporary_path = Path(temporary.name)
    try:
        with urlopen(url, timeout=30) as response, temporary_path.open("wb") as stream:
            if response.geturl() != url or response.headers.get("Content-Length") != str(size):
                raise ValueError(f"Wheel download metadata mismatch: {path.name}")
            remaining = size
            while remaining:
                block = response.read(min(1024 * 1024, remaining))
                if not block:
                    raise ValueError(f"Wheel download stopped early: {path.name}")
                stream.write(block)
                remaining -= len(block)
            if response.read(1):
                raise ValueError(f"Wheel download was larger than expected: {path.name}")
        verify(temporary_path, size, digest)
        temporary_path.rename(path)
    finally:
        temporary_path.unlink(missing_ok=True)


def stage_file(path: Path, content: bytes) -> None:
    if path.exists():
        check_local(path, stat.S_IFREG)
        if path.read_bytes() == content:
            return
    with NamedTemporaryFile(dir=path.parent, prefix=".stage-", delete=False) as temporary:
        temporary_path = Path(temporary.name)
    try:
        temporary_path.write_bytes(content)
        temporary_path.replace(path)
    finally:
        temporary_path.unlink(missing_ok=True)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--download", action="store_true", help="Fetch the nine approved wheels")
    parser.add_argument("--stage", action="store_true", help="Stage broker files after verifying local wheels")
    args = parser.parse_args()
    if not (args.download or args.stage):
        parser.error("specify --download or --stage")

    guest = STAGE / "guest"
    for path in (PROJECT, PROJECT / "runtime", MEDIA.parent, MEDIA, STAGE, WHEELHOUSE):
        path.mkdir(exist_ok=True)
        check_local(path, stat.S_IFDIR)
    check_contents(STAGE, {"guest", "wheelhouse"})
    check_contents(WHEELHOUSE, {wheel[1] for wheel in WHEELS} | {"requirements.txt", "SHA256SUMS"})
    for _, filename, size, digest, url_path in WHEELS:
        path = WHEELHOUSE / filename
        if args.download and not path.exists():
            download(path, size, digest, url_path)
        verify(path, size, digest)

    if args.stage:
        guest.mkdir(exist_ok=True)
        check_local(guest, stat.S_IFDIR)
        check_contents(guest, set(GUEST_FILES))
        for filename in GUEST_FILES:
            source = GUEST_SOURCE / filename
            check_local(source, stat.S_IFREG)
            stage_file(guest / filename, source.read_bytes().replace(b"\r\n", b"\n"))

        requirements = "".join(
            f"{name} --hash=sha256:{digest}\n"
            for name, filename, _, digest, _ in WHEELS if not filename.startswith("pip-")
        ).encode("ascii")
        stage_file(WHEELHOUSE / "requirements.txt", requirements)
        checksums = "".join(f"{digest}  {filename}\n" for _, filename, _, digest, _ in WHEELS)
        checksums += f"{hashlib.sha256(requirements).hexdigest()}  requirements.txt\n"
        stage_file(WHEELHOUSE / "SHA256SUMS", checksums.encode("ascii"))
    print(f"Verified {len(WHEELS)} wheels ({sum(wheel[2] for wheel in WHEELS):,} bytes)")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (OSError, ValueError) as exc:
        print(exc, file=sys.stderr)
        raise SystemExit(1) from exc
