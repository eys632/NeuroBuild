"""Four held-out numerical briefs and hand tables, with no solid generation."""
from forms10 import Problem, encode, compare_probe, probe

# Each tuple has two public values followed by base, signed offset, size and hand endpoints.
# The last step restores the initial values. No starting expression is supplied.
TABLE = {
    1: ("mn", dict(axis="X", align="center", base="2*m+1", offset=-26, size="n"), [
        (30, 15, 61, -26, 15, 27.5, 42.5), (43, 15, 87, -26, 15, 53.5, 68.5),
        (30, 27, 61, -26, 27, 21.5, 48.5), (43, 27, 87, -26, 27, 47.5, 74.5),
        (30, 15, 61, -26, 15, 27.5, 42.5)]),
    2: ("qr", dict(axis="Y", align="max", base=-73, offset="3*q", size="2*r+3"), [
        (9, 11, -73, 27, 25, -71, -46), (17, 11, -73, 51, 25, -47, -22),
        (9, 15, -73, 27, 33, -79, -46), (17, 15, -73, 51, 33, -55, -22),
        (9, 11, -73, 27, 25, -71, -46)]),
    3: ("kj", dict(axis="Z", align="min", base="-k/2", offset=8, size="j+6"), [
        (58, 35, -29, 8, 41, -21, 20), (36, 35, -18, 8, 41, -10, 31),
        (58, 17, -29, 8, 23, -21, 2), (36, 17, -18, 8, 23, -10, 13),
        (58, 35, -29, 8, 41, -21, 20)]),
    4: ("av", dict(axis="Z", align="center", base=93, offset="-a/4", size="v/2"), [
        (48, 36, 93, -12, 18, 72, 90), (92, 36, 93, -23, 18, 61, 79),
        (48, 18, 93, -12, 9, 76.5, 85.5), (92, 18, 93, -23, 9, 65.5, 74.5),
        (48, 36, 93, -12, 18, 72, 90)]),
}
STEPS = ("start", "move", "size", "both", "restore")


def public(family):
    names, spec, table = TABLE[family]
    return dict(inputs=dict(zip(names, table[0][:2], strict=True)), relation=dict(spec))


def diagnose(family, arm, text):
    names, spec, table = TABLE[family]
    result = dict(stage="pass", states={})
    for step, (x, y, base, offset, size, lo, hi) in zip(STEPS, table, strict=True):
        p = dict(zip(names, (x, y), strict=True))
        truth = dict(spec, base=base, offset=offset, size=size, start=lo, end=hi)
        try:
            item = probe(text, arm, spec["axis"], p)
        except Problem as error:
            relation = error.stage == "relation"
            state = dict(ok=False, coordinate=None, copied=False if relation else None,
                         diagnosis="relation" if relation else "expression",
                         error=error.stage, reason=str(error))
        else:
            state = compare_probe(item, truth)
            state.update(start=item["start"], operands=item["positions"])
        result["states"][step] = dict(inputs=p, truth=truth, **state)
        if not state["ok"] and result["stage"] == "pass":
            first = "submission" if "error" in state else "initial"
            result.update(stage=first if step == "start" else "edit", first=step,
                          diagnosis=state["diagnosis"])
    result["coordinates"] = all(s["coordinate"] is True for s in result["states"].values())
    return result


def controls():
    checked = {}
    for family, (_, spec, _) in TABLE.items():
        text = encode(dict(start=dict(op="place", **spec))).decode()
        result = diagnose(family, "operator", text)
        if result["stage"] != "pass":
            raise ValueError(("diagnostic hand control", family, result))
        checked[family] = result["states"]
    return checked
