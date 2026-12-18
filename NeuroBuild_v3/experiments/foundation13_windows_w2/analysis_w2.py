"""Offline exports from a validated W2 replay. No transport or device access.

The caller admits a complete replay only after ledger, monitoring and release
checks. A technical hold has a separate descriptive entry point, even if all
288 envelopes happened to arrive. No packet, response or grade is repaired.
"""
from collections import Counter
import csv
from io import StringIO
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
W1 = HERE.with_name("foundation13_windows")
sys.path.insert(0, str(W1))
try:
    import score
    from storage import safe
finally:
    sys.path.pop(0)

require, encode, sha = score.require, score.encode, score.sha
require(Path(score.__file__).resolve() == W1 / "score.py", "unexpected scorer")
LAB = HERE.parents[1] / "runtime/foundations/13_windows_w2"
ARMS, MODES = "ABCD", ("official", "quoted", "expanded")
ORDER = "33592139408e47ff0cdcf71a68578569044513835944d00ec3c7d1f1fae33d9b"


def _prefix(replies, latency, bundle):
    """Only confirmed prefix rows. Never invent missing trials or a matched estimate."""
    n = len(replies)
    require(0 < n <= 288, "no confirmed prefix")
    plan = score.source.packets()
    require(score.source.fingerprints(plan) == ORDER, "reference order")
    records, mock = score._records(dict(list(plan.items())[:n+2]), replies, latency)
    rows = []
    for slot in score.schedule()[:n]:
        rec = records[slot["key"]]
        family, intent, arm = str(slot["family"]), slot["intent"], slot["arm"]
        targets, spec = bundle["truth"][family][intent], bundle["specs"][family]
        text = rec["text"]
        patch = score.stats.transform(text, arm)
        body = patch["body"]
        original = score.grade13.grade(text, arm, slot["axis"], targets)
        common = score.grade13.grade(text, "D", slot["axis"], targets)
        if original["format_ok"] or arm == "D":
            require(encode(original) == encode(common), "common grade drift")
        quoted = score.grade13.grade(body, arm, slot["axis"], targets)
        for grade in (original, quoted):
            grade["diagnosis"] = score.stats.diagnose(grade, targets, spec[intent])
        outcome = None
        if original["reason"] in ("syntax: unknown base", "syntax: unknown alignment"):
            outcome = ("recovered" if common["final"] else "coordinates" if common["available"]
                       else "format_or_calculation")
        usage = {k: rec.get(k) for k in ("request_sha", "response_sha", "tokens_in",
                                         "tokens_out", "latency_ms")}
        rows.append(dict(**slot, **usage, raw=text, body=body, official=original, quoted=quoted,
                         expanded=common, outcome=outcome, envelope=rec["stage"],
                         patch=patch["insertions"], status=patch["status"],
                         before=sha(text.encode()), after=sha(body.encode()), edit=spec["edit"],
                         direction="positive" if spec[intent]["offset"] > 0 else "negative",
                         floor=spec[intent]["base"] == "world.zero",
                         kind=score.stats.TYPES[(slot["family"]-1) % 4]))
    return dict(rows=rows, mock=mock, summary=None, plan_sha256=ORDER, descriptive_only=True)


def _diagnostic(row, goal, targets):
    """Labels describe raw JSON only. Offset diagnostics require measured values."""
    actual, expanded = row["official"], row["expanded"]
    obj = score.comparison._object(row["raw"])
    both = obj is not None and all(obj[k] == goal[k] for k in ("base", "align"))
    known = bool(obj and obj["base"] in score.grade13.bases("D")
                 and obj["align"] in score.grade13.aligns("D"))
    forbidden = known and (obj["base"] not in score.grade13.bases(row["arm"])
                           or obj["align"] not in score.grade13.aligns(row["arm"]))
    common = score.stats.diagnose(expanded, targets, goal)
    comparable = both and expanded["available"]
    offsets = [c["offset"] for c in expanded["states"].values()] if comparable else []
    opposite = any(v * goal["offset"] < 0 for v in offsets)
    failed = both and not expanded["final"]
    if row["envelope"] == "truncated":
        category = "generation_limit"
    elif actual["final"]:
        category = "success"
    elif not actual["format_ok"]:
        category = "menu" if forbidden and expanded["format_ok"] else "invalid_command"
    elif not actual["available"]:
        category = "calculation"
    else:
        category = "edit_loss" if actual["initial"] else "initial_position"
    return dict(category=category, known_labels=known, raw_points_match=both, menu_excluded=forbidden,
                matching_excluded=both and forbidden, matching_recovered=both and forbidden
                and expanded["final"], matching_still_failed=failed,
                official_both=both and actual["format_ok"],
                official_both_failed=both and actual["format_ok"] and not actual["final"],
                official_both_gap=failed and actual["available"] and not common["same_gap"],
                official_both_opposite=failed and actual["available"] and opposite,
                official_both_doubled=failed and actual["available"] and bool(common["doubled"]),
                matching_gap_error=failed and comparable and not common["same_gap"],
                matching_opposite_sign=failed and opposite,
                matching_doubled=failed and comparable and bool(common["doubled"]),
                matching_unavailable=failed and not comparable, common_diagnosis=common)


