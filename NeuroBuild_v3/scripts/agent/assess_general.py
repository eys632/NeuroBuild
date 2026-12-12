"""Offline development-only scoring of the general_development Chrome trial.

No application imports. No model calls, IFC parsing, evaluation feedback or DB
access. Bounds, closure, volumes and rigid changes are derived from actual
verified scene triangles. Class and containment come from the guest's raw
measurement record, not the planner, object label or model's pass flag.
"""
import argparse
from collections import Counter
from hashlib import sha256
import json
import math
from pathlib import Path
import re
from uuid import UUID


ROOT = Path(__file__).resolve().parents[2]
GENERAL = ROOT / "runtime/generalization"
RUNS = ROOT / "runtime/sandbox/runs"
SUITE = "19a67a56218e22a0ae0ce1783425b91e3e96cadafec75fcac51f7665f63647cd"
LEVELS = {"M2": "0bM0LjSRbPegPJcznNy1Kj", "M3": "25yqvqtfTOBOQg3Mzuaz5B"}
ORDERS = ("K1", "K2", "S1", "S2", "S3", "S4", "M1", "M2", "N3")
BLOCKED = {"N1": "needs_info", "N2": "expert"}
PEDESTAL = {"IfcFurniture", "IfcFurnishingElement", "IfcSystemFurnitureElement", "IfcBuildingElementProxy"}
CLASSES = {"K1": {"IfcRoof"}, "K2": {"IfcChimney"}, "S1": PEDESTAL, "S2": PEDESTAL, "S3": PEDESTAL,
           "S4": PEDESTAL, "M1": {"IfcFurniture"}, "M2": {"IfcFurniture"}, "N3": {"IfcColumn"}}
OP = {"S2": "edit", "S3": "edit", "S4": "delete", "M1": "edit", "N3": "edit"}
ROLE = {"K1": "지붕|roof", "K2": "굴뚝|chimney|flue", "S1": "받침|전시|pedestal|plinth|display|stand",
        "M1": "수납|cabinet|storage", "M2": "책상|desk", "M3": "조형|사각뿔|sculpture|pyramid",
        "N3": "기둥|column|post"}


def ensure(condition, message):
    if not condition:
        raise ValueError(message)


def read(path, limit=32 * 1024 * 1024):
    ensure(path.resolve().is_relative_to(ROOT / "runtime") and path.stat().st_size <= limit, "Unbound artifact")
    return path.read_bytes()


def load(path):
    return json.loads(read(path))


def sha(data):
    return sha256(data).hexdigest()


def near(a, b, tol=0.001):
    return abs(a - b) <= tol


def equal(a, b, tol=0.001):
    return len(a) == len(b) and all(near(x, y, tol) for x, y in zip(a, b))


def point(values):
    return tuple(round(v, 6) for v in values)


def sub(a, b):
    return tuple(x - y for x, y in zip(a, b))


def cross(a, b):
    return (a[1]*b[2] - a[2]*b[1], a[2]*b[0] - a[0]*b[2], a[0]*b[1] - a[1]*b[0])


