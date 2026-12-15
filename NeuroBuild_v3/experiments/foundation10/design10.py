"""Content-free study 10 assignment and paired summaries. No execution or transport."""

from collections import Counter
from itertools import product
from math import isfinite
from statistics import median

SEEDS = (101, 202, 303)
ARMS = ("direct", "operator")
NATURAL, DIAGNOSTIC = "natural", "diagnostic"
LIMITS = {NATURAL: 72, DIAGNOSTIC: 24}

# Rows are numbered families, columns are consecutive seed positions.
# Each column has three of either order. Each family sees both orders.
_A_FIRST = ("100", "010", "001", "011", "101", "110")
_DIRECT_FIRST_A = ("010", "100", "011", "110", "001", "101")


def _require(condition, message):
    if not condition:
        raise ValueError(message)


def _slots():
    def pair(study, family, intent, seed, direct_first):
        for arm in (ARMS if direct_first else ARMS[::-1]):
            key = f"{study}-{family}-{intent}-{seed}-{arm}"
            yield dict(study=study, family=family, intent=intent, seed=seed, arm=arm, key=key)

    # Cross over the two methods within each family and seed. Rotate the
    # family order between seeds. Each intent has 9 starts by each method.
    for i, seed in enumerate(SEEDS):
        for j in range(6):
            f = (j + 2*i) % 6
            for intent in ("ab" if _A_FIRST[f][i] == "1" else "ba"):
                direct = (_DIRECT_FIRST_A[f][i] == "1") == (intent == "a")
                yield from pair(NATURAL, f+1, intent, seed, direct)
    # Keep the separate calculation comparison after all natural requests.
    for i, seed in enumerate(SEEDS):
        for j in range(4):
            f = (j + i) % 4
            yield from pair(DIAGNOSTIC, f+1, "single", seed, (f+i) % 2 == 0)


def schedule():
    """Return fresh records. Slot identity, arm and order are private metadata."""
    return list(_slots())


def validate_schedule(slots):
    """Require the exact order and schema, including absent task content."""
    records = list(slots)
    expected = schedule()
    _require(len(records) == sum(LIMITS.values()), "wrong slot count")
    for i, (actual, planned) in enumerate(zip(records, expected, strict=True)):
        _require(type(actual) is dict and actual == planned
                 and type(actual["family"]) is int and type(actual["seed"]) is int,
                 f"assignment changed at position {i+1}")
    return True

# First failure stage, with pass reserved for the complete verdict. A missing
# ledger entry must never be converted to a false result by the summarizer.
_COMMON = ("unreached", "uncertain", "no_response", "submission", "initial", "edit", "pass")
_STAGES = {NATURAL: _COMMON + ("cad", "readback", "invalid"), DIAGNOSTIC: _COMMON}
_NO_REPLY = ("unreached", "uncertain", "no_response")
_OBSERVED = ("initial", "edit", "invalid", "pass")
_INITIAL_OK = ("edit", "invalid", "pass")
_EDITS_OK = ("invalid", "pass")
_DIAGNOSES = ("expression", "relation", "conversion", "unresolved")
_TRIALS = ("accepted", "rejected", "other", "unreached")
_USAGE = ("tokens_in", "tokens_out", "latency_ms")
_OPTIONAL = {"selected", "connected", "invalid", "adjacent", "diagnosis", *_USAGE}


def _check(slot, row):
    study, arm, key = slot["study"], slot["arm"], slot["key"]
    stage = row.get("stage")
    _require(stage in _STAGES[study], "unknown stage for " + key)
    _require(not (row.keys() - slot.keys() - _OPTIONAL - {"stage"}), "unexpected fields for " + key)
    for field in row.keys() & slot.keys():
        _require(row[field] == slot[field] and type(row[field]) is type(slot[field]), "changed " + key)

    for field in _USAGE:
        if field in row:
            value = row[field]
            _require((type(value) is int or (field == "latency_ms" and type(value) is float))
                     and isfinite(value) and value >= 0 and stage not in ("unreached", "uncertain"),
                     "invalid usage for " + key)

    if "diagnosis" in row:
        reason = row["diagnosis"]
        _require(study == DIAGNOSTIC and stage in ("submission", "initial", "edit")
                 and reason in _DIAGNOSES and (reason != "conversion" or arm == "operator"),
                 "invalid diagnostic reason for " + key)
    for field in ("selected", "connected"):
        if field in row:
            _require(study == NATURAL and arm == "operator" and stage not in _NO_REPLY
                     and type(row[field]) is bool, "invalid operation flag for " + key)
    _require(not row.get("connected") or row.get("selected") is True, "unselected use for " + key)

    for field, expected in (("invalid", "rejected"), ("adjacent", "accepted")):
        if field not in row:
            continue
        trials = row[field]
        _require(study == NATURAL and type(trials) is list and all(t in _TRIALS for t in trials),
                 "invalid boundary records for " + key)
        if stage in (*_NO_REPLY, "submission"):
            _require(all(t == "unreached" for t in trials), "boundary without submission for " + key)
        if stage == "pass" or (stage == "invalid" and field == "adjacent"):
            _require(all(t == expected for t in trials), "inconsistent boundary pass for " + key)
        if stage == "invalid" and field == "invalid":
            _require(any(t != expected for t in trials), "missing invalid failure for " + key)


def _index(slots, rows):
    by_key = {s["key"]: s for s in slots}
    seen = {}
    for row in rows:
        _require(type(row) is dict and type(row.get("key")) is str, "expected a keyed judgment")
        key = row["key"]
        _require(key in by_key and key not in seen, "extra or duplicate judgment " + key)
        _check(by_key[key], row)
        seen[key] = {**by_key[key], **row}
    _require(seen.keys() == by_key.keys(), "missing judgment, use an explicit unreached stage")
    return [seen[k] for k in by_key]


