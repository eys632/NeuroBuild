"""Read-only post hoc joins of the two study 09 result sets.

This tool checks existing scores and annotations. It never classifies geometry
or changes a verdict. Submission identity is the source ledger plus slot key,
not a hash of generated text, an identical solid or a measured coordinate.
"""
import argparse
from collections import Counter
import csv
from hashlib import sha256
import io
import json
from pathlib import Path
import re

ROOT = Path(__file__).resolve().parents[2]
LAB = ROOT / "runtime" / "foundations"
REF, CENTER = "기준면·방향·원점", "중심·경계·반폭"
PREP = "8b93f05a31beb0823b7f311e6eb2d8239aacb5510089d7f09ec5b304166eff28"
PHASE1 = "f3cbec1ba2c9e0289afa6ce5764cd8241de9c03ec24c30fb7c380c0664929896"
PHASE2 = "3873dd3f794e7ecc00cb965e6272b0010e2777f9a215649aa64f4cb9e78c9c78"
ORIGINAL = "a59d304a572c09d419a3804c1dc3590745540213ab872b74f22659dcc0614d58"
SUPPLEMENT = "bc0e721a1f4e37d27b42463bdc80fc536590f47314a24938fce78648659c0bad"


def check(ok, detail):
    if not ok:
        raise ValueError("history audit " + detail)


def digest(raw):
    return sha256(raw).hexdigest()


def fingerprint(value, sort=False):
    return digest(json.dumps(value, sort_keys=sort, ensure_ascii=False, allow_nan=False,
                             separators=(",", ":")).encode())


def index(rows, key="key"):
    out = {}
    for r in rows:
        check(r[key] and r[key] not in out, "empty or duplicate " + key)
        out[r[key]] = r
    return out


def checked(path):
    check(path.is_absolute() and path.is_relative_to(ROOT) and ".." not in path.parts
          and not any(p.is_symlink() for p in (*reversed(path.parents), path)), "unsafe path")
    return path


class Inputs:
    """Check a small selection against existing manifests. Never walk their file lists."""
    def __init__(self):
        self.hashes = {}
        self.missing = []
        self.old = LAB / "09"
        frozen = json.loads(self.read(self.old/"freeze/prepared.json", PREP))
        ident = frozen["id"]
        check(re.fullmatch(r"s09-[0-9]{8}-p[0-9]+", ident), "run ID")
        self.original = self.old/"runs"/ident
        self.one = LAB/"09b"/ident.replace("s09-", "s09b-")
        self.two = self.one/"phase2"
        self.first = self.manifest(self.one/"files.sha256", PHASE1)
        self.second = self.manifest(self.two/"evidence.sha256", PHASE2)
        verified = self.phase1("verification.json")
        check(verified["prep"] == ident and verified["phase"] == self.one.name, "run linkage")
        self.old_sha = verified["source"]
        self.read(ROOT/"experiments/foundation09b/initial09b.py", self.first["experiments/foundation09b/initial09b.py"])

    def read(self, path, expected=None):
        path = checked(path)
        check(path.stat().st_size <= 2_000_000 and path.is_file(), "unexpected file " + path.name)
        raw = path.read_bytes()
        value = digest(raw)
        check(expected is None or value == expected, "digest " + path.name)
        self.hashes[str(path.relative_to(ROOT))] = value
        return raw

    def manifest(self, path, pin):
        refs = {}
        for line in self.read(path, pin).decode().splitlines():
            stamp, key = line.split("  ", 1)
            check(key not in refs, "duplicate manifest key")
            refs[key] = stamp
        return refs

    def data(self, path, pin):
        raw = self.read(path, pin)
        if path.suffix == ".csv":
            return list(csv.DictReader(io.StringIO(raw.decode("utf-8-sig"))))
        return json.loads(raw)

    def phase1(self, key):
        path = self.one/key
        return self.data(path, self.first[str(path.relative_to(ROOT))])

    def phase2(self, key):
        return self.data(self.two/key, self.second[key])

    def prior(self, name):
        return self.data(self.old/name, self.old_sha[name])

    def summaries(self):
        base = json.loads(self.read(self.original/"primary/summary.json"))
        add = self.phase2("primary/summary.json")
        for doc, expected in ((base, ORIGINAL), (add, SUPPLEMENT)):
            stable = [{k: v for k, v in row.items() if not k.endswith("_seconds")} for row in doc["rows"]]
            check(fingerprint(stable) == doc["stable"] == expected, "stable verdicts")
        return index(base["rows"]), index(add["rows"])

    def ledger(self, extra=False):
        key = "collector/checkpoint.json"
        old_key = str((self.original/key).relative_to(self.old))
        record = self.phase2(key) if extra else self.prior(old_key)
        check(fingerprint(record["data"]) == record["sha256"], "ledger seal")
        slots = record["data"]["slots"]
        return index([dict(r, slot=i) for i, r in enumerate(slots, 1)])

    def proof(self, row, extra=False):
        """Validate saved evidence hashes, without opening solids or calling graders."""
        base = (self.two if extra else self.original)/"primary"/row["key"]/"design"
        def load(name):
            path = base/name
            if extra:
                return self.phase2(str(path.relative_to(self.two)))
            return self.data(path, None)
        try:
            result = load("result.json")
            submitted = load("submission.json")
        except FileNotFoundError:
            self.missing.append(row["key"])
            return None
        decision = {k: result[k] for k in ("syntax", "types", "cad", "initial", "valid", "invalid_ok",
                                          "success", "stage", "first", "reason")}
        value = fingerprint([row["case"], submitted, decision, result["evidence"]], sort=True)
        check(result["stable"] == row["proof"] == value and result["stage"] == row["stage"]
              and result["success"] == row["success"], "saved proof " + row["key"])
        return result


