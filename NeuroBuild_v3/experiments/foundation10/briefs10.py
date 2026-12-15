"""Public requirements and the hidden edit tree. No construction code."""
from dataclasses import dataclass


@dataclass(frozen=True)
class Brief:
    names: str
    limits: tuple
    start: tuple
    change: tuple
    extra: tuple
    # At the chosen second input the first input has this equality boundary.
    edge: tuple
    inclusive: bool
    outputs: str
    common: str
    a: str
    b: str


BRIEFS = {
    1: Brief("WK", ((400, 600), (60, 180)), (480, 100), (552, 126), (433, 73),
             (450, 150), True, "o j",
             "서로 닿지 않는 두 직육면체 차음판을 만들어. o는 X=-450에서 오른쪽으로 길이 W, "
             "Y=-130~-50, Z=0~160이야. j는 X 길이 K, Y=25~95, Z=40~240이야. "
             "{} W가 K의 세 배보다 작으면 거부하고 같으면 허용해.",
             "j의 오른쪽 끝은 o의 양 끝 중간보다 오른쪽으로 45만큼 더 나와야 해.",
             "두 판의 오른쪽 끝을 X축에 투영하면 j가 o보다 195만큼 왼쪽에 있게 해."),
    2: Brief("Lw", ((600, 860), (70, 150)), (720, 90), (803, 113), (648, 76),
             (680, 120), False, "o",
             "X=120에서 오른쪽으로 길이 L, Y=-150~150, Z=15~75인 직육면체 판에 직사각 통풍구 두 개를 "
             "위에서 아래까지 뚫고 판 o만 남겨. 각각의 X폭은 w이고 둘 다 Y=-110~110이야. "
             "구멍 사이 칸막이의 X폭은 60으로 유지해. {} L이 w의 네 배에 200을 더한 값 이하면 거부해.",
             "칸막이의 폭 중앙은 판 오른쪽 끝에서 왼쪽으로 360 떨어져 있어.",
             "칸막이의 폭 중앙은 판 왼쪽 끝에서 오른쪽으로 360 떨어져 있어."),
    3: Brief("DP", ((320, 460), (140, 220)), (360, 160), (411, 148), (385, 180),
             (340, 170), True, "o",
             "X=-90~150, Y=-240부터 뒤쪽(+Y)으로 깊이 D, Z=-60~0인 직육면체 받침 위에 "
             "직육면체 차양을 올려 한 입체 o로 붙여. 차양은 X=-40~90이고 바닥은 받침 윗면에 닿아. "
             "앞에서 뒤로 길이 P, 두께는 P의 절반이야. {} "
             "D가 P의 두 배에 못 미치면 거부하되 같은 경우는 허용해.",
             "차양 밑에서 받침과 맞닿는 부분의 앞뒤 길이는 항상 90이야. 나머지는 뒤로 내밀어.",
             "차양은 받침 뒤쪽 4분의 1 구간 전체를 앞뒤 방향으로 덮고 그 구간의 앞 경계에서 시작해 뒤로 내밀어."),
    4: Brief("DB", ((380, 540), (60, 150)), (450, 90), (513, 99), (399, 74),
             (420, 105), False, "o",
             "X=-100~180, Y=-540에서 +Y로 길이 D, Z=0~100인 직육면체 상부에 직사각 단면 배수로 하나를 파서 "
             "입체 o를 만들어. 배수로는 X 양쪽 끝까지 열리고 바닥은 수평이야. Y폭은 B이고 윗면에서 파는 깊이는 "
             "그 폭의 절반이야. {} D가 B의 네 배 이하면 거부해.",
             "배수로의 폭 중앙이 판의 Y 길이를 1대 2로 나누고 -Y 쪽이 짧아야 해.",
             "배수로의 폭 중앙은 판의 -Y쪽 끝에서 안쪽으로 150 떨어져 있어."),
    5: Brief("HT", ((650, 860), (100, 220)), (720, 150), (793, 177), (681, 138),
             (690, 190), True, "o",
             "X=-300~300, Y=40~120, Z=-180에서 위로 높이 H인 직육면체 벽에 T자 모양 개구부 하나를 "
             "앞뒤로 완전히 뚫고 벽 o만 남겨. 개구부는 X=0에 좌우 대칭이고, 폭 160 높이 T의 아래 직사각형 바로 위에 "
             "폭 280 높이 40인 직사각형이 빈틈없이 이어져. {} H가 T의 세 배와 120을 더한 값보다 작을 때만 거부해.",
             "개구부 위로 남는 벽의 높이를 120으로 유지해.",
             "아래 직사각형의 윗변은 바닥 기준면 Z=0에서 위로 380 떨어져 있어."),
    6: Brief("Ht", ((360, 560), (42, 85)), (420, 60), (491, 55), (407, 49),
             (390, 65), False, "o j k",
             "직육면체 수평 선반 세 장을 아래부터 o, j, k로 서로 떼어 놓아. 모두 Y=-80~150이고, "
             "X 범위는 차례로 -200~200, -160~160, -120~120이야. o의 밑면은 Z=70이고 세 장을 아우르는 전체 "
             "높이는 H야. 아래와 위 선반의 두께는 t, 가운데 선반의 두께는 그 두 배야. {} H가 t의 여섯 배 이하면 거부해.",
             "가운데 선반 아래 빈 높이와 위 빈 높이의 비가 1대 2가 되게 해.",
             "아래 선반과 가운데 선반 사이의 순수한 빈 높이는 아래 선반 한 장 두께와 같아야 해."),
}


