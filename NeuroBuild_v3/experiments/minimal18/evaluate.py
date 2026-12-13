"""Independent, post-seal scoring only. Never imported by a model or online reviewer."""
import re
from collections import Counter
from itertools import permutations
from pathlib import Path

from experiments.minimal14.evaluate import frozen_at, hash_file, require
from experiments.minimal15.evaluate import sealed
from experiments.minimal17.evaluate import subject
from .evaluate_guest import annotation, measure, evaluator
from .protocol import LAB, OLD, ROOT, HERE, read, write, digest, ready, core, vm


def schedule(order):
    expected = {(a, n, s, "main") for a in "WGT" for n in range(1,6) for s in (101,202,303)}
    for prefix, n, seed, subset in (("N",8,404,"new"), ("D",6,606,"transfer"),
                                    ("E",6,707,"unseen"), ("F",12,808,"fresh")):
        expected.update((a, prefix+str(i), seed, subset) for a in "WGT" for i in range(1,n+1))
    require(len(order) == len(expected) == len({r["job_id"] for r in order}) and
            {(r["arm"], r["case"], r["seed"], r["subset"]) for r in order} == expected,
            "missing, duplicate or foreign trial")
    counts = Counter()
    for i in range(0, len(order), 3):
        group = order[i:i+3]
        counts[tuple(r["arm"] for r in group)] += 1
        for r in group:
            require(r["key"] == f'{r["arm"]}-{r["case"]}-{r["seed"]}' and
                    re.fullmatch("[a-f0-9]{32}", r["job_id"]) and
                    all(r[k] == group[0][k] for k in ("case","seed","subset")), "mismatched triplet")
    require(set(counts) == set(permutations("WGT")) and max(counts.values())-min(counts.values()) <= 1,
            "arm order was not balanced")


def protocol():
    from .transfer import check
    old, frozen = frozen_at(OLD), frozen_at(LAB)
    schedule(frozen["order"])
    check()
    require(not {r["job_id"] for r in old["order"]}.intersection(r["job_id"] for r in frozen["order"]),
            "an archival trial was reused")
    register = (LAB/"transfer/frozen.json").relative_to(ROOT).as_posix()
    require(register in frozen["sources"], "missing independent study registration")
    for relative, stamp in frozen["sources"].items():
        if relative.startswith(("experiments/","backend/")) or relative == register:
            require(hash_file(ROOT/relative) == stamp, "frozen code drift "+relative)
    require(frozen["inputs"] == old["inputs"] == read(LAB/"inputs.json") and
            hash_file(LAB/"base.ifc") == frozen["inputs"]["sha256"], "original changed")
    require(all(frozen["arms"][a][k] == old["arms"]["W"][k] for a in "WGT" for k in ("model","digest"))
            and all(frozen["settings"][k] == old["settings"][k] for k in ("options","budget")),
            "model, sampling or budget changed")
    require(isinstance(read(LAB/"sealed.json").get("artifacts"), dict), "missing sealed views")
    sealed(LAB, frozen)
    return frozen


def empty(case, message, sha=None, *, ms=0):
    return dict(candidate_sha256=sha, probe_ms=ms, outcome="unverified", misses=[message],
                observations={}, purpose=dict(annotation(case), state="unverified", reason=message, items=[]),
                protection=dict(state="unverified", checks={}), audited_met=False, grade=None, scene_sha256=None)


def summarize(case, measured, verdict):
    raw = verdict["grade"]
    if type(case) is int:
        parts = {k:raw[k] for k in ("common", "request_proxies", "study_assumptions")}
        observations, outcome = raw["facts"], raw["verdict"]
    else:
        parts = {k:raw[k] for k in ("required", "conservative")}
        observations, outcome = raw["values"], raw["outcome"]
    protected = {"graph_preserved", "protected_mesh", "no_new_voids", "no_new",
                 "existing_ids", "classes_and_storeys", "names_held", "rigid",
                 "protected_geometry", "protected", "protected_graph", "same_roots",
                 "renamed_stationary", "orientation", "same_outer", "no_unrequested_material"}
    checks = {k:v for sub in parts.values() for k,v in sub.items() if k in protected}
    state = "unverified" if not checks else "pass" if all(checks.values()) else "fail"
    purpose = verdict["purpose"]
    valid_use = (purpose["state"] == "aligned" if purpose["required"]
                 else purpose["state"] == "not_applicable")
    return dict(candidate_sha256=measured["sha256"], probe_ms=measured["duration_ms"]+verdict["duration_ms"],
                outcome=outcome, observations=observations, grade=raw,
                misses=[g+"."+k for g,row in parts.items() for k,v in row.items() if not v],
                protection=dict(state=state, checks=checks), purpose=purpose,
                audited_met=outcome == "met" and valid_use and state == "pass",
                scene_sha256=measured["scene_sha256"], job_ids=[measured["job_id"], verdict["job_id"]])


