"""Read-only export of scored, reopened BREP observations for an offline review.

The completed ledger is read without a transport guard. Only verified data fields
are exported. The only formulas shown are controlled R0 expression trees. The geometric observations, including
all tolerances and verdicts, come from the independent readers, never from R0.
"""
from __future__ import annotations

import json
import math
import re
import sys

from aids09 import DIMS, PAIR, TASKS, FAMILY
from compat09 import LAB, digest, encode, interface
from contract09 import OLD, WORDS, AXES
from linux09 import _directory, _publish, _read, _read_json
from oracle09 import boundaries, reference, sequence
from summary09 import summary

REF = LAB / "calibration/ref03"
DEST = LAB / "review-data-dev"
GROUPS = dict(level="수직 원기둥", crossbar="수평 원기둥", pairgap="두 부재의 여백",
              recess="판의 홈", capring="원형 받침", shear="경사 부재",
              slot="판의 관통 구멍", tiers="두 수평판", pad="받침과 윗부재",
              corner="모서리 절단", sleeve="관통 원통", wings="양쪽 날개")
TITLES = dict(slotmid="좌우 여백 균등", slotland="오른쪽 여백 고정", tiergap="두 판 사이 간격 고정",
              tierair="두 빈 높이 균등", padaxis="같은 축의 치수에 비례", padcross="다른 축의 치수에 비례",
              cornersquare="정사각형 제거", cornerlegs="남는 폭과 깊이 지정", sleevewall="관 벽 두께 고정",
              sleevebore="길이에 비례한 구멍", wingtop="기둥 높이에 비례한 윗면", wingfloor="밑면 높이 고정")
LABELS = dict(start="최초", x="첫 변수 변경", xy="둘째 변수 추가 변경", xy_y0="둘째 변수 복원",
              xy_back="정순 원복", y="둘째 변수 변경", yx="첫 변수 추가 변경", yx_x0="첫 변수 복원",
              yx_back="역순 원복", extra_x="추가 조합 첫 변경", extra="추가 조합",
              near="인접 유효값", wide="편집 후 인접 유효값")
STAGES = dict(pass_="전체 통과", ok="실측 통과", syntax="문법 오류", types="자료형 또는 참조 오류",
              definition="중간 치수 정의 형식 오류", order="참조 순서 오류", guard="유효 입력 오거부",
              range="수치 또는 자원 한도 초과", cad="유효 입체 생성 실패", observer="독립 실측 실패",
              infrastructure="실행 환경 문제", initial="최초 형상 불일치", edit="편집 후 형상 불일치",
              invalid="무효 입력 처리 실패", blocked="직전 저장본이 없어 미도달",
              unreached="형상 생성 단계 미도달", transport="호출 실패", uncertain="전송 상태 미확정",
              skipped="치수 정의 실패로 형상 작성 미도달", truncated="생성 한도 도달", expansion="형상 명령 전개 한도 초과")
STAGES["pass"] = STAGES.pop("pass_")
# Use measurements from the reader instead of interpreting the model's dimensions.
FOCUS = dict(level=("하단 Z", "상단 Z"), crossbar=("아래 여백", "위 여백"),
             pairgap=("왼쪽 여백", "중간 여백", "오른쪽 여백", "o 중심 X", "j 중심 X"),
             recess=("홈 중심 X", "홈 폭", "왼쪽 여백", "홈 깊이"),
             capring=("윗부분 폭", "+X 노출 폭"), shear=("변위 X", "변위 Y"),
             slot=("오른쪽 살 두께", "구멍 폭", "관통 잔류 두께"),
             tiers=("판 사이 빈 높이", "천장 여유"), pad=("윗부재 중심 X", "윗부재 중심 Y"),
             corner=("절단부 잔류",), sleeve=("관 벽 두께", "관통부 잔류 두께"), wings=())


def require(ok, context):
    if not ok:
        raise ValueError("review evidence mismatch: " + context)


def _number(value):
    return type(value) in (int, float) and math.isfinite(value)


