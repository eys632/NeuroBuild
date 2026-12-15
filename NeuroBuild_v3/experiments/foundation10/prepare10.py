"""Print a deterministic preparation seal or placeholder packets. No run mode."""
import argparse
from pathlib import Path
import sys

from forms10 import contract09, encode, mocks, sha, RULE, SUFFIX
from compat09 import SOURCES

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
PROTOCOL = (
    "axis10.py", "design10.py", "forms10.py", "ledger10.py", "prepare10.py",
    "protocol.md", "test_axis10.py", "test_design10.py", "test_forms10.py", "test_ledger10.py",
)
PIN = "aa272fd8ecdadafd021c824c8a29d5e79d92bfaa7fa1ade4dcb1dfecea02d5d2"


def mock_bytes():
    raw = encode(mocks())
    if sha(raw) != PIN:
        raise ValueError("mock changed")
    return raw


def seal():
    paths = [HERE / name for name in PROTOCOL]
    paths.extend(HERE.parent / "foundation09" / name for name in ("contract09.py", "compat09.py"))
    paths.extend(SOURCES.values())
    checks = {}
    for path in sorted(paths):
        if not path.is_relative_to(ROOT) or path.resolve(strict=True) != path:
            raise ValueError("untrusted source")
        checks[path.relative_to(ROOT).as_posix()] = sha(path.read_bytes())
    mock_bytes()
    obj = mocks()
    systems = {}
    for key, packet in obj["templates"].items():
        role, seed = key.rsplit("/", 1)
        system = packet["messages"][0]["content"].encode()
        profile = dict(bytes=len(system), sha256=sha(system))
        if systems.setdefault(role, profile) != profile:
            raise ValueError("system varies with seed")
    return dict(version=1, phase="offline-only", permitted_calls=0, evaluation_content=False,
                model=contract09.MODEL, model_sha256=contract09.DIGEST, quantization="Q4_K_M",
                systems=systems, rule_sha256=sha(RULE.encode()), suffix_sha256=sha(SUFFIX.encode()),
                mock_sha256=PIN, order_sha256=sha(encode(obj["slots"])), source_sha256=checks)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("what", choices=("seal", "mocks"))
    args = parser.parse_args()
    sys.stdout.buffer.write(mock_bytes() if args.what == "mocks" else encode(seal()))
