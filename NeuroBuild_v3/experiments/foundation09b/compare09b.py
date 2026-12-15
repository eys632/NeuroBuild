"""Offline stage 2 reporting. B_prime keeps every original B result except the sealed new slots.

D charges shared R to C. D_standalone is an alternative attribution. B_prime
includes B and the supplementary BG calls. Only actual counts are additive.
The upper bound is arithmetic and is never a sixth observed arm.
"""
import argparse
import csv
from collections import Counter
from hashlib import sha256
import io
import json
import math
from pathlib import Path

ARMS = ("A", "B", "B_prime", "C", "D")
SEEDS = (101, 202, 303)
SCOPES = (("new", "all"), ("new", "outside_pad"), ("old", "all"))
MATCHES = (("A", "B"), ("A", "B_prime"), ("B", "B_prime"), ("B_prime", "C"), ("B_prime", "D"))


def require(ok, why):
    if not ok:
        raise ValueError("comparison " + why)


def index(rows, key="key"):
    result = {}
    for row in rows:
        k = row[key]
        require(k and k not in result, "missing or duplicate " + key)
        result[k] = row
    return result


def boolean(value):
    require(type(value) is bool or value in ("True", "False"), "boolean")
    return value in (True, "True")


def nonnegative(value):
    require(type(value) is not bool and math.isfinite(float(value)) and float(value) >= 0, "duration")
    return float(value)


def merge(v, entry, replacement, call):
    """Only a previously unsubmitted BG can substitute for a failed definition."""
    original = boolean(v["success"])
    fresh = entry["decision"] == "new"
    require(entry["key"] == v["G"] and entry["decision"] in ("new", "retained", "hold", "reject"),
            "decision linkage")
    retained = entry["decision"] == "retained"
    require(retained == (v["stage"] != "definition") and (retained or not original), "original result")
    require(fresh == (replacement is not None) == (call is not None), "scope")
    if not fresh:
        return original, v["stage"]
    r = replacement
    require(r["key"] == v["key"] and r["arm"] == "B" and r["g_key"] == call["key"] == v["G"]
            and r["r_key"] == v["R"] and str(r["seed"]) == v["seed"]
            and all(r[k] == v[k] for k in ("case", "side", "group", "cohort")), "replacement identity")
    require(type(r["success"]) is bool and r["success"] == (r["stage"] == "pass")
            and (call["stage"] == "ok" or not r["success"]), "replacement verdict")
    return r["success"], r["stage"]


def pairing(info, left, right):
    require((left["cohort"], left["group"], left["seed"], left["side"]) ==
            (right["cohort"], right["group"], right["seed"], "a") and right["side"] == "b", "pair")
    row = dict(info, new_slots=int(left["fresh"]) + int(right["fresh"]))
    for arm in (*ARMS, "upper"):
        row[arm] = left[arm] and right[arm]
    row["recovered"] = row["B_prime"] and not row["B"]
    return row


def score(sides, pairs, arm):
    counts = Counter(r["group"] for r in pairs if r[arm])
    return dict(individual=sum(r[arm] for r in sides), sides=len(sides),
                paired=sum(counts.values()), pairs=len(pairs), any_seed=len(counts),
                every_seed=sum(n == len(SEEDS) for n in counts.values()),
                types=len({r["group"] for r in pairs}))


def overlap(rows, left, right):
    n = Counter((r[left], r[right]) for r in rows)
    return dict(left=left, right=right, n=len(rows), both=n[True, True], left_only=n[True, False],
                right_only=n[False, True], neither=n[False, False])


