"""Study 5 `5 only. Fresh two-message requests and offline reading diagnostics."""
import hashlib
import json
import math
import re
import sys
from decimal import Decimal
from pathlib import Path

# Study 4 spec imports its sibling language by its bare name.
_directory = Path(__file__).resolve().parent
sys.path[:0] = [str(_directory.parent / "foundation04"), str(_directory.parents[1])]
try:
    from experiments.foundation04 import language, reading, spec
finally:
    del sys.path[:2]


_RULES = spec.COMMON.split("허용 연산과 인수 역할 전부\n")[1].split("\n입력을 다시 출력하지 않는다.")[0]
_SYSTEM = (
    "올바른 F2 문서를 읽고 질문에 지정한 답 JSON 하나만 출력한다. "
    "길이 mm, 각도 도, 오른손 좌표계, 위쪽 +Z. 좌표와 방향은 [x,y,z]다. "
    "이름은 대소문자를 구별하고 입력이나 앞선 결과를 참조한다.\n"
    + _RULES + "\n" + spec.FORMAT["F2"]
)
_EXPR = (
    "value는 물어본 변경 후 값(mm)을 구하는 짧은 산술식 문자열이다. "
    "다른 입력값에서도 통하는 식을 쓴다. 변경 뒤의 모든 입력과 수치 명령은 이름으로, "
    "모든 수치 인수는 id.역할명, 벡터 성분은 id.역할명.x 또는 .y 또는 .z로 참조한다. "
    "@ 없이 아래 기호, 십진수, + - * / ( ) 및 sin(도), cos(도)만 쓴다. "
    "곱은 *로 명시한다. 최대 256자, 64토큰, 괄호 10겹, 각 값의 절댓값은 10억 이하다.\n"
    "사용 가능한 기호 전체 "
)

# Neither these alternate dimensions nor the validation expressions enter conditions 1–3.
_VARIANTS = {
    "r1": (dict(diam=354, rise=410), dict(diam=246, rise=395)),
    "r2": (dict(span=740, height=130), dict(span=910, height=85)),
    "r3": (dict(shift=96, wide=230), dict(shift=155, wide=210)),
    "r4": (dict(total=564, size=226), dict(total=418, size=178)),
    "r5": (dict(angle=30, width=154), dict(angle=124, width=205)),
    "r6": (dict(layers=4, step=135), dict(layers=7, step=95)),
}
_ARITHMETIC = {
    "r1": "40 + 270 / 2",
    "r2": "820 / 2 + 100 + 90",
    "r3": "30 + 180 / 2 + 135",
    "r4": "0 - (480 - 215)",
    "r5": "300 + 120 / 2 + 600",
    "r6": "1200 - 5 * 110 - 110",
}


def _fields(rows):
    """Every numeric slot, including unrelated literals and components."""
    for name, (op, *args) in rows:
        kind, names, types = language.SPECS[op]
        if kind == "n":
            yield name, "@" + name
        for role, t, value in zip(names.split(), types, args, strict=True):
            if t == "n":
                yield name + "." + role, value
            if t == "v":
                for axis, v in zip("xyz", value, strict=True):
                    yield name + "." + role + "." + axis, v


def messages(case: str, condition: int) -> list:
    if case not in reading.READ or condition not in range(1, 5):
        raise ValueError("reading case or condition")
    if condition == 4:
        return [
            dict(role="system", content="산술식을 계산한다. 답은 value 필드 하나만 있는 JSON 객체로 출력한다. value는 숫자다."),
            dict(role="user", content=_ARITHMETIC[case]),
        ]
    task = {key: reading.READ[case][key] for key in ("inputs", "commands", "question")}
    result = spec.reading_prompt("F2", task)
    if condition != 1:
        result[0]["content"] = _SYSTEM
    if condition == 3:
        names = [*task["inputs"], *(key for key, _ in _fields(task["commands"]))]
        start, marker, _ = result[1]["content"].rpartition("value는 ")
        if not marker:
            raise ValueError("reading contract changed")
        result[1]["content"] = start + _EXPR + ", ".join(names)
    return result


