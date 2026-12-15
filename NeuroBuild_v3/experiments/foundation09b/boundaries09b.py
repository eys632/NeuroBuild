"""Study 09b post hoc counts from sealed study 09 data. No grading or live services.

Only the saved tables, the task schedule, and small JSON records are needed.
The four numeric checks below audit the original boundary trials independently.
They are unrelated to the vocabulary decision and never provide model inputs.
"""
import argparse
import csv
import hashlib
import io
import json
import math
import operator
from pathlib import Path
import re

FREEZE = "8b93f05a31beb0823b7f311e6eb2d8239aacb5510089d7f09ec5b304166eff28"
OLD = {"level", "crossbar", "pairgap", "recess", "capring", "shear"}
RULES = {
    "crossbar": ("H > 4r", ">", lambda p: (p["H"], 4*p["r"])),
    "recess": ("8H >= L", ">=", lambda p: (8*p["H"], p["L"])),
    "tiers": ("H > 3t", ">", lambda p: (p["H"], 3*p["t"])),
    "slot": ("W - w >= 300", ">=", lambda p: (p["W"]-p["w"], 300)),
}
OPS = {">": operator.gt, ">=": operator.ge, "<": operator.lt,
       "<=": operator.le, "==": operator.eq, "!=": operator.ne}
META = ("key", "cohort", "group", "case", "seed", "arm", "side")
STEPS = ("compiled", "first_saved", "initial", "valid", "final")
CHECKS = ("invalid_assigned", "invalid_reached", "invalid_unreached", "invalid_rejected",
          "invalid_accepted", "invalid_other", "near_assigned", "near_reached",
          "near_unreached", "near_guard_rejection")
MISSING = {"blocked", "unreached"}


def need(ok, reason):
    if not ok:
        raise ValueError("boundary audit " + reason)


def plain(path):
    path = Path(path).absolute()
    need(".." not in path.parts and not any(x.is_symlink() for x in (*reversed(path.parents), path)),
         "unexpected path")
    return path


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def read(path):
    path = plain(path)
    size = path.stat().st_size
    need(path.is_file() and size <= 8_000_000, "invalid record " + path.name)
    return path.read_bytes()


def index(rows, *fields):
    out = {}
    for r in rows:
        key = tuple(r[f] for f in fields)
        need(key not in out and all(key), "duplicate or empty key " + str(key))
        out[key] = r
    return out


def rule(group, p):
    name, op, calc = RULES[group]
    left, right = calc(p)
    return dict(rule=name, left=left, right=right, equality=left == right,
                allowed=OPS[op](left, right))


def flags(row):
    parsed = json.loads(row["flags"] or "{}")
    need(isinstance(parsed, dict), "flag fields")
    for f in parsed.values():
        a, b, op = f["left"], f["right"], f["op"]
        need(op in OPS and all(type(v) in (float, int) and math.isfinite(v) for v in (a, b))
             and OPS[op](a, b) is f["ok"], "comparison evidence")
    return parsed


def decision(near, current):
    """Require an actual comparison reversal and preservation for a rejection."""
    good, bad = flags(near), flags(current)
    flipped = [k for k, f in bad.items() if not f["ok"] and good.get(k, {}).get("ok")]
    status = current["status"]
    if status in MISSING:
        verdict = "unreached"
    elif (status == "guard" and flipped and current["preserved"] == "True"
          and current["readback"] == "False" and near["status"] not in MISSING):
        verdict = "rejected"
    elif current["readback"] == "True":
        verdict = "accepted"
    else:
        verdict = "other"
    return verdict, flipped


def accepts_equality(near, current, required):
    """Observe the recorded operands and operator before attributing a boundary error."""
    if not required["equality"] or required["allowed"]:
        return False
    return any(f["op"] in (">=", "<=") and f["ok"] and near.get(k, {}).get("ok")
               and f["left"] == f["right"] == required["left"] for k, f in current.items())


def schedule(tasks, case):
    """Rebuild both valid and invalid states, always editing the designated parent."""
    states = {}
    original = tasks["public"][case]["inputs"]
    for step, parent, edit in tasks["edits"][case]:
        need(step not in states, "duplicate step")
        base = states[parent]["values"] if parent else original
        states[step] = dict(parent=parent, edit=edit, values={**base, **edit}, near=None)
    i = 0
    for near, parent, key, good, bad in tasks["boundaries"][case]:
        anchor = states[near]
        need(anchor["edit"] == {key: good} and anchor["parent"] == parent
             and abs(bad[0]-good) == 1, "invalid schedule")
        for value in bad:
            states[f"invalid{i}"] = dict(parent=parent, edit={key: value}, near=near,
                                         values={**states[parent]["values"], key: value})
            i += 1
    return states


