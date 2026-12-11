"""Host-only client for the Phase 1 Linux BIM sandbox."""

from __future__ import annotations

import base64
import ctypes
import hashlib
import json
import math
import os
import re
import select
import socket
import stat
import struct
import tempfile
import time
from dataclasses import asdict, dataclass
from pathlib import Path
from uuid import UUID, uuid4


SANDBOX_ROOT = Path(__file__).resolve().parent.parent / "runtime" / "sandbox"
VM_ID_VARIABLE = "NEUROBUILD_SANDBOX_VM_ID"
SERVICE_GUID = UUID("00009e3d-facb-11e6-bd58-64006a7986d3")
AF_HYPERV = 34
HV_PROTOCOL_RAW = 1
WSA_CONNECT_PENDING = {10035, 10036, 10037}
VM_ID_WILDCARDS = frozenset(map(UUID, (
    "00000000-0000-0000-0000-000000000000",
    "ffffffff-ffff-ffff-ffff-ffffffffffff",
    "90db8b89-0d35-4f79-8ce9-49ea0ac8b7cd",
    "e0e16197-dd56-4a10-9195-5ee7a155a838",
    "a42e7cda-d03f-480c-9cc2-a4de20abb878",
)))

VERSION = 1
MAX_FRAME = 32 * 1024 * 1024
MAX_IFC = 16 * 1024 * 1024
MAX_CODE = 64 * 1024
MAX_LOG = 64 * 1024
MAX_DETAIL = 4 * 1024
MAX_JOB_METADATA = 2 * 1024 * 1024
MAX_OBJECTS = 300
MAX_COORDINATES = 450_000
MAX_INDICES = 300_000
MAX_WARNINGS = 100
STATUS_TIMEOUT = 25.0
ARTIFACT_LIMITS = {"candidate.ifc": MAX_IFC, "scene.json": MAX_FRAME}
RESULT_STATUSES = {"succeeded", "failed", "timed_out", "resource_limited"}
LIMIT_RANGES = {
    "seconds": (1, 120), "memory_mib": (64, 4096),
    "cpu_percent": (1, 400), "work_mib": (1, 128),
}
HEX_COLOR = re.compile(r"#[0-9a-fA-F]{6}\Z")


class SandboxError(RuntimeError):
    """The configured sandbox could not be reached or did not honor its contract."""


@dataclass(frozen=True)
class RunLimits:
    seconds: int = 30
    memory_mib: int = 1024
    cpu_percent: int = 100
    work_mib: int = 64

    def request(self) -> dict:
        limits = asdict(self)
        for name, value in limits.items():
            low, high = LIMIT_RANGES[name]
            if type(value) is not int or not low <= value <= high:
                raise ValueError(f"{name} must be an integer from {low} to {high}.")
        return limits


def _safe_entry(path: Path):
    info = path.lstat()
    if stat.S_ISLNK(info.st_mode) or getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT:
        raise SandboxError("Sandbox storage cannot use symlinks or reparse points.")
    return info


def _directory(path: Path) -> None:
    if not stat.S_ISDIR(_safe_entry(path).st_mode):
        raise SandboxError("Expected a regular sandbox directory.")


def _regular_file(path: Path, maximum: int) -> None:
    info = _safe_entry(path)
    if not stat.S_ISREG(info.st_mode) or info.st_size > maximum:
        raise SandboxError("Sandbox file is not regular or exceeds its size limit.")


def _bounded_file(path: Path, maximum: int) -> bytes:
    _regular_file(path, maximum)
    with path.open("rb") as handle:
        content = handle.read(maximum + 1)
    if len(content) > maximum:
        raise SandboxError("Sandbox file exceeds its size limit.")
    return content


def _sandbox_directory(*, create: bool = False) -> Path:
    _directory(SANDBOX_ROOT.parent.parent)
    if create:
        SANDBOX_ROOT.parent.mkdir(exist_ok=True)
    _directory(SANDBOX_ROOT.parent)
    if create:
        SANDBOX_ROOT.mkdir(exist_ok=True)
    _directory(SANDBOX_ROOT)
    return SANDBOX_ROOT