def _measure(row, targets):
    for name, target in targets.items():
        cells = {m: row[m]["states"][name] for m in MODES}
        out = dict(key=row["key"], state=name, **target["inputs"], expected_lo=target["lo"],
                   expected_hi=target["hi"])
        for mode, cell in cells.items():
            for key in ("base", "offset", "lo", "hi", "size", "ok", "reason"):
                out[mode+"_"+key] = cell[key]
            for end in ("lo", "hi"):
                out[mode+"_error_"+end] = (None if cell[end] is None else cell[end]-target[end])
        yield out


def _csv(rows):
    if not rows:
        # The only empty table can be the failure list of an all-pass control.
        return "key,arm,first,reason,goal\n".encode("utf-8-sig")
    stream = StringIO(newline="")
    writer = csv.DictWriter(stream, fieldnames=list(rows[0]), lineterminator="\n")
    writer.writeheader()
    for row in rows:
        # Never pass model strings into spreadsheet formula cells.
        writer.writerow({k: json.dumps(v, ensure_ascii=True, separators=(",", ":"))
                         if isinstance(v, (list, dict)) or
                         (isinstance(v, str) and v.lstrip().startswith(("=", "+", "-", "@")))
                         else v for k, v in row.items()})
    return stream.getvalue().encode("utf-8-sig")


def _pair_table(rows):
    index = {(r["family"], r["seed"], r["intent"], r["arm"]): r for r in rows}
    pairs = []
    for family in range(1, 13):
        for seed in score.stats.SEEDS:
            item = dict(family=family, seed=seed, kind=score.stats.TYPES[(family-1) % 4])
            for arm in ARMS:
                a, b = [index.get((family, seed, intent, arm)) for intent in "ab"]
                for mode in MODES:
                    item[mode+"_"+arm] = a[mode]["final"] and b[mode]["final"] if a and b else None
            pairs.append(item)
    return pairs


def _contrasts(pairs):
    groups = {"all": pairs}
    for field in ("seed", "kind", "family"):
        for value in sorted({r[field] for r in pairs}):
            groups[f"{field}:{value}"] = [r for r in pairs if r[field] == value]
    for family in range(1, 13):
        groups[f"omit:{family}"] = [r for r in pairs if r["family"] != family]
    for group, subset in groups.items():
        for mode in MODES:
            table = {a: {(r["family"], r["seed"]): r[mode+"_"+a] for r in subset} for a in ARMS}
            require(all(None not in t.values() for t in table.values()), "incomplete pair table")
            for name, comp in score.stats.compare(table).items():
                yield dict(group=group, mode=mode, comparison=name, n=len(subset),
                           **{a: sum(t.values()) for a, t in table.items()},
                           delta=comp["delta"], pp=comp["pp"], both=comp.get("both"),
                           neither=comp.get("neither"), recovered=comp.get("recovered"),
                           lost=comp.get("lost"))