def verify_edits(meta, plan, states):
    """Independently check readback, classification and schedule before counting."""
    failures = []
    for step, item in plan.items():
        row = states[step]
        invalid = item["near"] is not None
        context = meta["key"] + " " + step
        need(all(row[f] == meta[f] for f in META) and row["invalid"] == str(invalid)
             and row["parent"] == (item["parent"] or "") and json.loads(row["edit"]) == item["edit"],
             "state identity " + context)
        status = row["status"]
        need(status in MISSING or status in ("ok", "initial", "edit", "guard", "cad", "range"),
             "unknown state " + context)
        saved = status in ("ok", "initial", "edit")
        need(row["readback"] == str(saved) and (int(row["differences"]) > 0) ==
             (saved and status != "ok"), "readback " + context)
        need(row["preserved"] == ("" if status in MISSING else "True"), "preservation " + context)
        if status != "unreached" and item["parent"]:
            need((states[item["parent"]]["readback"] == "False") == (status == "blocked"),
                 "parent " + context)
        if not invalid:
            need(row["ok"] == ("" if status == "unreached" else str(status == "ok")), "valid state " + context)
            if status != "ok":
                failures.append(step)
    return failures


def boundary_rows(meta, plan, states):
    for step, item in plan.items():
        ref = item["near"]
        if ref is None:
            continue
        good, bad = states[ref], states[step]
        actual = rule(meta["group"], item["values"])
        near_rule = rule(meta["group"], plan[ref]["values"])
        need(near_rule["allowed"] and not actual["allowed"], "boundary direction")
        verdict, flips = decision(good, bad)
        near_flags, invalid_flags = flags(good), flags(bad)
        stored = bad["verdict"] or "unreached"
        need((stored if stored != "blocked" else "unreached") == verdict
             and json.loads(bad["guard_flips"] or "[]") == flips
             and bad["ok"] == ("" if bad["status"] == "unreached" else str(verdict == "rejected")),
             "guard verdict " + meta["key"] + " " + step)
        yield dict(**meta, step=step, parent=item["parent"], near=ref, **actual,
                   parent_meets_measurements=states[item["parent"]]["ok"], inputs=item["values"],
                   near_inputs=plan[ref]["values"], near_equality=near_rule["equality"],
                   near_status=good["status"], near_saved=good["readback"], near_preserved=good["preserved"],
                   near_comparisons=near_flags, comparisons=invalid_flags, flipped=flips,
                   non_strict_at_equality=accepts_equality(near_flags, invalid_flags, actual),
                   status=bad["status"], saved=bad["readback"], preserved=bad["preserved"],
                   outcome=verdict)


def verify_parent(path, parent, states):
    """Hash the still-saved parent document, independently of a child's own result."""
    worker = parent["worker"]
    need(re.fullmatch("[a-f0-9]{32}", worker), "job reference")
    signature = parent["files"]["next.json"]
    need(digest(read(path/"work"/worker/"next.json")) == signature, "saved parent")
    for state in states:
        need(state["input_hash"] == signature and state["preserved"] is True,
             "child used different document")
        if "files" in state:
            need(state["files"]["u.brep"] == parent["files"]["u.brep"], "protected hash")
    return signature


def evidence(root, key, edges, plan, states, proof, missing, hashes):
    """One parent per distinct near state. No models, mesh buffers or BREP files."""
    reached = [e for e in edges if e["outcome"] != "unreached"]
    if not reached:
        return
    try:
        base = root/key
        idx = json.loads(read(base/"design-index.json"))
        need(re.fullmatch(r"design(?:-[a-f0-9]{32})?", idx["folder"]), "design reference")
        path = base/idx["folder"]
        raw = read(path/"result.json")
        need(digest(raw) == idx["hash"], "result fingerprint " + key)
        result = json.loads(raw)
        need(not result["environment"] and result["stable"] == proof
             and result["stage"] == edges[0]["design_stage"], "result identity " + key)
        hashes[key] = idx["hash"]
        saved = dict(result["steps"])
        saved.update({f"invalid{i}": s for i, s in enumerate(result["invalid"])})
        for ref in sorted({e["near"] for e in reached}):
            batch = [e for e in reached if e["near"] == ref]
            parent = batch[0]["parent"]
            children = [ref] + [e["step"] for e in batch]
            for name in [parent, *children]:
                s, r = saved[name], states[name]
                need(s["p"] == plan[name]["values"] and s["edit"] == plan[name]["edit"]
                     and s["parent"] == plan[name]["parent"] and s["status"] == r["status"]
                     and s["flags"] == flags(r) and s["preserved"] is True
                     and str(bool(s.get("files"))) == r["readback"], "state proof " + key)
                if plan[name]["near"]:
                    need(s["near"] == ref and s["verdict"] == r["verdict"]
                         and s["flips"] == json.loads(r["guard_flips"])
                         and str(s["correct"]) == r["ok"], "invalid evidence " + key)
            signature = verify_parent(path, saved[parent], [saved[name] for name in children])
            for edge in batch:
                edge["parent_sha256"] = signature
    except FileNotFoundError:
        missing.append(dict(key=key, scope="result or saved parent", unchecked=[
            e["step"] for e in reached if not e["parent_sha256"]]))


