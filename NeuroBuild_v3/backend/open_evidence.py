"""Bind public clauses to measurements from the independent IFC comparison.

Call only after open_delta.evidence_valid. No IFC, generated code, model opinion,
investigation output or previous plan is interpreted here. 'supported' describes
the observable part of a claim. It never certifies a building's intended use.
"""
from __future__ import annotations

from collections import Counter
from copy import deepcopy
import math
import re

from . import open_delta, open_intent as spec
from .web_contract import UNITS, metres


_NUM = r"[+-]?\d{1,10}(?:\.\d{1,9})?"
_LEN = re.compile(rf"({_NUM})\s*({'|'.join(UNITS)})(?![a-z])", re.I)
_ANGLE = re.compile(rf"({_NUM})\s*(?:도|°|degrees?|deg)", re.I)
_COUNTS = dict(한=1, 두=2, 세=3, 네=4, 다섯=5, 여섯=6, 일곱=7, 여덟=8, 아홉=9, 열=10)
_COUNT = re.compile(rf"(\d{{1,5}}|{'|'.join(_COUNTS)})\s*(?:개(?!구|념)|대(?!상))")
_DIMS = {"가로": (0,), "너비": (0,), "폭": (0,), "width": (0,), "밑변": (0,),
         "세로": (1,), "깊이": (1,), "depth": (1,), "높이": (2,), "두께": (2,),
         "height": (2,), "thickness": (2,), "반지름": (0, 1), "지름": (0, 1),
         "직경": (0, 1), "diameter": (0, 1), "radius": (0, 1)}
_GAP = r"간격|사이|틈|통로|이격|gap|apart"
_AXES = {0: (r"동쪽|동향|east", r"서쪽|서향|west"), 1: (r"북쪽|북향|north", r"남쪽|남향|south"),
         2: (r"위로|상향|올려|올리|upward", r"아래로|하향|내려|내리|downward")}
_MOVE = r"옮|이동|move|translat|올려|내려"
_TURN = r"회전|돌려|돌리|rotat|turn"
_RENAME = r"이름|명칭|rename|name"
_REMOVE = r"삭제|제거|지워|지우|없애|철거|delete|remove|erase"
_ADD = r"추가|생성|설치|만들|새로|신설|create|add|install"
_KEEP = r"보존|유지|남기|그대로|건드리지|변경하지|preserve|unchanged|keep"
_JOIN = re.compile(r"(?<=고)\s+|한\s*(?:후|뒤)\s+|[;]|\s+and\s+", re.I)
_LIMIT = "실측 가능한 변경만 대조했습니다. 용도와 설계 적합성은 별도 판단이 필요합니다."


def _near(a, b, tol=0.001):
    return math.isclose(a, b, rel_tol=0, abs_tol=tol + 1e-8)


def _negated(text, verb):
    return re.search(rf"(?:{verb})(?:하|시키|되|해|주|은|는|을|를|지|시)?\s*"
                     rf"(?:지\s*)?(?:말|마|않|없이|금지)|(?:do not|don't|never)\s+(?:{verb})", text, re.I)


def _mentions(text, target):
    quote = target["quote"].strip()
    return bool(quote and quote in text)


def _scope(text, targets):
    """Use exact quotes first. Fall back to action-specific or contextual evidence."""
    ids = [i for i, t in enumerate(targets) if _mentions(text, t)]
    if ids:
        return ids
    patterns = {"delete": _REMOVE, "edit": f"{_MOVE}|{_TURN}|{_RENAME}", "add": _ADD}
    return [i for i, t in enumerate(targets) if re.search(patterns[t["op"]], text, re.I)] or list(range(len(targets)))


def _local(text, target, targets):
    """Do not borrow another target's permission, movement or dimensions."""
    parts = _JOIN.split(text)
    mine = [p for p in parts if _mentions(p, target)]
    if len(mine) == 1 and any(_mentions(p, other) for other in targets for p in parts if p != mine[0]):
        return mine[0]
    return text