def attach_old(src, base):
    verdicts = index(src.prior("review/verdicts.csv"))
    requests = index(src.prior("review/requests.csv"))
    slots = src.ledger()
    check(len(slots) == 396 and requests.keys() == slots.keys() and len(base) == 288
          and base.keys() == verdicts.keys(), "primary coverage")
    for key, s in slots.items():
        r = requests[key]
        check(s["state"] == r["state"] and s["slot"] == int(r["slot"])
              and s.get("receipt", "") == r["receipt_sha"] and s.get("request", "") == r["request_sha"],
              "original receipt " + key)
    edits = src.prior("review/edits.csv")
    starts = index(r for r in edits if r["step"] == "start")
    misaccepted = {}
    for r in edits:
        if r["verdict"] == "accepted":
            misaccepted.setdefault(r["key"], []).append(r["step"])
    check(starts.keys() == base.keys(), "start coverage")
    selected = {}
    for key, r in verdicts.items():
        if r["cohort"] != "new":
            continue
        v, start = base[key], starts[key]
        for f in ("arm", "side", "cohort", "group", "case", "seed"):
            check(r[f] == str(v[f]) == start[f], "design fields " + key)
        prefix = r["group"]+"-"+r["seed"]+"-"
        arm, side = r["arm"], r["side"]
        expected_r = "" if arm == "A" else prefix+("BR" if arm == "B" else "CR")+side
        expected_g = prefix+("D" if arm == "D" else "A"+side if arm == "A" else arm+"G"+side)
        check(key == prefix+arm+side and (v["r_key"] or "") == r["R"] == expected_r
              and v["g_key"] == r["G"] == expected_g, "role " + key)
        check(v["stage"] == r["stage"] and str(v["success"]) == r["success"]
              and v["success"] == (r["stage"] == "pass")
              and (r["cad"] == "True") == (start["readback"] == "True")
              and (r["initial"] == "True") == (start["ok"] == "True")
              and (r["compiled"] == "True") == bool(v.get("proof")), "verdict " + key)
        req = slots[r["G"]]
        check(req["state"] == ("skipped" if r["stage"] == "definition" else "received"), "G " + key)
        check(len(misaccepted.get(key, [])) == int(r["invalid_accepted"]), "invalid edit count")
        selected[key] = dict(r, g_receipt=req.get("receipt", ""), first_differences=int(start["differences"]),
                             accepted_steps="|".join(misaccepted.get(key, [])),
                             r_receipt=slots[r["R"]]["receipt"] if r["R"] else "")
    check(len(selected) == 144, "new cohort")
    return selected, slots


def annotation(tags):
    terms = tags.split("|")
    check(all(terms) and len(set(terms)) == len(terms), "duplicate or empty label")
    return dict(reference=REF in terms, center=CENTER in terms, intersection=REF in terms and CENTER in terms,
                union=REF in terms or CENTER in terms, multiple=len(terms) > 1)