def collect(paired, verdicts, requests, decisions, targets, rows, calls):
    v, req, d = map(index, (verdicts, requests, decisions))
    extra, additions = index(rows), index(calls)
    order = [t["key"] for t in targets]
    require(len(order) == 21 and list(additions) == order ==
            [r["key"] for r in decisions if r["decision"] == "new"], "sealed BG order")
    for t in targets:
        call = additions[t["key"]]
        require(int(req[t["key"]]["slot"]) == int(d[t["key"]]["slot"]) == t["slot"]
                and req[t["br_key"]]["receipt_sha"] == t["br_receipt_sha"], "slot or BR receipt")
        if call.get("request_sha"):
            require(call["request_sha"] == t["sha256"], "BG request hash")
    require(len(v) == 288 and len(req) == 396 and len(d) == 72 and len(paired) == 36, "source size")
    seen, consumed = set(), set()
    sides, pairs = [], []
    for pair in paired:
        group, seed, cohort = pair["group"], int(pair["seed"]), pair["cohort"]
        prefix = f"{group}-{seed}-"
        require(seed in SEEDS and prefix not in seen and cohort in ("old", "new"), "pair identity")
        seen.add(prefix)
        info = dict(cohort=cohort, group=group, seed=seed)
        for side in "ab":
            item = dict(info, side=side, key=prefix+side)
            for arm in "ABCD":
                r = v[prefix+arm+side]
                require(r["arm"] == arm and r["side"] == side and r["cohort"] == cohort
                        and r["group"] == group and int(r["seed"]) == seed
                        and r["case"] == item.setdefault("case", r["case"]), "source identity")
                g = prefix + (arm+side if arm == "A" else "D" if arm == "D" else arm+"G"+side)
                br = "" if arm == "A" else prefix+("BR" if arm == "B" else "CR")+side
                require(r["G"] == g and r["R"] == br, "request linkage")
                consumed.add(g)
                if br:
                    consumed.add(br)
                item[arm] = boolean(r["success"])
                item[arm+"_stage"] = r["stage"]
                require(item[arm] == boolean(pair[arm+side]) == (r["stage"] == "pass"), "source score")
                if arm == "B":
                    assignment = d[g]
                    item["decision"] = assignment["decision"]
                    item["fresh"] = item["decision"] == "new"
                    item["new_slots"] = int(item["fresh"])
                    retained = item["decision"] == "retained"
                    require((req[g]["state"] == ("received" if retained else "skipped"))
                            and int(req[g]["calls"]) == int(retained), "original BG")
                    item["B_prime"], item["B_prime_stage"] = merge(
                        r, assignment, extra.pop(r["key"], None), additions.get(g))
                    item["upper"] = item["B"] or item["fresh"]
                    item["recovered"] = item["B_prime"] and not item["B"]
                    item["BG_key"] = g
            sides.append(item)
        joint = pairing(info, *sides[-2:])
        require(all(joint[a] == boolean(pair[a]) for a in "ABCD"), "source pair")
        pairs.append(joint)
    require(not extra and consumed == req.keys(), "unlinked record")
    return sides, pairs


def cost(calls, rows):
    sent = [r for r in calls if int(r.get("calls", 1))]
    known = [r for r in sent if r.get("tokens_known", True) not in (False, "False")
             and r["prompt"] not in (None, "") and r["output"] not in (None, "")]
    def tokens(name):
        values = [int(r[name]) for r in known]
        require(all(i >= 0 for i in values), "tokens")
        return sum(values)
    latencies = [nonnegative(r["seconds"]) for r in sent if r["seconds"] not in (None, "")]
    return dict(calls=len(sent), input_tokens=tokens("prompt"), output_tokens=tokens("output"),
                tokens_unknown=len(sent)-len(known), seconds=math.fsum(latencies),
                seconds_unknown=len(sent)-len(latencies),
                cad_seconds=math.fsum(nonnegative(r["cad_seconds"]) for r in rows),
                diagnostic_seconds=math.fsum(nonnegative(r["diagnostic_seconds"]) for r in rows))


def costs(groups, verdicts, requests, rows, calls):
    req = [r for r in requests if r["group"] in groups]
    original = [r for r in verdicts if r["group"] in groups]
    added = [r for r in rows if r["group"] in groups]
    keys = {r["g_key"] for r in added}
    new = [r for r in calls if r["key"] in keys]
    out = {}
    for arm in "ABCD":
        records = [r for r in req if r["role"].startswith(arm)]
        designs = [r for r in original if r["arm"] == arm]
        out[arm] = cost(records, designs)
        if arm == "B":
            require(all(not nonnegative(r[f]) for r in designs if r["G"] in keys
                        for f in ("cad_seconds", "diagnostic_seconds")), "prior BG cost")
            out["B_prime"] = cost(records + new, designs + added)
        if arm == "D":
            out["D_standalone"] = cost(records + [r for r in req if r["role"].startswith("CR")], designs)
    out["added"] = cost(new, added)
    out["actual"] = cost(req + new, original + added)
    return out