def summarize_design(v, plan, states, edges, failures):
    start = states["start"]
    near = [states[key] for key in sorted({e["near"] for e in edges})]
    reached = [e for e in edges if e["outcome"] != "unreached"]
    outcomes = [e["outcome"] for e in edges]
    compiled = start["status"] != "unreached"
    saved = start["readback"] == "True"
    initial = start["status"] == "ok"
    valid = not failures
    final = valid and all(x == "rejected" for x in outcomes)
    for column, val in (("compiled", compiled), ("cad", saved), ("initial", initial),
                        ("valid", valid), ("success", final)):
        need(v[column] == (str(val) if compiled or column in ("compiled", "success") else ""),
             v["key"] + " " + column)
    if compiled:
        stage = start["status"] if not initial else "edit" if not valid else "pass" if final else "invalid"
        need(v["stage"] == stage, "earliest stage " + v["key"])
    else:
        need(all(states[s]["status"] == "unreached" for s in plan), "partial uncompiled submission")
    item = dict(**{k: v[k] for k in META}, stage=v["stage"], compiled=compiled, first_saved=saved,
                initial=initial, valid=valid, final=final,
                near_assigned=len(near), near_reached=sum(s["status"] not in MISSING for s in near),
                near_unreached=sum(s["status"] in MISSING for s in near),
                near_guard_rejection=sum(s["status"] == "guard" for s in near),
                near_preserved=sum(s["preserved"] == "True" for s in near),
                near_parent_verified=len({e["near"] for e in reached if e["parent_sha256"]}),
                near_meets_design=sum(s["status"] == "ok" for s in near),
                near_equality_reached=len({e["near"] for e in edges if e["near_equality"]
                                            and e["near_status"] not in MISSING}),
                invalid_assigned=len(edges), invalid_reached=len(reached),
                invalid_unreached=outcomes.count("unreached"),
                invalid_blocked=sum(e["status"] == "blocked" for e in edges),
                invalid_rejected=outcomes.count("rejected"), invalid_accepted=outcomes.count("accepted"),
                invalid_other=outcomes.count("other"), invalid_flipped=sum(bool(e["flipped"]) for e in reached),
                invalid_preserved=sum(e["preserved"] == "True" for e in reached),
                invalid_parent_verified=sum(bool(e["parent_sha256"]) for e in reached),
                invalid_equality_assigned=sum(e["equality"] for e in edges),
                invalid_equality_reached=sum(e["equality"] for e in reached),
                invalid_non_strict_acceptance=sum(e["non_strict_at_equality"] and e["outcome"] == "accepted"
                                                  for e in reached),
                invalid_equality_accepted=sum(e["equality"] and e["outcome"] == "accepted" for e in reached))
    need(all(item[k] == int(v[k]) for k in CHECKS), "trial counts " + v["key"])
    return item


def totals(rows, **identity):
    counts = {f: sum(r[f] for r in rows) for f in rows[0] if f.startswith(("invalid_", "near_"))}
    stages = {f: sum(r[f] for r in rows) for f in STEPS}
    funnel = dict(**identity, assigned=len(rows), **stages,
                  before_assembly=len(rows)-stages["compiled"],
                  assembly_to_save=stages["compiled"]-stages["first_saved"],
                  save_to_initial=stages["first_saved"]-stages["initial"],
                  initial_to_valid=stages["initial"]-stages["valid"],
                  valid_to_final=stages["valid"]-stages["final"])
    accepted = [r for r in rows if r["invalid_accepted"]]
    boundary = dict(**identity, designs_assigned=sum(bool(r["invalid_assigned"]) for r in rows),
                    designs_reached=sum(bool(r["invalid_reached"]) for r in rows),
                    designs_with_acceptance=len(accepted),
                    accepted_after_valid=sum(r["valid"] for r in accepted),
                    accepted_after_initial_failure=sum(r["stage"] == "initial" for r in accepted),
                    edits_accepted_after_valid=sum(r["invalid_accepted"] for r in accepted if r["valid"]),
                    edits_accepted_after_initial_failure=sum(r["invalid_accepted"] for r in accepted
                                                             if r["stage"] == "initial"),
                    **counts)
    return funnel, boundary