def _tree(node, inputs, depth=0):
    require(depth <= 16, "R0 depth")
    if _number(node):
        require(abs(node) <= 1e6, "number")
        return node
    if type(node) is str:
        require(node in {"@" + name for name in inputs}, "variable")
        return node
    require(type(node) in (list, tuple) and len(node) in (2, 3), "R0 shape")
    op, *args = node
    require(op in (("sin", "cos") if len(args) == 1 else ("+", "-", "*", "/")), "R0 operation")
    return op, *(_tree(a, inputs, depth + 1) for a in args)


def _formula(tree, parent=0):
    if _number(tree):
        return str(tree)
    if type(tree) is str:
        return tree[1:]
    op, *args = tree
    if op in ("sin", "cos"):
        return f"{op}({_formula(args[0])})"
    level = 1 if op in ("+", "-") else 2
    value = _formula(args[0], level) + " " + op + " " + _formula(args[1], level + 1)
    return "(" + value + ")" if parent > level else value


def _dimensions(trees, p):
    # Formula evaluation on this step's public inputs, not a physical measurement.
    values = {}
    for key, tree in trees.items():
        try:
            values[key] = interface.calculate({key: tree}, p)[key]
        except ArithmeticError:
            values[key] = None
    return values


def _mesh(ob, registry):
    """Split world-space vertices by the reader's half-open face ranges."""
    vertices, faces = ob["mesh"]["v"], ob["mesh"]["f"]
    result = {}
    for key, obj in ob["objects"].items():
        require(key in {"o", "j", "k", "u"}, "output")
        if key == "u" or "triangle_range" not in obj:
            continue
        start, end = obj["triangle_range"]
        require(0 <= start <= end <= len(faces), "mesh slice")
        if start == end:
            continue
        local, xyz, indices = {}, [], []
        for face in faces[start:end]:
            require(len(face) == 3, "mesh face")
            for index in face:
                require(type(index) is int and 0 <= index < len(vertices), "mesh index")
                if index not in local:
                    point = vertices[index]
                    require(len(point) == 3 and all(map(_number, point)), "mesh point")
                    local[index] = len(local)
                    xyz.extend(point)
                indices.append(local[index])
        data = dict(vertices=xyz, indices=indices)
        # This reference identifies only a display mesh, never a saved file or a job.
        uid = "m" + digest(encode(data))[:16]
        require(registry.setdefault(uid, data) == data, "mesh key")
        result[key] = uid
    return result


def _focus(group, ob):
    actual, target = {}, {}
    # The section readers report maximal endpoint errors. For L profiles and
    # wings, also show the physical endpoints sampled at the central section.
    for line in ob.get("lines", []):
        if group == "corner" and line["start"][2] == 47:
            label = line["label"]
            spans = line["intervals"]
            if label in ("뒤쪽 남은 폭", "오른쪽 남은 깊이") and len(spans) == 1:
                actual[label + " (mm)"] = spans[0][1] - spans[0][0]
        if group == "wings" and line["start"][:2] in ([-61, 90], [61, 90]):
            name = "왼쪽" if line["start"][0] < 0 else "오른쪽"
            spans = line["intervals"]
            if len(spans) == 1:
                for i, face in enumerate(("밑면", "윗면")):
                    actual[f"{name} 날개 {face} Z (mm)"] = spans[0][i]
    for label in FOCUS[group]:
        matches = [m for m in ob["metrics"] if m["label"] == label and _number(m["target"])]
        if not matches:
            continue
        numeric = [m for m in matches if _number(m["actual"])]
        # Preserve the complete, ordered list separately. Show the greatest
        # deviation for a repeated measurement with the same target.
        m = max(numeric, key=lambda x: abs(x["actual"] - x["target"])) if numeric else matches[0]
        field = label + " (" + m["unit"] + ")"
        target[field] = m["target"]
        if _number(m["actual"]):
            actual[field] = m["actual"]
    return actual, target


