"""Test the reviewed wheel and its loader paths as the development SSH user."""

import hashlib
import json
import os
from pathlib import Path
import pwd
import subprocess
import sys
import tempfile


RUN = r"""
import ifcopenshell
import ifcopenshell.geom
import ifcopenshell.validate
import json
import numpy as np
import shapely
from shapely.geometry import Point
area = Point(0, 0).buffer(1).area
model = ifcopenshell.file(schema='IFC4')
point = model.create_entity('IfcCartesianPoint', (1., 2.))
assert 3 < area < 3.15 and np.linalg.norm([3, 4]) == 5 and point.Coordinates == (1., 2.)
print(json.dumps(dict(shapely=shapely.__version__, geos=shapely.geos_version_string,
                      numpy=np.__version__, ifcopenshell=ifcopenshell.version, buffer_area=area,
                      ifc_point=point.Coordinates)))
"""


def run(argv, env, check=True):
    result = subprocess.run(argv, env=env, text=True, capture_output=True, timeout=120)
    if check and result.returncode:
        raise RuntimeError((result.stderr or result.stdout)[-3500:])
    return result


def main():
    if os.geteuid() == 0 or pwd.getpwuid(os.getuid()).pw_name != "nb-dev":
        raise SystemExit("Run with the unprivileged nb-dev SSH identity.")
    wheelhouse = Path(__file__).resolve().parents[1] / "wheelhouse"
    if not os.statvfs(wheelhouse).f_flag & os.ST_RDONLY:
        raise SystemExit("Expected a read-only development DVD.")
    pip, = wheelhouse.glob("pip-*.whl")
    if hashlib.sha256(pip.read_bytes()).hexdigest() != "9655943313a94722b7774661c21049070f6bbb0a1516bf02f7c8d5d9201514cd":
        raise SystemExit("Unexpected pip wheel.")
    env = dict(PATH="/usr/bin:/bin", LANG="C", LC_ALL="C", PYTHONUTF8="1",
               PYTHONNOUSERSITE="1", PIP_CONFIG_FILE="/dev/null", OPENBLAS_NUM_THREADS="1")
    with tempfile.TemporaryDirectory(prefix="nb-geos-", dir=Path.home()) as work:
        packages = Path(work) / "packages"
        run([sys.executable, "-B", "-P", "-S", "-m", "pip", "--disable-pip-version-check", "--no-cache-dir",
             "install", "--no-index", "--require-hashes", "--only-binary=:all:", "--find-links", str(wheelhouse),
             "--target", str(packages), "-r", str(wheelhouse / "requirements.txt")],
            env | {"PYTHONPATH": str(pip), "HOME": work})
        capi, = (packages / "shapely.libs").glob("libgeos_c-*.so.*")
        standalone = run(["/usr/bin/ldd", str(capi)], env, check=False)
        corrected = run(["/usr/bin/ldd", str(capi)], env | {"LD_LIBRARY_PATH": str(capi.parent)})
        if "not found" in corrected.stdout or str(capi.parent) not in corrected.stdout:
            raise RuntimeError("Bundled library did not resolve: " + corrected.stdout)
        runtime = run([sys.executable, "-B", "-P", "-s", "-c", RUN],
                      env | {"PYTHONPATH": str(packages), "HOME": work})
        print(json.dumps({"uid": os.getuid(), "kernel": os.uname().release,
                          "standalone_missing": [s.strip() for s in standalone.stdout.splitlines() if "not found" in s],
                          "resolved": [s.strip() for s in corrected.stdout.splitlines() if "libgeos-" in s],
                          "runtime": json.loads(runtime.stdout.strip().splitlines()[-1])}, indent=2))


if __name__ == "__main__":
    main()
