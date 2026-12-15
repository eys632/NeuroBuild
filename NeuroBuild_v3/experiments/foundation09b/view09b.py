"""Build one disconnected, read-only view of Study 9b's newly submitted B items.

Read only already-scored observations and the matching calibration runs. No shape
commands, model messages, private file paths, or process identifiers are exported.
"""
from pathlib import Path
import re
import sys

from offline09b import LAB, encode, parse, read, require, sha
from vocabulary09b import WORDS, _decode
from verify09b import BUDGET_SHA

HERE = Path(__file__).absolute().parent
ORIGINAL = HERE.parent / "foundation09"
PHASE = LAB / "09b/s09b-20261215-p01/phase2"
EVIDENCE = {"compound": "부위 명사로 끝나는 합성어", "possessive": "‘의’ 다음에 기하 명사",
            "counter": "바로 뒤에 개수 표현"}
RENDER_SHA = "a16ffb49b0f425db87d7cca1fdaadb53c96a57f6d447f7c1b654f91d55514de6"
STYLE_SHA = "d8d02b26c3e13f885e60faeeda9eb167aa9a1e3ecd4cd141bd874904cec0bafe"


def _reader():
    # A lazy import keeps synthetic export tests independent of the CAD archive.
    sys.path.insert(0, str(ORIGINAL))
    try:
        import viewdata09
        require(Path(viewdata09.__file__).resolve() == ORIGINAL / "viewdata09.py", "unexpected reader")
        return viewdata09
    finally:
        sys.path.pop(0)


def _terms(record, task, answer, info):
    """Match first-stage admitted terms to the unchanged BR and its exact public spans."""
    req = task["request"]
    require(record["decision"] == "new" and record["extras"] and
            sha(req.encode()) == record["public_sha"] and
            sha(answer["first"].encode()) == record["first_sha"], "first response binding")
    specs = _decode(answer["first"])
    defs = {k: "{from} 기준 {to}, {axis}, {unit}".format(**specs[k]) for k in sorted(specs)}
    require(defs == answer["dims"] == info["dims"], "model definitions")
    allowed = WORDS.union(task["outputs"])
    extras = [(k, field, n, term) for k in sorted(specs) for field in ("from", "to")
              for n, term in enumerate(specs[k][field].split(" ")) if term not in allowed]
    require(extras == [(e["key"], e["field"], e["index"], e["token"]) for e in record["extras"]],
            "definition positions")
    evidence = {}
    for e in record["extras"]:
        term = e["token"]
        require(e["status"] == "admit" and re.fullmatch("[가-힣]{2,48}", term), "admission")
        matches = []
        for h in e["witnesses"]:
            lo, hi, end = h["start"], h["stop"], h["word_stop"]
            require(0 <= lo < hi <= end <= len(req) and req[lo:hi] == term and
                    req[lo:end] == h["word"] == term + h["suffix"], "public span")
            if h["evidence"]:
                matches.append(dict(start=lo, stop=hi, word=h["word"],
                                    reasons=[EVIDENCE[code] for code in h["evidence"]]))
        require(matches and evidence.setdefault(term, matches) == matches, "missing noun evidence")
    return [dict(term=k, witnesses=v) for k, v in evidence.items()]


def _baseline(v, case, registry, proof):
    folder = v.REF / case
    result = v._read_json(folder / "result.json")
    info = v.reference(case)
    require(result["success"] and result["case"] == case and result["stable"] == proof[case]["stable"]
            and v._read_json(folder / "submission.json") == info["doc"], "reference identity")
    v._verify_design(result, info)
    return v._arm(case, folder, result, info, registry)


def _model(v, folder, row, info, registry, ref):
    """Use study 9's reader and score proofs, with the already verified 9b vocabulary."""
    case = row["case"]
    require(v._read_json(folder / "verdict.json") == row and info["errors"] == row["errors"] and
            info.get("use", {}) == row["use"] and type(row["success"]) is bool, "verdict")
    result, design = None, None
    if info["doc"] is None:
        require(not row["success"] and "proof" not in row and row["stage"] in info["errors"].values(),
                "unreached design")
    else:
        design, result = v._checked_index(folder, "design")
        require(v._read_json(design / "submission.json") == info["doc"] and result["case"] == case
                and result["stage"] == row["stage"] and result["success"] == row["success"]
                and result["stable"] == row["proof"] and not result["environment"], "design identity")
        v._verify_design(result, info)
    defs = info["dims"]
    trees = {k: v._tree(node, v.TASKS[case]["inputs"]) for k, node in (info.get("trees") or {}).items()}
    require((not trees or trees.keys() == defs.keys()) and row["use"].keys() <= defs.keys() and
            set(row["use"].values()) <= {"solid", "comparison", "unused"}, "binding")
    steps = list(v._steps(case, design, result, trees, registry, ref))
    stage = row["stage"]
    first = result.get("first") if result else None
    if first and stage == "invalid":
        first = next(s["id"] for s in steps if s["near"] == first and not s["success"])
    require(not first or first in {s["id"] for s in steps}, "failed step")
    reason = v.STAGES.get(stage, "미통과")
    if row["errors"]:
        labels = {"R": "관계식", "G": "형상 명령", "join": "결합"}
        reason = " · ".join(labels[k] + " " + v.STAGES.get(code, "미통과") for k, code in row["errors"].items())
    return dict(success=row["success"], reason=reason, first=first, steps=steps, use=row["use"],
                reached=steps[0]["reached"], definitions=defs, dimensions=steps[0]["dimensions"],
                expressions={k: v._formula(node) for k, node in trees.items()},
                diagnostics=v._diagnostics(folder, row, info))