def _tables(result, bundle, complete):
    rows = result["rows"]
    trials, states, common, errors, diagnostics = [], [], [], [], []
    for row in rows:
        f, i = str(row["family"]), row["intent"]
        targets, goal = bundle["truth"][f][i], bundle["specs"][f][i]
        info = _diagnostic(row, goal, targets)
        diagnostics.append(info)
        current = row["official"]
        key = row["key"]
        states.extend(_measure(row, targets))
        trials.append(dict(**{k: row[k] for k in ("key", "family", "intent", "seed", "arm",
                        "axis", "kind", "edit", "direction", "floor", "envelope", "request_sha",
                        "response_sha", "tokens_in", "tokens_out", "latency_ms", "before", "after",
                        "status", "patch")}, **{k: current[k] for k in ("expression", "format_ok",
                        "available", "initial", "final", "first", "reason", "diagnosis")},
                        quoted_final=row["quoted"]["final"], quoted_first=row["quoted"]["first"],
                        category=info["category"]))
        common.append(dict(key=key, arm=row["arm"], original=current["final"],
                           outcome=row["outcome"], **{k: row["expanded"][k] for k in
                           ("format_ok", "available", "initial", "final", "first", "reason")}, **info))
        if not current["final"]:
            errors.append(dict(key=key, arm=row["arm"], first=current["first"],
                               reason=current["reason"], goal=goal, **info))
    pairs = _pair_table(rows)
    arms, extras = [], {}
    for arm in ARMS:
        group = [r for r in rows if r["arm"] == arm]
        ds = [d for r, d in zip(rows, diagnostics, strict=True) if r["arm"] == arm]
        modes = {}
        for mode in MODES:
            wins = [p[mode+"_"+arm] for p in pairs if p[mode+"_"+arm] is not None]
            modes[mode] = dict(n=len(group), pair_n=len(wins), pairs=sum(wins),
                               **{k: sum(r[mode][k] for r in group) for k in
                                  ("format_ok", "available", "initial", "final")})
            if complete:
                audited = (result["common_menu"]["audit"]["expanded"]["arms"][arm]
                           if mode == "expanded" else result["summary"][mode]["arms"][arm])
                require(modes[mode]["pairs"] == audited["pairs"] and modes[mode]["final"] ==
                        audited["final"] and len(wins) == 36 and len(group) == 72, "export recount")
            arms.append(dict(arm=arm, mode=mode, **modes[mode],
                             **{k+"_rate": modes[mode][k]/len(group) if group else None
                                for k in ("format_ok", "initial", "final")},
                             pair_rate=sum(wins)/len(wins) if wins else None))
        extras[arm] = dict(modes=modes, categories=dict(Counter(d["category"] for d in ds)),
                           failures=dict(Counter(r["official"]["reason"] for r in group
                                                 if not r["official"]["final"])),
                           flags={k: sum(d[k] for d in ds) for k in diagnostics[0]
                                  if k not in ("category", "common_diagnosis")},
                           quote_changes=sum(bool(r["patch"]) for r in group),
                           menu_outcomes=dict(Counter(r["outcome"] for r in group if r["outcome"])))
    require(len(states) == 17*len(rows), "missing measured states")
    output = dict(arms=arms, trials=trials, states=states, pairs=pairs, common_d=common,
                  failures=errors)
    if complete:
        output["contrasts"] = list(_contrasts(pairs))
    return output, extras


def _export(result, replies, bundle, complete, dest):
    tables, extras = _tables(result, bundle, complete)
    rows = []
    for row in result["rows"]:
        message = score.dispatch._loads(replies[row["key"]]).get("message")
        text = message.get("content") if isinstance(message, dict) else None
        require(row["envelope"] == "truncated" or text == row["raw"], "response text drift")
        rows.append(dict(**row, verbatim=text))
    viewer = dict(mock=result["mock"], complete=complete, rows=rows, bundle=bundle,
                  summary=result["summary"])
    report = {k: v for k, v in result.items() if k != "rows"}
    report.update(complete=complete, observations=len(rows), states=17*len(rows), diagnostics=extras)
    files = {"result.json": encode(result), "summary.json": encode(report),
             "viewer.json": encode(viewer)}
    files.update({k+".csv": _csv(v) for k, v in tables.items()})
    require(dest.is_relative_to(LAB) and dest != LAB, "wrong W2 export directory")
    safe(dest, inside=False).mkdir(parents=True, exist_ok=False)
    for name, raw in files.items():
        with safe(dest / name, inside=False).open("xb") as stream:
            require(stream.write(raw) == len(raw), "short export")
    return {k: sha(data) for k, data in files.items()}


def analyze(replies, latency, dest):
    """Full W1 replay contract. Only a validated complete run or a marked mock."""
    require(latency is not None, "missing timings")
    result = score.evaluate(replies, latency_ms=latency)
    require(result["plan_sha256"] == ORDER and (result["mock"] or None not in latency.values()),
            "unverified plan or timings")
    return _export(result, replies, score.scene_data(), True, dest)


def describe_partial(replies, latency, dest):
    """Descriptive only. Never returns an official score, even after a late hold."""
    bundle = score.scene_data()
    return _export(_prefix(replies, latency, bundle), replies, bundle, False, dest)