_TOKEN = re.compile(r"\s*([A-Za-z][A-Za-z_0-9]*(?:\.[A-Za-z][A-Za-z_0-9]*){0,2}|[0-9]+(?:\.[0-9]+)?|[()+*/-])")


def _calculate(expression, bindings):
    """Decimal literals, whitelisted names, four arithmetic ops and degree sin/cos."""
    tokens, i = [], 0
    if type(expression) is not str or len(expression) > 256:
        raise ValueError("expression type/length")
    text = expression.strip()
    while i < len(text):
        token = _TOKEN.match(text, i)
        if not token or len(tokens) >= 64:
            raise ValueError("unknown token or token limit")
        tokens.append(token[1])
        i = token.end()
    cursor = 0

    def bounded(value):
        if not math.isfinite(value) or abs(value) > 1e9:
            raise ValueError("number out of bounds")
        return value

    def take():
        nonlocal cursor
        if cursor >= len(tokens):
            raise ValueError("missing operand or parenthesis")
        cursor += 1
        return tokens[cursor - 1]

    def parse(depth=0, minimum=0):
        if depth > 10:
            raise ValueError("parenthesis limit")
        first = take()
        if first in ("+", "-"):
            value = parse(depth, 3) * (1 if first == "+" else -1)
        elif first in ("(", "sin", "cos"):
            if first != "(" and take() != "(":
                raise ValueError("expected opening parenthesis")
            value = parse(depth + 1)
            if take() != ")":
                raise ValueError("expected closing parenthesis")
            if first != "(":
                value = (math.sin if first == "sin" else math.cos)(math.radians(value))
        elif first[0].isdigit():
            value = float(first)
        elif first in bindings:
            value = float(bindings[first])
        else:
            raise ValueError("unknown symbol or operand")
        value = bounded(value)
        while cursor < len(tokens) and tokens[cursor] in language.MATH:
            priority = 2 if tokens[cursor] in ("*", "/") else 1
            if priority < minimum:
                break
            op = take()
            right = parse(depth, priority + 1)
            if op == "/" and right == 0:
                raise ValueError("zero divisor")
            value = bounded(language.MATH[op](value, right))
        return value

    result = parse()
    if cursor != len(tokens):
        raise ValueError("trailing tokens")
    return result


def _states(case):
    task = reading.READ[case]
    name, changed = re.match(r"([A-Za-z]+)만 ([0-9]+)", task["question"]).groups()
    return name, (dict(task["inputs"], **{name: int(changed)}), *_VARIANTS[case])


def _bindings(case, inputs):
    values = dict(inputs)
    rows = reading.READ[case]["commands"]

    def resolve(x):
        return values[x[1:]] if type(x) is str else x

    for key, (op, *args) in rows:
        if op in language.MATH:
            values[key] = language.MATH[op](*map(resolve, args))
    return {**inputs, **{key: resolve(x) for key, x in _fields(rows)}}


