"""Build a local, read-only review from a completed p02.

Run with /usr/bin/python3 -I -B experiments/foundation10_p02_results/view_p02.py
in the source root. Needs the private evidence and the two original, pinned
BREP reader files. Only the self-contained result needs to travel to the browser.
"""
import base64
from collections import Counter
from hashlib import sha256
import importlib.util
import json
import os
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
SEAL = "696dee11fac57612240b361744f824ae9373696c368fd49dd43465ea41c4b59e"
PARSER = "f5c327ed14ffe074b1e39d6404b8f3321f5490943cdef6a452926a69f49c95cf"
READER = "68ec6dd7a9888e7d6ba2a443db80a5d72080969820c5e9bce1721e462dc92275"
RASTER = "a16ffb49b0f425db87d7cca1fdaadb53c96a57f6d447f7c1b654f91d55514de6"


def check(test, reason):
    if not test:
        raise ValueError(reason)


def digest(raw):
    return sha256(raw).hexdigest()


def read(path, expected=None):
    check(path.resolve(strict=True) == path and path.is_file(), "linked or missing input")
    data = path.read_bytes()
    check(expected is None or digest(data) == expected, "file changed " + path.name)
    return data


def read_json(path, expected=None):
    return json.loads(read(path, expected))


def private_reader():
    """The two local reader modules predate this run. Never load code from evidence."""
    folder = HERE.parent / "foundation10_report"
    names = {"viewer10_mesh": PARSER, "viewer10": READER}
    originals = sys.modules.copy()
    try:
        for name, pin in names.items():
            path = folder / (name + ".py")
            read(path, pin)
            spec = importlib.util.spec_from_file_location(name, path)
            module = importlib.util.module_from_spec(spec)
            sys.modules[name] = module
            spec.loader.exec_module(module)
        return module
    finally:
        for name in names:
            if name in originals:
                sys.modules[name] = originals[name]
            else:
                sys.modules.pop(name, None)


def completed(root):
    summary = read_json(root / "completed.json")
    result = summary["result"]
    check(summary["seal"] == SEAL and result["mode"] == "live", "unverified run")
    end = read_json(root / "window/end.json", summary["release_sha256"])
    check(end["returned"] is True and end["monitor_ok"] is True, "unconfirmed release")
    analysis = read_json(root / "analysis.json", result["analysis_sha256"])
    replay = read_json(root / "reproduction.json")
    check(analysis["mode"] == "live" and replay == result["replay"] == analysis["replay"]
          and replay == dict(equal=96, different=[], same_summary=True, same_scores=True),
          "incomplete reproduction")
    check(result["collection_sha256"] == analysis["collection_sha256"], "response set changed")
    return analysis


def render_case(reader, root, family, slot, evidence, reply, finding, meshes):
    key, intent = slot["key"], slot["intent"]
    check(finding["key"] == evidence["row"]["key"] == key
          and finding["stage"] == evidence["row"]["stage"], "inconsistent judgment")
    check(reply["stage"] == evidence["response_stage"] and reply["state"] == "confirmed"
          and not reply["hold"], "unconfirmed response")
    text = None
    if reply["stage"] == "ok":
        text = reply["text"]
        check(digest(text.encode()) == evidence["text_sha"], "response differs from submission")
    check(tuple(evidence["states"]) == tuple(family["edits"]) == reader.STEP_KEYS, "wrong edit order")
    trace = evidence.get("trace", {})
    states = {}
    for step, row in evidence["states"].items():
        edit = family["edits"][step]
        check(row.get("inputs", edit["inputs"]) == edit["inputs"], "edit values changed")
        target = edit["targets"][intent]
        # readback() inside state_data() verifies separate writer/reader identities,
        # the observations and the hashes of the actual saved BREP files.
        state = reader.state_data(root / key / step, row, str(slot["family"]), target, meshes)
        state["boundary"] = row["boundary"]
        if row["saved"]:
            check(row["status"] != "unreached" and set(state["objects"]) == set(target),
                  "absent geometry cannot have a saved view")
            if edit["role"] == "invalid":
                state.pop("feature", None)
        else:
            check("objects" not in state, "invented measurement")
        state["command"] = finding["states"].get(step, {}).get("features", [])
        states[step] = state
    return dict(**slot, row=evidence["row"], reason=evidence.get("reason"),
                issue=evidence.get("issue"), first=evidence.get("first"),
                reply=reply["stage"], text=text, placements=trace.get("placements", []),
                expressions=trace.get("expressions", []), states=states)