def summarize_tags(rows):
    grouped = {}
    for key in ("reference", "center", "intersection", "union", "multiple", "all"):
        subset = [r for r in rows if key == "all" or r[key]]
        counts = Counter(r["G"] for r in subset)
        grouped[key] = dict(n=len(subset), by_arm=dict(Counter(r["arm"] for r in subset)),
                            by_group=dict(Counter(r["group"] for r in subset)),
                            distinct_g=len(counts), g_reused=sum(n-1 for n in counts.values()),
                            shared_c_d_r=sum(n-1 for n in Counter(r["R"] for r in subset if r["R"]).values()))
    check(grouped["union"]["n"] == grouped["reference"]["n"]+grouped["center"]["n"]
          - grouped["intersection"]["n"], "set arithmetic")
    return grouped


def initial_losses(src, selected, base):
    records = index(src.phase1("initial/cases.csv"))
    summary = src.phase1("initial/summary.json")
    errors = src.phase1("initial/errors.csv")
    failed = Counter(r["key"] for r in errors)
    unavailable = Counter(r["key"] for r in errors if not r["delta"])
    check(len({(r["key"], r["position"]) for r in errors}) == len(errors)
          and failed.keys() == records.keys(), "measurement references")
    losses = {k for k, r in selected.items() if r["cad"] == "True" and r["initial"] == "False"}
    check(losses == records.keys() == {k for k, r in selected.items() if r["stage"] == "initial"},
          "saved then failed")
    counts = Counter(selected[k]["G"] for k in losses)
    shared = Counter(selected[k]["R"] for k in losses if selected[k]["R"])
    rows = []
    for key, data in records.items():
        row = selected[key]
        check(int(data["failed"]) == row["first_differences"] == failed[key]
              and int(data["unavailable"]) == unavailable[key], "measurement failures " + key)
        check(row["first"] == "start" and all(row[f] == data[f] for f in
              ("arm", "side", "group", "case", "seed")), "annotation linkage")
        proof = src.proof(base[key])
        if proof:
            obs = proof["evidence"]["states"]["start"]
            check(obs["input_hash"] == data["document_sha256"] and obs["observation"] == data["observation_sha256"]
                  and obs["status"] == "initial", "annotation proof " + key)
        rows.append(dict(data, **annotation(data["tags"]), G=row["G"], R=row["R"],
                         g_receipt=row["g_receipt"], r_receipt=row["r_receipt"],
                         rows_per_g=counts[row["G"]], rows_per_r=shared[row["R"]],
                         proof_checked=bool(proof)))
    tags = summarize_tags(rows)
    tags["checks"] = dict(total=sum(int(r["checks"]) for r in rows), failed=len(errors),
                          no_numeric_delta=sum(unavailable.values()))
    check(summary["cases"] == len(rows) and summary["tags"][REF] == tags["reference"]["n"]
          and summary["tags"][CENTER] == tags["center"]["n"] and summary["overlap"] == tags["multiple"]["n"]
          and summary["groups"] == tags["all"]["by_group"], "annotation totals")
    return rows, tags


def supplementary(src, base, old_slots, extra):
    slots = src.ledger(extra=True)
    decisions = index(src.phase1("offline/decisions.json"))
    budget = src.phase1("offline/budget.json")
    calls = index(src.phase2("calls.json"))
    replies = src.phase2("answers.json")
    replays = index(src.phase2("reproduction.csv"))
    check(list(slots) == list(calls) == [t["key"] for t in budget["targets"]]
          == [k for k, v in decisions.items() if v["decision"] == "new"]
          and len(extra) == len(slots) == budget["bg_limit"] and extra.keys() == replies.keys() == replays.keys(),
          "supplementary coverage")
    for key, d in decisions.items():
        old, first = old_slots[key], old_slots[d["br_key"]]
        check(d["slot"] == old["slot"] and first["receipt"] == d["br_receipt_sha"]
              and first["request"] == d["br_request_sha"]
              and (old["state"] == "received") == (d["decision"] == "retained"), "first response")
    for t in budget["targets"]:
        bg = t["key"]
        slot, call = slots[bg], calls[bg]
        key = bg[:-2]+bg[-1]
        v, prev = extra[key], base[key]
        check(prev["stage"] == "definition" and not prev["success"] and old_slots[bg]["state"] == "skipped"
              and all(prev[k] == v[k] for k in ("key","case","arm","group","cohort","side","seed","r_key","g_key"))
              and bg == v["g_key"] and v["r_key"] == t["br_key"], "replacement " + bg)
        check(slot["state"] == "received" and slot["request"] == t["sha256"] == call["request"]
              and digest(replies[key]["first"].encode()) == t["first_sha"] == decisions[bg]["first_sha"]
              and digest(replies[key]["geometry"].encode()) == call["content_sha"], "answer linkage " + bg)
        check(replays[key]["stage"] == v["stage"] and replays[key]["passed"] == str(v["success"])
              and replays[key]["metrics"] == replays[key]["equal"], "repeat " + bg)
    return slots, decisions, replies