def _motion(text, row, issues, unknown, original):
    delta, angle = row["translation_m"], row["rotation_delta_z_deg"]
    if any(abs(v) > 1e-4 for v in delta) and _negated(text, _MOVE):
        issues.append("이동 금지 조건과 다릅니다.")
    if abs(angle) > 1e-4 and _negated(text, _TURN):
        issues.append("회전 금지 조건과 다릅니다.")
    angles = _ANGLE.findall(text)
    for degrees in angles:
        expected = float(degrees)
        if re.search(r"반시계|counterclockwise|anticlockwise|ccw", text):
            expected = abs(expected)
        elif re.search(r"시계\s*방향|clockwise|\bcw\b", text):
            expected = -abs(expected)
        elif degrees[0] not in "+-":
            expected = math.copysign(expected, angle)
        if not _near(math.remainder(angle - expected, 360), 0, 1e-4):
            issues.append("실측 회전각 또는 방향이 다릅니다.")
    moves = {}
    for i, (positive, negative) in _AXES.items():
        axis = "xyz"[i]
        match = re.search(rf"([+-]?)\s*{axis}\s*(?:축|방향|axis)|{positive}|{negative}", text, re.I)
        if match:
            sign = -1 if match[1] == "-" or re.search(negative, match[0], re.I) else 1
            moves[i] = (match.end(), sign)
    lengths = list(_LEN.finditer(text))
    if moves and lengths:
        order = sorted(moves, key=lambda i: moves[i][0])
        if len(order) != len(lengths):
            unknown.append("축별 이동량의 대응이 모호합니다.")
        else:
            for i, m in zip(order, lengths):
                distance = metres(*m.groups()) * moves[i][1]
                if not _near(delta[i], distance, 1e-4):
                    issues.append(f"{'XYZ'[i]}축의 실측 변위가 다릅니다.")
    elif lengths and (original or not all(any(_near(abs(v), abs(metres(*m.groups())), 1e-4)
                                            for v in delta) for m in lengths)):
        unknown.append("명시한 이동 거리의 기준축을 확인하지 못했습니다.")
    return set(moves)


def _spacing(rows):
    """For a single row of boxes, measure every adjacent clear gap, never a size."""
    if len(rows) < 2:
        return []
    axes = [i for i in range(3) if len({r["min_m"][i] for r in rows}) > 1]
    if len(axes) != 1:
        return []
    i, = axes
    ordered = sorted(rows, key=lambda r: r["min_m"][i])
    return [round(b["min_m"][i] - a["min_m"][i] - a["size_m"][i], 8)
            for a, b in zip(ordered, ordered[1:])]


def _sizes(text, rows, values, issues, unknown):
    for m in _LEN.finditer(text):
        n = metres(*m.groups())
        before, after = text[:m.start()].rstrip(), text[m.end():].lstrip()
        coordinate = re.search(r"([xyz])(?:축)?\s*(?:좌표)?\s*[=:]?\s*$", before)
        if coordinate and not re.search(r"\d\s*(?:mm|cm|m)?\s*x\s*$", before):
            i = "xyz".index(coordinate[1])
            if re.search(r"최소|최저|minimum|\bmin\b", before):
                actual = [r["min_m"][i] for r in rows]
            elif re.search(r"외곽\s*중심|bounding box center", before):
                actual = [r["min_m"][i] + r["size_m"][i] / 2 for r in rows]
            else:
                unknown.append("명시한 좌표가 어떤 기준점인지 확인하지 못했습니다.")
                continue
            if not all(_near(v, n) for v in actual):
                issues.append("실제 배치 좌표와 원문이 다릅니다.")
            continue
        if re.search(r"\d\s*[x×*]\s*$", before):
            numbers = re.search(r"(\d+(?:\.\d+)?)\s*[x×*]\s*(?:(\d+(?:\.\d+)?)\s*[x×*]\s*)?$", before)
            if not numbers:
                unknown.append("복합 치수의 단위를 확인하지 못했습니다.")
            else:
                dims = [metres(v, m[2]) for v in numbers.groups() if v] + [n]
                if not all(all(_near(a, b) for a, b in zip(r["size_m"], dims)) for r in rows):
                    issues.append("실측 크기와 축 순서가 다릅니다.")
            continue
        if (re.search(rf"(?:{_GAP})\s*[은는을를이가]?\s*$", before)
                or re.match(rf"(?:의\s*)?(?:{_GAP})", after)):
            gaps = _spacing(rows)
            if not gaps:
                unknown.append("기준선 또는 복수 열의 간격을 독립 확인하지 못했습니다.")
            else:
                values["adjacent_gaps_m"] = gaps
                minimum = re.match(r"이상|이상으로", after)
                if any(not _near(g, n) and not (minimum and g > n) for g in gaps):
                    issues.append("객체 사이의 실측 간격이 다릅니다.")
            continue
        dim = re.search(rf"({'|'.join(_DIMS)})\s*[은는이가]?\s*$", before)
        if dim:
            axes = _DIMS[dim[1]]
            if dim[1] in ("반지름", "radius"):
                n *= 2
            if dim[1] == "높이" and "밑변" in before:
                axes = (1,)
            if not all(all(_near(row["size_m"][i], n) for i in axes) for row in rows):
                issues.append(f"{dim[1]} 실측치가 명시한 값과 다릅니다.")
        elif not any(_near(v, n) for row in rows for v in row["size_m"]):
            unknown.append("수치의 대상 또는 좌표 기준을 확인하지 못했습니다.")