def audit(source):
    files, missing, hashes = {}, [], {}

    def table(name):
        raw = read(source/"review"/(name+".csv"))
        files[name+".csv"] = digest(raw)
        return list(csv.DictReader(io.StringIO(raw.decode("utf-8-sig"))))

    raw = read(source/"freeze"/"prepared.json")
    need(digest(raw) == FREEZE, "preparation fingerprint")
    frozen = json.loads(raw)
    tasks = frozen["tasks"]
    primary = source/"runs"/frozen["id"]/"primary"
    verdicts = index(table("verdicts"), "key")
    edits = index(table("edits"), "key", "step")
    pairs = index(table("paired"), "group", "seed")
    repeats = index(table("replay"), "key")
    baseline = index(table("funnel"), "cohort", "arm")
    performance = index(table("performance"), "cohort", "arm")
    designs, edges = [], []
    for group, cases in tasks["pairs"].items():
        cohort = "old" if group in OLD else "new"
        for seed in ("101", "202", "303"):
            pair = pairs.pop((group, seed))
            need(pair["cohort"] == cohort, "cohort")
            for arm in "ABCD":
                both = True
                for side, case in zip("ab", cases, strict=True):
                    key = f"{group}-{seed}-{arm}{side}"
                    v, replay = verdicts.pop((key,)), repeats.pop((key,))
                    need((v["group"], v["cohort"], v["seed"], v["arm"], v["side"], v["case"])
                         == (group, cohort, seed, arm, side, case), "design identity")
                    need(v["success"] == pair[arm+side] == replay["primary_pass"] == replay["replay_pass"]
                         and v["stage"] == replay["primary"] == replay["replay"]
                         and replay["design"] == replay["replay_design"], "prior tables " + key)
                    plan = schedule(tasks, case)
                    states = {step: edits.pop((key, step)) for step in plan}
                    failures = verify_edits(v, plan, states)
                    meta = {k: v[k] for k in META}
                    trials = list(boundary_rows(meta, plan, states))
                    for edge in trials:
                        edge.update(parent_sha256="", design_stage=v["stage"])
                    evidence(primary, key, trials, plan, states, replay["design"], missing, hashes)
                    item = summarize_design(v, plan, states, trials, failures)
                    designs.append(item)
                    edges.extend(trials)
                    both &= item["final"]
                need(str(both) == pair[arm], "paired outcome")
    need(not (verdicts or edits or pairs or repeats) and len(designs) == 288, "key coverage")
    funnels, counts = [], []
    for cohort in ("old", "new", "all"):
        for arm in "ABCD":
            selected = [r for r in designs if r["arm"] == arm and cohort in ("all", r["cohort"])]
            funnel, trial = totals(selected, cohort=cohort, arm=arm)
            base = baseline.pop((cohort, arm))
            need(all(funnel[f] == int(base[f]) for f in ("assigned", *STEPS)), "funnel")
            if cohort != "all":
                prior = performance.pop((cohort, arm))
                need(int(prior["individual"]) == funnel["final"] and
                     all(trial[f] == int(prior[f]) for f in CHECKS), "performance")
            funnels.append(funnel)
            counts.append(trial)
    need(not baseline and not performance, "extra aggregate rows")
    aggregate = {}
    for group in ("old", "new", "all", *RULES):
        selected = [r for r in designs if group in ("all", r["cohort"], r["group"])]
        funnel, trials = totals(selected)
        aggregate[group] = dict(funnel=funnel, boundaries=trials)
    summary = dict(input_hashes=files, freeze=FREEZE, primary_results=hashes,
                   missing=missing, aggregates=aggregate,
                   acceptance_by_design={r["key"]: r["invalid_accepted"] for r in designs
                                         if r["invalid_accepted"]})
    tables = dict(designs=designs, funnel=funnels, boundary_counts=counts, boundaries=edges,
                  accepted=[e for e in edges if e["outcome"] == "accepted"])
    return summary, tables


def run(source, output):
    """Write only into a new or empty directory, outside the study 09 input tree."""
    source, output = plain(source), plain(output)
    need(source.is_dir() and not output.is_relative_to(source), "input/output overlap")
    if output.exists():
        need(output.is_dir() and not any(output.iterdir()), "output must be empty")
    summary, tables = audit(source)
    output.mkdir(exist_ok=True, mode=0o700)
    for name, rows in tables.items():
        with (output/(name+".csv")).open("x", encoding="utf-8-sig", newline="") as out:
            writer = csv.DictWriter(out, fieldnames=(rows or tables["boundaries"])[0])
            writer.writeheader()
            for row in rows:
                writer.writerow({k: json.dumps(x, ensure_ascii=False, separators=(",", ":"))
                                 if isinstance(x, (dict, list)) else x for k, x in row.items()})
    with (output/"summary.json").open("x", encoding="utf-8") as out:
        json.dump(summary, out, ensure_ascii=False, indent=2)
        out.write("\n")
    return summary


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    print(json.dumps(run(args.source, args.output)["aggregates"], indent=2))