def _uuid_text(value: str) -> str:
    try:
        normalized = str(UUID(value))
    except (ValueError, TypeError, AttributeError) as exc:
        raise ValueError("Expected a valid job ID.") from exc
    if value != normalized:
        raise ValueError("Expected a canonical job ID.")
    return normalized


def _vm_id() -> UUID | None:
    value = os.environ.get(VM_ID_VARIABLE, "").strip()
    if not value:
        try:
            root = _sandbox_directory()
            value = _bounded_file(root / "vm-id.txt", 128).decode("utf-8-sig").strip()
        except FileNotFoundError:
            return None
        except UnicodeError as exc:
            raise SandboxError("The configured Hyper-V VM ID is not valid text.") from exc
    if not value:
        return None
    try:
        vm_id = UUID(value)
    except ValueError as exc:
        raise SandboxError("The configured Hyper-V VM ID is not a UUID.") from exc
    if vm_id in VM_ID_WILDCARDS:
        raise SandboxError("The sandbox requires one specific Hyper-V VM ID.")
    return vm_id


def _connect(vm_id: UUID, timeout: float) -> socket.socket:
    if os.name != "nt":
        raise SandboxError("The Hyper-V host transport requires Windows.")
    address = struct.pack("<HH16s16s", AF_HYPERV, 0, vm_id.bytes_le, SERVICE_GUID.bytes_le)

    # Python 3.11 can create the Winsock socket, but has no sockaddr_hv conversion.
    winsock = ctypes.WinDLL("ws2_32.dll", winmode=0x00000800)
    connect = winsock.connect
    connect.argtypes = (ctypes.c_size_t, ctypes.c_char_p, ctypes.c_int)
    connect.restype = ctypes.c_int
    winsock.WSAGetLastError.restype = ctypes.c_int

    connection = socket.socket(AF_HYPERV, socket.SOCK_STREAM, HV_PROTOCOL_RAW)
    try:
        connection.setblocking(False)
        if connect(connection.fileno(), address, len(address)) != 0:
            error = winsock.WSAGetLastError()
            if error not in WSA_CONNECT_PENDING:
                raise ctypes.WinError(error)
            _, ready, exceptional = select.select([], [connection], [connection], timeout)
            if not ready and not exceptional:
                raise TimeoutError("Hyper-V guest connection timed out.")
            error = connection.getsockopt(socket.SOL_SOCKET, socket.SO_ERROR)
            if error:
                raise ctypes.WinError(error)
            if exceptional:
                raise SandboxError("Hyper-V rejected the guest connection.")
        return connection
    except BaseException:
        connection.close()
        raise


def _remaining(deadline: float) -> float:
    remaining = deadline - time.monotonic()
    if remaining <= 0:
        raise TimeoutError("Hyper-V sandbox response timed out.")
    return remaining


def _read_exact(connection: socket.socket, length: int, deadline: float) -> bytes:
    parts = bytearray()
    while len(parts) < length:
        connection.settimeout(_remaining(deadline))
        chunk = connection.recv(min(length - len(parts), 128 * 1024))
        if not chunk:
            raise SandboxError("Hyper-V sandbox closed an incomplete response.")
        parts.extend(chunk)
    return bytes(parts)


def _reject_json_constant(value: str):
    raise ValueError(f"Invalid JSON constant: {value}")


def _decode_json(content: bytes) -> dict:
    try:
        result = json.loads(content, parse_constant=_reject_json_constant)
    except (ValueError, RecursionError) as exc:
        raise SandboxError("Invalid sandbox JSON.") from exc
    if not isinstance(result, dict):
        raise SandboxError("Expected a sandbox JSON object.")
    return result


def _json_bytes(value: dict) -> bytes:
    return json.dumps(value, ensure_ascii=False, allow_nan=False, separators=(",", ":")).encode("utf-8")


