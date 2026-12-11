"""Privileged, guest-only Hyper-V worker broker. It never imports job code or IFC."""

import base64
import json
import logging
import os
import pwd
import selectors
import shutil
import socket
import stat
import struct
import subprocess
import sys
import tempfile
import time
import uuid
from pathlib import Path


INSTALL = Path("/opt/neurobuild-sandbox")
ROOT = INSTALL / "rootfs"
SPOOL = Path("/run/neurobuild-sandbox")
CANARY = Path("/var/lib/neurobuild-sandbox/isolation.canary")
PARENT_UNIT = "neurobuild-sandbox.service"
WORKER = "nb-sandbox-job"
CHECKER = "nb-sandbox-check"
PYTHON = "/usr/bin/python3.12"
PORT = 40509
MIB = 1024 * 1024
MAX_FRAME = 32 * MIB
MAX_IFC = 16 * MIB
MAX_CODE = 64 * 1024
MAX_LOG = 64 * 1024
MAX_SCENE = 8 * MIB
MAX_FILES = 256
LIMITS = {
    "seconds": (1, 120),
    "memory_mib": (64, 4096),
    "cpu_percent": (1, 400),
    "work_mib": (1, 128),
}
SYSTEM_ENV = {"PATH": "/usr/sbin:/usr/bin:/sbin:/bin", "LANG": "C", "LC_ALL": "C"}
PROBE = """
import errno
import os
import socket
import ifcopenshell
import ifcopenshell.geom
assert os.geteuid() != 0
assert os.statvfs("/job").f_flag & os.ST_RDONLY
assert os.statvfs("/work").f_flag & os.ST_RDONLY == 0
assert os.statvfs("/usr").f_flag & os.ST_RDONLY
assert not os.access("/dev/shm", os.W_OK)
assert not os.access("/run", os.W_OK)
for family in (socket.AF_INET, socket.AF_INET6, socket.AF_VSOCK, socket.AF_UNIX):
    try:
        connection = socket.socket(family)
    except OSError as error:
        assert error.errno in (errno.EAFNOSUPPORT, errno.EPERM, errno.EACCES)
    else:
        connection.close()
        raise RuntimeError("Socket creation is permitted")
try:
    pair = socket.socketpair()
except OSError as error:
    assert error.errno in (errno.EAFNOSUPPORT, errno.EPERM, errno.EACCES)
else:
    for connection in pair:
        connection.close()
    raise RuntimeError("Socket pair creation is permitted")
print("isolation-probe-ok")
"""


class RequestError(ValueError):
    """A request or candidate violated the Phase 1 contract."""


class IsolationError(RuntimeError):
    """Guest setup or cleanup needs operator attention."""


def read_n(connection, count, deadline):
    data = bytearray()
    while len(data) < count:
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            raise TimeoutError("Frame deadline expired")
        connection.settimeout(remaining)
        chunk = connection.recv(min(count - len(data), 64 * 1024))
        if not chunk:
            raise RequestError("Incomplete frame")
        data.extend(chunk)
    return data


def unique_members(pairs):
    result = {}
    for name, value in pairs:
        if name in result:
            raise RequestError("Duplicate JSON member")
        result[name] = value
    return result


def receive_request(connection):
    deadline = time.monotonic() + 10
    length = struct.unpack("!I", read_n(connection, 4, deadline))[0]
    if not 0 < length <= MAX_FRAME:
        raise RequestError("Frame size is outside the supported range")
    data = json.loads(read_n(connection, length, deadline), object_pairs_hook=unique_members)
    if not isinstance(data, dict) or type(data.get("version")) is not int or data["version"] != 1:
        raise RequestError("Expected a version 1 request")
    return data


def send_reply(connection, reply):
    data = json.dumps(reply, ensure_ascii=False, allow_nan=False, separators=(",", ":")).encode("utf-8")
    if len(data) > MAX_FRAME:
        raise IsolationError("Reply exceeds its frame limit")
    connection.settimeout(10)
    connection.sendall(struct.pack("!I", len(data)))
    connection.sendall(data)


