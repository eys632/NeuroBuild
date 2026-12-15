"""Score immutable responses through either one injected CAD bridge or synthetic observations."""
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
import json

import axis10
import briefs10 as b
import cad10
import design10
from forms10 import encode, sha
from intake10 import require
import measure10
import numeric10
import oracle10


def parse(text, family, intent, arm, trace):
    public = b.public(family, intent)
    if arm == "operator":
        return axis10.compile_axis(text, public["inputs"], public["outputs"], trace)
    require(arm == "direct", "arm")
    rows = axis10.shapes.compile_g("G2", text, public, {}, trace)
    trace.update(inputs=sorted(public["inputs"]), placements=[])
    return rows


def selected(text):
    """Look at typed slots even if expansion or binding fails earlier."""
    def contains(arg, kind):
        if kind == "n":
            return type(arg) is dict and arg.get("op") == "place"
        if kind == "v" and type(arg) is list:
            return any(contains(x, "n") for x in arg)
        if kind in ("w", "s") and type(arg) is dict:
            op = arg.get("op")
            if type(op) is str and op in axis10.lang.SPECS:
                _, fields, types = axis10.lang.SPECS[op]
                return any(contains(arg.get(k), t) for k, t in zip(fields.split(), types))
        return False
    try:
        rows = axis10.lang.parse("F2", text)
        return any(contains(x, k) for _, (op, *args) in rows
                   for x, k in zip(args, axis10.lang.SPECS[op][2], strict=True))
    except (ValueError, RecursionError, OverflowError, UnicodeError):
        return None


def simulated(folder, rows, p, target, *, previous):
    """Mock only. No real files are made, so file preservation is not attested."""
    import mockshape10
    flags = axis10.lang.inspect_values(rows, p)
    if any(not v["ok"] for v in flags.values()):
        raise cad10.DesignError("guard", "explicit comparison", flags)
    actual = mockshape10.cells(rows, p, list(target))
    return measure10.synthetic(target, actual)


def _failed(stage, reason):
    return dict(status=stage, reason=str(reason)[:300].encode(errors="replace").decode(),
                saved=False, passed=False, boundary="other")


def _state(folder, rows, trace, family, intent, spec, parent, bridge):
    p = spec["inputs"]
    try:
        numeric = axis10.inspect_edit(rows, trace, p)
    except axis10.Problem as error:
        return _failed("numeric", error)
    flags = numeric["comparisons"]
    rejected = [k for k, v in flags.items() if v["ok"] is False]
    info = dict(flags=flags, placements=numeric["placements"])
    target = oracle10.occupancy(family, intent, p)
    invalid = spec["role"] == "invalid"
    previous = folder.parent/spec["parent"] if parent else None
    try:
        observations = bridge(folder, rows, p, target, previous=previous)
    except cad10.DesignError as error:
        if error.stage != "guard":
            return dict(_failed(error.stage, error), **info)
        if not rejected or error.flags != flags:
            raise cad10.ToolError("comparison evidence differs from evaluated F2")
        flips = [k for k in rejected if parent and parent.get("flags", {}).get(k, {}).get("ok") is True]
        normal = bool(invalid and parent and parent["passed"] and flips)
        boundary = ("rejected" if normal else "other") if invalid else "rejected"
        return dict(status="guard", saved=False, passed=normal, boundary=boundary, **info, flips=flips)
    if rejected:
        raise cad10.ToolError("worker ignored guard")
    if any(bool(v.get("synthetic")) != (bridge is simulated) for v in observations.values()):
        raise cad10.ToolError("evidence mode mismatch")
    errors = measure10.judge(target, observations)
    # In-file geometry is verified separately by the adapter. File hashes,
    # temporary paths and worker PIDs are not equality tests on the solution.
    proof = {k: {n: v for n, v in obj.items() if n != "sha256"} for k, obj in observations.items()}
    signature = sha(json.dumps(proof, allow_nan=False, sort_keys=True, separators=(",", ":")).encode())
    return dict(**info, status="accepted_invalid" if invalid else "geometry" if errors else "ok",
                saved=True, passed=not invalid and not errors, observation=signature,
                discrepancies=errors, boundary="accepted")


