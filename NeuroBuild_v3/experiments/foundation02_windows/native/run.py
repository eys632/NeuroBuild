"""Run trusted FreeCAD probes on freshly created synthetic FCStd files only."""
import datetime as dt
import hashlib
import json
import os
from pathlib import Path
import subprocess
import time
import zipfile

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
LAB = ROOT / "runtime/foundations/02/native"
PYTHON = ROOT / ".tools/FreeCAD-26.3/FreeCAD_26.3-Windows-x86_64/bin/python.exe"
BOOT = ("import os,sys;sys.path.insert(0,os.path.dirname(sys.executable));"
        "dll=os.add_dll_directory(sys.path[0]);import FreeCAD,Part,runpy;"
        "runpy.run_path(sys.argv[1],run_name='__main__')")


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def inventory(folder):
    return {p.name: sha(p) for p in sorted(folder.iterdir()) if p.is_file()}


def put(path, obj):
    with path.open("x", encoding="utf8", newline="\n") as stream:
        json.dump(obj, stream, indent=2, allow_nan=False)


def run():
    assert PYTHON.resolve(strict=True).is_relative_to(ROOT / ".tools")
    folder = LAB / dt.datetime.now().strftime("%Y%m%d-%H%M%S-%f")
    folder.mkdir(parents=True)
    print(folder, flush=True)
    for name in ("protocol.md", "run.py", "create.py", "edit.py", "readback.py"):
        (folder / name).write_bytes((HERE / name).read_bytes())
    put(folder / "inputs.json", dict(start=dt.datetime.now().astimezone().isoformat(),
                                     python_sha256=sha(PYTHON), files=inventory(folder)))
    originals = {}
    try:
        for stage in ("create", "edit", "readback"):
            env = os.environ.copy()
            for key in ("PYTHONHOME", "PYTHONPATH", "FREECAD_LIB", "FREECAD_USER_LIB"):
                env.pop(key, None)
            env["PATH"] = str(PYTHON.parent) + os.pathsep + env["PATH"]
            for key in ("APPDATA", "LOCALAPPDATA", "FREECAD_USER_HOME", "TEMP", "TMP"):
                private = folder / "private" / stage / key
                private.mkdir(parents=True)
                env[key] = str(private)
            started = time.perf_counter()
            with (folder / (stage + ".log")).open("xb") as log:
                task = subprocess.run([str(PYTHON), "-I", "-B", "-c", BOOT, stage + ".py"],
                                      cwd=folder, env=env, stdout=log, stderr=subprocess.STDOUT,
                                      timeout=120)
            print(stage, "process ms", round(1000 * (time.perf_counter() - started)), flush=True)
            task.check_returncode()
            assert all(sha(folder / k) == v for k, v in originals.items())
            for p in folder.glob("*.FCStd"):
                with zipfile.ZipFile(p) as archive:
                    assert archive.testzip() is None and "Document.xml" in archive.namelist()
                originals[p.name] = sha(p)
            assert len(originals) == (10 if stage == "create" else 18)
        result = json.loads((folder / "readback.json").read_bytes())
        print(result["summary"])
        if not result["expected_outcomes"]:
            raise RuntimeError("Inspect individual readback observations")
    finally:
        put(folder / "hashes.json", inventory(folder))


if __name__ == "__main__":
    run()
