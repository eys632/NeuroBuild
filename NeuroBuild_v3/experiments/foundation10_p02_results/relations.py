"""Post-hoc positional checks on saved evidence. Never changes a verdict."""
from collections import Counter
from hashlib import sha256
import json
import math
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2] / "runtime/foundations/10/s10-20261216-p02/phase2"


def inverse(record, align):
    """Recover a signed offset from the expanded interval and the chosen anchor."""
    if not all(math.isfinite(record[k]) for k in ("base", "offset", "start", "size")):
        raise ValueError("invalid numeric evidence")
    lo, hi = record["start"], record["start"] + record["size"]
    anchor = {"min": lo, "center": (hi + lo) / 2, "max": hi}[align]
    return abs((anchor - record["base"]) - record["offset"])


def classify(states):
    """Test only the frozen focal axis, never infer an unobserved relation."""
    available = [s for s in states.values() if s["interval_ok"] is not None]
    if not available:
        return "unknown"
    if any(s["interval_ok"] is False for s in available):
        return "mismatch"
    if len(available) != 13:
        return "partial"
    return "all_valid"


def analyze(details, evidence):
    stats = {k: Counter() for k in ("natural", "diagnostic")}
    responses = {}
    for study, records in details["judgments"].items():
        totals = stats[study]
        for row in records:
            key, arm = row["key"], row["arm"]
            source = evidence[key]
            align = {p["path"]: p["raw"]["align"] for p in source.get("trace", {}).get("placements", [])}
            if study == "natural":
                label = classify(row["states"])
                totals[arm+"_"+label] += 1
                if label == "all_valid":
                    totals[arm+"_all_valid_"+row["stage"]] += 1
                direct_places = [p for state in row["states"].values() for feature in state["features"]
                                 for p in feature["places"]]
                if direct_places:
                    totals["place_on_focal_axis"] += 1
                    totals["focal_place_"+label] += 1
                    if row["stage"] == "pass":
                        totals["focal_place_passed"] += 1
                if arm == "operator" and row["connected"]:
                    totals["connected_"+row["stage"]] += 1
            else:
                label = None
            errors = []
            for step, state in source["states"].items():
                if study == "natural":
                    for placement in state.get("placements", []):
                        errors.append(inverse(placement, align[placement["path"]]))
                elif arm == "operator" and state.get("copied") is True:
                    totals["copied_states"] += 1
                    if state["coordinate"] is True:
                        totals["copied_matching_coordinates"] += 1
                    for placement in state["operands"]:
                        errors.append(inverse(placement, state["truth"]["align"]))
            totals["checked_offsets"] += len(errors)
            totals["discrepancies_over_1e-9"] += sum(e > 1e-9 for e in errors)
            if errors:
                totals["with_evaluable_offsets"] += 1
            responses[key] = dict(interval=label, checks=len(errors),
                                  max_residual_mm=max(errors, default=None),
                                  submission=source.get("issue"), first=source.get("first"))
    return dict(totals=stats, observations=responses)


def description(text, study, arm):
    """Lexical hints only. Never repair unparseable JSON, evaluate text or change selected."""
    try:
        raw = json.loads(text)
    except (ValueError, RecursionError):
        raw = None
    if study == "natural":
        literal = "place" in text
        rows = raw if isinstance(raw, list) else []
        standalone = sum(isinstance(row, dict) and row.get("op") == "place" for row in rows)
        return dict(literal_place=literal, json_list=isinstance(raw, list), standalone=standalone)
    expr = raw.get("start") if isinstance(raw, dict) else None
    if arm == "operator":
        return dict(numeric_literal=type(expr) in (int, float))
    return dict(literal_arithmetic=type(expr) in (int, float) or
                (isinstance(expr, str) and bool(re.fullmatch(r"[-0-9.+*/()\s]+", expr))))


def presentation(root, summary):
    """Record stage-specific burdens and boundary outcomes independently of the primary score."""
    plan = json.loads((root.parent / "phase1/freeze.json").read_bytes())["ordered"][2:]
    verdicts = {r["key"]: r for group in summary["judgments"].values() for r in group}
    rows, counts = {}, {}
    for i, (key, _, _) in enumerate(plan):
        verdict = verdicts[key]
        group, arm = verdict["study"], verdict["arm"]
        frequencies = counts.setdefault(group + "_" + arm, Counter())
        document = json.loads((root / "primary/evidence" / (key + ".json")).read_bytes())
        reply = json.loads((root / "journal/live/main" / f"{i:03}.response").read_bytes())
        text = reply["message"]["content"]
        if document.get("text_sha") != sha256(text.encode()).hexdigest():
            raise ValueError("expected fully submitted response")
        clues = description(text, group, arm)
        rows[key] = clues
        if group == "natural":
            if clues["literal_place"]:
                frequencies["mentions"] += 1
                frequencies["place_occurrences"] += text.count("place")
                if clues["standalone"]:
                    frequencies["top_level_requests"] += 1
                    frequencies["top_level_commands"] += clues["standalone"]
                if not clues["json_list"]:
                    frequencies["mentions_without_json_list"] += 1
            if verdict["stage"] == "submission":
                frequencies["submission_" + (document.get("issue") or
                                              document["states"]["start"]["status"])] += 1
            for step, item in document["states"].items():
                tag = "invalid_" if step in ("bad", "far") else "valid_"
                frequencies[tag + item["status"]] += 1
        elif any(clues.values()):
            frequencies["literal_" + verdict["stage"]] += 1
    return dict(counts=counts, rows=rows)


def from_saved(root):
    final = json.loads((root / "completed.json").read_bytes())["result"]
    data = (root / "analysis.json").read_bytes()
    if sha256(data).hexdigest() != final["analysis_sha256"] or final["mode"] != "live":
        raise ValueError("unverified analysis")
    evidence = {}
    summary = json.loads(data)
    for records in summary["judgments"].values():
        for row in records:
            name = row["key"]
            if Path(name).name != name or name in evidence:
                raise ValueError("invalid evidence name")
            raw = (root / "primary/evidence" / (name + ".json")).read_bytes()
            if sha256(raw).hexdigest() != row["proof"]:
                raise ValueError("changed evidence")
            evidence[name] = json.loads(raw)
    if len(evidence) != 96:
        raise ValueError("incomplete evidence")
    result = analyze(summary, evidence)
    result["presentation"] = presentation(root, summary)
    return result


if __name__ == "__main__":
    print(json.dumps(from_saved(ROOT), indent=2, allow_nan=False))
