"""Run reviewed synthetic Phase 1 checks through the real Hyper-V connection."""

from datetime import datetime, timezone
import hashlib
import json
import sys
from pathlib import Path
from uuid import uuid4

PROJECT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(PROJECT))
from backend.sandbox_runner import RunLimits, read_artifact, run_code, sandbox_status


CREATE = """
import ifcopenshell.api.aggregate as aggregate
import ifcopenshell.api.context as context
import ifcopenshell.api.geometry as geometry
import ifcopenshell.api.project as project
import ifcopenshell.api.root as root
import ifcopenshell.api.spatial as spatial
import ifcopenshell.api.unit as unit
from pathlib import Path

model = project.create_file(version="IFC4")
building_project = root.create_entity(model, ifc_class="IfcProject", name="Phase 1 synthetic building")
site = root.create_entity(model, ifc_class="IfcSite", name="Synthetic site")
building = root.create_entity(model, ifc_class="IfcBuilding", name="Synthetic building")
storey = root.create_entity(model, ifc_class="IfcBuildingStorey", name="Level 1")
for parent, child in [(building_project, site), (site, building), (building, storey)]:
    aggregate.assign_object(model, products=[child], relating_object=parent)
unit.assign_unit(model, units=[unit.add_si_unit(model, unit_type="LENGTHUNIT")])
model_context = context.add_context(model, context_type="Model")
body = context.add_context(model, context_type="Model", context_identifier="Body",
                           target_view="MODEL_VIEW", parent=model_context)
roof = root.create_entity(model, ifc_class="IfcRoof", name="Phase 1 triangular roof")
spatial.assign_container(model, products=[roof], relating_structure=storey)
vertices = [(-2, 0, 0), (2, 0, 0), (0, 0, 1.2), (-2, 3, 0), (2, 3, 0), (0, 3, 1.2)]
faces = [[0, 1, 2], [3, 5, 4], [0, 3, 4, 1], [1, 4, 5, 2], [2, 5, 3, 0]]
mesh = geometry.add_mesh_representation(model, context=body, vertices=[vertices], faces=[faces])
geometry.assign_representation(model, product=roof, representation=mesh)
geometry.edit_object_placement(model, product=roof)
model.write("/work/candidate.ifc")
Path("/work/cleanup.canary").write_text("synthetic phase 1")
"""

MODIFY = """
import errno
import ifcopenshell
import ifcopenshell.api.geometry as geometry
import ifcopenshell.util.placement as placement
from pathlib import Path

if Path("/work/cleanup.canary").exists():
    raise RuntimeError("Previous job workspace was visible")
path = Path("/job/input.ifc")
try:
    with path.open("r+b"):
        raise RuntimeError("Synthetic IFC was writable")
except OSError as error:
    if error.errno not in {errno.EACCES, errno.EPERM, errno.EROFS}:
        raise
model = ifcopenshell.open(str(path))
roof, = model.by_type("IfcRoof")
matrix = placement.get_local_placement(roof.ObjectPlacement)
matrix[0, 3] += 2
geometry.edit_object_placement(model, product=roof, matrix=matrix, is_si=True)
model.write("/work/candidate.ifc")
print("input_read_only=1 workspace_clean=1")
"""

COPY_OUTPUT = """
from pathlib import Path
Path("/work/candidate.ifc").write_bytes(Path("/job/input.ifc").read_bytes())
"""

ISOLATION = """
import errno
import os
import socket
from pathlib import Path

if os.geteuid() == 0:
    raise RuntimeError("Worker is root")
for filename in ("/var/lib/neurobuild-sandbox/isolation.canary",
                 "/proc/1/root/var/lib/neurobuild-sandbox/isolation.canary"):
    try:
        with Path(filename).open("rb"):
            raise RuntimeError("Isolation test file was accessible")
    except OSError as error:
        if error.errno not in {errno.ENOENT, errno.EACCES, errno.EPERM}:
            raise
        print(f"file_denied={filename} errno={error.errno}")
for directory in ("/", "/tmp", "/usr", "/run", "/dev/shm"):
    try:
        with (Path(directory) / "phase1-synthetic-write-test").open("xb"):
            raise RuntimeError("A file outside the job workspace was writable")
    except OSError as error:
        if error.errno not in {errno.ENOENT, errno.EACCES, errno.EPERM, errno.EROFS}:
            raise
        print(f"write_denied={directory} errno={error.errno}")
for family in (socket.AF_INET, socket.AF_INET6, socket.AF_UNIX, socket.AF_VSOCK):
    try:
        connection = socket.socket(family, socket.SOCK_STREAM)
    except OSError as error:
        if error.errno not in {errno.EAFNOSUPPORT, errno.EPERM, errno.EACCES}:
            raise
        print(f"socket_denied={family.name} errno={error.errno}")
    else:
        connection.close()
        raise RuntimeError("Worker opened a restricted socket family")
print("worker_nonroot=1 controlled_path_denied=1 socket_families_denied=4")
""" + COPY_OUTPUT

CPU = """
import time

cpu_start, wall_start = time.process_time(), time.monotonic()
while time.monotonic() - wall_start < 4:
    pass
ratio = (time.process_time() - cpu_start) / (time.monotonic() - wall_start)
if not 0.05 <= ratio <= 0.42:
    raise RuntimeError(f"CPU share outside expected bounds: {ratio:.3f}")
print(f"measured_cpu_share={ratio:.3f}")
""" + COPY_OUTPUT

MEMORY = """
buffers = []
for _ in range(64):
    buffers.append(bytearray(b"x" * (8 * 1024 * 1024)))
    print(f"allocated_mib={len(buffers) * 8}", flush=True)
raise RuntimeError("memory audit exceeded expected limit")
"""