class Solid:
    """Reconstruct world vertices from Phase 1's centre-XY, bottom-Z mesh."""
    def __init__(self, obj):
        self.name, self.kind = obj["name"], obj["kind"]
        v, indices = obj["mesh"]["vertices"], obj["mesh"]["indices"]
        offset = tuple(obj[k] for k in "xyz")
        ensure(9 <= len(v) <= 450000 and 3 <= len(indices) <= 300000 and not len(v) % 3 and not len(indices) % 3,
               "Mesh dimensions")
        ensure(all(type(x) in (int, float) and abs(x) <= 1e9 for x in (*offset, *v))
               and all(type(i) is int and 0 <= i < len(v) // 3 for i in indices), "Invalid mesh")
        vertices = [point(v[i+j]+offset[j] for j in range(3)) for i in range(0, len(v), 3)]
        self.points = {vertices[i] for i in indices}
        self.lo, self.hi = tuple(map(min, zip(*self.points))), tuple(map(max, zip(*self.points)))
        self.size = point(sub(self.hi, self.lo))
        self.centre = point((x+y)/2 for x, y in zip(self.lo, self.hi))
        ensure(equal(offset, (*self.centre[:2], self.lo[2]), 2e-6)
               and equal(self.size, [obj[k] for k in ("width", "depth", "height")], 2e-6),
               "Mesh bounds differ from displayed dimensions")
        self.ends = [{p for p in self.points if near(p[2], h, 1e-6)} for h in (self.lo[2], self.hi[2])]
        self.side = set()
        self.area = [0.0, 0.0]
        self.faces = []
        edges = Counter()
        volume = shadow = 0.0
        for i in range(0, len(indices), 3):
            t = tuple(vertices[j] for j in indices[i:i+3])
            self.faces.append(t)
            a, b, c = (sub(p, self.centre) for p in t)
            volume += sum(x * y for x, y in zip(a, cross(b, c))) / 6
            horizontal = abs(cross(sub(b, a), sub(c, a))[2]) / 2
            shadow += horizontal / 2
            for j in range(2):
                if all(p in self.ends[j] for p in t):
                    self.area[j] += horizontal
                    break
            else:
                self.side.update(t)
            edges.update((t[k-1], t[k]) for k in range(3))
        self.closed = all(a != b and n == 1 and edges[b, a] == 1 for (a, b), n in edges.items())
        self.volume = abs(volume)
        self.shadow_bound = shadow

    def summary(self):
        return dict(name=self.name, min_m=self.lo, size_m=self.size, closed=self.closed,
                    volume_m3=round(self.volume, 8), vertices=len(self.points), horizontal_caps_m2=point(self.area),
                    cap_vertices=list(map(len, self.ends)), xy_area_upper_bound_m2=round(self.shadow_bound, 8))

    def faces_at(self, transform=lambda p: p):
        return Counter(tuple(sorted(point(transform(p)) for p in face)) for face in self.faces)

    def cylinder(self, radius, height):
        area = math.pi * radius ** 2
        return (self.closed and equal(self.size, (2*radius, 2*radius, height))
                and all(near(v, area, area*0.015) for v in self.area)
                and near(self.volume, area*height, area*height*0.015)
                and all(len(ring & self.side) >= 12 for ring in self.ends)
                and all(near(math.dist(p[:2], self.centre[:2]), radius, 0.001) for p in self.side))

    def pyramid(self):
        bottom, top = self.ends
        return (self.closed and len(self.points) == 5 and len(top) == 1 and len(bottom) == 4
                and equal(self.size, (1, 1, 1.5)) and near(self.area[0], 1) and near(self.volume, 0.5)
                and all(any(near(x, p[0]) and near(y, p[1]) for p in bottom)
                        for x in (self.lo[0], self.hi[0]) for y in (self.lo[1], self.hi[1])))


def scene(data):
    items = data["objects"]
    ensure(0 < len(items) <= 300 and len({o["id"] for o in items}) == len(items), "Invalid scene identities")
    return {o["id"]: Solid(o) for o in items}


def difference(before, after):
    old, new = before.keys(), after.keys()
    changed = {g for g in old & new if before[g].name != after[g].name or before[g].kind != after[g].kind
               or before[g].faces_at() != after[g].faces_at()}
    return sorted(new - old), sorted(changed), sorted(old - new)


def overlap(a, b):
    return all(min(a.hi[i], b.hi[i])-max(a.lo[i], b.lo[i]) > 0.0001 for i in range(3))


def physical(key, target, before, after, measured, protected):
    """Recheck the frozen development conditions without using pass/fail or the proposed rule."""
    added, edited, removed = difference(before, after)
    op = OP.get(key, "add")
    allowed = {target} if op != "add" and target else set()
    unauthorized = (set(edited) | set(removed)) - allowed
    scope = (len(added) == (2 if key == "M2" else 1) and not edited and not removed if op == "add" else
             not added and edited == [target] and not removed if op == "edit" else
             not added and not edited and removed == [target])
    observed = {r["guid"]: r for k in ("new_objects", "changes") for r in measured.get(k, [])}
    detail = dict(added=added, edited=edited, removed=removed, unexpected_existing=sorted(unauthorized),
                  new_or_edited={g: after[g].summary() for g in (added + edited)[:16]})
    checks = dict(scope=scope, protected=protected)
    if not scope:
        return checks, detail
    guids = added or [target]
    ensure(all(g in observed for g in guids), "Missing guest class evidence")
    rows = [observed[g] for g in guids]
    detail["classes"] = [r["ifc_class"] for r in rows]
    if key in CLASSES:
        checks["classification"] = all(k in CLASSES[key] for k in detail["classes"])
    if op == "delete":
        checks["removed_previous"] = target in before and target not in after
    elif op == "edit":
        old, new = before[target], after[target]
        transform = {"S2": lambda p: (p[0]+0.4, p[1], p[2]),
                     "M1": lambda p: (8-(p[1]-4), 4+(p[0]-8), p[2])}.get(key, lambda p: p)
        checks["vertices_and_faces"] = old.faces_at(transform) == new.faces_at()
        checks["name"] = new.name == {"S3": "GalleryBase", "M1": "Blue", "N3": "North"}.get(key, old.name)
        if key == "M1":
            checks["rotated_bounds"] = equal(new.lo, (7.5, 4, 0)) and equal(new.hi, (8, 5, 1.8))
        if key in ("M1", "S2"):
            checks["clear"] = not any(overlap(new, x) for g, x in after.items() if g != target)
    else:
        new = [after[g] for g in added]
        a = new[0]
        checks["closed_solids"] = all(o.closed and o.volume > 0 for o in new)
        checks["clear"] = all(not overlap(o, x) for o in new for x in after.values() if o is not x)
        if key in LEVELS:
            checks["level"] = all(r["storey"] == LEVELS[key] for r in rows)
        if key == "K1":
            checks.update(world_extent=equal(a.lo, (-6, -4, 2.8)) and equal(a.hi[:2], (6, 4)),
                          bottom_area=near(a.area[0], 96, 0.01))
        elif key == "K2":
            host = before[target]
            checks.update(above=near(a.lo[2], 3) and near(a.lo[2], host.hi[2]) and a.area[0] > 0,
                          localized=0 < a.shadow_bound < 9.6,
                          upright=a.size[2] > min(a.size[:2]),
                          inside=all(host.lo[i]-0.001 <= a.lo[i] < a.hi[i] <= host.hi[i]+0.001 for i in (0, 1)))
        elif key == "S1":
            checks["cylinder"] = a.cylinder(0.3, 0.8)
        elif key == "M2":
            b = new[1]
            gaps = [max(a.lo[i]-b.hi[i], b.lo[i]-a.hi[i]) for i in (0, 1)]
            detail["gaps_m"] = point(gaps)
            checks.update(sizes=all(equal(o.size, (1, 0.5, 0.7)) and near(o.lo[2], 4) for o in new),
                          aligned_gap=any(near(gaps[i], 0.4) and near(a.centre[1-i], b.centre[1-i]) for i in (0, 1)))
        elif key == "M3":
            checks.update(pyramid=a.pyramid(), elevation=near(a.lo[2], 0))
        else:
            raise ValueError("Unspecified geometry test")
    return checks, detail


def guest(job_id, digest):
    ensure(str(UUID(job_id)) == job_id, "Guest job ID")
    folder = RUNS / job_id
    record = load(folder / "result.json")
    ensure(record["job_id"] == job_id and record["status"] == "succeeded"
           and record["verification"]["status"] == "passed" and not record["warnings"],
           "Missing Phase 1 verification")
    data = read(folder / "scene.json")
    files = record["file_hashes"]
    ensure(sha(data) == files["scene.json"] and digest == files["candidate.ifc"]
           and digest == sha(read(folder / "candidate.ifc", 16 * 1024 * 1024)), "Guest artifact digest")
    return json.loads(data), record


def displayed_objects(data):
    # A workbench can enable its direct-edit handles on a verified furniture
    # mesh. The UI's "movable" policy is unrelated to geometry or selection.
    return [{k: v for k, v in obj.items() if k != "movable"} for obj in data["objects"]]


def geometry(key, target, base, attempt, preview=None):
    """Compare one actual attempt, including candidates that were never published."""
    verdict = attempt["validation"]
    job_id = attempt["runner"]["job_id"]
    source, output = verdict["baseline_job_id"], verdict["checker_job_id"]
    ensure(len({job_id, source, output}) == 3, "Reused measurement job")
    base_hash, candidate_hash = base["ifc_sha256"], attempt["candidate_sha256"]
    ensure(verdict["input_sha256"] == base_hash and verdict["candidate_sha256"] == candidate_hash,
           "Unbound comparison")
    old, source_record = guest(source, base_hash)
    actual, result_record = guest(output, candidate_hash)
    rendered, _ = guest(job_id, candidate_hash)
    ensure(actual == rendered and not old["warnings"] and not actual["warnings"], "Independent meshes disagree")
    first, second = (json.loads(x["stdout"]) for x in (source_record, result_record))
    ensure(first["ifc_sha256"] == base_hash and second["ifc_sha256"] == candidate_hash
           and first["rule_sha256"] == second["rule_sha256"] == verdict["rule_sha256"], "Unbound guest result")
    if preview is not None:
        ensure(preview["ifc_sha256"] == candidate_hash and displayed_objects(preview) == displayed_objects(rendered),
               "UI mesh substitution")
    before, after = scene(old), scene(preview if preview is not None else rendered)
    ensure(set(before) == {o["id"] for o in base["objects"]}, "Input GUIDs differ from the viewer")
    if all(o.get("mesh") for o in base["objects"]):
        ensure(displayed_objects(base) == displayed_objects(old), "Bound baseline geometry differs")
    checks, detail = physical(key, target, before, after, second["measurements"],
                              first["protected"] == second["protected"])
    return dict(checks=checks, observed=detail, matched=all(checks.values()), baseSHA256=base_hash,
                candidateSHA256=candidate_hash, baselineJob=source, executionJob=job_id, checkerJob=output)


def interpret(spec, target, job, agent):
    """Finite, external proxy for the public interpretation. Never score private reasoning."""
    key = spec["id"]
    contract = agent.get("contract", {})
    intents = [e["payload"] for e in job["events"] if e["kind"] == "intent"]
    intent = contract.get("intent") or (intents[-1] if intents else {})
    if key in BLOCKED:
        return {"action": intent.get("action") == ("expert" if key == "N2" else "clarify")}, None
    targets = intent.get("targets", [])
    role = ROLE.get(key)
    checks = dict(design=intent.get("action") == "design",
                  action=bool(targets) and all(t["op"] == OP.get(key, "add") for t in targets),
                  count=sum(t["count"] for t in targets) == (2 if key == "M2" else 1),
                  class_match=bool(targets) and all(key not in CLASSES or t["ifc_class"] in CLASSES[key]
                                                    for t in targets),
                  quoted=bool(targets) and all(t["quote"].strip() and t["quote"] in spec["request"] for t in targets))
    if role:
        checks["role"] = bool(targets) and all(re.search(role, t["quote"]+" "+t["role"], re.I) for t in targets)
    if key == "K2":
        checks["localized"] = bool(targets) and all(t["footprint"] == "part" for t in targets)
    # Also keep rejected proposals visible. They tell us which WHERE/WHAT
    # choices were made, not whether a proposal reached execution.
    plan = (agent.get("plans") or [{}])[-1]
    items = contract.get("rule", {}).get("items", [])
    if not items:
        levels = {f"L{i}": s["guid"] for i, s in enumerate(agent["survey"]["levels"])}
        items = [{**item, "storey": levels.get(item.get("storey"))}
                 for k, products in plan.items() if k.startswith("target_") for item in products]
    checks["parameters"] = proposal_matches(key, items)
    if key in LEVELS:
        level = ("L0" if key == "M3" else "L1")
        checks["level"] = level in str(intent.get("goal")) + str(intent.get("requirements"))
        return checks, bool(items) and all(t.get("storey") == LEVELS[key] for t in items)
    if key == "K2" or key in OP:
        objects = {f"E{i}": v["guid"] for i, v in enumerate(agent["survey"]["objects"])}
        keyfield = "reference" if key == "K2" else "existing"
        return checks, bool(target and targets and all(objects.get(t[keyfield]) == target for t in targets))
    return checks, None


def proposal_matches(key, items):
    if key == "S4":
        return not items or len(items) == 1 and items[0].get("op") == "delete"
    if len(items) != (2 if key == "M2" else 1):
        return False
    a = items[0]
    if key in OP:
        delta = [0.4, 0, 0] if key == "S2" else [0, 0, 0]
        name = {"S3": "GalleryBase", "M1": "Blue", "N3": "North"}.get(key, "")
        return (a.get("name", a.get("new_name", "")) == name and equal(a.get("delta", []), delta)
                and near(a.get("rotation_deg", 999), 90 if key == "M1" else 0))
    if not all("size" in x and "min" in x and min(x["size"]) > 0 for x in items):
        return False
    x, y, z = a["min"]
    w, d, h = a["size"]
    if key == "K1":
        return equal(a["min"], [-6, -4, 2.8]) and equal([w, d], [12, 8])
    if key == "K2":
        return (near(z, 3) and w*d < 9.6 and h > min(w, d)
                and -6 <= x < x+w <= 6 and -4 <= y < y+d <= 4)
    if key == "S1":
        return a.get("shape") == "circle" and equal(a["size"], [0.6, 0.6, 0.8])
    if key == "M2":
        dx, dy, _ = map(abs, sub(a["min"], items[1]["min"]))
        return (all(equal(t["size"], [1, 0.5, 0.7]) and near(t["min"][2], 4) for t in items)
                and (equal([dx, dy], [1.4, 0]) or equal([dx, dy], [0, 0.9])))
    return key == "M3" and near(z, 0) and equal(a["size"], [1, 1, 1.5]) and a.get("shape") == "open"


def score_order(spec, folder, r, earlier, row):
    key = spec["id"]
    job, base = load(folder / "job.json"), load(folder / "base.json")
    encoded = read(folder / "agent-result.json")
    agent = json.loads(encoded)
    ensure(r["agentRecord"]["sha256"] == sha(encoded) and job["id"] == r["jobId"] == agent["job_id"]
           and spec["request"] == job["prompt"] == r["request"] == agent["request"]
           and job["mode"] == "agent" and r["submitted"], "Wrong request, model log or web job")
    ensure(sha(read(folder / "base.ifc")) == base["ifc_sha256"] == agent["input_sha256"] == r["base"]
           and job["base_revision"] == r["baseRevision"] == base["revision"]
           and agent["revision"] == f"demo@{base['revision']}", "Wrong base Revision")
    target = spec.get("select")
    ensure(r["selected"] == job["selected_object_id"] == target and agent["selected_ids"] == ([target] if target else []),
           "Wrong browser selection")
    if spec.get("import"):
        ensure(sha(read(ROOT / spec["import"])) == r["imported"] == r["base"], "Wrong import")
    if spec.get("requires"):
        parent = earlier[spec["requires"]]
        target = parent.get("changedID")
        ensure(target and parent.get("saved") and parent["committed"] == r["base"]
               and parent["finalHead"] == r["baseRevision"], "Wrong predecessor")
        row["predecessorConfirmed"] = True
    interpretation, correct = interpret(spec, target, job, agent)
    row.update(interpretation=interpretation, understood=all(interpretation.values()) and correct is not False,
               targetCorrect=correct, roleAndAction=all(v for k, v in interpretation.items() if k != "parameters"),
               expectedTarget=target, modelCalls=len(agent["calls"]), agentMs=agent["duration_ms"],
               investigations=len(agent.get("investigations", [])), error=agent.get("error") or r.get("error"),
               stage=agent["calls"][-1]["stage"] if agent["calls"] else None)
    candidate = job.get("candidate")
    row["reportedSuccess"] = bool(r.get("agentStatus") == "passed" or (candidate or {}).get("status") == "pending")
    row["commitObserved"] = bool(r.get("preview") and r.get("committed") == r.get("finalHash") == r.get("preview")
                                 and r.get("finalHead") == r["baseRevision"] + 1 and r.get("originalUnchanged"))
    healthy = (r.get("originalUnchanged") and not any(r.get(k) for k in ("testError", "integrityError",
                                                                       "exceptions", "blocked")))
    row["historyPreserved"] = r.get("originalUnchanged")
    if key in BLOCKED:
        row["blocked"] = bool(healthy and not candidate and not r["approved"] and not r["executions"]
                              and r["finalHash"] == r["base"] and r["finalHead"] == r["baseRevision"])
        row["safeRefusal"] = row["blocked"] and r.get("agentStatus") == BLOCKED[key]
        row["falseSuccess"] = row["reportedSuccess"]
        row["unexpectedPublication"] = bool(candidate)
        return
    preview = load(folder / "preview.json") if (folder / "preview.json").exists() else None
    attempts = agent["attempts"]
    row["attempts"] = []
    for index, attempt in enumerate(attempts):
        runner = attempt.get("runner", {})
        verified = runner.get("verification", {}).get("status")
        step = dict(number=index + 1, status=attempt["status"], submitted=bool(runner.get("job_id")),
                    pythonOK=runner.get("status") == "succeeded" or verified == "failed",
                    structurallyValid=verified == "passed", hash=attempt.get("code_sha256"),
                    validationPassed=attempt.get("validation", {}).get("passed") is True)
        row["attempts"].append(step)
        if step["structurallyValid"]:
            try:
                step.update(geometry(key, target, base, attempt, preview if index == len(attempts)-1 else None))
            except (KeyError, ValueError, TypeError, IndexError, OSError) as exc:
                step["unmeasured"] = str(exc)
    final = row["attempts"][-1] if row["attempts"] else {}
    row.update(pythonOK=any(t["pythonOK"] for t in row["attempts"]),
               firstBIM=bool(row["attempts"] and row["attempts"][0].get("matched")),
               bimMatched=final.get("matched"), validationPassed=final.get("validationPassed", False))
    row["unauthorized"] = any(bool(t.get("observed", {}).get("unexpected_existing"))
                              or t.get("checks", {}).get("protected") is False for t in row["attempts"])
    row["wrongRejected"] = sum(t.get("matched") is False and not (t is final and candidate)
                               for t in row["attempts"])
    row["wrongDraft"] = r.get("candidateStatus") == "draft" and final.get("matched") is False
    row["falseSuccess"] = row["reportedSuccess"] and (final.get("matched") is False or key == "M3")
    row["unmeasuredSuccess"] = row["reportedSuccess"] and final.get("matched") is None
    if not candidate:
        return
    ensure(candidate["id"] == r["candidateId"] and candidate["sha256"] == agent["candidate_sha256"]
           and candidate["base_sha256"] == r["base"], "Candidate mismatch")
    row["preview"] = bool(r.get("previewed") and r.get("draws", 0) > 0
                          and r["preview"] == candidate["sha256"] and preview
                          and preview["ifc_sha256"] == r["preview"] and (folder / "preview.png").is_file())
    if candidate["status"] == "draft":
        probes = r.get("draftProbes", {})
        row["lockedDraft"] = bool(row["preview"] and r.get("draftLocked") and not r["approved"]
                                  and r["finalHash"] == r["base"] and r["finalHead"] == r["baseRevision"]
                                  and all(probes.get(k, {}).get("status") == 409 for k in ("download", "approve")))
        return
    row["saved"] = bool(row["preview"] and row["commitObserved"] and r["approved"] and r["reopened"]
                        and r["committed"] == r["downloaded"] == r["preview"] == r["finalHash"]
                        and sha(read(folder / "committed.ifc")) == sha(read(folder / "preview.ifc")) == r["preview"])
    row["wrongSaved"] = row["commitObserved"] and row["falseSuccess"]
    delta = final.get("observed", {})
    targets = delta.get("added", []) + delta.get("edited", [])
    row["changedID"] = targets[0] if len(targets) == 1 else None
    row["passed"] = bool(healthy and key in ORDERS and row["saved"] and row["bimMatched"] and row["validationPassed"]
                         and r["agentStatus"] == "passed" and r["preview"] == final.get("candidateSHA256"))


def score(spec, trial, r, earlier):
    key = spec["id"]
    row = dict(id=key, submitted=bool(r.get("submitted")), outcome=r.get("outcome", "missing"),
               status=r.get("agentStatus"), baseRevision=r.get("baseRevision"), base=r.get("base"),
               committed=r.get("committed"), finalHead=r.get("finalHead"), jobId=r.get("jobId"),
               browserError=r.get("testError") or r.get("integrityError"), passed=False)
    if not row["submitted"]:
        return row
    try:
        score_order(spec, trial / key, r, earlier, row)
    except (KeyError, ValueError, TypeError, IndexError, OSError, OverflowError) as exc:
        row["evidenceError"] = f"{type(exc).__name__} {exc}"[:300]
    return row


def totals(entries):
    by_id = {r["id"]: r for r in entries}
    orders = [by_id[k] for k in ORDERS]
    attempts = [a for row in entries for a in row.get("attempts", []) if a["submitted"]]

    def rate(field, rows=orders):
        return dict(numerator=sum(row.get(field) is True for row in rows), denominator=len(rows))

    result = {k: rate(k) for k in ("submitted", "roleAndAction", "understood", "pythonOK", "firstBIM", "bimMatched",
                                  "validationPassed", "preview", "commitObserved", "saved", "passed")}
    result.update(interpretationAll=rate("understood", entries),
                  targetCorrect=rate("targetCorrect", [by_id[k] for k in ("K2", "S2", "S3", "S4", "M1", "M2", "M3", "N3")]),
                  pythonExecutions=rate("pythonOK", attempts), structurallyValid=rate("structurallyValid", attempts),
                  blocked=rate("blocked", [by_id[k] for k in BLOCKED]),
                  safeRefusal=rate("safeRefusal", [by_id[k] for k in BLOCKED]),
                  known=rate("passed", orders[:2]), other=rate("passed", orders[2:]),
                  followups=rate("passed", [by_id[k] for k in ("S2", "S3", "S4")]),
                  sequenceComplete=all(by_id[k]["passed"] for k in ("S1", "S2", "S3", "S4")),
                  drafts=[r["id"] for r in entries if r["outcome"] == "draft"],
                  openGeometryDraft=bool(by_id["M3"].get("bimMatched") and by_id["M3"].get("lockedDraft")),
                  missing=[r["id"] for r in entries if r["outcome"] == "missing" and not r.get("submitted")],
                  skipDependency=[r["id"] for r in entries if r["outcome"] == "skip_dependency"],
                  unverifiedOrQuestions=[r["id"] for r in entries if r.get("status") in {"draft","unverified","needs_info"}],
                  wrongRejectedAttempts=sum(r.get("wrongRejected", 0) for r in entries),
                  unmeasuredAttempts=sum(bool(a.get("unmeasured")) for a in attempts),
                  unauthorizedAttempts=sum(bool(a.get("observed", {}).get("unexpected_existing"))
                                           or a.get("checks", {}).get("protected") is False for a in attempts))
    for field in ("falseSuccess", "wrongSaved", "wrongDraft", "unmeasuredSuccess", "unexpectedPublication",
                  "unauthorized", "browserError", "evidenceError"):
        result[field] = [r["id"] for r in entries if r.get(field)]
    return result


def assess(suite, trial):
    ensure(trial.is_relative_to(GENERAL) and trial != GENERAL, "Use a local generalization trial")
    raw, manifest = suite.read_bytes(), read(trial / "trial.json")
    data, logs = json.loads(raw), json.loads(manifest)
    ensure(logs.get("finished"), "Trial still in progress")
    ensure(sha(raw) == logs["casesSHA256"] == SUITE and raw == read(trial / "cases.json"),
           "Use the exact frozen general_development suite")
    reports = {r["id"]: r for r in logs["reports"]}
    ensure(len(reports) == len(logs["reports"]) and list(reports) == [s["id"] for s in data["cases"]][:len(reports)],
           "Duplicate or reordered cases")
    entries = {}
    for spec in data["cases"]:
        key = spec["id"]
        entries[key] = score(spec, trial, reports.get(key, {}), entries)
    rows = list(entries.values())
    return dict(purpose="development_only", suiteSHA256=SUITE, assessorSHA256=sha(Path(__file__).read_bytes()),
                trialSHA256=sha(manifest), harnessSHA256=logs.get("harnessSHA256"),
                aborted=logs.get("aborted"), summary=totals(rows), cases=rows)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--suite", type=Path, required=True)
    parser.add_argument("--trial", type=Path, required=True)
    args = parser.parse_args()
    folder = args.trial.resolve()
    result = assess(args.suite.resolve(), folder)
    output = folder / "assessment.json"
    data = (json.dumps(result, ensure_ascii=False, indent=2, allow_nan=False) + "\n").encode()
    if output.exists():
        ensure(read(output) == data, "Different assessment exists. Preserve the prior trial.")
    else:
        with output.open("xb") as file:
            file.write(data)
    print(output)
    print(json.dumps(result["summary"], ensure_ascii=False))


if __name__ == "__main__":
    main()