def _measure(case, inputs):
    """Independent analytic check for these six documents, not a CAD or model run.

    Rectangle corners and axial extrema of Z-normal circles suffice here.
    Rotation is used only on the rectangular prism, about the world Z axis.
    """
    data = dict(inputs)

    def resolve(x):
        if type(x) is list:
            return tuple(map(resolve, x))
        return data[x[1:]] if type(x) is str else x

    for key, (op, *args) in reading.READ[case]["commands"]:
        a = resolve(args)
        if op in language.MATH:
            data[key] = language.MATH[op](*a)
        elif op == "rect":
            (x, y, z), w, d = a
            data[key] = [(x, y, z), (x+w, y, z), (x+w, y+d, z), (x, y+d, z)]
        elif op == "circle" and a[1] == (0, 0, 1):
            (x, y, z), _, r = a
            data[key] = [(x+r, y, z), (x, y+r, z), (x-r, y, z), (x, y-r, z)]
        elif op in ("extrude", "translate"):
            points, (dx, dy, dz) = a
            moved = [(x+dx, y+dy, z+dz) for x, y, z in points]
            data[key] = points + moved if op == "extrude" else moved
        elif op == "rotate" and a[1:3] == ((0, 0, 0), (0, 0, 1)):
            t = math.radians(a[3])
            rot = complex(math.cos(t), math.sin(t))
            data[key] = [(point.real, point.imag, z)
                         for x, y, z in a[0] for point in [complex(x, y)*rot]]
        else:
            raise ValueError("outside analytic check")

    def midpoint(points):
        return tuple(sum(axis)/len(points) for axis in zip(*points))

    def top_area(points):
        return math.dist(points[4], points[5]) * math.dist(points[5], points[6])

    o, j = data["o"], data["j"]
    bounds = {k: [(min(axis), max(axis)) for axis in zip(*data[k])] for k in ("o", "j")}
    (xl, xr), _, (zb, zt) = bounds["o"]
    (jl, jr), (_, ymax), (jb, jt) = bounds["j"]
    oc, jc = midpoint(o), midpoint(j)
    if case == "r1":
        value, options = ymax, (jr-jl, abs(zt-jt), jl-xr)
    elif case == "r2":
        value, options = jt, (abs(zb-jb), zb, jc[2])
    elif case == "r3":
        low, high = midpoint(o[:4]), midpoint(o[4:])
        value, options = high[0], (xr, math.dist(low, high), math.dist(o[4], o[5]))
    elif case == "r4":
        value, options = xl, (abs((xr-xl)-(jr-jl))/2, jl, jl-xr)
    elif case == "r5":
        value, options = jc[1], (jr-jl, top_area(o)+top_area(j), math.dist(oc, jc))
    elif case == "r6":
        value, options = zb-jt, (zt, zt-zb+jt-jb, oc[2])
    else:
        raise ValueError("unknown reading case")
    return value, options, bounds


def _decode(text):
    if not isinstance(text, str) or len(text.encode("utf8", errors="replace")) > 24576:
        raise ValueError("response size")
    raw = text.strip()
    fence = re.fullmatch(r"```[a-zA-Z0-9_-]*[ \t]*\r?\n(.*?)\r?\n```", raw, re.S)
    ans = json.loads(fence[1].strip() if fence else raw, object_pairs_hook=reading._unique,
                     parse_constant=reading._reject, parse_float=Decimal)
    if type(ans) is not dict:
        raise ValueError("expected object")
    return ans


def score(case: str, condition: int, content: str) -> dict:
    if case not in reading.READ or condition not in range(1, 5):
        raise ValueError("reading case or condition")
    if condition in (1, 2):
        return dict(reading.score(case, content), transfer=None, portable=None)
    expr = condition == 3
    outcome = dict(syntax=False, relation=False if expr else None, numeric=False,
                   transfer=False if expr else None, portable=False if expr else None)
    try:
        answer = _decode(content)
        value = answer.get("value")
        if not expr:
            if set(answer) != {"value"} or type(value) not in (int, Decimal) or not math.isfinite(value):
                raise ValueError("expected one finite number")
            target = Decimal(reading.READ[case]["answer"]["value"])
            tol = Decimal("0.05")
            outcome.update(syntax=True, numeric=target-tol <= Decimal(value) <= target+tol)
            return outcome
        original = reading.score(case, json.dumps(dict(answer, value=0)))
        if not original["syntax"] or "value" not in answer:
            raise ValueError("three-field contract")
        outcome["relation"] = original["relation"]
        trials = []
        for p in _states(case)[1]:
            target = _measure(case, p)[0]
            try:
                actual = _calculate(value, _bindings(case, p))
                trials.append(dict(inputs=p, target=target, actual=actual,
                                   ok=abs(actual-target) <= 0.05 + 1e-10))
            except ValueError as exc:
                trials.append(dict(inputs=p, target=target, actual=None, ok=False, error=str(exc)))
        transfer = all(t["ok"] for t in trials[1:])
        outcome.update(syntax=trials[0]["actual"] is not None, trials=trials,
                       numeric=trials[0]["ok"], transfer=transfer, portable=transfer and trials[0]["ok"])
    except (ValueError, TypeError, ArithmeticError, RecursionError) as exc:
        outcome["error"] = str(exc)[:90]
    return outcome