def public(family, intent):
    b = BRIEFS[family]
    if intent not in ("a", "b"):
        raise ValueError("intent")
    limits = ", ".join(f"{k}={lo}~{hi}" for k, (lo, hi) in zip(b.names, b.limits, strict=True))
    text = b.common.format(getattr(b, intent)) + (
        f"\n오른쪽은 +X, 위는 +Z이고 모든 면은 좌표축에 수직이야. 단위는 mm야. 입력 범위는 {limits}야. "
        "양 끝을 포함한 범위 자체는 검사하지 말고 요청한 거부 조건을 비교 명령으로 선언해. "
        "두 입력을 따로 편집해도 이 요구를 유지해. 보호 입체 u는 시스템이 관리해.")
    return dict(request=text, inputs=dict(zip(b.names, b.start)), outputs=b.outputs.split())


def states(family):
    """Paths run in order. Each edge changes one public variable only."""
    b = BRIEFS[family]
    x, y = b.start
    u, v = b.change
    h, q = b.extra
    edge, r = b.edge
    near = edge + int(not b.inclusive)
    result = {}
    for name, parent, a, c, role in [
        ("start", None, x, y, "initial"),
        ("x", "start", u, y, "edit"), ("xy", "x", u, v, "edit"),
        ("ux", "xy", u, y, "restore"), ("home1", "ux", x, y, "restore"),
        ("y", "start", x, v, "edit"), ("yx", "y", u, v, "edit"),
        ("uy", "yx", x, v, "restore"), ("home2", "uy", x, y, "restore"),
        ("extra1", "start", h, y, "edit"), ("extra2", "extra1", h, q, "edit"),
        ("edge", "start", x, r, "edit"), ("near", "edge", near, r, "adjacent"),
        ("bad", "near", near-1, r, "invalid"), ("far", "near", near-12, r, "invalid"),
    ]:
        result[name] = dict(parent=parent, inputs=dict(zip(b.names, (a, c))), role=role)
    return result


# Family, intent, mutation, first expected failure, independent reason.
FAULTS = (
    (1, "a", "fixed", "x", "second panel right end frozen"),
    (1, "b", "reverse", "start", "signed setback reversed"),
    (2, "b", "half", "start", "web midpoint used as right window edge"),
    (3, "a", "bridge", "start", "extra material under unsupported overhang"),
    (4, "a", "size", "start", "trough has incorrect floor height"),
    (5, "a", "blind", "start", "back skin remains across opening"),
    (6, "a", "ratio", "start", "vertical gaps swapped"),
    (3, "b", "strict", "near", "legal equality rejected"),
    (6, "b", "loose", "bad", "forbidden equality accepted"),
)