def evaluate(slot, reply, folder, bridge):
    """Return a row for the frozen summarizer plus its full supporting evidence."""
    r = dict(key=slot["key"], stage="pass")
    natural = slot["study"] == "natural"
    family, intent, arm = (slot[k] for k in ("family", "intent", "arm"))
    for field in ("tokens_in", "tokens_out", "latency_ms"):
        if field in reply and reply["stage"] not in ("uncertain", "unreached"):
            r[field] = reply[field]
    out = dict(row=r, response_stage=reply["stage"], states={})
    if natural:
        edits = b.states(family)
        for kind in ("invalid", "adjacent"):
            r[kind] = ["unreached" for e in edits.values() if e["role"] == kind]
        out["states"] = {k: dict(status="unreached", saved=False, passed=False, boundary="unreached")
                         for k in edits}
    if reply["stage"] != "ok":
        status = reply["stage"]
        r["stage"] = status if status in ("uncertain", "no_response", "unreached") else "submission"
        out["reason"] = reply.get("reason", status)
        return out
    text = reply["text"]
    out["text_sha"] = sha(text.encode())
    if not natural:
        diag = numeric10.diagnose(family, arm, text)
        r["stage"] = diag.pop("stage")
        if "diagnosis" in diag:
            r["diagnosis"] = diag.pop("diagnosis")
        out.update(diag)
        return out
    if arm == "operator":
        choice = selected(text)
        if choice is not None:
            r["selected"] = choice
    trace = {}
    try:
        rows = parse(text, family, intent, arm, trace)
    except axis10.Problem as error:
        r["stage"] = "submission"
        out.update(first="parse", reason=str(error).encode(errors="replace").decode(), issue=error.stage,
                   limit=trace.get("limit"), at=trace.get("at"))
        return out
    if r.get("selected"):
        r["connected"] = any(item["outputs"] for item in trace["placements"])
    out.update(trace=trace, rows=rows)
    for step, spec in edits.items():
        parent = out["states"].get(spec["parent"])
        if parent is not None and not parent["saved"]:
            continue
        state = _state(folder/step, rows, trace, family, intent, spec, parent, bridge)
        state.update(parent=spec["parent"], inputs=spec["inputs"], role=spec["role"])
        out["states"][step] = state
        if not state["passed"] and r["stage"] == "pass":
            out["first"] = step
            if step == "start":
                r["stage"] = {"numeric": "submission", "guard": "submission",
                              "readback": "readback", "geometry": "initial"}.get(state["status"], "cad")
            else:
                r["stage"] = "invalid" if spec["role"] == "invalid" else "edit"
    for kind in ("invalid", "adjacent"):
        r[kind] = [out["states"][step]["boundary"] for step, spec in edits.items() if spec["role"] == kind]
    return out


def calibration(root, bridge, progress, checkpoint):
    from controls10 import calibration, answer
    controls = list(calibration())
    report = []
    progress("calibration", 0, len(controls))
    for f, i, version, first in controls:
        key = f"{f}-{i}-{version}"
        arm = "operator" if version == "alternative" else "direct"
        slot = dict(family=f, intent=i, key=key, study="natural", arm=arm)
        doc = evaluate(slot, dict(stage="ok", text=answer(f, i, version)), root/key, bridge)
        checkpoint(root, key, doc)
        state = doc["states"].get(first, {})
        observed = state.get("status")
        wanted = {"strict": "guard", "loose": "accepted_invalid"}.get(version, "geometry")
        if doc.get("first") != first or (first is None and doc["row"]["stage"] != "pass") or (
                first and observed != wanted):
            raise cad10.ToolError(f"control mismatch {key}, expected {first}, got {doc.get('first')} {observed}")
        if first and wanted == "geometry":
            labels = [d["label"] for d in state["discrepancies"]]
            reason = {"fixed": "X 최대", "reverse": "X 최대", "half": "면 +X 위치 오차",
                      "bridge": "잉여 체적", "size": "면 +Z 위치 오차",
                      "blind": "관통부 잔류", "ratio": "Z 최소"}[version]
            require(any(reason in v for v in labels), "missing failure evidence "+key)
        report.append(dict(key=key, expected_first=first, stage=doc["row"]["stage"],
                           counts=dict(Counter(v["status"] for v in doc["states"].values())),
                           proof=sha(encode(doc))))
        progress("calibration", len(report), len(controls))
    return report


def score(replies, root, bridge, progress, checkpoint):
    slots = design10.schedule()
    require(set(replies) == {s["key"] for s in slots}
            and all(not v.get("hold") and v["state"] in ("confirmed", "reconciled")
                    for v in replies.values()), "incomplete ledger or hold")
    proofs, rows = {}, []
    coords, operations = {}, Counter()

    def one(slot):
        key = slot["key"]
        doc = evaluate(slot, replies[key], root/key, bridge)
        checkpoint(root, key, doc)
        return doc

    for group, allocation in (("cad", slots[:72]), ("numeric", slots[72:])):
        label = root.name+"-"+group
        progress(label, 0, len(allocation))
        with ThreadPoolExecutor(max_workers=2 if group == "cad" else 1) as pool:
            for n, (s, doc) in enumerate(zip(allocation, pool.map(one, allocation), strict=True), 1):
                rows.append(doc["row"])
                proofs[s["key"]] = sha(encode(doc))
                if group == "numeric":
                    coords[s["key"]] = doc.get("coordinates")
                else:
                    for item in doc.get("trace", {}).get("placements", []):
                        operations[item["connection"]] += 1
                    for state in doc["states"].values():
                        for item in state.get("placements", []):
                            spans = item["spans"]
                            if not spans:
                                operations["span_unavailable"] += 1
                            for span in spans:
                                name = {None: "unknown", True: "same", False: "different"}[span["size_match"]]
                                operations["size_"+name] += 1
                                if span["direction"] == "-":
                                    operations["negative_sweep"] += 1
                progress(label, n, len(allocation))
    metrics = design10.summarize(rows)
    for arm in design10.ARMS:
        flags = [coords[s["key"]] for s in slots[72:] if s["arm"] == arm]
        metrics["diagnostic"]["arms"][arm]["coordinate_only"] = dict(
            n=len(flags), correct=flags.count(True), unknown=flags.count(None))
    return dict(proofs=proofs, scores=rows, metrics=metrics, operations=dict(operations),
                coordinate_only=coords)
