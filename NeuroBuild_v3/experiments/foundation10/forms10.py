"""Study 10 packet construction, synthetic inspection and numeric diagnostic. No client."""
from hashlib import sha256
import json
import math
import re

from axis10 import (contract09, compile_axis, inspect_edit, lang, shapes, require,
                    Problem, AXES, FIELDS, ALIGN, number)
from design10 import ARMS, SEEDS, schedule, validate_schedule

A_SYSTEM = "2ad8f21b60ca181edc520eb7270b4a99bcf3868b28f4f8ad736daffbadd6eda8"
RULE = (
    'place는 한 축의 시작 좌표를 반환하는 객체다. 필드는 "op":"place", "axis":축, "align":맞출 부분, '
    '"base":기준 위치, "offset":부호 있는 거리, "size":양수 크기다. 축은 "X","Y","Z" 중 하나이며 벡터라면 성분과 일치시킨다. '
    '맞출 부분은 "min"(최솟값), "center"(중심), "max"(최댓값) 중 하나다. 목표=base+offset, 시작=목표−k×size이고 '
    'k는 각각 0, 1/2, 1이다. 거리의 부호는 맞출 부분과 독립이다. 마지막 세 값에는 기존 수치나 참조 또는 산식을 쓴다. '
    'place 중첩은 금지한다. 세 값의 산술과 변환을 합쳐 16연산 이내다. 변환은 순서대로 1, 3, 2연산이다. '
    '대상, 기준, 축, 크기, 돌출 및 절삭 방향과 범위, 접촉, 거부 조건을 자동으로 정하지 않는다.'
)
SUFFIX = "\n수치 인수 또는 벡터 한 성분에 아래 객체를 선택적으로 쓸 수 있다. 기존 방식도 가능하다.\n" + RULE
DIAG_COMMON = (
    '주어진 한 축의 관계에서 대상의 최솟값인 시작 좌표를 구한다. 단위 mm. 입력 값은 편집될 수 있다. '
    'axis는 축, base는 기준 위치, offset은 부호 있는 거리, size는 양수 크기다. 기준 위치에서 부호 있는 거리만큼 '
    '옮긴 곳에 align에서 지정한 min(최솟값), center(중심), max(최댓값) 중 하나를 맞춘다. '
    '수치는 숫자, "@이름" 또는 공개 입력 산식 문자열이다. 산식은 십진수, 입력 이름(@ 생략 가능), '
    '+ - * /, 괄호와 도 단위 sin, cos만 허용한다. 한 식 200자, 16연산 이내다. '
    '설명 없이 "start" 키 하나를 가진 JSON 객체만 출력한다.\n'
)
DIAG_FORM = dict(direct="start 값으로 시작 좌표의 수치식을 직접 쓴다.",
                 operator="start 값으로 주어진 관계를 place 객체 하나로 옮긴다.\n"+RULE)


def encode(obj):
    return json.dumps(obj, allow_nan=False, ensure_ascii=False, separators=(",", ":")).encode()


def sha(raw):
    return sha256(raw).hexdigest()


def _base(arm, seed, public):
    require(arm in ARMS and type(seed) is int and seed in SEEDS, "arm/seed")
    pkt = contract09.packet("A", public, seed)
    require(sha(pkt["messages"][0]["content"].encode()) == A_SYSTEM, "G2 system drift")
    return pkt


def _budget(pkt):
    require(sum(len(m["content"].encode()) for m in pkt["messages"])+256+2048 < 16384,
            "context limit")
    return pkt


def _public(values):
    require(type(values) is dict and values, "public variables")
    for k, v in values.items():
        require(type(k) is str and re.fullmatch(lang.ID, k) and k != "u", "public identifier")
        number(v)
    return dict(values)


def natural(arm, seed, *, request, inputs, outputs):
    """Keyword allowlist. Metadata must never be interpolated into request."""
    require(type(request) is str and request.strip(), "request")
    require(type(outputs) in (list, tuple) and outputs and
            all(type(x) is str and re.fullmatch(lang.ID, x) and x != "u" and x not in inputs
                for x in outputs) and len(set(outputs)) == len(outputs), "outputs")
    pkt = _base(arm, seed, dict(inputs=_public(inputs), outputs=outputs, request=request))
    if arm == "operator":
        pkt["messages"][0]["content"] += SUFFIX
    return _budget(pkt)


def diagnostic(arm, seed, *, inputs, relation):
    values = _public(inputs)
    require(type(relation) is dict and set(relation) == {"axis", "align", *FIELDS}
            and relation["axis"] in AXES and relation["align"] in ALIGN, "relation shape")
    operands = {k: contract09.r0.parse_expr(relation[k], values)
                if type(relation[k]) is str else number(relation[k]) for k in FIELDS}
    try:
        current = contract09.r0.calculate(operands, values)
    except ArithmeticError:
        raise Problem("range", "invalid public relation") from None
    require(current["size"] > 0, "nonpositive public size", "range")
    pkt = _base(arm, seed, dict(inputs=values, outputs=["v"], request=""))
    relation = {k: relation[k] for k in ("axis", "align", *FIELDS)}
    pkt["messages"] = [
        dict(role="system", content=DIAG_COMMON+DIAG_FORM[arm]),
        dict(role="user", content="공개 입력과 현재 값 "+encode(values).decode()+
             "\n맞출 관계 "+encode(relation).decode())]
    return _budget(pkt)


