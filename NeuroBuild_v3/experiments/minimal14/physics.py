"""Paired world-SI measurements, with no access to labels or original model code."""
from hashlib import sha256
import json
from pathlib import Path
from backend import autonomous_agent as core, sandbox_runner as vm
from experiments.minimal12 import physics as base

HERE = Path(__file__).resolve().parent
QUERY_HELP = base.QUERY_HELP


def _program(options):
    """Compose only trusted project sources and one strictly encoded data literal."""
    prior = base._HERE
    prefix = (HERE.parents[1]/"backend/quality_probes/open_delta.py").read_text("utf8")
    definitions, marker, invocation = (prior/"physics_guest.py").read_text("utf8").partition('raw=Path("/job/input.ifc")')
    pre, post, footer = invocation.partition('print(json.dumps(output,')
    if not marker or not post or "def pose_and_vertices(" not in prefix:
        raise RuntimeError("unsupported probe source")
    payload = repr(json.dumps(options,ensure_ascii=True,allow_nan=False,separators=(",",":")))
    return (prefix.split("def pose_and_vertices(",1)[0]+"\noptions=json.loads("+payload+")\n"
            +definitions+"\n"+(HERE/"physics_guest.py").read_text("utf8")+"\n"
            +marker+pre+"output['supplement']=augment()\n"+post+footer)


def _probe(raw,options,callback):
    code=_program(options)
    if callback:
        callback()
    core.check_isolation()
    job=vm.run_code(code,raw)
    uid=job["job_id"]
    if (job["status"]!="succeeded" or job["verification"]["status"]!="passed" or
            job["resource_violation"] or vm.read_artifact(uid,"candidate.ifc")!=raw):
        raise RuntimeError("No trusted measurement "+uid+" "+str(job.get("stderr") or
                           job.get("error") or job["verification"]["detail"])[-500:])
    try:
        row=json.loads(job["stdout"])
        json.dumps(row,allow_nan=False)
    except (ValueError,RecursionError) as e:
        raise RuntimeError("Measurement incomplete "+uid) from e
    if (not isinstance(row,dict) or row.get("sha256")!=sha256(raw).hexdigest()
        or not isinstance(row.get("roots"),dict) or not all(base._ID.fullmatch(k) for k in row["roots"])
        or not isinstance(row.get("supplement"),dict)):
        raise RuntimeError("Measurement identity mismatch "+uid)
    row.update(job_id=uid,duration_ms=job["duration_ms"],program_sha256=sha256(code.encode()).hexdigest(),
               warnings=job["warnings"])
    return row


def _compare(old,new,issues):
    # Do not feed invalid questions into the legacy proposal test. Keep all observations on disk.
    valid=[]
    for row in new["queries"]:
        q=row["query"]
        if q["op"]=="path" and "result" in row and row["result"]["connected"] is None:
            issues.append("Path "+row["result"]["limitation"]+"; global access unknown")
        else:
            valid.append(row)
    return base._compare(old,dict(new,queries=valid),issues)


def measure(raw:bytes,candidate:bytes,selected:list[str],queries:list[dict],*,before_probe=None):
    if (type(selected) is not list or len(selected)>32 or
            not all(type(k) is str and base._ID.fullmatch(k) for k in selected)):
        raise ValueError("invalid selection")
    issues=[]
    valid=[]
    if type(queries) is not list:
        issues.append("Expected a query list")
    else:
        if len(queries)>4:
            issues.append("Only four queries measured")
        for n,q in enumerate(queries[:4]):
            if base._query(q):
                valid.append(q)
            else:
                issues.append("Invalid measurement query "+str(n+1))
    old=_probe(raw,dict(roots=None,selected=selected,queries=[]),before_probe)
    if not set(selected)<=set(old["items"]):
        raise RuntimeError("Selection absent from baseline")
    mesh={k:v["mesh"] for k,v in old["items"].items() if "mesh" in v}
    options=dict(roots=sorted(old["roots"]),old_mesh=mesh,selected=selected,queries=valid,
                 prior=old["supplement"]["prior"])
    new=_probe(candidate,options,before_probe)
    delta=_compare(old,new,issues)
    extra=base._round(new["supplement"])
    extra["scoped_graph_unchanged"]=extra.pop("scope")==old["supplement"]["scope"]
    extra["units"]="World XYZ m, m2, m3. XY projections are not travel claims."
    for entry in new["queries"]:
        if "unknown" in entry:
            extra["unknown"].append(entry["query"]["op"]+" "+entry["unknown"])
        if "limitation" in entry.get("result",{}):
            extra["unknown"].append(entry["result"]["limitation"])
    extra["unknown"]+=issues
    return dict(input_sha256=old["sha256"],candidate_sha256=new["sha256"],
                job_ids=[old["job_id"],new["job_id"]],feedback=base._brief(delta,new),
                contradictions=delta["contradictions"],unknown=delta["unknown"],extra=extra,
                details=dict(original=old,candidate=new,delta=delta))