def score(case, original_bytes, candidate_bytes, selected_ids, folder):
    """Offline assessment helper, for sealed main or independent controlled-repair comparisons.

    A caller with a failed IFC must retain the failure. A guest probe rejection
    is unverified. Infrastructure or integrity failures abort instead.
    """
    folder = Path(folder).resolve()
    require(folder.is_relative_to(LAB.resolve()), "wrong lab")
    ready()
    base = measure(case, original_bytes, {}, folder.parent/"baselines"/str(case)/digest(original_bytes))
    require(all(k in base["roots"] for k in selected_ids), "wrong selection")
    issue = folder/"probe-error.json"
    if not issue.exists():
        try:
            m = measure(case, candidate_bytes, base["roots"], folder)
            verdict = evaluator(case, base, m, selected_ids, candidate_bytes, folder)
        except ValueError as exc:
            ready()
            match = re.match(r"^Guest ([0-9a-f-]{36})\b", str(exc))
            if not match:
                raise
            uid = match.group(1)
            write(issue, dict(error=str(exc)[:800], job_id=uid, duration_ms=vm.get_job(uid)["duration_ms"],
                              sha256=digest(candidate_bytes), input_sha256=base["sha256"]))
        else:
            return summarize(case, m, verdict)
    error = read(issue)
    require(error["sha256"] == digest(candidate_bytes) and error["input_sha256"] == digest(original_bytes),
            "unbound probe error")
    return dict(empty(case, "independent_guest_probe_failed", digest(candidate_bytes),
                      ms=error["duration_ms"]), error=error, job_ids=[error["job_id"]])


def assess(item, log, choice, sources):
    key, case = item["key"], item["case"]
    source = LAB/"base.ifc" if type(case) is int else LAB/"transfer"/sources[case]["filename"]
    require(hash_file(source) == log["input_sha256"], "baseline mismatch")
    note = annotation(case)
    require(not note.get("quote") or note["quote"] in log["request"], "invalid purpose evidence")
    attempts = []
    for t in log["attempts"]:
        n, sha = t["attempt"], t.get("candidate_sha256")
        result = empty(case, "no_ifc")
        if sha:
            view = LAB/"views"/f"{key}-{n}"
            raw = (view/"candidate.ifc").read_bytes()
            require(digest(raw) == sha, "candidate mismatch")
            result = score(case, source.read_bytes(), raw, log["selected_ids"], LAB/"evaluation"/view.name)
            if result["scene_sha256"] is not None:
                result["original_scene_sha256"] = hash_file(view/"scene.json")
                # A different rendering is never silently accepted or recalculated on the host.
                result["scene_bytes_equal"] = result["scene_sha256"] == result["original_scene_sha256"]
                if not result["scene_bytes_equal"]:
                    result["misses"].append("unverified.scene_identity")
                    result["audited_met"] = False
        attempts.append(dict(attempt=n, code_sha256=t["code_sha256"], status=t["status"], **result))
    record = dict(key=key, case=case, arm=item["arm"], seed=item["seed"], subset=item["subset"],
                  input_sha256=log["input_sha256"], job_id=item["job_id"], attempts=attempts,
                  selected=choice["selected"], normal=choice["normal"], selected_sha256=choice.get("candidate_id"))
    write(LAB/"score"/f"{key}.json", record)
    return record


def process():
    require(core.DATA == LAB, "wrong lab")
    study = protocol()
    ready()
    # Validate all calls, selected attempts and hashes before any rating.
    attachments = [subject(LAB, item, study) for item in study["order"]]
    sources = {s["key"]: s for s in read(LAB/"transfer/inputs.json")["jobs"]}
    rows = []
    for item, (_, log, choice) in zip(study["order"], attachments, strict=True):
        record = assess(item, log, choice, sources)
        for t in record["attempts"]:
            rows.append(dict(key=item["key"], attempt=t["attempt"], candidate_sha256=t["candidate_sha256"],
                             selected=t["attempt"] == choice["selected"], normal=choice["normal"],
                             frozen=t["outcome"], audited_met=t["audited_met"], purpose=t["purpose"]))
        print(item["key"], "scored", flush=True)
    sealed(LAB, study)
    write(LAB/"evaluation/purpose.json", dict(policy_sha256=hash_file(HERE/"purpose.py"), rows=rows))


if __name__ == "__main__":
    process()
