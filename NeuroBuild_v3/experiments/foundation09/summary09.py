"""Pure post-scoring aggregates. No transport, CAD, or evidence file operations.

Seconds are sums of measured work, not elapsed wall time. D's incremental cost
is its shared geometry request. Attributing C's R requests to D again describes
a standalone run and must never be added to the actual call total.
"""
from collections import Counter
import math

from plan09 import PAIR, plan
from oracle09 import boundaries

_ARMS = "ABCD"
_STAGES = ("ok", "truncated", "transport", "uncertain", "skipped")


def _require(condition, context):
    if not condition:
        raise ValueError("Study 9 accounting: " + context)


def _seconds(value):
    _require(type(value) in (int, float) and math.isfinite(value) and value >= 0, "invalid duration")
    return value


def _expected():
    for b in plan():
        prefix = b["key"] + "-"
        for side, case in zip("ab", PAIR[b["group"]], strict=True):
            for arm in _ARMS:
                relation = ("C" if arm == "D" else arm) + "R" + side
                geometry = "D" if arm == "D" else arm + ("" if arm == "A" else "G") + side
                yield dict(key=prefix + arm + side, group=b["group"], case=case, side=side,
                           cohort=b["cohort"], seed=b["seed"], arm=arm,
                           r_key=None if arm == "A" else prefix + relation, g_key=prefix + geometry)


def _checks(row):
    """Retain all scheduled invalid and adjacent tests even before CAD is reached."""
    limits = list(boundaries(row["case"]))
    c = row["counts"]
    _require(isinstance(c, dict) and all(type(v) is int and v >= 0 for v in c.values()), row["key"])
    out = {}
    for prefix, n in (("invalid", sum(len(bad) for *_, bad in limits)), ("near", len(limits))):
        reached = c.get(prefix + "_reached", 0)
        for name, value in (("assigned", n), ("reached", reached), ("unreached", n - reached)):
            key = prefix + "_" + name
            _require(value >= 0 and c.get(key, value) == value, row["key"] + "/" + key)
            out[key] = value
    for name in ("invalid_rejected", "invalid_accepted", "invalid_other", "near_guard_rejection"):
        out[name] = c.get(name, 0)
    _require(out["invalid_reached"] == sum(out["invalid_" + k] for k in ("rejected", "accepted", "other"))
             and out["near_guard_rejection"] <= out["near_reached"], row["key"] + "/boundary totals")
    if row["success"]:
        _require(out["invalid_rejected"] == out["invalid_assigned"] and not out["near_unreached"]
                 and not out["near_guard_rejection"], row["key"] + "/unverified pass")
    return out


def _contrast(before, after):
    """The key is either group-seed or group-seed-side, identical in both arms."""
    _require(before.keys() == after.keys(), "unmatched comparison")
    kept = [k for k in before if before[k] and after[k]]
    recovered = [k for k in before if not before[k] and after[k]]
    lost = [k for k in before if before[k] and not after[k]]
    return dict(retained=len(kept), recovered=len(recovered), lost=len(lost),
                both_failed=len(before) - len(kept) - len(recovered) - len(lost),
                recovered_keys=recovered, lost_keys=lost)


def _cohort(rows, blocks):
    by_arm, individual, paired = {}, {}, {}
    for arm in _ARMS:
        scores = individual[arm] = {}
        pairs = paired[arm] = {}
        checks, stages, freq = Counter(), Counter(), Counter()
        times, probes = [], []
        for b in blocks:
            key = b["key"]
            for side in "ab":
                row = rows[key + "-" + arm + side]
                scores[key + "-" + side] = row["success"]
                checks.update(_checks(row))
                stages[row["stage"]] += 1
                times.append(_seconds(row["cad_seconds"]))
                probes.append(_seconds(row["diagnostic_seconds"]))
            pairs[key] = scores[key + "-a"] and scores[key + "-b"]
            freq[b["group"]] += int(pairs[key])
        _require(len(scores) == 36 and len(pairs) == 18 and len(freq) == 6, "cohort assignment")
        by_arm[arm] = dict(individual=sum(scores.values()), paired=sum(pairs.values()),
                           types=sum(n > 0 for n in freq.values()), all_seeds=sum(n == 3 for n in freq.values()),
                           seeds_passed=dict(freq), stages=dict(stages), checks=dict(checks),
                           cad_seconds=math.fsum(times), diagnostic_seconds=math.fsum(probes))

    changes, against = {}, {}
    for metric, data in (("paired", paired), ("individual", individual)):
        for left, right in ("AB", "BC", "CD"):
            changes.setdefault(left + "_to_" + right, {})[metric] = _contrast(data[left], data[right])
        for arm in "AB":
            delta = _contrast(data["D"], data[arm])
            n = sum(data["D"].values())
            against.setdefault(arm, {})[metric] = dict(
                d_successes=n, retained=delta["retained"], retention=delta["retained"] / n if n else None,
                d_failed_arm_passed=delta["recovered"], reverse_keys=delta["recovered_keys"])
    # Leave pointers to the original cases. This routine never invents example responses.
    examples = dict(A_without_B=[], B_without_A=[], assisted_only=[], all_failed=[])
    for key in individual["A"]:
        a, b, c, d = (individual[arm][key] for arm in _ARMS)
        if not (a and b):
            category = ("A_without_B" if a else "B_without_A" if b else
                        "assisted_only" if c or d else "all_failed")
            examples[category].append(key)
    return dict(denominators=dict(individual=36, paired=18, types=6, all_seeds=6),
                arms=by_arm, changes=changes, against_D=against, examples=examples)


