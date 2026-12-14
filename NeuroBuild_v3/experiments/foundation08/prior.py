"""Audit studies 6 and 7 in a separate offline process. Never edits old studies."""
import csv
import io
import json
import re
import sys
from collections import Counter
from pathlib import Path

if not __debug__:
    raise RuntimeError("Assertions must be enabled")
sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "foundation07"))
import disclosure
from common7 import OLD, LAB, Problem, digest, encode, geometry, lang, read, sha
from diagnose import _rows
from pairs7 import DIMS, PAIR, TASKS
from schedule import frozen

OUT = LAB.parent / "08/prior"
PINS = {
    "06/batch/frozen.json": "35debf3c4fe06c72f66489dabfb11862e9255934e81f67bd2a3ab2d580831d9f",
    "06/batch/records.json": "22102b89e431570892ea3edf937f9a881ef89b31166a221da603208ceb7a483c",
    "07/batch/frozen.json": "72a6868311402fe710260c662864cb1baf98d19c8c4b9fe106b03af4d700639d",
    "07/batch/records.json": "e71175f3686f1336d6b2698271ddb3b0fab4527222b9bb099c05445a74753f13",
    "07/primary/summary.json": "3b01ecf741d1193954c96b621085f1e58b3105fcd9bce7d336b4e1c1254c4f94",
}


def verify():
    for name, pin in PINS.items():
        assert sha(LAB.parent / name) == pin, name
    six = frozen(OLD / "batch")  # all 180 historical payloads and file hashes
    seven = disclosure.verify()  # checks the actual HTTP transaction files, including 54 reuses
    assert (LAB / "tables/disclosure.json").read_bytes() == encode(seven)
    assert sha(LAB / "replay/summary.json") == PINS["07/primary/summary.json"]
    rows = []
    for k, item in sorted(seven["rows"].items()):
        if item["scope"] == "synthetic":
            continue
        source = "06" if item["scope"] == "old" else "07"
        entry = read(LAB / "batch/done" / (k + ".json"))
        pair, seed = entry["assignment"]["group"], item["seed"]
        for role, name in zip(("G", "1", "2"), (pair, *PAIR[pair]), strict=True):
            mode = "G" if role == "G" else "R"
            if source == "06":
                key = f"27-{name}-{seed}-{mode}"
                trans = item["reused"][role]
                assert trans["request"] == six["requests"][key]
            else:
                key = f"{k}/{role}"
                trans = item["calls"][role]
            path = LAB.parent / source / "batch/calls" / key
            rec = entry["initial"][role]
            assert rec["calls"] == 1 and trans["stage"] in {"ok", "truncated"}
            raw = read(path / "1/response.json")["message"]["content"].encode("utf8")
            assert raw == rec["text"].encode("utf8") and digest(raw) == rec["attempts"][0]["content_sha"]
            rows.append(dict(source=source, key=k, role=mode, case=name, seed=seed,
                             folder=path.relative_to(LAB.parent).as_posix(), bytes=len(raw), content=digest(raw),
                             **{a:trans[a] for a in ("request", "response", "record", "stage")}))
    assert len({r["folder"] for r in rows}) == len(rows) == 108
    assert Counter((r["source"], r["role"]) for r in rows) == {
        (s, role): n for s in ("06", "07") for role, n in (("R", 36), ("G", 18))}
    return rows