def _addition(text, item, row, target, ref, issues, unknown):
    shape = item["shape"]
    if shape == "open":
        unknown.append("폐합과 외곽을 측정했지만 상세 형상은 미검증입니다.")
    form = row.get("observed_shape", {})
    if shape == "open" and form.get("vertical_simple_prism") and _near(form.get("box_volume_ratio", 0), 1, 1e-7):
        issues.append("자유 형상으로 계획했으나 실제로는 외접 직육면체를 모두 채웠습니다.")
    if re.search(r"원기둥|원형\s*단면|cylind", text) and shape != "open" and shape != "circle":
        issues.append("원형 단면의 독립 검사 결과가 다릅니다.")
    if re.search(r"삼각형|삼각기둥|triangular", text) and shape != "open" and form.get("xy_outer_vertices") != 3:
        issues.append("실측 평면의 꼭짓점 수가 다릅니다.")
    if re.search(r"직육면체|cuboid", text) and shape != "open" and not _near(form.get("box_volume_ratio", 0), 1):
        issues.append("실측 체적과 외접 직육면체의 체적이 다릅니다.")
    if re.search(r"관통구|관통\s*구멍|through[- ]hole", text) and not form.get("xy_through_holes"):
        unknown.append("관통 단면을 확인하지 못했습니다.")
    if row["ifc_class"] == "IfcBuildingElementProxy":
        unknown.append("대체 분류의 실제 용도는 미검증입니다.")
    if not ref:
        if row.get("cover") and row.get("support") and row.get("gap_m")==0 and row.get("xy_contact_m2",0)>0:
            if row["cover"]!=row["support"] and row.get("uncovered_m2")==0 and row.get("overhang_m2")==0:
                return
        if target["footprint"]=="whole" or re.search(r"전체.*덮|전부.*덮|외곽.*맞|위에|상단에|바로\s*옆|on top of|next to", text):
            unknown.append("실측 대상과 연결되는 참조면이 없습니다.")
        return
    guid = ref["guid"]
    if row.get("cover") and re.search(r"부분|일부|끝에|한쪽|가장자리|모서리|localized|part of", text):
        issues.append("부분 배치 조건과 달리 전체 외곽에 일치합니다.")
    if row.get("cover") and re.search(r"위에|상단에|on top of", text) and not re.search(
            r"전체|모두|전부|외곽|동일|덮|같은\s*크기|cover|entire|full", text):
        unknown.append("위에 놓으라는 요청만으로 전체 외곽을 차지할 근거가 없습니다.")
    if target["footprint"] == "whole" and row.get("cover") != guid:
        unknown.append("요청한 전체 경계와의 일치를 확인하지 못했습니다.")
    if target["footprint"] == "part" or re.search(r"위에|상단에|on top of", text):
        if not row.get("support"):
            unknown.append("참조면의 접촉 증거가 없습니다.")
        elif row["support"] != guid or row["xy_contact_m2"] <= 0 or abs(row["gap_m"]) > 0.0001:
            issues.append("참조면 또는 접촉 조건이 다릅니다.")
        elif target["footprint"] == "part" and row["xy_contact_m2"] >= row["support_top_m2"]:
            issues.append("부분 부착 요청과 달리 참조면 전체를 차지합니다.")
    if "min" not in ref:
        unknown.append("참조 대상의 월드 경계가 없습니다.")
        return
    for i, (positive, negative) in _AXES.items():
        lo = row["min_m"][i]
        hi = lo + row["size_m"][i]
        if ((re.search(positive, text) and lo < ref["max"][i] - 1e-4)
                or (re.search(negative, text) and hi > ref["min"][i] + 1e-4)):
            issues.append("참조 대상과의 실측 방향이 다릅니다.")
    if re.search(r"중앙|중심에|가운데|centered|centred", text):
        if not all(_near((ref["min"][i] + ref["max"][i]) / 2,
                         row["min_m"][i] + row["size_m"][i] / 2) for i in (0, 1)):
            issues.append("기준 평면과 후보의 외곽 중심이 다릅니다.")
    if target["footprint"] == "independent" and not row.get("support") and not row.get("cover"):
        if re.search(r"옆|인접|내부|안쪽|가까이|사이|near|adjacent|inside", text):
            unknown.append("참조 대상과의 구체적인 위치 관계를 실측으로 확정하지 못했습니다.")


