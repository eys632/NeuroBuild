"""Recheck exactly the original FCStd artifacts without running create.py or edit.py."""
import datetime as dt
import json
import os
from pathlib import Path
import subprocess
import sys

from run import BOOT, HERE, LAB, PYTHON, inventory, put, sha


def main():
    source = Path(sys.argv[1]).resolve(strict=True)
    assert source.parent == LAB.resolve() and source.name[:8].isdigit()
    assert PYTHON.resolve(strict=True).is_relative_to(HERE.parents[2] / ".tools")
    manifest = json.loads((source / "hashes.json").read_bytes())
    inputs = json.loads((source / "inputs.json").read_bytes())
    assert sha(PYTHON) == inputs["python_sha256"]
    for name, digest in manifest.items():
        assert Path(name).name == name and sha(source / name) == digest
    assert all(sha(HERE / name) == digest for name, digest in inputs["files"].items())
    folder = LAB / ("integral-" + dt.datetime.now().strftime("%Y%m%d-%H%M%S-%f"))
    folder.mkdir()
    print(folder, flush=True)
    for name in ("integration_note.md", "recheck.py", "integral.py", "readback.py", "protocol.md"):
        (folder / name).write_bytes((HERE / name).read_bytes())
    files = [name for name in manifest if name.endswith(".FCStd")]
    assert len(files) == 18
    for name in [*files, "readback.json"]:
        (folder / name).write_bytes((source / name).read_bytes())
        assert sha(folder / name) == manifest[name]
    put(folder / "inputs.json", dict(source=source.name, files=inventory(folder),
                                     original_manifest=sha(source / "hashes.json")))
    env = os.environ.copy()
    for key in ("PYTHONHOME", "PYTHONPATH", "FREECAD_LIB", "FREECAD_USER_LIB"):
        env.pop(key, None)
    env["PATH"] = str(PYTHON.parent) + os.pathsep + env["PATH"]
    for key in ("APPDATA", "LOCALAPPDATA", "FREECAD_USER_HOME", "TEMP", "TMP"):
        private = folder / "private" / key
        private.mkdir(parents=True)
        env[key] = str(private)
    try:
        with (folder / "integral.log").open("xb") as log:
            subprocess.run([str(PYTHON), "-I", "-B", "-c", BOOT, "integral.py"],
                           cwd=folder, env=env, stdout=log, stderr=subprocess.STDOUT,
                           timeout=120, check=True)
        assert all(sha(folder / name) == manifest[name] == sha(source / name) for name in files)
        result = json.loads((folder / "recheck.json").read_bytes())
        print(result["summary"])
        if not result["expected_outcomes"]:
            raise RuntimeError("Review the second measurements")
    finally:
        put(folder / "hashes.json", inventory(folder))


if __name__ == "__main__":
    main()