def _fingerprint(value):
    return digest(json.dumps(value, sort_keys=True, ensure_ascii=False, allow_nan=False,
                             separators=(",", ":")).encode())


def _observation(folder, result, key, state):
    if not state or "observer" not in state:
        return None
    name = state["observer"]
    require(re.fullmatch("[a-f0-9]{32}", name), "observer")
    ob = _read_json(folder / "work" / name / "observation.json")
    ob.pop("pid")
    stable = result["evidence"]["states"][key]["observation"]
    require(_fingerprint(ob) == stable and ob["pass"] == state["ok"], "independent observation")
    require({key + ".brep": meta["sha256"] for key, meta in ob["objects"].items()} ==
            {k: v for k, v in state["files"].items() if k.endswith(".brep")}, "solid identity")
    return ob


def _schedule(case):
    start = TASKS[case]["inputs"]
    values = {None: start}
    for name, parent, edit in sequence(case, start):
        p = values[name] = dict(values[parent], **edit)
        yield name, LABELS[name], p, parent, edit, None
    n = 0
    for near, parent, key, _, bad in boundaries(case):
        for val in bad:
            yield f"invalid{n}", f"무효 {n + 1}", dict(values[parent], **{key: val}), parent, {key: val}, near
            n += 1


def _conditions(s):
    # The names of model-selected commands are never rendered.
    if not s:
        return []
    flags = []
    for name, value in s["flags"].items():
        require(value["op"] in (">", "<", ">=", "<=") and _number(value["left"]) and
                _number(value["right"]) and type(value["ok"]) is bool, "comparison")
        flags.append({**{k: value[k] for k in ("op", "left", "right", "ok")}, "flipped": name in s.get("flips", [])})
    return flags


def _steps(case, folder, result, trees, registry, ref):
    states = {}
    if result and result["steps"]:
        states.update(result["steps"])
        states.update({f"invalid{i}": v for i, v in enumerate(result["invalid"])})
        require(list(states) == [s[0] for s in _schedule(case)], "scheduled observations")
    for i, (key, label, p, parent, edit, near) in enumerate(_schedule(case)):
        s = states.get(key)
        if s:
            require(s["p"] == p and s["edit"] == edit, "edit values")
        status = s["status"] if s else "unreached"
        reached = status not in ("blocked", "infrastructure", "unreached")
        success = bool(s and s["correct" if near else "ok"])
        meshes, actual, expected, metrics = {}, {}, {}, []
        if ref is not None:
            baseline = ref["steps"][i]
            require(baseline["id"] == key and baseline["inputs"] == p, "reference alignment")
            expected.update(baseline["expected"])
        ob = _observation(folder, result, key, s)
        if ob is not None:
            meshes = _mesh(ob, registry)
            metrics = [{k: m[k] for k in ("label", "actual", "target", "unit", "ok", "tolerance")}
                       for m in ob["metrics"]]
            actual, targets = _focus(FAMILY[case], ob)
            if ref is None:
                expected.update(actual)
            expected.update(targets)
        reason = STAGES.get(status, "미통과")
        if near:
            expected = {"처리": "거부"}
            outcome = "미도달" if not reached else "정상 거부" if success else (
                "오수락" if s.get("files") else "다른 조건으로 거부" if status == "guard" else "실행 실패")
            actual = {"처리": outcome}
            reason = outcome
        yield dict(id=key, label=label, kind="invalid" if near else "valid", parent=parent, near=near,
                   success=success, reached=reached, status=status, reason=reason,
                   inputs=p, edit=edit, dimensions=_dimensions(trees, p), meshes=meshes,
                   actual=actual, expected=expected, metrics=metrics, comparisons=_conditions(s),
                   preserved=s.get("preserved") if s else None)