def _exchange(vm_id: UUID, request: dict, timeout: float) -> dict:
    content = _json_bytes(request)
    if not 0 < len(content) <= MAX_FRAME:
        raise ValueError("Sandbox request exceeds its size limit.")
    deadline = time.monotonic() + timeout
    with _connect(vm_id, min(3.0, _remaining(deadline))) as connection:
        connection.settimeout(_remaining(deadline))
        connection.sendall(struct.pack("!I", len(content)))
        connection.settimeout(_remaining(deadline))
        connection.sendall(content)
        header = _read_exact(connection, 4, deadline)
        length = struct.unpack("!I", header)[0]
        if not 0 < length <= MAX_FRAME:
            raise SandboxError("Sandbox response exceeds its size limit.")
        result = _decode_json(_read_exact(connection, length, deadline))
    if type(result.get("version")) is not int or result["version"] != VERSION:
        raise SandboxError("The sandbox protocol version did not match.")
    return result


def _text(value, maximum: int, *, optional: bool = False):
    if optional and value is None:
        return None
    try:
        if isinstance(value, str) and len(value.encode("utf-8")) <= maximum:
            return value
    except UnicodeError:
        pass
    raise SandboxError("Invalid or oversized sandbox text.")


def _number(value, *, dimension: bool = False):
    lower = 0 if dimension else -1_000_000_000
    if type(value) not in (int, float) or not lower <= value <= 1_000_000_000 or not math.isfinite(value):
        raise SandboxError("Invalid sandbox scene coordinate.")
    return value


def _warnings(value) -> list[str]:
    if not isinstance(value, list) or len(value) > MAX_WARNINGS:
        raise SandboxError("Invalid sandbox warning list.")
    return [_text(warning, MAX_DETAIL) for warning in value]


def _scene(objects, warnings) -> dict:
    if not isinstance(objects, list) or len(objects) > MAX_OBJECTS:
        raise SandboxError("Invalid number of sandbox scene objects.")
    ids = set()
    total_coordinates = total_indices = 0
    safe = []
    for element in objects:
        if not isinstance(element, dict):
            raise SandboxError("Invalid sandbox scene object.")
        object_id = _text(element.get("id"), 128)
        if not object_id or object_id in ids:
            raise SandboxError("Missing or duplicate sandbox scene object ID.")
        ids.add(object_id)
        name = _text(element.get("name"), 1024)
        kind = _text(element.get("kind"), 64)
        color = _text(element.get("color"), 7)
        if not kind or not HEX_COLOR.fullmatch(color):
            raise SandboxError("Invalid sandbox scene style.")
        mesh = element.get("mesh")
        if not isinstance(mesh, dict):
            raise SandboxError("Sandbox scene objects require a verified triangle mesh.")
        vertices = mesh.get("vertices")
        indices = mesh.get("indices")
        if not isinstance(vertices, list) or not isinstance(indices, list):
            raise SandboxError("Invalid sandbox scene mesh.")
        total_coordinates += len(vertices)
        total_indices += len(indices)
        if total_coordinates > MAX_COORDINATES or total_indices > MAX_INDICES:
            raise SandboxError("Sandbox scene exceeds the mesh limits.")
        if len(vertices) < 9 or len(indices) < 3 or len(vertices) % 3 or len(indices) % 3:
            raise SandboxError("Invalid sandbox scene triangulation.")
        vertex_count = len(vertices) // 3
        if any(type(index) is not int or not 0 <= index < vertex_count for index in indices):
            raise SandboxError("Sandbox scene index is outside its mesh.")
        safe.append({
            "id": object_id, "name": name, "kind": kind, "color": color, "movable": False,
            **{field: _number(element.get(field)) for field in ("x", "y", "z")},
            **{field: _number(element.get(field), dimension=True) for field in ("width", "depth", "height")},
            "rotation": _number(element.get("rotation", 0)),
            "mesh": {"vertices": [_number(value) for value in vertices], "indices": indices},
        })
    return {"objects": safe, "warnings": _warnings(warnings)}


def _empty_job(job_id: str) -> dict:
    return {
        "job_id": job_id, "status": "running", "duration_ms": None,
        "stdout": "", "stderr": "", "error": None, "resource_violation": None,
        "verification": {"status": "not_run", "detail": ""},
        "artifact_available": False, "warnings": [], "file_hashes": {},
    }