def audit_pairs(cases, pairs, measured):
    check(len(cases) == 72 and len(pairs) == 36, "missing natural cases")
    combinations = set()
    identities = set()
    counts = Counter()
    for pair in pairs:
        identity = pair["family"], pair["intent"], pair["seed"]
        identities.add(identity)
        stages = []
        for key, arm in zip(pair["keys"], ("direct", "operator"), strict=True):
            case = cases[key]
            check((case["family"], case["intent"], case["seed"]) == identity
                  and case["arm"] == arm and key not in combinations, "incorrect counterpart")
            stages.append(case["row"]["stage"] == "pass")
            combinations.add(key)
        classification = {(True, True): "both", (True, False): "lost",
                          (False, True): "recovered", (False, False): "neither"}[tuple(stages)]
        check(classification == pair["outcome"], "outcome drift")
        counts[classification] += 1
    check(identities == {(f, i, s) for f in range(1, 7) for i in "ab" for s in (101, 202, 303)},
          "missing assignment")
    check(all(counts[k] == measured[k] for k in ("both", "neither", "lost", "recovered")),
          "comparison totals differ")


def diagnostics(folder, records, answers, primary, numeric):
    """Independent numeric tasks have no BREP and never contribute to the 3D totals."""
    order = sorted(records, key=lambda row: (row["family"], row["seed"]))
    check([(r["family"], r["seed"]) for r in order] ==
          [(f, seed) for f in range(1, 5) for seed in (101, 202, 303)], "incomplete diagnostic")
    result = []
    for pair in order:
        family, seed = pair["family"], pair["seed"]
        names, relation, manual = numeric.TABLE[family]
        steps = {}
        for id_, (a, b, base, distance, size, lo, hi) in zip(numeric.STEPS, manual, strict=True):
            truth = dict(relation, base=base, offset=distance, size=size, start=lo, end=hi)
            steps[id_] = dict(inputs=dict(zip(names, (a, b), strict=True)), truth=truth)
        arms = {}
        for arm, key in zip(("direct", "operator"), pair["keys"], strict=True):
            check(key == f"diagnostic-{family}-single-{seed}-{arm}", "incorrect diagnostic key")
            doc = read_json(folder / (key + ".json"), primary["proofs"][key])
            reply = answers[key]
            check(doc["row"]["key"] == key and reply["stage"] == doc["response_stage"]
                  and reply["state"] == "confirmed" and not reply["hold"], "diagnostic reply")
            text = None
            if reply["stage"] == "ok":
                text = reply["text"]
                check(digest(text.encode()) == doc["text_sha"] and doc["states"].keys() == steps.keys(),
                      "diagnostic response or states changed")
            arms[arm] = dict(text=text, stage=doc["row"]["stage"], first=doc.get("first"))
            for name, state in doc["states"].items():
                expected = steps[name]
                check(expected["inputs"] == state["inputs"] and expected["truth"] == state["truth"],
                      "diagnostic hand table changed")
                expected[arm] = {k: state[k] for k in ("start", "copied", "coordinate", "diagnosis",
                                                      "reason", "ok", "operands") if k in state}
        both = tuple(arms[arm]["stage"] == "pass" for arm in ("direct", "operator"))
        label = {(True, True): "both", (False, True): "recovered",
                 (True, False): "lost", (False, False): "neither"}[both]
        check(label == pair["outcome"], "diagnostic classification changed")
        result.append(dict(family=family, seed=seed, outcome=label, relation=relation,
                           steps=steps, arms=arms))
    return result