def _arm(case, folder, result, info, registry, ref=None, row=None, diagnostics=None):
    task = TASKS[case]
    definitions = info.get("dims") or {}
    arm = row["arm"] if row else "ref"
    if arm in ("ref", "C", "D"):
        require(definitions == DIMS[FAMILY[case]], "reference definitions")
    elif arm == "B":
        allowed = set(WORDS).union(task["outputs"])
        for value in definitions.values():
            text, axis, unit = value.split(", ")
            require(axis in AXES and unit in ("mm", "도") and len(text) <= 102 and
                    set(text.split()) <= allowed, "restricted dimension definition")
    else:
        require(not definitions, "direct geometry")
    require(set(definitions) <= {"d", "e"}, "dimension key")
    trees = {k: _tree(v, task["inputs"]) for k, v in (info.get("trees") or {}).items()}
    require(not trees or trees.keys() == definitions.keys(), "direct equations")
    uses = info.get("use", {})
    require(uses.keys() <= definitions.keys() and set(uses.values()) <= {"solid", "comparison", "unused"}, "usage")
    expressions = {k: _formula(v) for k, v in trees.items()}
    stage = row["stage"] if row else result["stage"]
    require(re.fullmatch("[a-z_]{1,32}", stage), "decision stage")
    steps = list(_steps(case, folder, result, trees, registry, ref))
    errors = info["errors"]
    require(errors.keys() <= {"R", "G", "join"} and all(re.fullmatch("[a-z_]{1,32}", v)
            for v in errors.values()), "error category")
    reason = STAGES.get(stage, "미통과")
    if errors:
        names = {"R": "관계식", "G": "형상", "join": "결합"}
        reason = " · ".join(names[k] + " " + STAGES.get(v, "미통과") for k, v in errors.items())
    first = result.get("first") if result else None
    if first:
        require(first in LABELS, "first failed edit")
        if stage == "invalid":
            # bench reports the associated *valid* boundary. Focus the viewer
            # on the actual failing invalid edit, retaining its near-step link.
            first = next(s["id"] for s in steps if s["near"] == first and not s["success"])
    return dict(success=result["success"] if result else False, stage=stage, reason=reason,
                reached=steps[0]["reached"], definitions=definitions, expressions=expressions,
                dimensions=steps[0]["dimensions"], use=uses, diagnostics=diagnostics or {},
                errors=errors, first=first, steps=steps)


def _references(registry):
    proof = _read_json(REF / "proof.json")["evidence"]
    arms = {}
    for case in TASKS:
        folder = REF / case
        result = _read_json(folder / "result.json")
        info = reference(case)
        require(result["success"] and result["case"] == case and result["stable"] == proof[case]["stable"]
                and info["doc"] == _read_json(folder / "submission.json"), "reference design")
        _verify_design(result, info)
        arms[case] = _arm(case, folder, result, info, registry)
    return arms


def _case(case, seed, ref):
    group = FAMILY[case]
    side = "ab"[PAIR[group].index(case)]
    task = TASKS[case]
    return dict(id=f"{case}-{seed}" if seed else case, group=group, groupLabel=GROUPS[group],
                title=TITLES.get(case, task["title"]), side=side, seed=seed,
                cohort="old" if group in OLD else "new", request=task["request"], inputs=task["inputs"],
                outputs=task["outputs"], arms={"ref": ref})


def references():
    meshes = {}
    refs = _references(meshes)
    return dict(title="기초 연구 9 · 기준 설계", run="기준 검증", meshes=meshes,
                cases=[_case(case, None, ref) for case, ref in refs.items()])


def _checked_index(folder, role):
    index = _read_json(folder / (role + "-index.json"))
    name = index["folder"]
    require(re.fullmatch(role + r"(?:-[a-f0-9]{32})?", name), "index directory")
    source = folder / name
    raw = _read(source / ("result.json" if role == "design" else "diagnostic.json"))
    require(digest(raw) == index["hash"], "indexed record changed")
    return source, json.loads(raw)