def parse_job(request):
    if set(request) != {"version", "operation", "job_id", "code", "input_ifc", "limits"}:
        raise RequestError("Invalid run request fields")
    job_id = request["job_id"]
    try:
        if not isinstance(job_id, str) or str(uuid.UUID(job_id)) != job_id:
            raise ValueError
    except ValueError as error:
        raise RequestError("Expected a canonical job UUID") from error
    code = request["code"]
    if not isinstance(code, str) or not code or "\0" in code:
        raise RequestError("Missing Python source")
    source = code.encode("utf-8")
    if len(source) > MAX_CODE:
        raise RequestError("Python source exceeds 64 KiB")
    encoded = request["input_ifc"]
    input_ifc = None
    if encoded is not None:
        if not isinstance(encoded, str) or len(encoded) > ((MAX_IFC + 2) // 3) * 4:
            raise RequestError("Input IFC exceeds 16 MiB")
        input_ifc = base64.b64decode(encoded, validate=True)
        if not 0 < len(input_ifc) <= MAX_IFC:
            raise RequestError("Input IFC has an invalid size")
    limits = request["limits"]
    if not isinstance(limits, dict) or limits.keys() != LIMITS.keys():
        raise RequestError("Invalid resource limit fields")
    for name, (minimum, maximum) in LIMITS.items():
        if type(limits[name]) is not int or not minimum <= limits[name] <= maximum:
            raise RequestError(f"{name} is outside the permitted range {minimum}–{maximum}")
    return job_id, source, input_ifc, limits


def system_command(*args, check=True):
    return subprocess.run(args, check=check, stdin=subprocess.DEVNULL, capture_output=True,
                          timeout=10, env=SYSTEM_ENV)


def systemd_status(unit):
    result = system_command("/usr/bin/systemctl", "show", "--property=Result,ExecMainCode,ExecMainStatus",
                            "--", unit, check=False)
    return dict(line.split("=", 1) for line in result.stdout.decode("ascii", "replace").splitlines() if "=" in line)


def capture_unit(args, seconds, stdout_limit):
    output = [bytearray(), bytearray()]
    overflow = [False, False]
    limits = (stdout_limit, MAX_LOG)
    deadline = time.monotonic() + seconds + 12
    with subprocess.Popen(args, env=SYSTEM_ENV, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                          stderr=subprocess.PIPE) as process, selectors.DefaultSelector() as selector:
        selector.register(process.stdout, selectors.EVENT_READ, 0)
        selector.register(process.stderr, selectors.EVENT_READ, 1)
        try:
            while selector.get_map():
                delay = deadline - time.monotonic()
                if delay <= 0:
                    raise TimeoutError("Guest supervisor deadline expired")
                for key, _ in selector.select(delay):
                    chunk = os.read(key.fd, 16384)
                    if not chunk:
                        selector.unregister(key.fileobj)
                        continue
                    index = key.data
                    available = limits[index] - len(output[index])
                    overflow[index] |= len(chunk) > available
                    output[index].extend(chunk[:available])
            return process.wait(timeout=max(0.01, deadline - time.monotonic())), output, overflow
        except BaseException:
            process.kill()
            raise


def run_unit(account, arguments, limits, binds="", work=None, stdout_limit=MAX_LOG):
    unit = f"nb-sandbox-{uuid.uuid4().hex}.service"
    settings = {
        "User": account,
        "Group": account,
        "RootDirectory": str(ROOT),
        "WorkingDirectory": "/work" if work else "/",
        "UMask": "0077",
        "NoNewPrivileges": "yes",
        "CapabilityBoundingSet": "",
        "AmbientCapabilities": "",
        "ProtectSystem": "strict",
        "ProtectHome": "yes",
        "ProtectControlGroups": "yes",
        "ProtectKernelTunables": "yes",
        "ProtectKernelModules": "yes",
        "ProtectKernelLogs": "yes",
        "ProtectClock": "yes",
        "ProtectProc": "invisible",
        "ProcSubset": "pid",
        "PrivateDevices": "yes",
        "PrivateNetwork": "yes",
        "PrivateIPC": "yes",
        "TemporaryFileSystem": "/run:ro,nosuid,nodev,noexec,mode=0555,size=64k",
        "InaccessiblePaths": "-+/dev/shm -+/dev/mqueue",
        "RestrictNamespaces": "yes",
        "RestrictSUIDSGID": "yes",
        "RestrictRealtime": "yes",
        "LockPersonality": "yes",
        # systemd 255's transient unit API expects family names. Deny socket()
        # and socketpair() independently, including the AF_UNIX case.
        "RestrictAddressFamilies": "AF_UNIX",
        "SystemCallArchitectures": "native",
        "SystemCallFilter": ("~@mount @privileged @obsolete io_uring_setup io_uring_enter io_uring_register "
                             "socket:EPERM socketpair:EPERM"),
        "RuntimeMaxSec": str(limits["seconds"]),
        "TimeoutStopSec": "2",
        "KillMode": "control-group",
        "Slice": "system.slice",
        "OOMPolicy": "kill",
        "MemoryAccounting": "yes",
        "MemoryMax": f"{limits['memory_mib']}M",
        "MemorySwapMax": "0",
        "CPUAccounting": "yes",
        "CPUQuota": f"{limits['cpu_percent']}%",
        "TasksMax": "32",
        "LimitFSIZE": str(min(limits["work_mib"] * MIB, MAX_IFC)),
        "LimitCORE": "0",
        "BindsTo": PARENT_UNIT,
        "After": PARENT_UNIT,
    }
    if work:
        settings["BindPaths"] = f"{work}:/work"
        settings["ReadWritePaths"] = "+/work"
    if binds:
        settings["BindReadOnlyPaths"] = binds
    args = ["/usr/bin/systemd-run", "--quiet", "--wait", "--pipe", "--service-type=exec",
            "--expand-environment=no", f"--unit={unit}", "--setenv=HOME=/nonexistent",
            "--setenv=PYTHONPATH=/opt/packages", "--setenv=PYTHONUTF8=1", "--setenv=OPENBLAS_NUM_THREADS=1",
            "--setenv=OMP_NUM_THREADS=1", "--setenv=MKL_NUM_THREADS=1"]
    if work:
        args.extend(["--setenv=TMPDIR=/work", "--setenv=XDG_CACHE_HOME=/work"])
    args.extend(f"--property={name}={value}" for name, value in settings.items())
    args.extend([PYTHON, "-P", "-B", "-s", "-u", *arguments])
    try:
        exit_code, streams, truncated = capture_unit(args, limits["seconds"], stdout_limit)
        status = systemd_status(unit) if exit_code else {}
        return exit_code, streams, truncated, status
    finally:
        # Wait for all service processes before the broker reads any file in /work.
        system_command("/usr/bin/systemctl", "stop", "--", unit, check=False)
        state = system_command("/usr/bin/systemctl", "show", "--property=ActiveState", "--value",
                               "--", unit, check=False)
        if state.stdout.strip() not in (b"inactive", b"failed") and state.returncode == 0:
            raise IsolationError("Transient unit did not stop")
        group_events = Path("/sys/fs/cgroup/system.slice") / unit / "cgroup.events"
        try:
            if "populated 0" not in group_events.read_text().splitlines():
                raise IsolationError("Transient cgroup still contains processes")
        except FileNotFoundError:
            pass
        system_command("/usr/bin/systemctl", "reset-failed", "--", unit, check=False)


def mount_work(work, limits):
    account = pwd.getpwnam(WORKER)
    options = (
        f"size={limits['work_mib']}m,nr_inodes={MAX_FILES},uid={account.pw_uid},gid={account.pw_gid},"
        "mode=0700,nosuid,nodev,noexec"
    )
    system_command("/usr/bin/mount", "-t", "tmpfs", "-o", options, "tmpfs", str(work))


def unmount_work(work):
    try:
        system_command("/usr/bin/umount", "--", str(work))
    except (subprocess.SubprocessError, OSError) as error:
        raise IsolationError("Temporary workspace could not be unmounted") from error


def read_candidate(path):
    try:
        descriptor = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    except OSError as error:
        raise RequestError("Job did not produce a regular /work/candidate.ifc") from error
    with os.fdopen(descriptor, "rb") as source:
        metadata = os.fstat(source.fileno())
        if not stat.S_ISREG(metadata.st_mode) or metadata.st_nlink != 1:
            raise RequestError("Candidate must be a regular file with no other links")
        if not 0 < metadata.st_size <= MAX_IFC:
            raise RequestError("Candidate size is outside the IFC limit")
        data = source.read(MAX_IFC + 1)
        if len(data) != metadata.st_size:
            raise RequestError("Candidate changed during recovery")
        return data


def log_text(data, truncated=False):
    prefix = data.decode("utf-8", "replace").encode("utf-8")
    if len(prefix) > MAX_LOG or truncated:
        suffix = b"\n[log truncated]"
        return prefix[:MAX_LOG - len(suffix)].decode("utf-8", "ignore") + suffix.decode()
    return prefix.decode()


def classify(exit_code, state, work):
    if state.get("Result") == "timeout":
        return "timed_out", "time", "Execution time limit reached"
    if state.get("Result") == "oom-kill":
        return "resource_limited", "memory", "Guest cgroup memory limit reached"
    usage = os.statvfs(work)
    if (state.get("ExecMainCode") in {"2", "3"} and state.get("ExecMainStatus") == "25") or (
        usage.f_bavail == 0 or usage.f_favail == 0
    ):
        return "resource_limited", "storage", "Job file size, space or file count limit reached"
    if exit_code:
        return "failed", None, f"Sandbox program exited with status {exit_code}"
    return "succeeded", None, None


def run_job(job_id, source, input_ifc, limits):
    start = time.monotonic()
    reply = {
        "version": 1,
        "job_id": job_id,
        "status": "failed",
        "duration_ms": 0,
        "stdout": "",
        "stderr": "",
        "error": None,
        "resource_violation": None,
        "verification": {"status": "not_run", "detail": ""},
        "ifc_base64": None,
        "objects": [],
        "warnings": [],
    }
    workdir = Path(tempfile.mkdtemp(dir=SPOOL, prefix="job-"))
    work = workdir / "work"
    inputs = workdir / "inputs"
    work.mkdir()
    inputs.mkdir()
    inputs.chmod(0o755)
    mounted = False
    try:
        task = inputs / "task.py"
        task.write_bytes(source)
        task.chmod(0o444)
        if input_ifc is not None:
            source_ifc = inputs / "input.ifc"
            source_ifc.write_bytes(input_ifc)
            source_ifc.chmod(0o444)
        mount_work(work, limits)
        mounted = True
        exit_code, (stdout, stderr), truncated, state = run_unit(
            WORKER, ["/job/task.py"], limits, f"{inputs}:/job", work
        )
        reply["stdout"] = log_text(stdout, truncated[0])
        reply["stderr"] = log_text(stderr, truncated[1])
        reply["status"], reply["resource_violation"], reply["error"] = classify(exit_code, state, work)
        if reply["status"] == "succeeded":
            artifact = read_candidate(work / "candidate.ifc")
            inspection = workdir / "inspection"
            inspection.mkdir()
            inspection.chmod(0o755)
            candidate = inspection / "candidate.ifc"
            candidate.write_bytes(artifact)
            candidate.chmod(0o444)
            verification_limits = {"seconds": 25, "memory_mib": 1024, "cpu_percent": 100, "work_mib": 16}
            exit_code, (scene, details), truncated, _ = run_unit(
                CHECKER, ["/opt/verify_ifc.py", "/job/candidate.ifc"], verification_limits,
                f"{inspection}:/job", stdout_limit=MAX_SCENE,
            )
            if exit_code or truncated[0]:
                detail = log_text(details, truncated[1])[:1000] or "Candidate verification did not finish"
                reply["verification"] = {"status": "failed", "detail": detail}
                raise RequestError("Independent IFC verification failed")
            result = json.loads(scene)
            reply["verification"] = {"status": "passed", "detail": "IFC reopened, validated and tessellated"}
            reply["objects"] = result["objects"]
            reply["warnings"] = result["warnings"]
            reply["ifc_base64"] = base64.b64encode(artifact).decode("ascii")
    except RequestError as error:
        reply["status"], reply["error"] = "failed", str(error)
    except (TimeoutError, subprocess.TimeoutExpired):
        reply["status"], reply["error"] = "failed", "Guest supervisor did not finish in time"
    except (OSError, subprocess.SubprocessError, UnicodeError, ValueError, KeyError):
        logging.exception("Guest job failed")
        reply["status"], reply["error"] = "failed", "Guest execution service failed"
    finally:
        if mounted:
            unmount_work(work)
        shutil.rmtree(workdir)
        reply["duration_ms"] = round((time.monotonic() - start) * 1000)
    return reply


def check_environment():
    if os.geteuid() != 0 or os.uname().machine != "x86_64" or not os.path.samefile(
        "/proc/1/exe", "/usr/lib/systemd/systemd"
    ):
        raise IsolationError("Expected the system service manager on the x86-64 Linux guest")
    if set(os.listdir("/sys/class/net")) != {"lo"}:
        raise IsolationError("The guest must have no network adapters")
    controllers = set(Path("/sys/fs/cgroup/cgroup.controllers").read_text().split())
    if not {"cpu", "memory", "pids"}.issubset(controllers):
        raise IsolationError("CPU, memory and process cgroup v2 controllers are required")
    for name in (WORKER, CHECKER):
        account = pwd.getpwnam(name)
        if not account.pw_uid or not account.pw_gid or account.pw_shell != "/usr/sbin/nologin":
            raise IsolationError("A non-root sandbox account is misconfigured")
    if pwd.getpwnam(WORKER).pw_uid == pwd.getpwnam(CHECKER).pw_uid:
        raise IsolationError("Worker and IFC verifier accounts must differ")
    for path in (INSTALL, ROOT, ROOT / "usr/bin/python3.12", ROOT / "opt/verify_ifc.py", SPOOL):
        data = path.lstat()
        if stat.S_ISLNK(data.st_mode) or data.st_uid != 0 or data.st_mode & 0o022:
            raise IsolationError("Guest runtime file or directory is not root-controlled")
    canary = CANARY.lstat()
    if not stat.S_ISREG(canary.st_mode) or canary.st_uid != 0 or canary.st_mode & 0o077:
        raise IsolationError("The synthetic guest isolation canary is missing or unsafe")


def readiness_probe():
    check_environment()
    directory = Path(tempfile.mkdtemp(dir=SPOOL, prefix="probe-"))
    work = directory / "work"
    inputs = directory / "inputs"
    work.mkdir()
    inputs.mkdir()
    inputs.chmod(0o755)
    mounted = False
    limits = {"seconds": 10, "memory_mib": 256, "cpu_percent": 100, "work_mib": 1}
    try:
        mount_work(work, limits)
        mounted = True
        code, (out, err), _, state = run_unit(WORKER, ["-c", PROBE], limits, f"{inputs}:/job", work)
        if code or out.strip() != b"isolation-probe-ok":
            # Only the built-in readiness probe's output is reported here.
            detail = bytes(err[-800:]).decode("utf-8", "replace").strip()
            raise IsolationError(f"Worker isolation probe failed (exit {code}, "
                                 f"Result={state.get('Result', 'unknown')}): {detail or 'no stderr'}")
    except subprocess.CalledProcessError as error:
        detail = (error.stderr or b"")[-800:].decode("utf-8", "replace").strip()
        raise IsolationError(f"Probe setup failed in {Path(error.cmd[0]).name}: {detail or error.returncode}") from error
    except (OSError, subprocess.TimeoutExpired) as error:
        raise IsolationError(f"Unable to run readiness probe: {error}") from error
    finally:
        if mounted:
            unmount_work(work)
        shutil.rmtree(directory)


def serve():
    ready_until = 0
    logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(message)s")
    check_environment()
    with socket.socket(socket.AF_VSOCK, socket.SOCK_STREAM) as listener:
        listener.bind((socket.VMADDR_CID_ANY, PORT))
        listener.listen(2)
        logging.info("Guest broker listening for Hyper-V host on port %s", PORT)
        while True:
            connection, peer = listener.accept()
            with connection:
                if peer[0] != getattr(socket, "VMADDR_CID_HOST", 2):
                    continue
                try:
                    request = receive_request(connection)
                    operation = request.get("operation")
                    if operation == "status" and set(request) == {"version", "operation"}:
                        check_environment()
                        if time.monotonic() >= ready_until:
                            readiness_probe()
                            ready_until = time.monotonic() + 20
                        reply = {"version": 1, "status": "ready"}
                    elif operation == "run":
                        job = parse_job(request)
                        readiness_probe()
                        reply = run_job(*job)
                    else:
                        raise RequestError("Unknown operation")
                    send_reply(connection, reply)
                except (RequestError, UnicodeError, ValueError, RecursionError):
                    continue
                except (OSError, TimeoutError):
                    continue
                except IsolationError as error:
                    try:
                        send_reply(connection, {"version": 1, "status": "unavailable", "detail": str(error)[:900]})
                    except OSError:
                        pass
                    raise


if __name__ == "__main__":
    try:
        serve()
    except IsolationError:
        logging.exception("Sandbox isolation failed; inspect the service before restarting")
        sys.exit(os.EX_CONFIG)