def summary(rows):
    """Require one final row for each of the 288 assignments, including non-reached ones."""
    expected = {x["key"]: x for x in _expected()}
    actual = {}
    for row in rows:
        key = row.get("key")
        _require(key in expected and key not in actual, f"unexpected or duplicate key {key}")
        _require(all(k in row and row[k] == v for k, v in expected[key].items())
                 and type(row["seed"]) is int and type(row.get("success")) is bool
                 and isinstance(row.get("stage"), str) and row["stage"]
                 and all(k in row for k in ("counts", "cad_seconds", "diagnostic_seconds")), key)
        actual[key] = row
    _require(len(actual) == len(expected) == 288, "incomplete assignment set")
    results = {name: _cohort(actual, [b for b in plan() if b["cohort"] == name])
               for name in ("new", "old")}
    a, b = (results["new"]["arms"][x]["paired"] for x in "AB")
    return dict(primary=dict(cohort="new", paired_A=a, paired_B=b, B_minus_A=b-a, denominator=18),
                **results)


def _request(key, role, rec):
    stage = rec.get("stage")
    skipped = stage == "skipped"
    _require(rec.get("key") == key and stage in _STAGES and type(rec.get("calls")) is int
             and rec["calls"] == int(not skipped) and (not skipped or role.startswith("BG")), key)
    prompt, output, seconds = (rec[k] for k in ("prompt", "output", "seconds"))
    _require(all(type(n) is int and n >= 0 for n in (prompt, output)), key + "/tokens")
    _require(not skipped or (prompt == output == 0 and seconds is None), key + "/skip")
    _require(seconds is not None or stage in ("uncertain", "skipped"), key + "/duration")
    if seconds is not None:
        _seconds(seconds)
    return dict(stage=stage, calls=rec["calls"], seconds=seconds, prompt=prompt, output=output,
                phase=rec.get("phase"), tokens_known=stage in ("ok", "truncated") or bool(prompt or output))


def _cost(records):
    stages = Counter(r["stage"] for r in records)
    return dict(planned=len(records), calls=sum(r["calls"] for r in records),
                stages={k: stages[k] for k in _STAGES},
                connect_failed=sum(r["stage"] == "transport" and r["phase"] == "connect" for r in records),
                prompt=sum(r["prompt"] for r in records), output=sum(r["output"] for r in records),
                unknown_tokens=sum(r["calls"] and not r["tokens_known"] for r in records),
                seconds=math.fsum(r["seconds"] for r in records if r["seconds"] is not None),
                unknown_seconds=sum(r["calls"] and r["seconds"] is None for r in records))


def usage(records):
    """Count reserved attempts once, separating connection failures and uncertain delivery.

    Missing timing and tokens are explicit. No model text is included in the return value.
    """
    slots = {b["key"] + "-" + role: (b["cohort"], role) for b in plan() for role in b["roles"]}
    _require(len(slots) == 396 and records.keys() == slots.keys(), "incomplete 396-slot ledger")
    requests = {key: _request(key, role, records[key]) for key, (_, role) in slots.items()}

    def scope(cohort=None):
        group = [(role, requests[k]) for k, (name, role) in slots.items() if cohort in (None, name)]
        arms = {a: _cost([r for role, r in group if role[0] == a]) for a in _ARMS}
        shared = [r for role, r in group if role.startswith("CR")]
        additional = [r for role, r in group if role == "D"]
        return dict(total=_cost([r for _, r in group]), arms=arms,
                    shared_D=dict(C_relations=_cost(shared), G_uses=2 * len(additional),
                                  additional_G=_cost(additional), standalone=_cost(shared + additional)))

    return dict(**scope(), new=scope("new"), old=scope("old"), requests=requests)