def _comparison(outcomes):
    counts = Counter(outcomes)
    both = counts[True, True]
    recovered, lost = counts[False, True], counts[True, False]
    return dict(n=sum(counts.values()), direct=both+lost, operator=both+recovered,
                delta=recovered-lost, both=both, recovered=recovered,
                lost=lost, neither=counts[False, False])


def _usage(rows, field):
    values = [r[field] for r in rows if field in r]
    return dict(known=len(values), total=sum(values) if values else None,
                median=median(values) if values else None)


def _boundaries(rows, field, wrong):
    trials = [r[field] for r in rows if field in r]
    counts = Counter(t for sequence in trials for t in sequence)
    return dict(known_designs=len(trials), assigned=sum(counts.values()),
                reached=sum(counts.values()) - counts["unreached"],
                **{k: counts[k] for k in _TRIALS},
                errors=counts[wrong], affected_designs=sum(wrong in seq for seq in trials))


def _arm(rows):
    study, arm = rows[0]["study"], rows[0]["arm"]
    counts = Counter(r["stage"] for r in rows)
    n = len(rows)
    measured = sum(counts[s] for s in _OBSERVED)
    out = dict(n=n, stages={s: counts[s] for s in _STAGES[study]},
               sent_confirmed=n-counts["unreached"]-counts["uncertain"],
               sent_uncertain=counts["uncertain"], replies=n-sum(counts[s] for s in _NO_REPLY),
               initial_measured=measured, initial_unreached=n-measured,
               initial_passed=sum(counts[s] for s in _INITIAL_OK),
               edits_passed=sum(counts[s] for s in _EDITS_OK), final=counts["pass"],
               usage={f: _usage(rows, f) for f in _USAGE})
    if study == DIAGNOSTIC:
        reasons = Counter(r.get("diagnosis", "unresolved") for r in rows
                          if r["stage"] in ("submission", "initial", "edit"))
        out["diagnoses"] = {d: reasons[d] for d in _DIAGNOSES}
    else:
        out.update(first_saved=measured+counts["readback"],
                   invalid=_boundaries(rows, "invalid", "accepted"),
                   adjacent=_boundaries(rows, "adjacent", "rejected"))
        if arm == "operator":
            selected = [r for r in rows if r.get("selected")]
            out["operation"] = dict(n=n, selection_known=sum("selected" in r for r in rows),
                                    selected=len(selected),
                                    connection_known=sum("connected" in r for r in selected),
                                    connected=sum(bool(r.get("connected")) for r in selected))
    return out


def _outcomes(records, families, intents):
    """Each tuple is oriented (direct, operator). Never mix seeds across intents."""
    units = list(product(families, SEEDS, intents))

    def compare(stages):
        return _comparison(tuple(records[(*unit, a)] in stages for a in ARMS) for unit in units)

    result = dict(individual=compare(("pass",)), initial=compare(_INITIAL_OK),
                  edits=compare(_EDITS_OK))
    if intents == ("single",):
        return result
    paired = {(f, s, a): all(records[f, s, t, a] == "pass" for t in intents)
              for f, s, a in product(families, SEEDS, ARMS)}
    result["pairs"] = _comparison(tuple(paired[f, s, a] for a in ARMS)
                                  for f, s in product(families, SEEDS))
    for name, reduce in (("families_any", any), ("families_all", all)):
        result[name] = _comparison(tuple(reduce(paired[f, s, a] for s in SEEDS) for a in ARMS)
                                   for f in families)
    return result


def _summarize(study, rows):
    natural = study == NATURAL
    families = tuple(range(1, 7 if natural else 5))
    intents = ("a", "b") if natural else ("single",)
    stages = {(r["family"], r["seed"], r["intent"], r["arm"]): r["stage"] for r in rows}
    result = _outcomes(stages, families, intents)
    result["arms"] = {a: _arm([r for r in rows if r["arm"] == a]) for a in ARMS}
    result["by_family"] = {str(f): _outcomes(stages, [f], intents) for f in families}
    if natural:
        result["leave_one_out"] = {
            str(f): _outcomes(stages, [g for g in families if g != f], intents) for f in families
        }
    return result


def summarize_study(study, rows):
    """Require the entire allocation of a single comparison, including uncalled slots."""
    _require(study in LIMITS, "unknown study")
    return _summarize(study, _index([s for s in schedule() if s["study"] == study], rows))


def summarize(rows):
    """Return separate study summaries for all 96 explicit judgments. No combined score.

    Each row needs key and stage. Stage marks the first failure, or pass.
    Use unreached for an unsent slot, uncertain for an unresolved reservation,
    no_response for confirmed dispatch without a reply, submission for unusable
    responses, cad for initial save failure, readback for failed reopening,
    initial for a failed initial measurement, edit for valid-edit failures and
    invalid for failed invalid-input checks after passing the valid states.

    Optional fields are tokens_in, tokens_out, latency_ms, selected, connected,
    invalid and adjacent trial lists, and diagnostic failure reason diagnosis.
    Omitted counts remain unknown. A boundary outcome is accepted, rejected,
    other (including CAD failures), or unreached. Only explicit rejections
    count as rejections. Diagnostic causes require separate evidence. Use
    expression, relation, conversion or unresolved when a response fails.
    """
    records = _index(schedule(), rows)
    return {study: _summarize(study, [r for r in records if r["study"] == study])
            for study in LIMITS}