def build():
    sys.path.insert(0, str(HERE.parent / "foundation10_p02"))
    import p02_paths as paths
    import collection_p02
    import packets
    import stage10
    import session10
    import design10
    import numeric10

    root = paths.P02 / "phase2"
    analysis = completed(root)
    primary = session10.saved_report(root, "primary")
    replay = session10.saved_report(root, "replay")
    check(stage10.compare(primary, replay) == analysis["replay"]
          and primary["metrics"] == analysis["metrics"], "replay data drift")
    source = paths.P01 / "phase1/requirements"
    manifest = read_json(source / "requirements.json", stage10.REQUIREMENTS)
    criteria = read_json(source / "criteria.json", manifest["criteria"])["families"]
    reader = private_reader()
    replies = collection_p02.read_complete(root, SEAL, packets.packets(), mock=False)
    check(digest(stage10.encode(replies)) == analysis["collection_sha256"], "changed collection")
    meshes, cases, families = {}, {}, {}
    findings = {entry["key"]: entry for entry in analysis["judgments"]["natural"]}
    for slot in design10.schedule():
        if slot["study"] != "natural":
            continue
        key, f = slot["key"], str(slot["family"])
        expected = primary["proofs"][key]
        check(expected == findings[key]["proof"], "changed case proof")
        record = read_json(root / "primary/evidence" / (key + ".json"), expected)
        family = criteria[f]
        if f not in families:
            families[f] = dict(requests={i: family["public"][i]["request"] for i in "ab"},
                               distinct={i: family["spec"][i] for i in "ab"},
                               edits=family["edits"])
        cases[key] = render_case(reader, root / "primary", family, slot, record, replies[key],
                                 findings[key], meshes)
    pairs = sorted(analysis["comparisons"]["natural"],
                   key=lambda p: (p["family"], p["seed"], p["intent"]))
    scores = analysis["metrics"]["natural"]
    audit_pairs(cases, pairs, scores["individual"])
    probes = diagnostics(root / "primary/evidence", analysis["comparisons"]["diagnostic"],
                         replies, primary, numeric10)
    return dict(families=families, cases=cases, pairs=pairs, meshes=meshes,
                probes=probes, numeric=analysis["metrics"]["diagnostic"]["individual"],
                paired=scores["pairs"], individual=scores["individual"])


def html(payload):
    """Only the static app and pinned 09 canvas renderer are executable."""
    source = read(HERE.parent / "foundation09/viewer09.mjs", RASTER).decode()
    camera = source[source.index("export function basis"):source.index("export function compare")]
    js = "'use strict'\n" + camera.replace("export function ", "function ") + read(HERE / "view_p02.js").decode()
    signature = base64.b64encode(sha256(js.encode()).digest()).decode()
    document = read(HERE / "view_p02.html").decode()
    check(all(document.count("@@" + token + "@@") == 1 for token in ("CSP", "SCRIPT", "CSS", "DATA")),
          "invalid review template")
    body = json.dumps(payload, ensure_ascii=False, allow_nan=False, separators=(",", ":"))
    body = body.replace("&", r"\u0026").replace("<", r"\u003c").replace(">", r"\u003e")
    return (document.replace("@@CSS@@", read(HERE / "view_p02.css").decode())
            .replace("@@CSP@@", signature).replace("@@SCRIPT@@", js).replace("@@DATA@@", body)
            .encode())


def save(folder, raw):
    check(folder.resolve(strict=True) == folder and folder.is_dir()
          and folder.stat().st_uid == os.getuid() and not folder.stat().st_mode & 0o077, "private output")
    out = folder / "review10.html"
    if out.exists():
        check(read(out) == raw and out.stat().st_nlink == 1, "existing review changed")
    else:
        with out.open("xb") as stream:
            stream.write(raw)
            stream.flush()
            os.fsync(stream.fileno())
    check(digest(read(out)) == digest(raw), "review verification")
    return out


def main():
    os.umask(0o077)
    payload = build()
    import p02_paths as paths
    raw = html(payload)
    result = save(paths.P02 / "operations", raw)
    counts = Counter("absent" if not state["saved"] else "unsupported" if state.get("unsupported")
                     else "visible" for case in payload["cases"].values()
                     for state in case["states"].values())
    print(json.dumps(dict(output=result.name, sha256=digest(raw), bytes=len(raw),
                          meshes=len(payload["meshes"]), states=counts)))


if __name__ == "__main__":
    main()
