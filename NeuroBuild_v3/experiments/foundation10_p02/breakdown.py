"""Post-scoring evidence. No evaluator, CAD, transport or model is called here."""
from collections import Counter

import axis10
import design10
import forms10
import measure10
import oracle10


def _differences(reference, chosen):
    """Diagnostic references are specified. Natural references are one possible convention."""
    different = [field for field in ("axis", "align") if reference[field] != chosen[field]]
    different.extend(field for field in ("base", "offset", "size")
                     if abs(reference[field] - chosen[field]) > 1e-9)
    if "offset" in different:
        def sign(value):
            return (value > 1e-9) - (value < -1e-9)
        if sign(reference["offset"]) != sign(chosen["offset"]):
            different.append("direction")
    return different


def _features(slot, inputs):
    """Focal intervals from the frozen material cells, with one descriptive frame per interval."""
    family = slot["family"]
    target = oracle10.occupancy(family, slot["intent"], inputs)
    o = target["o"]

    def feature(axis, lo, hi, base, align):
        point = {"min": lo, "max": hi, "center": (lo+hi)/2}[align]
        return dict(axis=axis, interval=[lo, hi], size=hi-lo, base=base, align=align, offset=point-base)

    first = slot["intent"] == "a"
    if family == 1:
        j = target["j"][0]
        return [feature("X", j[0], j[3], (o[0][0]+o[0][3])/2 if first else o[0][3], "max")]
    if family == 2:
        middle = oracle10.witness(family, target)
        return [feature("X", o[2][3], o[3][0], middle, "max"),
                feature("X", o[3][3], o[4][0], middle, "min")]
    if family == 3:
        return [feature("Y", o[1][1], o[1][4], o[0][4], "min")]
    if family == 4:
        return [feature("Y", o[1][4], o[2][1], o[0][1], "center")]
    if family == 5:
        base = o[1][5] if first else o[2][5]
        return [feature("Z", part[2], part[5], base, "max") for part in (o[2], o[4])]
    j = target["j"][0]
    return [feature("Z", j[2], j[5], o[0][5], "min")]


def _boxes(doc, inputs, family):
    """Trace unambiguous, untransformed rectangular sweeps only, in either arm."""
    rows = doc["rows"]
    values = axis10.inspect_edit(rows, doc["trace"], inputs)["numbers"]
    commands = dict(rows)
    wanted = "j" if family in (1, 6) else "o"
    tools = family in (2, 4, 5)
    pending, seen, boxes = [(wanted, False)], set(), []

    def number(value):
        return values[value[1:]] if isinstance(value, str) else value

    while pending:
        name, tool = pending.pop()
        if (name, tool) in seen:
            continue
        seen.add((name, tool))
        op, *args = commands[name]
        if op == "union":
            pending.extend((arg[1:], tool) for arg in args)
            continue
        if op == "cut" and not tool:
            pending.extend(((args[0][1:], False), (args[1][1:], True)))
            continue
        if op != "extrude":
            return []
        if tool != tools:
            continue
        profile = commands[args[0][1:]]
        dx, dy, dz = map(number, args[1])
        if profile[0] != "rect" or dx or dy or not dz:
            return []
        x, y, z = map(number, profile[1])
        w, d = map(number, profile[2:])
        if w <= 0 or d <= 0:
            return []
        boxes.append(dict(extrude=name, width=w, X=[x, x+w], Y=[y, y+d], Z=sorted([z, z+dz]),
                          sweep="+" if dz > 0 else "-"))
    if family == 2:
        boxes.sort(key=lambda b: b["X"][0])  # left, then right opening
    elif family == 3:
        boxes = [b for b in boxes if _matches(b["X"], [-40, 90])]  # canopy
    elif family == 5:
        boxes.sort(key=lambda b: b["width"])  # narrow and wide parts of the aperture
        if not _matches([b["width"] for b in boxes], [160, 280]):
            return []
    return boxes


def _matches(a, b):
    return len(a) == len(b) and all(abs(x-y) <= measure10.LENGTH+1e-10 for x, y in zip(a, b))