def _result(data: dict, job_id: str) -> tuple[dict, bytes | None, dict | None]:
    status = data.get("status")
    if not isinstance(status, str) or status not in RESULT_STATUSES or data.get("job_id") != job_id:
        raise SandboxError("The sandbox returned an invalid job identity or status.")
    duration = data.get("duration_ms")
    if type(duration) is not int or not 0 <= duration <= 600_000:
        raise SandboxError("The sandbox returned an invalid runtime.")

    verification = data.get("verification")
    if not isinstance(verification, dict):
        raise SandboxError("The sandbox returned an invalid verification result.")
    verified = verification.get("status")
    if not isinstance(verified, str) or verified not in ("passed", "failed", "not_run"):
        raise SandboxError("The sandbox returned an invalid verification status.")
    if (status == "succeeded") != (verified == "passed"):
        raise SandboxError("The sandbox execution and verification statuses disagree.")

    output = data.get("ifc_base64")
    objects = data.get("objects")
    warnings = _warnings(data.get("warnings"))
    metadata = _empty_job(job_id)
    metadata.update({
        "status": status, "duration_ms": duration,
        "stdout": _text(data.get("stdout"), MAX_LOG),
        "stderr": _text(data.get("stderr"), MAX_LOG),
        "error": _text(data.get("error"), MAX_DETAIL, optional=True),
        "resource_violation": _text(data.get("resource_violation"), MAX_DETAIL, optional=True),
        "verification": {"status": verified, "detail": _text(verification.get("detail"), MAX_DETAIL)},
        "warnings": warnings,
    })
    if status != "succeeded":
        if output is not None or objects != []:
            raise SandboxError("The sandbox returned an artifact for an unverified job.")
        return metadata, None, None
    if metadata["error"] or metadata["resource_violation"]:
        raise SandboxError("The sandbox reported an error for a successful job.")

    if not isinstance(output, str) or len(output) > ((MAX_IFC + 2) // 3) * 4:
        raise SandboxError("The sandbox IFC exceeds its size limit.")
    try:
        content = base64.b64decode(output, validate=True)
    except ValueError as exc:
        raise SandboxError("Invalid sandbox IFC encoding.") from exc
    if not 0 < len(content) <= MAX_IFC or not content.removeprefix(b"\xef\xbb\xbf").lstrip().startswith(
        b"ISO-10303-21;"
    ):
        raise SandboxError("The sandbox IFC has an invalid header or size.")
    return metadata, content, _scene(objects, warnings)


def _atomic_write(path: Path, content: bytes) -> None:
    with tempfile.NamedTemporaryFile(dir=path.parent, prefix=".pending-", delete=False) as pending:
        temporary = Path(pending.name)
        try:
            pending.write(content)
        except BaseException:
            pending.close()
            temporary.unlink(missing_ok=True)
            raise
    try:
        for attempt in range(4):
            try:
                temporary.replace(path)
                break
            except PermissionError:
                if os.name != "nt" or attempt == 3:
                    raise
                time.sleep(0.02 * (attempt + 1))
    finally:
        temporary.unlink(missing_ok=True)


def _public(metadata: dict) -> dict:
    return {key: value for key, value in metadata.items() if key != "file_hashes"}


def _job_dir(root: Path, job_id: str) -> Path:
    _directory(root / "runs")
    folder = root / "runs" / _uuid_text(job_id)
    _directory(folder)
    return folder


def _read_metadata(folder: Path, job_id: str) -> dict:
    result = _decode_json(_bounded_file(folder / "result.json", MAX_JOB_METADATA))
    if result.get("job_id") != job_id:
        raise SandboxError("Sandbox job metadata does not match its directory.")
    return result


def get_job(job_id: str) -> dict:
    root = _sandbox_directory()
    return _public(_read_metadata(_job_dir(root, job_id), job_id))


def read_artifact(job_id: str, name: str) -> bytes:
    """Read a verified, bounded artifact without parsing IFC on the host."""
    if name not in ARTIFACT_LIMITS:
        raise FileNotFoundError("Unknown sandbox artifact.")
    root = _sandbox_directory()
    folder = _job_dir(root, job_id)
    metadata = _read_metadata(folder, job_id)
    verification = metadata.get("verification")
    if (metadata.get("status") != "succeeded" or metadata.get("artifact_available") is not True
            or not isinstance(verification, dict) or verification.get("status") != "passed"):
        raise FileNotFoundError("No verified artifact was published for this sandbox job.")
    content = _bounded_file(folder / name, ARTIFACT_LIMITS[name])
    hashes = metadata.get("file_hashes")
    if not isinstance(hashes, dict) or hashlib.sha256(content).hexdigest() != hashes.get(name):
        raise FileNotFoundError("The sandbox artifact no longer matches its verification entry.")
    return content


def _latest() -> dict | None:
    try:
        current = _decode_json(_bounded_file(_sandbox_directory() / "latest.json", 128))
        return get_job(current.get("job_id"))
    except (FileNotFoundError, SandboxError, ValueError, OSError):
        return None


def sandbox_status() -> dict:
    """Probe the trusted guest broker and report the most recent local job separately."""
    latest = _latest()
    try:
        vm_id = _vm_id()
        if vm_id is None:
            return {"status": "unconfigured", "detail": "Hyper-V VM ID is not configured.", "latest": latest}
        reply = _exchange(vm_id, {"version": VERSION, "operation": "status"}, STATUS_TIMEOUT)
        if reply.get("status") == "ready":
            return {"status": "ready", "detail": "The Hyper-V guest broker responded.", "latest": latest}
        if reply.get("status") != "unavailable":
            raise SandboxError("The guest returned an invalid readiness status.")
        reason = _text(reply.get("detail"), MAX_DETAIL, optional=True)
    except (SandboxError, OSError) as exc:
        reason = str(exc)
    return {"status": "unavailable", "detail": reason or "The guest broker is not ready.", "latest": latest}


def run_code(code: str, input_ifc: bytes | None = None, *, limits: RunLimits | None = None) -> dict:
    """Send one reviewed Python program to the configured VM and publish its verified output."""
    if not isinstance(code, str) or not code.strip() or "\0" in code:
        raise ValueError("Reviewed Python source is required.")
    if len(code.encode("utf-8")) > MAX_CODE:
        raise ValueError("Python source exceeds its size limit.")
    if input_ifc is not None and (type(input_ifc) is not bytes or not 0 < len(input_ifc) <= MAX_IFC):
        raise ValueError("Input IFC must contain at most 16 MiB of bytes.")
    request_limits = (limits if limits is not None else RunLimits()).request()
    vm_id = _vm_id()
    if vm_id is None:
        raise SandboxError("Hyper-V VM ID is not configured.")

    root = _sandbox_directory(create=True)
    jobs = root / "runs"
    jobs.mkdir(exist_ok=True)
    _directory(jobs)
    job_id = str(uuid4())
    folder = jobs / job_id
    folder.mkdir()
    metadata = _empty_job(job_id)
    _atomic_write(folder / "result.json", _json_bytes(metadata))
    _atomic_write(root / "latest.json", _json_bytes({"job_id": job_id}))
    started = time.monotonic()
    try:
        result = _exchange(vm_id, {
            "version": VERSION, "operation": "run", "job_id": job_id, "code": code,
            "input_ifc": base64.b64encode(input_ifc).decode("ascii") if input_ifc is not None else None,
            "limits": request_limits,
        }, request_limits["seconds"] + 90.0)
        metadata, ifc, scene = _result(result, job_id)
        if ifc is not None:
            artifacts = {"candidate.ifc": ifc, "scene.json": _json_bytes(scene)}
            for name, content in artifacts.items():
                _atomic_write(folder / name, content)
            metadata["file_hashes"] = {name: hashlib.sha256(content).hexdigest() for name, content in artifacts.items()}
            metadata["artifact_available"] = True
    except (SandboxError, OSError) as exc:
        metadata = _empty_job(job_id)
        metadata.update({
            "status": "failed", "duration_ms": round((time.monotonic() - started) * 1000),
            "error": str(exc),
        })
    _atomic_write(folder / "result.json", _json_bytes(metadata))
    return _public(metadata)