def flags(text, task, dims):
    """Collect evidence only. Do not infer the missing suffix or make any model document runnable."""
    records, complete = _rows(text, [])
    evidence = []

    def mark(kind, at, value):
        evidence.append(dict(kind=kind, at=at, value=value))

    if not complete:
        try:
            json.loads(text, object_pairs_hook=lang.unique)
        except json.JSONDecodeError as exc:
            mark("json", f"line {exc.lineno} col {exc.colno}", text[exc.pos:exc.pos+16])
    # Same pass order as frozen F2 parse + bind. A complete JSON parse precedes name binding.
    names = {key: ("n", 0) for key in (*task["inputs"], *dims)}
    valid = []
    for i, row in enumerate(records, 1):
        try:
            lang.parse("F2", encode([row]).decode())
        except Problem as exc:
            mark("unknown_op" if str(exc).startswith("unknown operation") else "other", f"#{i}", str(exc))
        else:
            valid.append((i, row))
    for i, row in valid:
        name = row["id"]
        if name in names or name == "u":
            mark("duplicate", f"#{i}.id", name)
        else:
            names[name] = lang.SPECS[row["op"]][0], i
    if complete:
        for key in task["outputs"]:
            if names.get(key, (None,))[0] != "s":
                mark("output", "output", key)

    def check(x, kind, at):
        if kind == "v":
            if type(x) is list and len(x) == 3:
                for j, part in enumerate(x):
                    check(part, "n", f"{at}[{j}]")
            else:
                mark("type", at, x)
        elif kind == "n" and type(x) is dict and x.get("op") in lang.MATH:
            mark("numeric_object", at, x)
        elif type(x) is str:
            if kind == "n" and re.search(r"[-+*/]", x):
                mark("numeric_string", at, x)
            elif not x.startswith("@") or x[1:] not in names:
                mark("unresolved" if complete else "unverified", at, x)
            else:
                actual, index = names[x[1:]]
                if actual != kind:
                    mark("type", at, x)
                elif index >= i:
                    mark("order", at, x)
        elif kind != "n" or type(x) not in (float, int):
            mark("type", at, x)

    for i, row in valid:
        _, fields, kinds = lang.SPECS[row["op"]]
        for field, kind in zip(fields.split(), kinds, strict=True):
            check(row[field], kind, f"#{i}.{field}")
    return complete, len(records), evidence


def analyse(row, summary):
    key, group = row["key"], row["case"]
    task = TASKS[PAIR[group][0]]
    rec = read(LAB.parent / row["folder"] / "record.json")
    assert rec["done_reason"] == "stop"
    text = rec["text"]
    complete, count, evidence = flags(text, task, DIMS[group])
    stage, reason = "ok", ""
    try:
        geometry(text, task, DIMS[group])  # frozen static checker only
    except Problem as exc:
        stage, reason = exc.stage, str(exc)
    for case in PAIR[group]:
        old = summary[f"{key}/A/G/{case}"]
        assert old["errors"].get("G") == ([stage, reason] if reason else None)
        assert old["g_hash"] == digest(encode(text)) and stage == old["static"]
    assert bool(evidence) == (stage != "ok")
    return dict(key=key, content=row["content"], parsed_commands=count, complete=complete, stage=stage,
                reason=reason, first=evidence[0]["kind"] if evidence else "ok",
                position=evidence[0]["at"] if evidence else "", evidence=evidence)


def lock(name, raw):
    path = OUT / name
    if not path.exists():
        with path.open("xb") as stream:
            stream.write(raw)
    assert path.read_bytes() == raw, path
    print(name, sha(path))


def table(name, rows):
    buf = io.StringIO(newline="")
    out = csv.DictWriter(buf, fieldnames=list(rows[0]))
    out.writeheader()
    out.writerows(rows)
    lock(name, buf.getvalue().encode("utf-8-sig"))


def main():
    sources = verify()
    summary = read(LAB / "primary/summary.json")["rows"]
    audit = [analyse(r, summary) for r in sources if r["source"] == "07" and r["role"] == "G"]
    stages = Counter(r["stage"] for r in audit)
    first = Counter(r["first"] for r in audit)
    assert stages == {"ok": 4, "syntax": 5, "types": 9}
    assert first == {"ok": 4, "json": 3, "unknown_op": 2, "numeric_object": 6, "numeric_string": 2, "type": 1}
    OUT.mkdir(parents=True, exist_ok=True)
    table("sources.csv", sources)
    table("static.csv", [dict(r, evidence=encode(r["evidence"]).decode()) for r in audit])
    lock("checks.json", encode(dict(pins=PINS, stages=stages, first=first, sources=len(sources), rows=audit)))
    print(stages, first)


if __name__ == "__main__":
    main()
