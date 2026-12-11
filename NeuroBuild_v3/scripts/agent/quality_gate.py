"""Offline, read-only cross-batch checks for a registered comparison.

Use the three complete cohort UUIDs in single/same-model/mixed order.
A passing run covers these model trials only. VM, browser and data preservation
regressions have separate reports. No program from a trial is imported.
"""

import argparse
from datetime import datetime
import json
import re
from uuid import uuid4

from summarize_batches import DATA, canonical, digest, inspect_batch, read_json


BASELINE = "fabdfbef-00e0-4e57-a036-00f9ec38bc4d"
NEGATIVE_SHA = "941598543e1c8c4b733e4fbbcc0f91467dd8d29202654653fe101ae1dda33ad7"
SEEDS = [101, 202, 303]


def require(condition, message):
    if not condition:
        raise ValueError(message)


def load(identifier):
    require(canonical(identifier), "Expected full local batch UUID")
    folder = DATA / identifier
    audit = inspect_batch(folder)
    batch = read_json(folder / "batch.json")
    require(audit["verified_complete"], f"Cannot count {identifier}: {audit['issues']}")
    require(not batch.get("replay_source"), "Replayed trials are ineligible")
    require("--library" in batch["command"] and "--structured" not in batch["command"],
            "Inconsistent program contract")
    require(all(read_json(folder / row["job_id"] / "result.json")["attempt_limit"] == 3
                for row in batch["results"]), "Unexpected submission budget")
    return batch, audit


def frozen(suite, sha):
    require(re.fullmatch(r"blind-v[0-9]+", suite), "Invalid suite name")
    raw = (DATA / "quality" / suite / "manifest.json").read_bytes()
    require(digest(raw) == sha, "Frozen specification hash mismatch")
    manifest = json.loads(raw)
    cases = manifest["cases"]
    require(manifest["suite"] == suite and len(cases) >= 20, "Unexpected sample")
    require(len({c["input_sha256"] for c in cases.values()}) == len(cases), "Duplicated inputs")
    extra = {k: manifest[k] for k in ("checker_sha256", "criteria")}
    return datetime.fromisoformat(manifest["frozen_at_utc"]), {k: v | extra for k, v in cases.items()}


def compare(args):
    frozen_at, tasks = frozen(args.suite, args.sha256)
    original = read_json(DATA / BASELINE / "batch.json")
    negative = (DATA / "negative/manifest.json").read_bytes()
    require(digest(negative) == NEGATIVE_SHA, "Changed negative specification")
    baseline, ref = load(args.baseline)
    require(baseline["seeds"] == SEEDS and original["fixtures"] == baseline["fixtures"]
            and set(baseline["fixtures"]) == set("ABCDE"), "A-E contract changed")
    require(not baseline.get("reviewer"), "Use the single-designer reference")
    designer = baseline["model"]["digest"]
    groups = {}
    seen_ids = {row["job_id"] for row in baseline["results"]}
    mixed = None
    for role, batch_id in zip(("single", "pair", "mixed", "controls"), [*args.arms, args.negative]):
        batch, report = load(batch_id)
        require(all(batch[k] == baseline[k] for k in ("sources", "options", "limits", "knowledge"))
                and batch["model"]["digest"] == designer, "Noncomparable setup")
        require(batch["seeds"] == [101], "Unexpected evaluation seeds")
        require(all(row["job_id"] not in seen_ids for row in batch["results"]), "Reused trial")
        seen_ids.update(row["job_id"] for row in batch["results"])
        reviewer = batch.get("reviewer", {}).get("digest")
        if role == "mixed":
            require(reviewer and reviewer != designer, "Missing separate reviewer")
            mixed = reviewer
        require(reviewer == {"single": None, "pair": designer, "mixed": mixed, "controls": mixed}[role],
                "Incorrect role assignment")
        counts = report["summary"]
        if role == "controls":
            require(batch["fixtures"] == json.loads(negative)["cases"], "Changed negative task")
            controls = {row["case"]: row["status"] == "needs_info" and not row["attempts"]
                        if row["case"] in {"N01", "N02"} else row["final_pass"] for row in report["jobs"]}
            passed = set(controls) == {"N01", "N02", "N03", "N04"} and all(controls.values())
        else:
            require(batch["blind_manifest_sha256"] == args.sha256 and batch["fixtures"] == tasks,
                    "Changed tasks, conditions or checker")
            require(datetime.fromisoformat(batch["started"]) >= frozen_at, "Unregistered comparison")
            passed = counts["final_pass"] * 5 >= len(tasks) * 4
        groups[role] = {"batch_id": batch_id, "manifest": report["manifest_sha256"],
                        "threshold_met": passed, "counts": counts, "reviewer_digest": reviewer}
    baseline_coverage = {k: v["final_pass"] for k, v in ref["per_case"].items()}
    accepted = [role for role, g in groups.items() if role != "controls" and g["threshold_met"]]
    return {"comparison_passed": bool(accepted and all(baseline_coverage.values()) and all(controls.values())),
            "suite": args.suite, "frozen_sha256": args.sha256, "samples_per_arm": len(tasks),
            "designer_digest": designer, "baseline": args.baseline, "baseline_coverage": baseline_coverage,
            "baseline_counts": ref["summary"], "eligible_arms": accepted,
            "controls": controls, "results": groups}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--suite", required=True)
    parser.add_argument("--sha256", required=True)
    parser.add_argument("--baseline", required=True)
    parser.add_argument("--arms", nargs=3, required=True)
    parser.add_argument("--negative", required=True)
    result = compare(parser.parse_args())
    target = DATA / ("model-comparison-" + uuid4().hex + ".json")
    with target.open("x", encoding="utf8") as output:
        json.dump(result, output, indent=2, ensure_ascii=False)
    print(target, result["baseline_coverage"], result["eligible_arms"], result["controls"])
    raise SystemExit(0 if result["comparison_passed"] else 1)
