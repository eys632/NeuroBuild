"""Read-only W1 evidence check. Packet contents are opaque bytes, never parsed.

This does not recreate a study, import study code, validate the model image
itself, authorize dispatch or assert equivalence with private server traffic.
Running this file directly runs only synthetic offline tests.
"""
import hashlib
import json
from pathlib import Path
import stat
import subprocess
import unittest


ROOT = Path(__file__).resolve().parents[2]
W1 = ROOT / "experiments/foundation13_windows"
LAB = ROOT / "runtime/foundations/13_windows"
BASELINE = "93eb0cc39e86e0d93aa861d8ce9be4226bb82e50"
BASE = "b38a13aa1a75f08b14417a3361c6a11423e53072"
# Public anchors from docs/foundations/13_windows.md, section 2.
SEAL = "1be5f7ac2ee2c166309cc80cf2e6bfb1863c155aa87fe496f293f8d42b8e0dad"
ORDER = "33592139408e47ff0cdcf71a68578569044513835944d00ec3c7d1f1fae33d9b"
FIRST95 = "9cd4c9dacfd258934a4ccb7f567ae0ff26b529d1320dc7da64e8987b0a941e5f"
SUFFIX = "413212d02d12a3f709f73cbd0b55a80b408159b7659bf867aecf9eac380b7e72"


def _require(ok, why):
    if not ok:
        raise ValueError(why)


def _sha(raw):
    return hashlib.sha256(raw).hexdigest()


def _fingerprint(rows):
    return _sha(json.dumps(rows, separators=(",", ":"), sort_keys=True,
                           ensure_ascii=False).encode())


def _regular(path, directory=False):
    info = path.lstat()
    _require(not getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT
             and (stat.S_ISDIR(info.st_mode) if directory else
                  stat.S_ISREG(info.st_mode) and info.st_nlink == 1), "unexpected file type")


def _read(path):
    _regular(path)
    return path.read_bytes()


def _inventory(root):
    _regular(root, directory=True)
    for p in root.iterdir():
        if p.is_dir():
            yield from _inventory(p)
        elif p.suffix.lower() in (".py", ".md", ".html"):
            yield p


def _sources(commit, roots, expected):
    dirs = [d.relative_to(ROOT).as_posix() for d in roots]
    git = subprocess.check_output(
        ["git", "--no-replace-objects", "ls-tree", "-rz", commit, "--", *dirs], cwd=ROOT)
    blobs = {}
    for record in git.rstrip(b"\0").split(b"\0"):
        header, path = record.split(b"\t", 1)
        if path.lower().endswith((b".py", b".md", b".html")):
            mode, kind, oid = header.split()
            _require(kind == b"blob" and mode in (b"100644", b"100755"), "Git source type")
            blobs[path.decode()] = oid.decode()
    actual = {}
    for root in roots:
        for path in _inventory(root):
            name = path.relative_to(ROOT).as_posix()
            _require(name in blobs, "unexpected source")
            raw = _read(path)
            obj = b"blob %d\0" % len(raw) + raw
            _require(hashlib.sha1(obj).hexdigest() == blobs[name], "Git blob drift")
            actual[name] = _sha(raw)
    _require(actual.keys() == blobs.keys() and actual == expected, "source manifest drift")


def _packets(order, read_packet):
    actual = [[key, _sha(read_packet(i))] for i, (key, _) in enumerate(order)]
    _require(actual == order, "packet byte or order drift")
    return _fingerprint(actual)


def _unused():
    names = {p.name.casefold() for p in LAB.iterdir()}
    _require(not names.intersection({"live", "dispatch.json", "qualification.json",
                                     "qualification-evidence.zip"}), "W1 records present")


def verify_inputs():
    """Compare this dictionary before and after. Host and image are local file hashes."""
    frozen = LAB / "frozen"
    for path in (ROOT / "runtime", LAB.parent, LAB, frozen, ROOT / "experiments", ROOT / "scripts"):
        _regular(path, directory=True)
    _unused()
    raw = _read(frozen / "manifest.json")
    _require(_sha(raw) == SEAL and _read(frozen / "seal.sha256") == (SEAL + "\n").encode(),
             "W1 seal drift")
    manifest = json.loads(raw)
    _require(manifest["base"] == BASE and manifest["study"] == "foundation13-windows-independent-v1",
             "unexpected W1 baseline")
    original, windows = manifest["original"], manifest["windows"]
    dirs = sorted({ROOT.joinpath(*Path(name).parts[:2]) for name in original})
    _sources(BASE, dirs, original)
    _sources(BASELINE, [W1], {(W1 / k).relative_to(ROOT).as_posix(): v for k, v in windows.items()})
    order = manifest["order"]
    names = {f"{i:03d}.request" for i in range(290)} | {"manifest.json", "seal.sha256"}
    _require(len(order) == 290 and {p.name for p in frozen.iterdir()} == names,
             "W1 frozen inventory drift")
    full = _packets(order, lambda i: _read(frozen / f"{i:03d}.request"))
    first, suffix = _fingerprint(order[2:97]), _fingerprint(order[:2] + order[97:])
    _require((full, first, suffix) == (ORDER, FIRST95, SUFFIX), "W1 order drift")
    host, image = _sha(_read(LAB / "host.json")), _sha(_read(LAB / "image.json"))
    _unused()
    return dict(baseline=BASELINE, base=BASE, seal=SEAL, order=full, requests=len(order),
                trials=len(order)-2, trial_order=_fingerprint(order[2:]), first95=first,
                setup_and_suffix=suffix, original_count=len(original), original=_fingerprint(original),
                windows_count=len(windows), windows=_fingerprint(windows), host=host, image=image,
                w1_records_absent=True)


class TestOpaqueInputs(unittest.TestCase):
    def test_byte_and_order_drift(self):
        bodies = (b"\x00\xff", b"\x80\x81")
        order = [[str(i), _sha(raw)] for i, raw in enumerate(bodies)]
        self.assertEqual(_packets(order, bodies.__getitem__), _fingerprint(order))
        for changed in ((b"\x00\xfe", bodies[1]), bodies[::-1]):
            with self.assertRaisesRegex(ValueError, "packet byte or order drift"):
                _packets(order, changed.__getitem__)


if __name__ == "__main__":
    unittest.main()