def _natural(slot, doc):
    """Compare nominal intervals without treating a different decomposition as a failure."""
    placements = {entry["path"]: entry for entry in doc.get("trace", {}).get("placements", [])}
    states = {}
    for step, state in doc["states"].items():
        if "placements" not in state or state["role"] == "invalid":
            continue
        features = _features(slot, state["inputs"])
        boxes = _boxes(doc, state["inputs"], slot["family"])
        matches = []
        if len(features) == len(boxes):
            for expected, box in zip(features, boxes, strict=True):
                axis = expected["axis"]
                chosen = []
                for position in state["placements"]:
                    raw = placements[position["path"]]["raw"]
                    if raw["axis"] != axis:
                        continue
                    for span in position["spans"]:
                        if span["extrude"] == box["extrude"]:
                            values = dict(position, axis=axis, align=raw["align"])
                            chosen.append(dict(path=position["path"], direction=span["direction"],
                                               size_match=span["size_match"],
                                               differences=_differences(expected, values)))
                matches.append(dict(reference=expected, extrude=box["extrude"], command=box[axis],
                                    sweep=box["sweep"], places=chosen,
                                    matched=_matches(box[axis], expected["interval"])))
        states[step] = dict(status=state["status"], features=matches,
                            interval_ok=all(m["matched"] for m in matches) if matches else None)

    first = doc.get("first")
    failure = states.get(first, {})
    assembly = failure.get("interval_ok") is True and failure["status"] == "geometry"
    return dict(states=states, assembly_candidate=assembly,
                valid_edit_loss=doc["row"]["stage"] == "edit",
                issue=doc.get("issue"), axis_conflict=doc.get("reason") == "vector axis mismatch")


def _diagnostic(slot, doc, reply):
    rows = {}
    for step, state in doc["states"].items():
        row = dict(coordinate=state["coordinate"], copied=state["copied"], differences=None,
                   diagnosis=state["diagnosis"])
        if slot["arm"] == "operator":
            if state.get("error") == "relation":
                row["differences"] = ["axis"]
            elif state.get("operands"):
                raw = forms10._response(reply["text"], "operator")
                chosen = dict(state["operands"][0], axis=raw["axis"], align=raw["align"])
                row["differences"] = _differences(state["truth"], chosen)
        rows[step] = row
    return rows


def _pairs(rows):
    """Same family, seed and intent. Keep each direction and both original keys."""
    cells = {}
    for row in rows:
        cells.setdefault((row["family"], row["seed"], row["intent"]), {})[row["arm"]] = row
    pairs = []
    for (family, seed, intent), arms in cells.items():
        passed = tuple(arms[a]["stage"] == "pass" for a in design10.ARMS)
        outcome = {(True, True): "both", (False, True): "recovered",
                   (True, False): "lost", (False, False): "neither"}[passed]
        pairs.append(dict(family=family, seed=seed, intent=intent, outcome=outcome,
                          keys=[arms[a]["key"] for a in design10.ARMS]))
    return pairs


def analyze(result, docs, replies):
    items = {"natural": [], "diagnostic": []}
    differences = {group: Counter() for group in items}
    coverage = Counter()
    for slot in design10.schedule():
        key = slot["key"]
        doc = docs[key]
        row = dict(**slot, stage=doc["row"]["stage"], first=doc.get("first"),
                   response_stage=doc["response_stage"], proof=result["proofs"][key],
                   usage={k: doc["row"].get(k) for k in ("tokens_in", "tokens_out", "latency_ms")})
        if slot["study"] == "natural":
            row.update(_natural(slot, doc))
            for flag in ("selected", "connected"):
                row[flag] = doc["row"].get(flag)
            places = [p for s in row["states"].values() for match in s["features"] for p in match["places"]]
            if places:
                coverage["natural"] += 1
            labels = {label for place in places for label in place["differences"]}
            if row["axis_conflict"]:
                labels.add("axis")
        else:
            row["states"] = _diagnostic(slot, doc, replies[key])
            if any(s["differences"] is not None for s in row["states"].values()):
                coverage["diagnostic"] += 1
            labels = {label for s in row["states"].values() for label in (s["differences"] or [])}
        differences[slot["study"]].update(labels)
        items[slot["study"]].append(row)
    natural = items["natural"]
    return dict(metrics=result["metrics"], operations=result["operations"], judgments=items,
                comparisons={name: _pairs(rows) for name, rows in items.items()},
                exploratory=dict(field_differences={k: dict(sorted(v.items())) for k, v in differences.items()},
                                 operand_coverage=dict(coverage),
                                 assembly_candidates=[r["key"] for r in natural if r["assembly_candidate"]],
                                 valid_edit_losses=[r["key"] for r in natural if r["valid_edit_loss"]],
                                 connected_and_passed=sum(r["connected"] is True and r["stage"] == "pass"
                                                          for r in natural)))