def build(root):
    root = Path(root)
    require(root == PHASE and root.resolve(strict=True) == root, "phase directory")
    v = _reader()
    primary = root / "primary"
    summary = parse(read(primary / "summary.json"))
    rows = summary["rows"]
    stable = [{k: val for k, val in row.items() if not k.endswith("_seconds")} for row in rows]
    require(sha(encode(stable)) == summary["stable"], "primary score binding")
    answers = parse(read(root / "answers.json"))
    records = [r for r in parse(read(root.parent / "offline/decisions.json")) if r["decision"] == "new"]
    budget = parse(read(root.parent / "offline/budget.json", BUDGET_SHA))
    require(len(rows) == len(records) == len(answers) == len(budget["targets"]) == budget["bg_limit"] == 21,
            "incomplete supplement")
    by_key = {row["key"]: row for row in rows}
    require(by_key.keys() == answers.keys(), "duplicate or missing submission")
    proof = v._read_json(v.REF / "proof.json")["evidence"]
    cases, meshes, refs = [], {}, {}
    for record, target in zip(records, budget["targets"], strict=True):
        match = re.fullmatch(r"([a-z]+)-(101|202|303)-BG([ab])", record["key"])
        require(match and record["key"] == target["key"] and record["slot"] == target["slot"] and
                record["first_sha"] == target["first_sha"] and record["rendered_sha"] == target["sha256"],
                "planned request")
        group, seed, side = match.groups()
        key = f"{group}-{seed}-B{side}"
        row = by_key.pop(key)
        case = v.PAIR[group]["ab".index(side)]
        require(row["case"] == case and row["arm"] == "B" and row["side"] == side and
                row["group"] == group and row["seed"] == int(seed) and row["r_key"] == record["br_key"]
                and row["g_key"] == record["key"], "case identity")
        folder = primary / key
        info = v._read_json(folder / "compiled.json")
        nouns = _terms(record, v.TASKS[case], answers[key], info)
        if case not in refs:
            refs[case] = _baseline(v, case, meshes, proof)
        entry = v._case(case, int(seed), refs[case])
        require(row["cohort"] == entry["cohort"], "cohort")
        entry["terms"] = nouns
        entry["arms"]["B"] = _model(v, folder, row, info, meshes, refs[case])
        cases.append(entry)
    return dict(title="기초 연구 9 보완 분석", run="추가 형상 요청 · 본평가 실측", cases=cases, meshes=meshes)


def document(data):
    # Share the frozen software rasterizer only. Never include Node's build/IO code.
    original = read(ORIGINAL / "viewer09.mjs", RENDER_SHA).decode()
    drawing = original[original.index("export function basis("):original.index("export function compare(")]
    drawing = drawing.replace("export function ", "function ")
    style = read(ORIGINAL / "viewer09.css", STYLE_SHA).decode() + "\n" + read(HERE / "view09b.css").decode()
    script = '"use strict"\n' + drawing + read(HERE / "view09b.js").decode()
    require("</script" not in script.lower() and "</style" not in style.lower(), "template boundary")
    raw = encode(data).decode().replace("<", "\\u003c").replace(">", "\\u003e").replace("&", "\\u0026")
    html = read(HERE / "view09b.html").decode()
    for token, text in (("/* STYLE */", style), ("/* SCRIPT */", script), ("/* DATA */", raw)):
        require(html.count(token) == 1, "template placeholder")
        html = html.replace(token, text)
    return html.encode()


def run(root):
    data = build(root)
    content = document(data)
    path = Path(root) / "index.html"
    if path.exists():
        require(read(path) == content, "existing viewer differs")
    else:
        _reader()._publish(path, content)
    return path
