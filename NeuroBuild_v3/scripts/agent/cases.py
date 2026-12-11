"""Operator search across audited synthetic development jobs. Never loads programs as tools."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import re
import sys
from time import perf_counter

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from backend.operation_guide import guidance
from scripts.agent.summarize_batches import inspect_batch

DATA = ROOT / "runtime/autonomous"
GUIDE = ROOT / "backend/operation_guide.py"


def words(value):
    words = set(re.findall(r"[a-z][a-z_0-9]*|[가-힣]{2,}", value.lower()))
    return words | {w[i:i+2] for w in words if "가" <= w[0] <= "힣" for i in range(len(w)-1)}


def build():
    rows = []
    for manifest in sorted(DATA.glob("*/batch.json")):
        batch = json.loads(manifest.read_bytes())
        if batch["status"] != "finished":
            continue
        argv = batch["command"]
        if "--suite" in argv and argv[argv.index("--suite")+1] != "development":
            continue  # No holdout data, diagnostic inputs or web projects.
        audit = inspect_batch(manifest.parent)
        if not audit["verified_complete"]:
            raise ValueError(f'Quarantined evidence {audit["id"]} {audit["issues"]}')
        for job in audit["jobs"]:
            fixture = batch["fixtures"][job["case"]]
            attempts = job["attempts"]
            rows.append(dict(batch=batch["id"], job=job["job_id"], request=fixture["request"],
                             model=batch["model"]["digest"], knowledge=batch["knowledge"],
                             library=batch["sources"].get("backend/agent_probes/bimkit.py"),
                             result=job["result_sha256"], outcome=job["status"],
                             passed=job["final_pass"], elapsed_ms=job["duration_ms"],
                             attempts=[{"failed":a["failed_checks"], "exception":a["exception"]}
                                       for a in attempts]))
    return {"version":1, "guide":sha256(GUIDE.read_bytes()).hexdigest(), "cases":rows}


def snapshot():
    raw = json.dumps(build(), ensure_ascii=False, sort_keys=True, indent=2).encode()
    directory = DATA / "casebook"
    directory.mkdir(exist_ok=True)
    index = directory / (sha256(raw).hexdigest()+".json")
    if not index.exists():
        index.write_bytes(raw)
    return index


def search(index, query, limit=3):
    if not 1 <= len(query.strip()) <= 300 or not 1 <= limit <= 10:
        raise ValueError("Invalid query or limit")
    raw = index.read_bytes()
    data = json.loads(raw)
    if (index.stem != sha256(raw).hexdigest() or data["version"] != 1
            or data["guide"] != sha256(GUIDE.read_bytes()).hexdigest()):
        raise ValueError("Index changed or guide outdated. Rebuild with --refresh")
    terms = words(query)
    result = {"success":[], "failure":[], "contracts":guidance(query,{}),
              "reference":"backend/agent_probes/bimkit.py", "index":index.stem}
    for row in data["cases"]:
        key = "success" if row["passed"] else "failure"
        hit = terms & words(row["request"]+" "+row["outcome"]+" "+str(row["attempts"]))
        if hit:
            result[key].append(dict(row,score=len(hit)))
    for key in ("success","failure"):
        result[key] = sorted(result[key],key=lambda r:-r["score"])[:limit]
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("query")
    parser.add_argument("--refresh", action="store_true")
    parser.add_argument("--limit", type=int, default=3)
    args = parser.parse_args()
    start = perf_counter()
    indices = list((DATA/"casebook").glob("*.json"))
    path = snapshot() if args.refresh or not indices else max(indices,key=lambda p:p.stat().st_mtime_ns)
    output = search(path, args.query, args.limit)
    print(json.dumps(dict(output,elapsed_ms=round((perf_counter()-start)*1000,2)),ensure_ascii=False,indent=2))


if __name__ == "__main__":
    main()
