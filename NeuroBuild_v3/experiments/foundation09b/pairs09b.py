"""Post hoc A/B key audit using four saved review tables and the transaction checkpoint.

No collector, model, CAD, historical package or filename search is used.
The outcome "neither" includes non-submissions. Consult BG and B_result to
separate a missing submission opportunity from failures after a BG request.
"""
from collections import Counter
import csv
from hashlib import sha256
import io
import json
import os
from pathlib import Path
import re


LAB = Path(__file__).absolute().parents[2] / "runtime/foundations"
RUN = "s09-20261215-p01"
INPUTS = ("review/paired.csv", "review/verdicts.csv", "review/relations.json",
          "review/requests.csv", f"runs/{RUN}/collector/checkpoint.json")
SEEDS = ("101", "202", "303")
COHORTS = ("new", "old")
ROLES = "Aa Ab BRa BRb BGa BGb CRa CRb CGa CGb D".split()
OUTCOMES = ("A_only", "B_only", "both", "neither")


def require(condition, message):
    if not condition:
        raise ValueError(message)


def unique(fields):
    result = {}
    for key, value in fields:
        require(key not in result, "duplicate JSON key")
        result[key] = value
    return result


def read_table(raw):
    reader = csv.DictReader(io.StringIO(raw.decode("utf-8-sig"), newline=""), strict=True)
    columns = reader.fieldnames or []
    require(columns and len(set(columns)) == len(columns), "missing or duplicate CSV column")
    rows = list(reader)
    require(all(None not in row and None not in row.values() for row in rows), "CSV width mismatch")
    return rows


def index(rows, key, label):
    result = {}
    for row in rows:
        item = key(row)
        require(item not in result, f"duplicate {label} key {item}")
        result[item] = row
    return result


def exact(mapping, expected, table):
    missing, extra = expected - set(mapping), set(mapping) - expected
    require(not missing and not extra,
            f"{table} missing {len(missing)} {sorted(missing)[:3]}, extra {len(extra)} {sorted(extra)[:3]}")


def flag(text):
    require(text in ("True", "False"), "invalid CSV boolean")
    return text == "True"


def seal(data):
    raw = json.dumps(data, ensure_ascii=False, allow_nan=False, separators=(",", ":")).encode()
    return sha256(raw).hexdigest()


def check_ledger(rows, checkpoint, blocks):
    """Validate request and receipt hash references, not receipt bodies."""
    data = checkpoint["data"]
    require(seal(data) == checkpoint["sha256"], "checkpoint digest")
    manifest, slots = data["manifest"], data["slots"]
    require(manifest["run"] == RUN and manifest["schema"] == 1, "wrong checkpoint")
    needed = {f"{g}-{s}-{role}": (g, s, role) for _, g, s in blocks for role in ROLES}
    calls = index(rows, lambda row: row["key"], "request")
    exact(calls, set(needed), "requests")
    plan = manifest["plan"]
    require(len(plan) == len(slots) == len(calls) and set(plan) == set(needed), "plan drift")
    for number, (key, slot) in enumerate(zip(plan, slots, strict=True), 1):
        row = calls[key]
        require(slot["key"] == key and row["slot"] == str(number) and
                (row["group"], row["seed"], row["role"]) == needed[key], f"assignment {key}")
        require(row["state"] == slot["state"], f"checkpoint state {key}")
        require(row["request_sha"] == slot.get("request", "") and
                row["receipt_sha"] == slot.get("receipt", ""), f"hash reference {key}")
        if slot["state"] == "skipped":
            require(row["role"] in ("BGa", "BGb") and row["stage"] == "skipped"
                    and row["calls"] == "0" and "request" not in slot and "receipt" not in slot
                    and not any(row[k] for k in ("sent_utc", "finished_utc", "phase", "status")),
                    f"unexpected skip {key}")
        else:
            require(slot["state"] == "received" and row["stage"] in ("ok", "truncated")
                    and row["calls"] == "1" and row["phase"] == "receive" and row["status"] == "200"
                    and row["sent_utc"] == slot["utc"] and row["sent_utc"] and row["finished_utc"]
                    and all(re.fullmatch("[a-f0-9]{64}", slot[k]) for k in ("request", "receipt")),
                    f"unresolved transaction {key}")
    return calls


def tally(rows):
    counts = Counter(row["outcome"] for row in rows)
    result = {name: counts[name] for name in OUTCOMES}
    require(sum(result.values()) == len(rows), "invalid outcome")
    return dict(n=len(rows), A=sum(row["A"] for row in rows), B=sum(row["B"] for row in rows), **result)


def summarize(rows):
    output = {}
    for cohort in COHORTS:
        items = [r for r in rows if r["cohort"] == cohort]
        paired = index(items, lambda r: (r["group"], r["seed"], r["side"]), "joined")
        blocks = {(r["group"], r["seed"]) for r in items}
        require(len(blocks) == 18 and len(items) == 36, f"denominator {cohort}")
        output[cohort] = {
            "all": tally(items),
            "sent": tally([r for r in items if r["BG"] == "sent"]),
            "skipped": tally([r for r in items if r["BG"] == "skipped"]),
            "paired": dict(n=len(blocks), **{
                arm: sum(all(paired[g, s, side][arm] for side in "ab") for g, s in blocks)
                for arm in "AB"}),
        }
    return output