def _intent_gaps(text, scope, targets, issues, unknown):
    """A successful check for some other subject is no evidence for an omitted clause."""
    # Remove only past attributive verbs in a deictic noun phrase. The unsimplified
    # text still controls deletion permission, target identity and exact dimensions.
    text = re.sub(r"(?:방금|직전(?:에)?|조금\s*전에)\s*(?:추가한|만든|생성한|옮긴|이동한|회전한|돌린|"
                  r"(?:이름|명칭)(?:을)?\s*(?:바꾼|변경한))(?=\s*[^\s.,!?])", "", text)
    ops = {targets[i]["op"] for i in scope}
    for pattern, op in ((_REMOVE, "delete"), (_MOVE, "edit"), (_TURN, "edit"), (_ADD, "add")):
        if op not in ops and re.search(pattern, text, re.I) and not _negated(text, pattern):
            # Deictic references to an existing entity are not new operations.
            if op == "add" and re.search(r"추가한|만든|생성한|just (?:added|created)", text, re.I) and not re.search(
                    r"추가해|추가하|생성해|생성하|만들어|설치해|설치하|\badd\b|\bcreate\b", text, re.I):
                continue
            if op == "edit" and "add" in ops:
                # A new item can be placed with a rotation. Placement alone does not certify it.
                if pattern == _TURN and _ANGLE.search(text):
                    unknown.append("신규 객체의 회전 기준을 확인하지 못했습니다.")
                continue
            unknown.append("명시한 작업에 직접 대응하는 변경 증거가 없습니다.")
    if "add" in ops and len(re.findall(r"추가해|추가하|생성해|생성하|만들어|설치해|설치하|\badd\b|\bcreate\b", text, re.I)) > 1:
        for part in _JOIN.split(text):
            if re.search(_ADD, part, re.I) and not any(_mentions(part, t) for t in targets if t["op"] == "add"):
                unknown.append("복합 요청 중 생성 대상이 연결되지 않은 부분이 있습니다.")