STORAGE = """
from pathlib import Path
for number in range(64):
    (Path("/work") / f"quota-{number}").write_bytes(b"x" * (128 * 1024))
    print(f"written_kib={(number + 1) * 128}", flush=True)
raise RuntimeError("disk audit exceeded expected limit")
"""

FILES = """
from pathlib import Path
for number in range(512):
    (Path("/work") / f"inode-{number}").touch()
    if number % 32 == 0:
        print(f"created_files={number + 1}", flush=True)
raise RuntimeError("file count audit exceeded expected limit")
"""

CHILD_CLEANUP = COPY_OUTPUT + """
import os
import time
from pathlib import Path

Path("/work/cleanup.canary").write_text("synthetic child cleanup")
if os.fork() == 0:
    time.sleep(60)
    os._exit(0)
print("background_child_started=1", flush=True)
"""


def verified_run(results, name, code, source=None, *, status="succeeded", violation=None, limits=None):
    run = run_code(code, source, limits=limits)
    results[name] = run
    print(f"{name}: {run['status']} {run['duration_ms']} ms", flush=True)
    if run["status"] != status or run["resource_violation"] != violation:
        raise RuntimeError(f"{name}: unexpected result {run['status']} ({run.get('error')})")
    if status == "succeeded" and (run["verification"]["status"] != "passed" or not run["artifact_available"]):
        raise RuntimeError(f"{name}: expected independently verified IFC")
    return run


def roof_scene(job):
    scene = json.loads(read_artifact(job["job_id"], "scene.json"))
    roof, = [obj for obj in scene["objects"] if obj["name"] == "Phase 1 triangular roof"]
    points = roof["mesh"]["vertices"]
    unique = set(zip(points[0::3], points[1::3], points[2::3]))
    if len(unique) != 6 or len(roof["mesh"]["indices"]) != 24:
        raise RuntimeError("Triangular prism tessellation did not contain six vertices and eight triangles")
    return roof


def main():
    results = {"allPassed": False, "transport": "real Hyper-V socket", "startedUTC": datetime.now(timezone.utc).isoformat()}
    report = PROJECT / "runtime" / "sandbox" / (
        "phase1-smoke-" + datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S") + "-" + uuid4().hex[:8] + ".json"
    )
    report.parent.mkdir(parents=True, exist_ok=True)
    try:
        if (report.parent / "dev-ssh/network-state.json").exists():
            raise RuntimeError("Remove the developer SSH network before running the final isolation checks.")
        results["readiness"] = sandbox_status()
        if results["readiness"]["status"] != "ready":
            raise RuntimeError(results["readiness"]["detail"])
        created = verified_run(results, "createIfc", CREATE)
        source = read_artifact(created["job_id"], "candidate.ifc")
        source_hash = hashlib.sha256(source).hexdigest()
        original_shape = roof_scene(created)

        verified_run(results, "fileAndNetwork", ISOLATION, source)
        verified_run(results, "pythonError", 'raise RuntimeError("PHASE_1_SYNTHETIC_ERROR")',
                     status="failed")
        if "PHASE_1_SYNTHETIC_ERROR" not in results["pythonError"]["stderr"]:
            raise RuntimeError("Python error was missing from stderr")
        verified_run(results, "time", "import time; time.sleep(10)", status="timed_out",
                     violation="time", limits=RunLimits(seconds=2))
        verified_run(results, "memory", MEMORY, status="resource_limited",
                     violation="memory", limits=RunLimits(memory_mib=96))
        verified_run(results, "storage", STORAGE, status="resource_limited",
                     violation="storage", limits=RunLimits(work_mib=2))
        verified_run(results, "files", FILES, status="resource_limited",
                     violation="storage", limits=RunLimits(work_mib=8))
        verified_run(results, "cpu", CPU, source, limits=RunLimits(cpu_percent=25))
        verified_run(results, "invalidIfc", 'from pathlib import Path; Path("/work/candidate.ifc").write_bytes(b"not an IFC")',
                     status="failed")
        if results["invalidIfc"]["verification"]["status"] != "failed":
            raise RuntimeError("Invalid IFC did not reach the separate verifier")

        linked = verified_run(results, "linkedOutput", 'from pathlib import Path; Path("/work/candidate.ifc").symlink_to("/job/input.ifc")',
                              source, status="failed")
        if linked["artifact_available"] or linked["verification"]["status"] != "not_run":
            raise RuntimeError("Linked output reached the independent verifier or host artifact store")
        cleanup = verified_run(results, "childCleanup", CHILD_CLEANUP, source, limits=RunLimits(seconds=8))
        if "background_child_started=1" not in cleanup["stdout"] or cleanup["duration_ms"] >= 25_000:
            raise RuntimeError("The detached child was not cleaned up promptly")

        modified = verified_run(results, "modifyIfc", MODIFY, source)
        if "input_read_only=1 workspace_clean=1" not in modified["stdout"]:
            raise RuntimeError("Missing read-only or cleanup evidence")
        new_shape = roof_scene(modified)
        if new_shape["id"] != original_shape["id"] or abs(new_shape["x"] - original_shape["x"] - 2) > 1e-5:
            raise RuntimeError("IFC element identity or location did not match the requested movement")
        if hashlib.sha256(read_artifact(created["job_id"], "candidate.ifc")).hexdigest() != source_hash:
            raise RuntimeError("Original IFC artifact changed")
        results["originalIfcSHA256"] = source_hash
        results["viewerJobId"] = modified["job_id"]
        results["allPassed"] = True
    except Exception as error:
        results["failure"] = str(error)
        raise
    finally:
        with report.open("x", encoding="utf-8") as stream:
            json.dump(results, stream, ensure_ascii=False, indent=2)
        print(f"Evidence: {report}", flush=True)


if __name__ == "__main__":
    main()