def _diagnostics(folder, row, info):
    if row["arm"] not in ("B", "C") or not info.get("rows") or not info.get("trees"):
        require("diagnostic_proof" not in row, "unexpected diagnostic")
        return {}
    _, rec = _checked_index(folder, "diagnostic")
    require(rec["case"] == row["case"] and not rec["environment"]
            and rec["stable"] == row["diagnostic_proof"], "diagnostic proof")
    light = {k: {f: value for f, value in item.items() if f != "state"}
             for k, item in rec["states"].items()}
    require(_fingerprint([rec["case"], info["rows"], info["dims"], info["trees"], rec["uses"],
                          rec["reason"], light, rec["evidence"]]) == rec["stable"], "diagnostic states")
    out = {}
    for key in info["dims"]:
        trials = out[key] = []
        for suffix, delta in (("_minus", -31), ("_plus", 46)):
            state = light.get(key + suffix)
            if state is None:
                continue
            effect, value = state["effect"], state["inputs"][key]
            require(effect in ("changed", "unchanged", "uninterpretable") and _number(value)
                    and type(state["valid"]) is bool, "diagnostic effect")
            trials.append(dict(delta=delta, value=value, effect=effect, valid=state["valid"]))
    return out


def _review_arm(primary, row, registry, ref):
    case = row["case"]
    folder = primary / row["key"]
    require(_read_json(folder / "verdict.json") == row, "verdict")
    info = _read_json(folder / "compiled.json")
    require(info["errors"] == row["errors"] and info.get("use", {}) == row["use"], "compiled metadata")
    target, result = None, None
    if info["doc"] is None:
        require(not row["success"] and "proof" not in row and row["stage"] in info["errors"].values(),
                "unreached design")
    else:
        target, result = _checked_index(folder, "design")
        require(_read_json(target / "submission.json") == info["doc"], "compiled design")
        require(result["case"] == case and result["stage"] == row["stage"] and
                result["success"] == row["success"] and result["stable"] == row["proof"]
                and not result["environment"], "verdict metadata")
        _verify_design(result, info)
    diagnostics = _diagnostics(folder, row, info)
    return _arm(case, target, result, info, registry, ref, row, diagnostics)


def _verify_design(result, info):
    decision = {k: result[k] for k in ("syntax", "types", "cad", "initial", "valid", "invalid_ok",
                                       "success", "stage", "first", "reason")}
    evidence = result["evidence"]
    require(_fingerprint([result["case"], info["doc"], decision, evidence]) == result["stable"], "design proof")
    states = dict(result["steps"])
    states.update({f"invalid{i}": s for i, s in enumerate(result["invalid"])})
    require(states.keys() == evidence["states"].keys(), "state count")
    for key, state in states.items():
        original = {k: v for k, v in state.items() if k not in ("worker", "observer")}
        checked = {k: v for k, v in evidence["states"][key].items() if k not in ("worker_log", "observation")}
        require(original == checked and ("observer" in state) == ("observation" in evidence["states"][key]),
                "state mismatch")


def _verified_rows(root):
    primary = None
    for phase in ("primary", "replay"):
        saved = _read_json(root / phase / "summary.json")
        rows = saved["rows"]
        require(summary(rows) == saved["aggregate"], "score accounting")
        stable = digest(encode([{k: v for k, v in r.items() if not k.endswith("_seconds")} for r in rows]))
        require(stable == saved["stable"], phase + " proof")
        if primary is None:
            primary = saved
        else:
            require(stable == primary["stable"], "primary versus replay")
    return primary["rows"]


def _rejected(record, task):
    """Keep a rejected term visible, separate from every accepted G input."""
    if record.get("stage") != "ok":
        return None
    try:
        value = json.loads(record["text"])
        fields, expressions = value["definitions"], value["expressions"]
        if not isinstance(fields, dict) or set(fields) not in ({"d"}, {"d", "e"}):
            return None
        items, outside = [], set()
        allowed = set(WORDS) | set(task["outputs"])
        trees = interface.relation(encode(expressions).decode(), task, fields)
        for k, spec in fields.items():
            a, b = spec["from"], spec["to"]
            if not all(type(x) is str and re.fullmatch("[가-힣A-Za-z0-9 =]{1,48}", x) for x in (a,b)):
                return None
            outside.update(set((a + " " + b).split()) - allowed)
            if spec["axis"] not in AXES or spec["unit"] not in ("mm", "도"):
                return None
            items.append(dict(key=k, meaning="{} 기준 {}, {}, {}".format(a,b,spec["axis"],spec["unit"]),
                              expression=_formula(_tree(trees[k], task["inputs"]))))
        if outside:
            return dict(words=sorted(outside), entries=items)
    except (KeyError, ValueError, TypeError, RecursionError, OverflowError):
        return None
    return None


