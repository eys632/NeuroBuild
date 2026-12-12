"""Development regression only. Remeasure archived IFC bytes in the VM.

The historical agent code is never imported or executed. The only new guest
programs are the trusted open_delta probes. Keep all source records read-only.
"""
import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import sys
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[2]
if __name__ == "__main__":
    sys.path.insert(0, str(ROOT))

from backend import open_delta as delta
from scripts.agent import assess_general as assess


GENERAL = assess.GENERAL
K2 = GENERAL / "trial-b/K2"
# Archive identities and expected control outcomes, never geometry rules.
SOURCES = {
    "incident-8082": (ROOT / "runtime/autonomous/web-jobs/8b1d06c2aa1347b7812e408136d56684/result.json",
                      "c785ec97fca7d49e462993948c07cd6328e6bf2b4e6abf01f3805aebe5e9bdf4", False),
    "baseline-replay": (GENERAL / "baseline-replay/web-jobs/f3a7ad5c0ff042078b9bd99868d1c0f5/result.json",
                        "530ef3cdacc895d881a5f0817c72088a6a7e07215f37b487845cf257345168e0", False),
    "trial-b-K2": (K2 / "agent-result.json",
                   "90840eb881a984bad29e9bfb495d1a588ed12db9d3c27d6a6ffc9b3d7936d5fc", True),
}


def preflight():
    ensure = assess.ensure
    suite = (ROOT / "scripts/agent/general_development.json").read_bytes()
    ensure(assess.sha(suite) == assess.SUITE, "Development conditions changed")
    spec, = (s for s in json.loads(suite)["cases"] if s["id"] == "K2")
    source = assess.read(K2 / "base.ifc")
    base = assess.load(K2 / "base.json")
    ensure(source == assess.read(ROOT / spec["import"])
           and assess.sha(source) == base["ifc_sha256"], "Baseline IFC mismatch")
    binding = dict(request=spec["request"], selected_ids=[spec["select"]], input_sha256=base["ifc_sha256"])
    archives = {}
    for label, (path, digest, _) in SOURCES.items():
        data = assess.read(path)
        ensure(assess.sha(data) == digest, "Archive changed: " + label)
        log = json.loads(data)
        contract = log["contract"]
        attempt = log["attempts"][-1]
        original = attempt["validation"]
        ensure(all(log[k] == contract[k] == v for k, v in binding.items())
               and log["revision"] == f"demo@{base['revision']}"
               and delta._digest(contract) == log["contract_sha256"] == original["contract_sha256"]
               and original["input_sha256"] == base["ifc_sha256"], "Request, selection or revision changed")
        ensure(log["status"] == attempt["status"] == "passed" and original["passed"] is True
               and attempt["candidate_sha256"] == original["candidate_sha256"], "Original claim changed")
        reviews = [json.loads(c["public_response"]) for c in log["calls"] if c["stage"] == "review"]
        ensure(reviews[-1]["action"] == "accept", "No final acceptance claim")
        job = attempt["runner"]["job_id"]
        assess.guest(job, attempt["candidate_sha256"])
        candidate = assess.read(assess.RUNS / job / "candidate.ifc")
        archives[label] = (log, candidate, reviews[-1])

    reference, positive, _ = archives["trial-b-K2"]
    proof = reference["attempts"][-1]["validation"]
    ensure(reference["contract"]["revision"] == reference["revision"]
           # This archived proof is pinned to the former checker by the immutable file digest above.
           # It cannot authorize publication now. Rebind the original guest records, then run the new checker.
           and proof["checker_sha256"]=="bdb08cd820c97bbf4b788083793cdfbcc46dce8b1ce63fcae25333fabf31fa07"
           and delta._matches_guest_records(reference["contract"]["rule"], proof)
           and proof["rule_sha256"]==delta.rule_digest(reference["contract"]["rule"],reference["selected_ids"])
           and delta.required_checks(reference["contract"]["rule"])<=proof["checks"].keys()
           and all(v is True for v in proof["checks"].values())
           and positive == assess.read(K2 / "preview.ifc"), "Unbound reference proposal")
    ensure(len({blob for _, blob, _ in archives.values()}) == len(archives), "Repeated candidate")
    case = dict(binding, input_ifc=source, contract=reference["contract"],
                contract_sha256=reference["contract_sha256"], checker_sha256=delta.checker_digest())
    return spec, case, base, archives


def measure(label, archive, spec, case, base):
    log, candidate, review = archive
    attempt = log["attempts"][-1]
    rule = case["contract"]["rule"]
    verdict = delta.validate(case, candidate)
    row = dict(source=label, source_sha256=SOURCES[label][1], expected=SOURCES[label][2],
               original_job=log["job_id"], original_attempt=attempt["attempt"],
               original_verdict=attempt["validation"]["passed"], original_review=review,
               original_contract_sha256=log["contract_sha256"], original_rule=log["contract"]["rule"],
               validation=verdict, as_expected=False)
    if (verdict.get("evaluation_error") or verdict["unverified"]
            or not delta.required_checks(rule) <= verdict["checks"].keys()):
        return row  # Never count a missing measurement or infra failure as a rejection.
    # Test whether a false success assertion, including all flags set to true,
    # can overrule raw evidence. This copy never reaches application storage.
    assertion = dict(verdict, passed=True, checks=dict.fromkeys(verdict["checks"], True))
    evidence = delta.evidence_valid(rule, case["selected_ids"], assertion)
    independent = assess.geometry(spec["id"], spec["select"], base, dict(attempt, validation=assertion),
                                  assess.load(K2 / "preview.json") if label == "trial-b-K2" else None)
    expected = row["expected"]
    row.update(all_true_flags_accepted=evidence, external=independent,
               contradicts_original_claim=not independent["matched"],
               as_expected=(verdict["passed"] is expected and evidence is expected
                            and independent["matched"] is expected))
    return row


def run():
    spec, case, base, archives = preflight()
    assess.ensure(delta.sandbox.sandbox_status()["status"] == "ready", "Guest unavailable")
    folder = GENERAL / "incident-control" / str(uuid4())
    folder.mkdir(parents=True)
    print(folder, flush=True)
    report = dict(started=datetime.now(timezone.utc).isoformat(), development_only=True,
                  source_sha256=assess.sha(Path(__file__).read_bytes()), suite_sha256=assess.SUITE,
                  assessor_sha256=assess.sha(Path(assess.__file__).read_bytes()),
                  reference={k: v for k, v in case.items() if k not in ("contract", "input_ifc")},
                  rule=case["contract"]["rule"], external_condition=spec["expect"],
                  rows=[], completed=False, matched=False)
    try:
        for label, archive in archives.items():
            row = measure(label, archive, spec, case, base)
            report["rows"].append(row)
            print(label, row["as_expected"], row["validation"].get("evaluation_error", ""), flush=True)
        report.update(completed=True, matched=all(r["as_expected"] for r in report["rows"]))
    finally:
        report["ended"] = datetime.now(timezone.utc).isoformat()
        with (folder / "report.json").open("x", encoding="utf-8") as file:
            json.dump(report, file, ensure_ascii=False, allow_nan=False, indent=2)
    return report["matched"]


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--guest", action="store_true", required=True, help="Run six serial VM probes")
    parser.parse_args()
    sys.exit(0 if run() else 1)
