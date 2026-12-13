"""Build bounded evaluator programs. Nothing here is imported by online design.

The Windows side only copies source, validates hashes, and joins verdict rows.
Numeric code, even on old observations, executes inside the research VM.
"""
import ast
import base64
import json
import zlib
from pathlib import Path

from experiments.minimal14.transfer import once, require, run
from experiments.minimal15 import transfer as fifteen
from experiments.minimal16 import transfer as sixteen
from experiments.minimal17 import transfer as seventeen
from .purpose import historical_brief
from .protocol import HERE, ROOT, LAB, OLD, ready, digest, vm, read, write

INIT = """import base64, json, zlib, ifcopenshell
from hashlib import sha256
from pathlib import Path
from math import prod
from types import SimpleNamespace
raw = Path('/job/input.ifc').read_bytes()
"""
FINAL = """
if sha256(raw).hexdigest() != m['sha256']:
    raise ValueError('different IFC')
model = ifcopenshell.open('/job/input.ifc', readonly=True)
audit = inspect_use(model, original['roots'], selected, annotation)
print(json.dumps(dict(grade=checks,purpose=audit),allow_nan=False,separators=(',',':')))
Path('/work/candidate.ifc').write_bytes(raw)
"""


def block(module, *names):
    """Take whole, unmodified trusted definitions from the frozen sources."""
    text = (ROOT / "experiments" / module).read_text("utf8")
    by_name = {f.name: f for f in ast.parse(text).body if isinstance(f, ast.FunctionDef)}
    lines = text.splitlines(keepends=True)
    return "\n".join("".join(lines[by_name[name].lineno-1:by_name[name].end_lineno]) for name in names) + "\n"


def bindings(**values):
    # Measurements are compressed *data*, not executable Python, even for hostile IFC names.
    raw = json.dumps(values, separators=(",", ":"), allow_nan=False).encode("utf8")
    text = base64.b64encode(zlib.compress(raw)).decode("ascii")
    return "payload=json.loads(zlib.decompress(base64.b64decode(" + repr(text) + ")))\n" + \
           "\n".join(f"{k}=payload[{k!r}]" for k in values) + "\n"


def inherited(key):
    """Exact guest-side legacy decisions. Never call the methods on Windows."""
    if key in (1, 2, 3, 4, 5):
        return (ROOT / "experiments/minimal12/rubric.py").read_text("utf8") + \
            "\nchecks=measure_checks(key,original,m,selected)\n"
    require(key in seventeen.TYPE, "unknown historical case")
    common = block("minimal14/transfer.py", "require", "center", "near")
    common += bindings(**{k: getattr(seventeen, k) for k in ("TABLE", "BENCH", "PANEL", "FLOOR", "TOL")})
    common += block("minimal15/transfer.py", "displacement", "clear_gap", "graph_delta", "explain")
    if key in fifteen.KEYS:
        return common + bindings(KEYS=fifteen.KEYS) + block("minimal15/transfer.py", "score") + \
            "checks=score(key,original,m)\n"
    common += "prior=SimpleNamespace(displacement=displacement,graph_delta=graph_delta,explain=explain)\n"
    common += block("minimal16/transfer.py", "size", "clear", "axis_step", "targets")
    if key in sixteen.TYPE:
        return common + bindings(TYPE=sixteen.TYPE) + block("minimal16/transfer.py", "score") + \
            "checks=score(key,original,m)\n"
    return common + bindings(TYPE=seventeen.TYPE, MUTATIONS=seventeen.MUTATIONS, MOVE=seventeen.MOVE) + \
        "old=SimpleNamespace(size=size,clear=clear)\n" + \
        block("minimal17/transfer.py", "new_edits", "places", "score_new") + \
        "checks=score_new(key,original,m)\n"


def is_fresh(case):
    return isinstance(case, str) and case.startswith("F")


def annotation(case):
    if is_fresh(case):
        from .transfer_cases import rule
        return rule(case)
    return historical_brief(case)


def edit_mask(case):
    if is_fresh(case):
        from .transfer_cases import edits
        return edits(case)
    return seventeen.edits(case)


def evaluator_code(case, base, measured, selected):
    if is_fresh(case):
        from .transfer_cases import evaluator
        body = evaluator(case)
    else:
        body = inherited(case)
    code = INIT + bindings(original=base, m=measured, selected=selected, key=case,
                           annotation=annotation(case)) + body + "\n" + \
        (HERE / "purpose.py").read_text("utf8") + FINAL
    require(len(code.encode("utf8")) <= vm.MAX_CODE, "assessment exceeds guest code limit")
    return code


def evaluator(case, original, measured, selected, candidate, folder):
    """One unchanged IFC through independent VM post-scoring and semantic audit."""
    require(measured["sha256"] == digest(candidate), "bad candidate")
    code = evaluator_code(case, original, measured, selected)
    link = dict(program_sha256=digest(code.encode()), input_sha256=original["sha256"],
                candidate_sha256=measured["sha256"], case=case, selected_ids=list(selected))
    record = folder / "judgment.json"
    if not record.exists():
        ready()
        result, returned, _ = run(code, candidate)
        require(returned == candidate, "post-scoring modified candidate")
        output = json.loads(result["stdout"])
        require(set(output) == {"grade", "purpose"}, "unexpected evaluation output")
        write(record, dict(**link, **output, job_id=result["job_id"], duration_ms=result["duration_ms"],
                           stdout_sha256=digest(result["stdout"].encode())))
    row = read(record)
    require(all(row[k] == v for k,v in link.items()), "different source, observations or IFC")
    return row


def main_probe(roots):
    """Reconstruct experiment 12 probe without importing its command-line module."""
    p = ROOT / "experiments/minimal12/adjudicate.py"
    extra, = [ast.literal_eval(n.value) for n in ast.parse(p.read_text("utf8")).body
              if isinstance(n, ast.Assign) and n.targets[0].id == "EXTRA"]
    common = (ROOT / "backend/quality_probes/open_delta.py").read_text("utf8").split("def pose_and_vertices(",1)[0]
    body = (ROOT / "experiments/root_cause_11/geometry.vm.py").read_text("utf8")
    jobs = read(ROOT / "runtime/generalization/experiment12/inputs.json")["jobs"]
    data = dict(original=roots, id_to_compare=jobs[3]["selected_ids"][0], ref_id=jobs[1]["selected_ids"][0])
    source = common + "\n" + "\n".join(k+"="+repr(v) for k,v in data.items()) + "\n"
    return source + body.replace("summary.update(elevations=cross)", "summary.update(elevations=cross)\n"+extra)


def measure(case, raw, roots, folder):
    if type(case) is int:
        src = main_probe(roots)
    elif is_fresh(case):
        from .transfer_cases import probe
        src = probe(case, roots)
    else:
        src = fifteen.guest_source(roots, edit_mask(case))
    expected = digest(src.encode())
    record = folder / "measured.json"
    scene = folder / "scene.json"
    once(folder / "candidate.ifc", raw)
    if not record.exists():
        ready()
        job, actual, render = run(src, raw)
        require(actual == raw, "measurement modified IFC")
        m = json.loads(job["stdout"])
        require(m["sha256"] == digest(raw) and isinstance(m["roots"], dict), "unbound measurement")
        m.update(job_id=job["job_id"], duration_ms=job["duration_ms"], warnings=job["warnings"],
                 program_sha256=expected, scene_sha256=digest(render))
        once(scene, render)
        write(record, m)
    row = read(record)
    require(row["sha256"] == digest(raw) and row["program_sha256"] == expected
            and row["scene_sha256"] == digest(scene.read_bytes()), "observation binding")
    return row
