"""Run with the verified portable FreeCAD bin/python.exe path. No GUI or installation."""
import datetime as dt
import hashlib
import json
import os
import subprocess
import sys
from pathlib import Path
import zipfile

here = Path(__file__).resolve().parent
base = here.parents[1]
lab = base / "runtime/foundations/01"


def run():
    python = Path(sys.argv[1]).resolve(strict=True)
    assert python.name.lower() == "python.exe" and python.is_relative_to(base)
    stamp = dt.datetime.now().strftime("%Y%m%d-%H%M%S-%f")
    folder = lab / ("cad-" + stamp)
    folder.mkdir(parents=True)
    print(folder, flush=True)
    env = os.environ.copy()
    env.update(NB_CAD_TRIAL=str(folder), PYTHONNOUSERSITE="1", PYTHONIOENCODING="utf-8",
               PATH=str(python.parent) + os.pathsep + env["PATH"])
    for k in ("APPDATA", "LOCALAPPDATA", "FREECAD_USER_HOME", "TEMP", "TMP"):
        sub = folder / "private" / k
        sub.mkdir(parents=True)
        env[k] = str(sub)
    for key in ("PYTHONHOME","PYTHONPATH","FREECAD_LIB","FREECAD_USER_LIB"):
        env.pop(key, None)
    for name in ("cad_probe.py", "protocol.md"):
        (folder / name).write_bytes((here / name).read_bytes())
    script = folder / "cad_probe.py"
    preamble = ("import os,sys;sys.path.insert(0,os.path.dirname(sys.executable));"
                "dll=os.add_dll_directory(sys.path[0]);import FreeCAD,Part;")
    def launch(args, name):
        proc = subprocess.run([str(python), "-I", "-B", "-c", preamble + args[0], *args[1:]],
                              cwd=folder, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                              timeout=100)
        (folder / (name + ".log")).write_bytes(proc.stdout)
        if proc.returncode:
            print(proc.stdout.decode("utf8","replace")[-1500:])
            proc.check_returncode()
    launch(["import json;open('version.json','w').write(json.dumps([FreeCAD.Version(),Part.OCC_VERSION]))"],
           "version")
    print((folder/"version.json").read_text(),flush=True)
    for phase in ("kernel","create","reopen"):
        launch(["import runpy;runpy.run_path('cad_probe.py',run_name='__main__')",phase],phase)
        rows=[json.loads(x) for x in (folder/(phase+".jsonl")).read_text("utf8").splitlines()]
        assert rows[-1]=={"complete":phase}
        print(phase,len(rows)-2,flush=True)
    native=sorted(folder.glob("*.FCStd"))
    assert len(native)==16
    for p in native:
        with zipfile.ZipFile(p) as z:
            assert z.testzip() is None and "Document.xml" in z.namelist()
    hashes = {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in folder.iterdir() if p.is_file()}
    (folder/"hashes.json").write_text(json.dumps(hashes,indent=2),encoding="utf8")


if __name__ == "__main__":
    run()
