"""Bounded API evidence and static diagnostics. Neither IFC nor submissions run on the host."""
import base64
import json
from pathlib import Path
from backend import autonomous_agent as core, bim_knowledge, sandbox_runner as vm
from backend.code_agent import digest

GUEST = Path(__file__).with_name("api_guest.py").read_text(encoding="utf8")
DEFAULT = ("model.by_guid", "pose", "s.bounds", "s.world", "s.product",
           "s.box", "s.prism", "s.polygon", "s.extrude", "s.place", "s.translated",
           "s.rotated", "model.by_type", "s.feature", "s.mesh", "s.disk", "s.level",
           "s.align_min", "s.fill", "s.property", "s.set_property", "s.group")


def _probe(raw, payload):
    # Source can contain arbitrary tokens. Insert only base64-encoded JSON as a literal.
    encoded = base64.b64encode(json.dumps(payload, ensure_ascii=False).encode()).decode("ascii")
    program = bim_knowledge.LIBRARY + "\nREQUEST_B64=" + repr(encoded) + "\n" + GUEST
    if len(program.encode()) > vm.MAX_CODE:
        raise core.Stopped("budget", "Static probe exceeds the VM program limit")
    core.check_isolation()
    job = vm.run_code(program, raw)
    if job["status"] != "succeeded" or job["verification"]["status"] != "passed":
        reason = (job["stderr"] or job["error"] or job["status"])[-500:]
        raise core.Stopped("execution_blocked", f"API probe {job['job_id']}: {reason}")
    if vm.read_artifact(job["job_id"], "candidate.ifc") != raw:
        raise core.Stopped("execution_blocked", "API probe output differs from its input IFC")
    answer = json.loads(job["stdout"])
    if answer.get("input_sha256") != digest(raw):
        raise core.Stopped("unverified", "Wrong API input hash")
    return dict(answer, job_id=job["job_id"], duration_ms=job["duration_ms"],
                probe_sha256=digest(program.encode()), library_sha256=bim_knowledge.LIBRARY_HASH)


def catalog(raw: bytes) -> dict:
    """Record installed callables, real examples and local survey frames in a disposable VM."""
    return _probe(raw, {"operation": "catalog"})


def _request(symbols):
    if isinstance(symbols, str):
        symbols = [symbols]
    return [s.strip() for s in list(symbols)[:16] if isinstance(s, str) and 0 < len(s) <= 96]


def context(catalog: dict, selected, symbols=(), max_bytes=3400) -> dict:
    """Prioritize explicit symbol queries. No free-text task classification."""
    if max_bytes < 700:
        raise ValueError("Need 700 bytes of API context")
    table = catalog["symbols"]
    result = dict(
        source=catalog["input_sha256"][:12], metres_per_native_unit=catalog["unit"],
        rules=("Original IFC only. Read existing by model.by_guid(GUID). s.product CREATES. "
               "pose is global, never s.pose. Positions in metres. T=s.world(obj) maps local to world, "
               "T[:3,:3] columns local axes, T[:3,3] origin. T @ pose(...) for local offsets. "
               "World point p to local: np.linalg.inv(T) @ [*p,1]. ShapeRep goes directly to product."),
        frames={}, api={}, examples={})

    def put(field, key, value):
        if key in result[field]:
            return
        result[field][key] = value
        if len(core.compact(result).encode()) > max_bytes:
            del result[field][key]

    resolved = []
    for requested in _request(symbols):
        if requested.startswith("Scene."):
            requested = "s."+requested[6:]
        names = [requested] if requested in table else [
            symbol for symbol in table if symbol.rsplit(".", 1)[-1] == requested]
        resolved.extend(names)
        if not names:
            put("api", requested, "No verified entry. Check the exact namespace.")
    for guid in list(selected)[:4]:
        if guid in catalog["frames"]:
            put("frames", guid, catalog["frames"][guid])
    # Requested entries come first even with a small context budget. Show only ancillary
    # signatures needed to interpret explicit lookups when a symbol list is given.
    defaults = DEFAULT[:12] if resolved else DEFAULT
    for symbol in dict.fromkeys([*resolved, *defaults]):
        if symbol not in table:
            continue
        entry = table[symbol]
        put("api", symbol, entry)
        if symbol in result["api"] and symbol in catalog["examples"]:
            put("examples", symbol, catalog["examples"][symbol])
    remaining = [key for key in table if key not in result["api"]]
    if remaining:
        result["other_installed"] = remaining
        if len(core.compact(result).encode()) > max_bytes:
            del result["other_installed"]
    return result


def check(raw: bytes, source: str, candidate_ids=()) -> dict:
    """The guest parses a submission as data. No source changes or Python evaluation."""
    ids = [v for v in candidate_ids if isinstance(v, str) and len(v) <= 40][:64]
    report = _probe(raw, {"operation": "check", "source": source, "candidate_ids": ids})
    if report.get("source_sha256") != digest(source.encode()):
        raise core.Stopped("unverified", "Wrong diagnostic source hash")
    return report