def analyse(paired, verdicts, relations, requests, checkpoint):
    blocks = index(paired, lambda row: (row["cohort"], row["group"], row["seed"]), "paired")
    groups = {k: {g for c, g, _ in blocks if c == k} for k in COHORTS}
    require(all(len(v) == 6 for v in groups.values()) and not groups["old"] & groups["new"],
            "expected two disjoint six-group cohorts")
    exact(blocks, {(c, g, s) for c in COHORTS for g in groups[c] for s in SEEDS}, "paired")
    calls = check_ledger(requests, checkpoint, blocks)
    lookup = index(verdicts, lambda row: row["key"], "verdict")
    exact(lookup, {f"{g}-{s}-{arm}{side}" for _, g, s in blocks for arm in "ABCD" for side in "ab"},
          "verdicts")
    exact(relations, {f"{g}-{s}-{arm}{side}" for _, g, s in blocks for arm in "BC" for side in "ab"},
          "relations")
    joined, labels = [], {}
    for (cohort, group, seed), block in sorted(blocks.items()):
        prefix = f"{group}-{seed}-"
        for arm in "AB":
            require(flag(block[arm]) == all(flag(block[arm+side]) for side in "ab"),
                    "joint verdict " + prefix + arm)
        for side in "ab":
            tag = prefix + side
            a_key, b_key = prefix + "A" + side, prefix + "B" + side
            br, bg = prefix + "BR" + side, prefix + "BG" + side
            a, b, rel = lookup[a_key], lookup[b_key], relations[b_key]
            case = a["case"]
            require(case and labels.setdefault((group, side), case) == case, "case changes across seeds " + tag)
            for arm, row in (("A", a), ("B", b)):
                require((row["cohort"], row["group"], row["seed"], row["side"], row["arm"], row["case"])
                        == (cohort, group, seed, side, arm, case), "verdict metadata " + tag)
                require(flag(row["success"]) == flag(block[arm+side]) == (row["stage"] == "pass"),
                        "individual verdict " + tag)
            require((a["R"], a["G"], b["R"], b["G"]) == ("", a_key, br, bg), "R/G references " + tag)
            require((rel["cohort"], rel["group"], rel["seed"], rel["side"], rel["arm"], rel["case"], rel["r_key"])
                    == (cohort, group, int(seed), side, "B", case, br), "relation metadata " + tag)
            require(rel["response_stage"] == calls[br]["stage"] and rel["g_stage"] == calls[bg]["stage"],
                    "response stage " + tag)
            sent = calls[bg]["state"] == "received"
            require(rel["definition_ok"] is sent and (b["stage"] == "definition") == (not sent),
                    "definition/BG mismatch " + tag)
            left, right = flag(a["success"]), flag(b["success"])
            require(sent or not right, "no submission cannot pass " + tag)
            result = "both" if left and right else "A_only" if left else "B_only" if right else "neither"
            joined.append(dict(cohort=cohort, group=group, case=case, side=side, seed=int(seed),
                               key=tag, A_key=a_key, B_key=b_key, BR_key=br, BG_key=bg,
                               BG_slot=int(calls[bg]["slot"]), BG="sent" if sent else "skipped",
                               A=left, B=right, outcome=result, A_stage=a["stage"], B_stage=b["stage"],
                               B_result="no_submission" if not sent else "passed" if right else "failed_after_BG"))
    require(len(set(labels.values())) == 24, "case label reused across intentions")
    joined.sort(key=lambda row: row["BG_slot"])
    totals = summarize(joined)
    counts = dict(paired=len(blocks), verdicts=len(lookup), relations=len(relations),
                  requests=len(calls), joined=len(joined), duplicates=0, missing=0,
                  received=sum(r["state"] == "received" for r in calls.values()),
                  skipped=sum(r["state"] == "skipped" for r in calls.values()))
    return joined, dict(counts=counts, cohorts=totals)


def csv_bytes(rows):
    file = io.StringIO(newline="")
    writer = csv.DictWriter(file, fieldnames=list(rows[0]), lineterminator="\n")
    writer.writeheader()
    writer.writerows(rows)
    return file.getvalue().encode("utf-8-sig")


def run(source, output):
    """Read only the five named records. Never overwrite a prior analysis."""
    source, output = Path(source).absolute(), Path(output).absolute()
    require(source == LAB / "09" and source.resolve(strict=True) == source, "source outside study 9")
    require(output.is_relative_to(LAB / "09b") and output != LAB / "09b"
            and output.resolve() == output, "output outside study 9b")
    parts = []
    hashes = {}
    for name in INPUTS:
        path = source / name
        require(path.resolve(strict=True) == path and path.is_file() and path.stat().st_nlink == 1,
                "linked source " + name)
        raw = path.read_bytes()
        hashes[name] = sha256(raw).hexdigest()
        parts.append(read_table(raw) if name.endswith(".csv") else json.loads(raw, object_pairs_hook=unique))
    rows, report = analyse(*parts)
    report["source_sha256"] = hashes
    by_bg, by_group = [], []
    for cohort in COHORTS:
        items = [r for r in rows if r["cohort"] == cohort]
        for status in ("sent", "skipped", "all"):
            by_bg.append(dict(cohort=cohort, BG=status, **report["cohorts"][cohort][status]))
            for g in sorted({r["group"] for r in items}):
                selected = [r for r in items if r["group"] == g and (status == "all" or r["BG"] == status)]
                by_group.append(dict(cohort=cohort, group=g, BG=status, **tally(selected)))
    files = {"details.csv": csv_bytes(rows), "by_bg.csv": csv_bytes(by_bg), "by_group.csv": csv_bytes(by_group),
             "summary.json": (json.dumps(report, indent=2, ensure_ascii=False) + "\n").encode()}
    output.mkdir(mode=0o700, parents=True, exist_ok=True)
    require(output.resolve(strict=True) == output and not any(output.iterdir()), "non-empty output")
    for name, payload in files.items():
        with os.fdopen(os.open(output / name, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600), "wb") as f:
            f.write(payload)
            f.flush()
            os.fsync(f)
    return report


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    print(json.dumps(run(LAB / "09", parser.parse_args().output)["cohorts"], indent=2))