def analyze(paired, verdicts, requests, decisions, budget, bounds, rows, calls):
    require(budget["bg_limit"] == 21 and budget["br_limit"] == budget["retries"] == 0, "budget")
    sides, pairs = collect(paired, verdicts, requests, decisions, budget["targets"], rows, calls)
    tables = dict(sides=sides, pairs=pairs, conditions=[], families=[], seeds=[], overlap=[],
                  costs=[], stages=[], extra=[])
    summary = dict(scopes=[], extra_stages=dict(Counter(r["stage"] for r in rows)),
                   call_stages=dict(Counter(r["stage"] for r in calls)))
    extras, by_call = index(rows), index(calls)
    for r in sides:
        if r["fresh"]:
            design = extras[r["key"][:-1]+"B"+r["side"]]
            call = by_call[r["BG_key"]]
            tables["extra"].append(dict(**r, call_stage=call["stage"], **cost([call], [design])))
    for cohort, label in SCOPES:
        identity = dict(cohort=cohort, scope=label)
        def subset(data):
            return [r for r in data if r["cohort"] == cohort and (label == "all" or r["group"] != "pad")]
        ss, pp = subset(sides), subset(pairs)
        groups = sorted({r["group"] for r in pp})
        require(len(groups) == (6 if label == "all" else 5) and len(pp) == 3*len(groups), "denominator")
        scores = {a: score(ss, pp, a) for a in ARMS}
        upper = score(ss, pp, "upper")
        prior, = [r for r in bounds if all(r[k] == v for k, v in identity.items())]
        for arm in ("A", "B", "upper"):
            result = upper if arm == "upper" else scores[arm]
            require(all(result[metric] == int(prior[arm+"_"+suffix]) for metric, suffix in
                        [("individual","side"), ("paired","both"), ("any_seed","any"), ("every_seed","every")]),
                    "stage 1 bounds")
        require(sum(r["fresh"] for r in ss) == int(prior["new"]), "eligibility count")
        for arm, values in scores.items():
            tables["conditions"].append(dict(**identity, arm=arm, **values))
            for stage, n in sorted(Counter(r[arm+"_stage"] for r in ss).items()):
                tables["stages"].append(dict(**identity, arm=arm, stage=stage, count=n))
        if label == "all":
            for group in groups:
                sf = [r for r in ss if r["group"] == group]
                pf = [r for r in pp if r["group"] == group]
                for arm in ARMS:
                    tables["families"].append(dict(cohort=cohort, group=group, arm=arm,
                        **score(sf, pf, arm), seeds="|".join(str(r["seed"]) for r in pf if r[arm]),
                        a=sum(r[arm] for r in sf if r["side"] == "a"),
                        b=sum(r[arm] for r in sf if r["side"] == "b")))
        for seed in SEEDS:
            for arm in ARMS:
                tables["seeds"].append(dict(**identity, seed=seed, arm=arm,
                    individual=sum(r[arm] for r in ss if r["seed"] == seed), sides=2*len(groups),
                    paired=sum(r[arm] for r in pp if r["seed"] == seed), pairs=len(groups)))
        contrasts = []
        for metric, data in (("individual", ss), ("paired", pp)):
            for subset_name, data_slice in (("all", data), ("with_added", [r for r in data if r["new_slots"]])):
                for left, right in MATCHES:
                    contrasts.append(dict(**identity, metric=metric, subset=subset_name,
                                          **overlap(data_slice, left, right)))
        tables["overlap"].extend(contrasts)
        charge = costs(groups, verdicts, requests, rows, calls)
        tables["costs"].extend(dict(**identity, charge=k, **v) for k, v in charge.items())
        summary["scopes"].append(dict(**identity, arms=scores, upper=upper, costs=charge,
            recovered=[r["key"] for r in ss if r["recovered"]],
            recovered_pairs=[r["group"]+"-"+str(r["seed"]) for r in pp if r["recovered"]],
            comparison=[r for r in contrasts if (r["left"],r["right"]) == ("A","B_prime")]))
    combined = costs({r["group"] for r in pairs}, verdicts, requests, rows, calls)
    tables["costs"].extend(dict(cohort="all", scope="all", charge=k, **v) for k, v in combined.items())
    summary["costs"] = combined
    return summary, tables


def run(root):
    root = Path(root).absolute()
    require(root.name == "phase2" and ".." not in root.parts and root.is_dir(), "phase directory")
    stage1 = root.parent
    review = stage1.parent.parent/"09"/"review"
    output = root/"comparison"
    hashes = {}

    def read(path):
        require(not any(x.is_symlink() for x in (*reversed(path.parents), path))
                and path.is_file() and path.stat().st_size <= 4_000_000, "invalid input " + path.name)
        raw = path.read_bytes()
        hashes[path.parent.name+"/"+path.name] = sha256(raw).hexdigest()
        if path.suffix == ".csv":
            return list(csv.DictReader(io.StringIO(raw.decode("utf-8-sig"))))
        return json.loads(raw)

    data = analyze(read(review/"paired.csv"), read(review/"verdicts.csv"), read(review/"requests.csv"),
                   read(stage1/"offline"/"decisions.csv"), read(stage1/"offline"/"budget.json"),
                   read(stage1/"analysis"/"totals.csv"), read(root/"primary"/"summary.json")["rows"],
                   read(root/"calls.json"))
    summary, tables = data
    summary["input_sha256"] = hashes
    results = {}
    for name, rows in tables.items():
        stream = io.StringIO()
        writer = csv.DictWriter(stream, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
        results[name+".csv"] = stream.getvalue().encode("utf-8-sig")
    results["summary.json"] = (json.dumps(summary, indent=2, allow_nan=False)+"\n").encode()
    require(not output.is_symlink(), "linked output")
    output.mkdir(mode=0o700, exist_ok=True)
    require(all(p.name in results and not p.is_symlink() and p.is_file()
                and p.read_bytes() == results[p.name] for p in output.iterdir()), "existing output drift")
    for name, raw in results.items():
        path = output/name
        if not path.exists():
            with path.open("xb") as out:
                out.write(raw)
    return summary


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    args = parser.parse_args()
    print(json.dumps(run(args.root)["extra_stages"]))
