"""Short, hand-authored reading diagnostics. Only inputs, commands and question are public."""
import json
import math
import re
from decimal import Decimal


_FORMAT = (
    "\n그 밖의 입력은 그대로다. 최종 입체 o, j만 비교한다. "
    "답은 세 필드만 있는 JSON 객체 하나로 쓴다. "
    "objects는 위치 또는 형상이 달라지는 최종 입체 이름의 중복 없는 문자열 배열, "
    "invariant는 변경 전후 값이 같은 보기 하나의 기호 문자열(A, B, C 중 하나), "
    "value는 물어본 변경 후 값의 숫자(mm 단위, 단위 표기 생략)다."
)

READ = {
    "r1": {
        "inputs": {"diam": 180, "rise": 340},
        "commands": [
            ["pad", ["rect", [0, 0, 0], 150, 90]],
            ["o", ["extrude", "@pad", [0, 0, 200]]],
            ["radius", ["/", "@diam", 2]],
            ["disk", ["circle", [560, 40, 0], [0, 0, 1], "@radius"]],
            ["j", ["extrude", "@disk", [0, 0, "@rise"]]],
        ],
        "question": (
            "diam만 270 mm로 변경한다. 변경 후 j에서 가장 큰 Y 좌표를 구해 줘.\n"
            "A. j의 지름\nB. 두 입체의 윗면 높이 차\nC. 두 입체의 X 방향 경계 사이의 빈 간격"
            + _FORMAT
        ),
        "answer": {"objects": ["j"], "invariant": "B", "value": 175},
    },
    "r2": {
        "inputs": {"span": 640, "height": 100},
        "commands": [
            ["half", ["/", "@span", 2]],
            ["base", ["rect", [0, 0, 0], 120, 80]],
            ["piece", ["extrude", "@base", [0, 0, "@height"]]],
            ["o", ["translate", "@piece", [0, 0, "@half"]]],
            ["j", ["translate", "@o", [320, 0, 90]]],
        ],
        "question": (
            "span만 820 mm로 변경한다. 변경 후 j의 윗면 Z 좌표를 구해 줘.\n"
            "A. 두 입체의 밑면 높이 차\nB. o의 밑면 높이\nC. j의 중심 높이"
            + _FORMAT
        ),
        "answer": {"objects": ["o", "j"], "invariant": "A", "value": 600},
    },
    "r3": {
        "inputs": {"shift": 60, "wide": 180},
        "commands": [
            ["foot", ["rect", [30, 0, 0], "@wide", 110]],
            ["o", ["extrude", "@foot", ["@shift", 0, 240]]],
            ["post", ["circle", [850, 0, 0], [0, 0, 1], 50]],
            ["j", ["extrude", "@post", [0, 0, 240]]],
        ],
        "question": (
            "shift만 135 mm로 변경한다. 변경 후 o의 윗면 중심 X 좌표를 구해 줘.\n"
            "A. o 전체의 최대 X 좌표\nB. o의 윗면과 밑면 중심 사이의 거리\nC. o의 윗면 자체의 X 방향 폭"
            + _FORMAT
        ),
        "answer": {"objects": ["o"], "invariant": "C", "value": 255},
    },
    "r4": {
        "inputs": {"total": 480, "size": 180},
        "commands": [
            ["other", ["-", "@total", "@size"]],
            ["large", ["circle", [0, 0, 0], [0, 0, 1], "@other"]],
            ["small", ["circle", [1400, 0, 0], [0, 0, 1], "@size"]],
            ["o", ["extrude", "@large", [0, 0, 500]]],
            ["j", ["extrude", "@small", [0, 0, 500]]],
        ],
        "question": (
            "size만 215 mm로 변경한다. 변경 후 o의 가장 작은 X 좌표를 부호를 포함해 구해 줘.\n"
            "A. 두 반지름의 차\nB. j의 가장 작은 X 좌표\nC. 두 원기둥 표면 사이의 최단거리"
            + _FORMAT
        ),
        "answer": {"objects": ["o", "j"], "invariant": "C", "value": -265},
    },
    "r5": {
        "inputs": {"angle": 0, "width": 120},
        "commands": [
            ["foot", ["rect", [300, 40, 0], "@width", 60]],
            ["o", ["extrude", "@foot", [0, 0, 220]]],
            ["turned", ["rotate", "@o", [0, 0, 0], [0, 0, 1], "@angle"]],
            ["j", ["translate", "@turned", [0, 600, 0]]],
        ],
        "question": (
            "angle만 90도로 변경한다. 변경 후 j의 중심 Y 좌표를 구해 줘.\n"
            "A. j의 월드 X 방향 폭\nB. 두 입체의 윗면 넓이의 합\nC. 두 입체의 중심 간 거리"
            + _FORMAT
        ),
        "answer": {"objects": ["j"], "invariant": "B", "value": 960},
    },
    "r6": {
        "inputs": {"layers": 3, "step": 110},
        "commands": [
            ["depth", ["*", "@layers", "@step"]],
            ["down", ["-", 0, "@depth"]],
            ["start", ["rect", [0, 0, 1200], 180, 80]],
            ["o", ["extrude", "@start", [0, 0, "@down"]]],
            ["lower", ["rect", [0, 0, 0], 180, 80]],
            ["j", ["extrude", "@lower", [0, 0, "@step"]]],
        ],
        "question": (
            "layers만 5로 변경한다. 변경 후 j의 윗면에서 o의 아랫면까지 위로 잰 빈 간격을 구해 줘.\n"
            "A. o의 윗면 Z 좌표\nB. 두 입체의 높이 합\nC. o의 중심 Z 좌표"
            + _FORMAT
        ),
        "answer": {"objects": ["o"], "invariant": "A", "value": 540},
    },
}


def _unique(pairs):
    value = dict(pairs)
    if len(value) != len(pairs):
        raise ValueError("duplicate key")
    return value


def _reject(name):
    raise ValueError(name)


def score(key, text):
    """Grade relations and arithmetic independently for well-formed submissions."""
    expected = READ[key]["answer"]
    invalid = dict(syntax=False, relation=False, numeric=False)
    if not isinstance(text, str) or len(text.encode("utf8", errors="replace")) > 24576:
        return invalid
    raw = text.strip()
    fence = re.fullmatch(r"```[a-zA-Z0-9_-]*[ \t]*\r?\n(.*?)\r?\n```", raw, re.S)
    if fence:
        raw = fence[1].strip()
    try:
        ans = json.loads(raw, object_pairs_hook=_unique, parse_constant=_reject, parse_float=Decimal)
        if type(ans) is not dict or set(ans) != set(expected):
            return invalid
        names, letter, number = ans["objects"], ans["invariant"], ans["value"]
        if (type(names) is not list or not all(isinstance(k, str) for k in names)
                or len(set(names)) != len(names) or letter not in ("A", "B", "C")
                or type(number) not in (int, Decimal) or not math.isfinite(number)):
            return invalid
        target, eps = Decimal(expected["value"]), Decimal("0.05")
        return dict(syntax=True,
                    relation=set(names) == set(expected["objects"]) and letter == expected["invariant"],
                    numeric=target-eps <= Decimal(number) <= target+eps)
    except (ValueError, OverflowError, ArithmeticError, RecursionError):
        return invalid