def observation(sent, executable, saved):
    check(not saved or executable, "measured without executable")
    check(not executable or sent, "executable without response")
    if not sent:
        return "G_not_sent"
    if not executable:
        return "G_not_executable"
    return "measured" if saved else "not_measured"


def row_detail(src, old, master, decision, slot, reply):
    key = old["key"]
    stage = master["stage"]
    sent = bool(slot)
    executable = bool(master.get("proof"))
    fresh = decision == "new"
    saved, initial, valid = (old[k] == "True" for k in ("cad", "initial", "valid"))
    first, reason = old["first"], old["reason"]
    if fresh:
        check(old["stage"] == "definition" and sent and master["g_key"] == old["G"], "fresh assignment")
        if executable:
            result = src.proof(master, extra=True)
            check(result is not None, "missing supplementary evidence " + key)
            saved, initial, valid = result["cad"], result["initial"], result["valid"]
            first, reason = result["first"] or "", result["reason"] or ""
        else:
            first, reason = "", stage
            if stage == "syntax":
                try:
                    json.loads(reply["geometry"])
                except json.JSONDecodeError as exc:
                    reason = "JSON " + str(exc)
    status = observation(sent, executable, saved)
    check(master["success"] == (stage == "pass") and (stage != "initial" or saved and not initial),
          "outcome " + key)
    return dict(source_key=key, group=old["group"], case=old["case"], side=old["side"], seed=old["seed"],
                arm="A" if old["arm"] == "A" else "B_prime", decision=decision,
                g_source="none" if not sent else "09b" if fresh else "09",
                r_source="09" if old["R"] else "none", G=old["G"], R=old["R"],
                g_receipt=slot, r_receipt=old["r_receipt"], original_stage=old["stage"],
                stage=stage, success=master["success"], first=first, reason=reason, observation=status,
                invalid_steps=old["accepted_steps"] if not fresh else "",
                initial_pass=initial, valid_pass=valid, invalid_accepted=master["counts"].get("invalid_accepted", 0))


def ab_rows(src, selected, base, extra, tagged, old_slots):
    slots, decisions, replies = supplementary(src, base, old_slots, extra)
    compare = index(s for s in src.phase2("comparison/sides.csv") if s["cohort"] == "new")
    rows, paired = [], []
    for code, ref in sorted(compare.items()):
        p = dict(assignment=code, group=ref["group"], seed=ref["seed"], side=ref["side"])
        for a in ("A", "B"):
            key = code[:-1]+a+code[-1]
            old = selected[key]
            check(old["G"] == base[key]["g_key"] and old["stage"] == ref[a+"_stage"]
                  and old["success"] == ref[a], "historical comparison " + code)
            rule = decisions[old["G"]] if a == "B" else None
            how = rule["decision"] if rule else "direct"
            if rule:
                check(ref["decision"] == how and ref["BG_key"] == old["G"], "decision " + key)
            changed = how == "new"
            receipt = slots[old["G"]]["receipt"] if changed else old["g_receipt"]
            item = row_detail(src, old, (extra if changed else base)[key], how, receipt, replies.get(key))
            arm = item["arm"]
            check(item["stage"] == ref[arm+"_stage"] and str(item["success"]) == ref[arm], "joined score " + code)
            item.update(assignment=code, rejection_flags="|".join(rule["flags"]) if not receipt else "",
                        old_tags=tagged[key]["tags"] if key in tagged and not changed else "")
            rows.append(item)
            p[arm] = item["success"]
            p[arm+"_stage"] = item["stage"]
        p.update(B=ref["B"] == "True", B_prime_source=item["g_source"])
        paired.append(p)
    check(len(rows) == 72 and len(index(rows, "source_key")) == 72, "matched cohort")
    return rows, paired