def _response(text, arm):
    require(type(text) is str and len(text) <= shapes.LIMIT, "response limit")
    try:
        require(len(text.encode()) <= shapes.LIMIT, "response limit")
        answer = json.loads(text, object_pairs_hook=lang.unique)
    except (ValueError, RecursionError, OverflowError):
        raise Problem("syntax", "invalid diagnostic JSON") from None
    require(type(answer) is dict and set(answer) == {"start"}, "start only")
    x = answer["start"]
    if arm == "operator":
        require(type(x) is dict and x.get("op") == "place", "place required")
    else:
        require(arm == "direct" and type(x) in (int, float, str), "direct scalar required")
        if type(x) is not str:
            number(x)
    return x


def probe(text, arm, axis, inputs):
    """Fixed symbolic slot. The other components are zero. No geometry is made."""
    require(axis in AXES, "axis")
    values = _public(inputs)
    start = _response(text, arm)
    pos = [0]*3
    pos[AXES.index(axis)] = start
    name = "probe"
    while name in values:
        name += "x"
    require(len(name) <= 32, "probe name")
    # A unit primitive is only a numeric slot. Its dimensions are unrelated
    # to the diagnostic object and are never used for span or CAD judgments.
    fixture = [dict(id=name, op="rect", origin=pos, width=1, depth=1)]
    trace = {}
    try:
        data = encode(fixture).decode()
    except (ValueError, UnicodeError, RecursionError, OverflowError):
        raise Problem("syntax", "invalid diagnostic scalar") from None
    if arm == "operator":
        try:
            rows = compile_axis(data, values, [], trace)
        except Problem as exc:
            if exc.stage == "types" and str(exc) == "vector axis mismatch":
                raise Problem("relation", "different axis copied") from None
            raise
    else:
        rows = shapes.compile_g("G2", data, dict(inputs=values, outputs=[]), {}, trace)
        trace.update(inputs=sorted(values), placements=[])
    measured = inspect_edit(rows, trace, values)
    scalar = rows[-1][1][1][AXES.index(axis)]
    value = measured["numbers"][scalar[1:]] if type(scalar) is str else scalar
    return dict(start=value, relation=start if arm == "operator" else None,
                positions=measured["placements"], rows=rows, trace=trace)


def compare_probe(submission, truth):
    """Check a frozen hand table by inverse distances, independent of expansion."""
    require(set(truth) == {"axis", "align", "base", "offset", "size", "start", "end"}
            and truth["axis"] in AXES and truth["align"] in ALIGN, "truth schema")
    for k in (*FIELDS, "start", "end"):
        number(truth[k])
    lo, hi = truth["start"], truth["end"]
    hit = {"min": lo, "max": hi, "center": (lo+hi)/2}[truth["align"]]
    def close(a, b):
        return math.isclose(a, b, abs_tol=1e-9, rel_tol=0)
    require(hi > lo and close(hi-lo, truth["size"]) and
            close(hit-truth["base"], truth["offset"]), "inconsistent hand control")
    matched = close(submission["start"], lo)
    if submission["relation"] is None:
        return dict(ok=matched, copied=None, coordinate=matched,
                    diagnosis=None if matched else "unresolved")
    item, spec = submission["positions"][0], submission["relation"]
    copied = (spec["axis"] == truth["axis"] and spec["align"] == truth["align"]
              and all(close(item[k], truth[k]) for k in FIELDS))
    return dict(ok=matched and copied, copied=copied, coordinate=matched,
                diagnosis="relation" if not copied else None if matched else "conversion")


def mocks():
    """One non-task placeholder repeated for each schema. Never enqueue these bytes."""
    slots = schedule()
    validate_schedule(slots)
    templates, plan = {}, []
    for s in slots:
        arm, seed = s["arm"], s["seed"]
        if s["study"] == "natural":
            packet = natural(arm, seed, request="[공개 요청 본문]", inputs=dict(p=1, q=2), outputs=["v"])
        else:
            packet = diagnostic(arm, seed, inputs=dict(p=1, q=2),
                                relation=dict(axis="X", align="min", base="p", offset=0, size="q"))
        name = "/".join((s["study"], arm, str(seed)))
        templates.setdefault(name, packet)
        require(templates[name] == packet, "template drift")
        plan.append(dict(**s, template=name, mock_sha=sha(encode(packet))))
    return dict(mode="placeholders-only", permitted_calls=0, templates=templates, slots=plan)