def _row(contract, verdict, text, original, indexed, required):
    targets = contract["intent"]["targets"]
    scope = _scope(text, targets)
    objects, _ = spec.indices(contract["survey"])
    ids = [i for i, (t, _, _) in enumerate(indexed) if t in scope]
    checks = sorted(k for k in required if not k.startswith("item_") or int(k.split("_")[1]) in ids)
    issues, unknown = [], []
    rows = [indexed[i][2] for i in ids]
    values = dict(objects=deepcopy(rows))
    guids = [r["guid"] for r in rows]
    text_low = text.lower()
    preserve = re.search(_KEEP, text_low)
    if preserve:
        values["protected_sha256"] = verdict["measurements"].get("protected_sha256")
    if original:
        _intent_gaps(text, scope, targets, issues, unknown)
        if not any(_mentions(text, t) for t in targets) and not (preserve or _LEN.search(text_low)
                or _ANGLE.search(text_low) or _COUNT.search(text_low)):
            unknown.append("이 원문 항목에 대응하는 명시적 대상 또는 측정 조건을 찾지 못했습니다.")
    if re.search(r"재질|재료|색상|하중|내화|단열|방수|법규|구조\s*안전|공법|강도|material|colou?r|fire rating", text_low):
        unknown.append("요청한 속성 또는 전문 성능을 독립 확인하지 못했습니다.")
    for key in checks:
        if verdict["checks"].get(key) is False:
            issues.append(f"독립 검사 {key} 실패")
        elif verdict["checks"].get(key) is not True:
            unknown.append(f"독립 검사 {key} 누락")
    for t in scope:
        target = targets[t]
        group = [(item, r) for j, item, r in indexed if j == t]
        local = _local(text, target, targets)
        low = local.lower()
        ref = objects.get(target["reference"])
        op = target["op"]
        if original and op != "add" and _mentions(local, target):
            matching = [x["guid"] for x in objects.values() if x.get("name") == target["quote"]]
            if matching and any(row["guid"] not in matching for _, row in group):
                issues.append("원문에 지정한 기존 이름과 실측 대상이 다릅니다.")
        if ref:
            guids.append(ref["guid"])
            values.setdefault("references", {})[ref["guid"]] = {k: ref[k] for k in ("type", "min", "max") if k in ref}
        if op == "add":
            _sizes(low, [r for _, r in group], values, issues, unknown)
        if re.fullmatch(r"Ifc[A-Z][a-zA-Z0-9]+", target["quote"]) and target["quote"] != target["ifc_class"]:
            issues.append("원문이 직접 지정한 IFC 분류와 다릅니다.")
        if original and _mentions(local, target):
            count = _COUNT.findall(low)
            if len(count) == 1 and len(_scope(local, targets)) == 1:
                n = int(count[0]) if count[0].isdigit() else _COUNTS[count[0]]
                if "씩" in low:
                    unknown.append("분배 수량과 기준 그룹의 대응을 확인하지 못했습니다.")
                elif len(group) != n:
                    issues.append("실제 변경 수량이 원문과 다릅니다.")
            if op == "delete" and (not re.search(_REMOVE, low) or _negated(low, _REMOVE) or
                    re.search(re.escape(target["quote"]) + r"\s*[은는을를]?\s*(?:" + _KEEP + ")", local)):
                issues.append("해당 대상에 대한 명시적 삭제 허용과 다릅니다.")
            if op == "add" and _negated(low, _ADD):
                issues.append("추가 금지 조건과 다릅니다.")
        for item, row in group:
            guid = row["guid"] if op != "add" else ref and ref["guid"]
            for pattern, key in ((r"선택|selected", "selected_ids"), (r"방금|직전|just (?:added|created)", "previous")):
                if re.search(pattern, low) and guid not in contract.get(key, []):
                    issues.append("선택 또는 직전 승인 대상과 실측 대상이 다릅니다.")
            if row["ifc_class"] != target["ifc_class"] or (op != "add" and row["guid"] != item["guid"]):
                issues.append("실측 IFC 분류 또는 식별자가 변경 대상과 다릅니다.")
            if op == "add":
                _addition(low, item, row, target, ref, issues, unknown)
            if op == "edit":
                axes = _motion(low, row, issues, unknown, original)
                if original and _mentions(local, target):
                    names = re.search(_RENAME, low) and not _negated(low, _RENAME)
                    if row["name"] != row["original_name"] and not (row["name"] in local and names):
                        issues.append("원문에 허용되지 않은 이름 변경입니다.")
                    if (row["name"] == row["original_name"] and names
                            and re.search(r"(?:이름|명칭).{0,40}(?:변경|바꿔|바꾸)|rename", low)
                            and not re.search(_KEEP, low)):
                        issues.append("이름 변경 요청이 반영되지 않았습니다.")
                    source = low if len(targets) > 1 else contract["request"].lower()
                    if abs(row["rotation_delta_z_deg"]) > 1e-4 and not _ANGLE.search(source):
                        issues.append("원문에 회전각이 없는 회전입니다.")
                    moved = {i for i, v in enumerate(row["translation_m"]) if abs(v) > 1e-4}
                    if not moved and axes and _LEN.search(low) and not _negated(low, _MOVE):
                        issues.append("명시한 축 방향 이동이 없습니다.")
                    if moved and not _LEN.search(source):
                        issues.append("원문에 이동 거리가 없는 이동입니다.")
                    elif axes and moved - axes and len(spec.clauses(contract["request"])) == 1:
                        issues.append("요청에 없는 축의 이동이 있습니다.")
    return dict(checks=checks, guids=list(dict.fromkeys(guids)), values=values,
                status="mismatch" if issues else "unverified" if unknown else "supported",
                limit=" ".join(dict.fromkeys(issues + unknown)) or _LIMIT)


def assess(contract, verdict):
    """One deterministic evidence record per original clause and interpretation."""
    texts = spec.requirements(contract)
    original = spec.clauses(contract["request"])
    try:
        rule, data = contract["rule"], verdict["measurements"]
        targets = [i for i, target in enumerate(contract["intent"]["targets"]) for _ in range(target["count"])]
        rows = data["new_objects"] + data["changes"]
        if len(targets) != len(rule["items"]) or Counter(r["product_index"] for r in rows) != Counter(range(len(targets))):
            raise ValueError("unbound rows")
        ordered = sorted(rows, key=lambda r: r["product_index"])
        indexed = list(zip(targets, rule["items"], ordered))
        required = open_delta.required_checks(rule)
        return [_row(contract, verdict, text, text in original, indexed, required) for text in texts]
    except (KeyError, ValueError, AttributeError, TypeError, IndexError, OverflowError):
        return [dict(checks=["protected_graph"], guids=[], values={}, status="unverified",
                     limit="요구사항과 연결할 독립 측정 기록이 불완전합니다.") for _ in texts]