def contrast(items):
    bins = Counter((r["A"], r["B_prime"]) for r in items)
    return dict(n=len(items), both=bins[True, True], A_only=bins[True, False], B_prime_only=bins[False, True],
                neither=bins[False, False], A=sum(r["A"] for r in items), B_prime=sum(r["B_prime"] for r in items))


def compare_pairs(items):
    sides = {}
    for r in items:
        key = (r["group"], r["seed"])
        bucket = sides.setdefault(key, {})
        check(r["side"] not in bucket, "duplicate pair member")
        bucket[r["side"]] = r
    pairs = []
    for (group, seed), parts in sorted(sides.items()):
        check(set(parts) == {"a", "b"}, "missing pair member")
        pairs.append(dict(group=group, seed=seed, **{arm: all(r[arm] for r in parts.values())
                                                   for arm in ("A", "B", "B_prime")}))
    return pairs


def sharing(selected, losses):
    pairs = {}
    for key, r in selected.items():
        if r["arm"] != "D":
            continue
        c = selected[key[:-2]+"C"+r["side"]]
        check(c["R"] == r["R"] and c["r_receipt"] == r["r_receipt"], "shared R")
        row = pairs.setdefault(r["G"], dict(G=r["G"], g_receipt=r["g_receipt"]))
        check(row["g_receipt"] == r["g_receipt"], "D sharing")
        side = r["side"]
        row[side+"_key"] = key
        row[side+"_shared_R"] = r["R"]
        row[side+"_stage"] = r["stage"]
        row[side+"_union"] = losses.get(key, {}).get("union", False)
    check(len(pairs) == 18 and all("a_key" in p and "b_key" in p for p in pairs.values()), "D pairs")
    return list(pairs.values())


def audit():
    src = Inputs()
    base, extra = src.summaries()
    selected, slots = attach_old(src, base)
    losses, tag_summary = initial_losses(src, selected, base)
    tagged = index(losses)
    rows, sides = ab_rows(src, selected, base, extra, tagged, slots)
    pairs = compare_pairs(sides)
    d = sharing(selected, tagged)
    details = {}
    for arm in ("A", "B_prime"):
        items = [r for r in rows if r["arm"] == arm]
        details[arm] = dict(stages=dict(Counter(r["stage"] for r in items)),
                            observation=dict(Counter(r["observation"] for r in items)),
                            decision=dict(Counter(r["decision"] for r in items)),
                            first_saved=sum(r["observation"] == "measured" for r in items),
                            initial_pass=sum(r["initial_pass"] for r in items),
                            valid_pass=sum(r["valid_pass"] for r in items),
                            old_tagged=sum(bool(r["old_tags"]) for r in items),
                            submitted_g=sum(bool(r["g_receipt"]) for r in items),
                            reused_br=sum(bool(r["r_receipt"]) for r in items))
    summary = dict(original_initial=tag_summary, additional_by_cohort=dict(Counter(r["cohort"] for r in extra.values())),
                   D=dict(rows=2*len(d), shared_g=len(d), shared_r_with_c=2*len(d)),
                   new=details, sides=contrast(sides), pairs=contrast(pairs),
                   without_pad=dict(sides=contrast([r for r in sides if r["group"] != "pad"]),
                                    pairs=contrast([r for r in pairs if r["group"] != "pad"])),
                   missing_proof=src.missing, files_checked=len(src.hashes))
    tables = dict(original_initial=losses, shared_D=d, new_A_B_prime=rows, aligned=sides, paired=pairs,
                  inputs=[dict(path=k, sha256=v) for k,v in sorted(src.hashes.items())])
    return summary, tables


def run(output):
    target = checked(Path(output))
    check(target.is_relative_to(LAB/"10") and not target.exists(), "require fresh study 10 output")
    summary, tables = audit()
    target.mkdir(mode=0o700)
    for name, rows in tables.items():
        with (target/(name+".csv")).open("x", encoding="utf-8-sig", newline="") as stream:
            writer = csv.DictWriter(stream, fieldnames=list(rows[0]))
            writer.writeheader()
            writer.writerows(rows)
    with (target/"summary.json").open("x", encoding="utf-8") as stream:
        json.dump(summary, stream, ensure_ascii=False, indent=2)
        stream.write("\n")
    return summary


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    print(json.dumps(run(parser.parse_args().output), ensure_ascii=False, indent=2))