def _issue(detail):
    # Suppress parser fragments and arbitrary model text.
    for prefix, explanation in (("Extra data", "단일 JSON 뒤에 문자가 남음"),
                                ("Expecting", "JSON 구문 불완전"),
                                ("output solid", "필수 출력 입체 누락 또는 자료형 불일치"),
                                ("duplicate or reserved", "이름 중복 또는 예약어 사용"),
                                ("anonymous operand", "중첩 명령의 피연산자 유형 불일치"),
                                ("argument fields", "명령 인자 필드 불일치"),
                                ("unknown operation", "지원하지 않는 연산")):
        if detail.startswith(prefix):
            return explanation
    return ""


def build(run_id):
    """Verify both phase manifests before opening the primary measurement data."""
    require(re.fullmatch(r"[A-Za-z0-9-]{1,64}", run_id), "run ID")
    root = LAB / "runs" / run_id
    rows = _verified_rows(root)
    from seal09 import FILE, sha
    from tables09 import read_ledger, command_issue
    require(sha(FILE)==FILE.with_suffix(".sha256").read_text().strip(), "freeze")
    frozen = _read_json(FILE)
    require(frozen["id"] == run_id, "different run")
    records, compiled, _ = read_ledger(frozen)
    meshes, cases = {}, {}
    refs = _references(meshes)
    for row in rows:
        case, seed, name = row["case"], row["seed"], row["arm"]
        key = case, seed
        if key not in cases:
            cases[key] = _case(case, seed, refs[case])
            cases[key]["arms"] = {}
        arms = cases[key]["arms"]
        require(name not in arms, "duplicate arm")
        arm = arms[name] = _review_arm(root / "primary", row, meshes, refs[case])
        info = compiled[row["key"]]
        require(encode(info) == _read(root / "primary" / row["key"] / "compiled.json"), "assembly")
        if row["stage"] == "definition" and name == "B":
            arm["rejected"] = _rejected(records[row["r_key"]], TASKS[case])
        elif row["errors"].get("G"):
            arm["issue"] = _issue(command_issue(row,info,records))
        if name in ("C", "D"):
            for stage, ref in zip(arm["steps"], refs[case]["steps"], strict=True):
                if stage["kind"] == "valid":
                    stage["expectedDimensions"] = ref["dimensions"]
    require(len(cases) == 72 and len(rows) == 288, "incomplete comparison")
    for (case, _), item in cases.items():
        arms = item["arms"]
        require(set(arms) == set("ABCD"), "arm count")
        for key in ("definitions", "expressions"):
            require(arms["C"][key] == arms["D"][key], "C/D relation sharing")
        arms["ref"] = refs[case]
    return dict(title="기초 연구 9 · 편집 실측 비교", run="본시험 및 재현", replayVerified=True,
                meshes=meshes, cases=list(cases.values()))


def export(run_id=None):
    data = references() if run_id is None else build(run_id)
    raw = encode(data)
    path = _directory(DEST) / ((run_id or "ref03") + ".json")
    if path.exists():
        require(_read(path) == raw, "existing export differs")
    else:
        _publish(path, raw)
    print(path, len(data["cases"]), "cases,", len(data["meshes"]), "meshes,", len(raw), "bytes")
    return path


if __name__ == "__main__":
    if sys.argv[1:] == ["references"]:
        export()
    elif len(sys.argv) == 3 and sys.argv[1] == "run":
        export(sys.argv[2])
    else:
        raise SystemExit("viewdata09.py references | viewdata09.py run RUN_ID")
