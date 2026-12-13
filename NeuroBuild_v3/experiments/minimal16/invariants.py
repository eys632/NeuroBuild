"""Read-only consistency checks shared by B and V.

Rebuild derived observations from each original pair. A secondary flow.combine query
appends to the first record, retaining the initial summary and all raw measurement
pairs. Live checks additionally bind those raw facts to saved runner stdout.
"""
import json
import re

from . import measure
from .protocol import vm, digest

_UNITS="World XYZ m, m2, m3. XY projections are not travel claims."


def _require(condition, message):
    if not condition:
        raise ValueError("measurement integrity: "+message)


def _same(left,right):
    # JSON booleans cannot satisfy a numeric comparison (or the converse).
    def canon(obj):
        return json.dumps(obj,sort_keys=True,allow_nan=False,separators=(",",":"))
    return canon(left)==canon(right)


def _raw(row,live):
    sha=row["sha256"]
    _require(re.fullmatch("[0-9a-f]{64}",sha) and re.fullmatch("[0-9a-f]{64}",row["program_sha256"]),
             "invalid hash")
    job=row["job_id"]
    _require(re.fullmatch("[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}",job),"invalid job id")
    if live:
        saved=vm.get_job(job)
        _require(saved["job_id"]==job and saved["status"]=="succeeded" and saved["artifact_available"]
                 and not saved["resource_violation"] and saved["verification"]["status"]=="passed"
                 and saved["duration_ms"]==row["duration_ms"] and saved["warnings"]==row["warnings"],
                 "unverified runner metadata")
        detail={k:v for k,v in row.items() if k not in {"job_id","program_sha256","warnings","duration_ms"}}
        _require(_same(json.loads(saved["stdout"]),detail),"different runner observation")


def _programs(old,new,selected,primary):
    from experiments.minimal15 import measure as previous
    from experiments.minimal14 import physics as original
    args=dict(roots=None,selected=selected,queries=[])
    options=dict(roots=sorted(old["roots"]),old_mesh={k:v["mesh"] for k,v in old["items"].items() if "mesh" in v},
                 selected=selected,queries=[r["query"] for r in new["queries"]],prior=old["supplement"]["prior"])
    versions=(measure,previous,original) if primary else (original,)
    _require(any(digest(v._program(args).encode())==old["program_sha256"] and
                 digest(v._program(options).encode())==new["program_sha256"] for v in versions),
             "foreign selection, queries or observation program")


def _pair(m, *, source, candidate, selected, live, primary):
    old,new=(m["details"][side] for side in ("original","candidate"))
    _require(old["sha256"]==source==m["input_sha256"] and
             new["sha256"]==candidate==m["candidate_sha256"],"foreign IFC")
    follow=m.get("secondary",[])
    _require(isinstance(follow,list) and len(follow)<=4 and (primary or not follow),"nested or excess recheck")
    jobs=[old["job_id"],new["job_id"]]
    additional=[]
    for sub in follow:
        _pair(sub,source=source,candidate=candidate,selected=selected,live=live,primary=False)
        jobs+=sub["job_ids"]
        for side,original in (("original",old),("candidate",new)):
            _require(_same(sub["details"][side]["items"],original["items"]),"remeasured a different subject")
        additional.extend(sub["details"]["candidate"]["queries"])
    _require(jobs==m["job_ids"] and len(set(jobs))==len(jobs),"duplicate or mismatched probe")
    if additional:
        queries=new["queries"]
        _require(_same(queries[-len(additional):],additional),"unbound follow-up observations")
        new=dict(new,queries=queries[:-len(additional)])
    _raw(old,live)
    _raw(new,live)
    if selected is not None:
        _programs(old,new,selected,primary)

    # Never accept geometry, placement or graph status copied from another invocation.
    extra=m["extra"]
    summary=measure.base._round(new["supplement"])
    summary["scoped_graph_unchanged"]=summary.pop("scope")==old["supplement"]["scope"]
    summary["units"]=_UNITS
    expected_unknown=summary.pop("unknown")
    # New diagnostics may have been appended by the caller. They are never positive facts.
    _require(_same(extra["unknown"][:len(expected_unknown)],expected_unknown),"missing observation diagnostic")
    _require(_same(summary,{k:v for k,v in extra.items() if k!="unknown"}),"foreign observation summary")

    expected=measure._compare(old,new,[])
    delta=m["details"]["delta"]
    for key,value in expected.items():
        if key in ("unknown","contradictions"):
            # check_assertions and combine can append advisory hypotheses or diagnostics.
            _require(all(x in delta[key] and x in m[key] for x in value),"lost "+key)
        else:
            _require(_same(value,delta[key]),"different original/candidate delta "+key)


def validate(m, *, source=None, candidate=None, selected=None, live=False):
    """Return True for a consistent pair. Raise ValueError before a mismatched pair can be used."""
    try:
        _pair(m,source=m["input_sha256"] if source is None else source,
              candidate=m["candidate_sha256"] if candidate is None else candidate,selected=selected,
              live=live,primary=True)
    except (KeyError,TypeError,IndexError,AttributeError,OSError,RuntimeError) as exc:
        raise ValueError("measurement integrity: malformed or unavailable observation") from exc
    return True