def verify() -> dict:
    """Preflight consistency, hidden dimensions, separation and bounded parsing."""
    symbolic = {
        "r1": "disk.center.y + diam / 2",
        "r2": "span / 2 + height + j.vector.z",
        "r3": "foot.origin.x + wide / 2 + shift",
        "r4": "size - total",
        "r5": "(foot.origin.x + width / 2) * sin(angle) + (foot.origin.y + foot.depth / 2) * cos(angle) + j.vector.y",
        "r6": "start.origin.z - layers * step - step",
    }
    evidence = {}
    checks = 0

    def check(ok, label):
        nonlocal checks
        if not ok:
            raise ValueError("diagnostic preflight failed " + label)
        checks += 1

    for case, task in reading.READ.items():
        answer = task["answer"]
        target = answer["value"]
        packets = [messages(case, c) for c in (1, 2, 3, 4)]
        one, two, three, four = packets
        check(one == spec.reading_prompt("F2", task) and two[1] == one[1], "prompt 1/2 " + case)
        check(two[0] == three[0] and two[1]["content"].rpartition("value는 ")[0] ==
              three[1]["content"].rpartition("value는 ")[0], "prompt 2/3 " + case)
        check("독립 문법 예시" not in two[0]["content"], "writing example")
        check(_calculate(four[1]["content"], {}) == target, "arithmetic " + case)
        joint = "\n".join(m["content"] for pair in packets[:3] for m in pair)
        check(_ARITHMETIC[case] not in joint and symbolic[case] not in joint, "formula exposure")
        check(not re.search(rf"(?<![\w.]){target}(?![\w.])", joint + "\n" + four[1]["content"]),
              "answer exposure " + case)
        key, states = _states(case)
        observations = []
        for i, p in enumerate(states):
            before = dict(p, **{key: task["inputs"][key]})
            for inputs in (before, p):
                language.bind(task["commands"], inputs, ["o", "j"])
                language.inspect_values(task["commands"], inputs)
            old, a, b = _measure(case, before)
            actual, options, bounds = _measure(case, p)
            invariant = [name for name, x, y in zip("ABC", a, options) if abs(x-y) < 1e-7]
            changed = [k for k in bounds if b[k] != bounds[k]]
            check(invariant == [answer["invariant"]] and set(changed) == set(answer["objects"]),
                  "relation " + case)
            check(abs(actual-_calculate(symbolic[case], _bindings(case, p))) < 1e-7, "cross-check " + case)
            check(actual == target if i == 0 else abs(actual-target) > 0.05, "numeric " + case)
            observations.append(dict(inputs=p, prior=old, target=actual, changed=changed,
                                     invariant=invariant[0], before_options=a, after_options=options))
        check(score(case, 3, json.dumps(dict(answer, value=symbolic[case])))["portable"], "portable")
        literal = score(case, 3, json.dumps(dict(answer, value=str(target))))
        check(literal["numeric"] and not literal["transfer"], "fixed number")
        evidence[case] = dict(states=observations, messages_sha256=[
            hashlib.sha256(json.dumps(pair, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
            for pair in packets])
    for invalid in ("unknown", "x.y.z", "1/0", "2**3", "2(3)", "sin(0,1)", "1e20",
                    "1+"*40+"1", "("*11+"3"+")"*11, "9"*257, "__import__('math')", "1;2"):
        try:
            _calculate(invalid, {})
        except ValueError:
            checks += 1
        else:
            raise ValueError("accepted invalid expression")
    return dict(passed=True, cases=len(evidence), checks=checks, evidence=evidence)


if __name__ == "__main__":
    print(json.dumps(verify(), ensure_ascii=False, indent=2))
