"""Post-hoc review of saved initial mismatches. No model, CAD or grading imports."""

import csv
import hashlib
import json
import math
import operator
import re
from decimal import Decimal
from collections import Counter, defaultdict
from pathlib import Path


ORIGINAL = "s09-20261215-p01"
REF, CENTER, AXIS = "기준면·방향·원점", "중심·경계·반폭", "축"
SIZE, CUT, UNKNOWN = "크기·비율", "절삭·연결", "기타·불확실"
TAGS = (REF, CENTER, AXIS, SIZE, CUT, UNKNOWN)
ID_FIELDS = ("key", "group", "case", "arm", "side", "seed")
OPS = {"+": operator.add, "-": operator.sub, "*": operator.mul, "/": operator.truediv}


def require(condition, message):
    if not condition:
        raise ValueError(message)


def digest(data):
    return hashlib.sha256(data).hexdigest()


def compact(obj):
    return json.dumps(obj, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False)


def checked(path):
    path = Path(path).absolute()
    require(".." not in path.parts and not any(p.is_symlink() for p in (*reversed(path.parents), path)),
            "링크 또는 상위 경로 이탈")
    return path


def table(source, name):
    with checked(source / "review" / (name + ".csv")).open(encoding="utf-8-sig", newline="") as f:
        yield from csv.DictReader(f)


def unique(rows, field):
    out = {}
    for row in rows:
        key = row[field]
        require(key not in out, f"{field} 중복 {key}")
        out[key] = row
    return out


def select(source):
    """Reconstruct the cohort via three separate exports, without fixing the loss count."""
    verdicts = unique((r for r in table(source, "verdicts") if r["cohort"] == "new"), "key")
    starts = unique((r for r in table(source, "edits")
                     if r["cohort"] == "new" and r["step"] == "start"), "key")
    funnel = unique((r for r in table(source, "funnel") if r["cohort"] == "new"), "arm")
    require(verdicts.keys() == starts.keys() and set(funnel) == set("ABCD"), "신규 키 불일치")
    lost, counts = {}, {}
    for arm, block in funnel.items():
        members = [r for r in verdicts.values() if r["arm"] == arm]
        totals = [len(members)] + [sum(r[f] == "True" for r in members) for f in ("cad", "initial")]
        require(totals == [int(block[f]) for f in ("assigned", "first_saved", "initial")], arm)
        counts[arm] = dict(assigned=totals[0], saved=totals[1], passed=totals[2],
                           lost=totals[1] - totals[2])
    require(len(verdicts) == sum(v["assigned"] for v in counts.values()), "미상 군")
    for key, r in verdicts.items():
        s = starts[key]
        require(re.fullmatch(r"[a-z]+-(101|202|303)-[ABCD][ab]", key)
                and key == "{group}-{seed}-{arm}{side}".format(**r)
                and all(s[f] == r[f] for f in ID_FIELDS) and s["invalid"] == "False", key)
        require((s["readback"] == "True") == (r["cad"] == "True")
                and (s["ok"] == "True") == (r["initial"] == "True"), key)
        if r["cad"] == "True" and r["initial"] == "False":
            require(s["status"] == r["stage"] == "initial" and r["first"] == "start"
                    and s["ok"] == r["success"] == "False" and s["preserved"] == "True", key)
            lost[key] = r
    require(len(lost) == sum(v["lost"] for v in counts.values()), "최초 탈락 수 불일치")
    metrics = defaultdict(list)
    for row in table(source, "measurements"):
        if row["key"] in lost and row["step"] == "start":
            metrics[row["key"]].append(row)
    for k in lost:
        metrics[k].sort(key=lambda m: int(m["position"]))
        require([int(m["position"]) for m in metrics[k]] == list(range(1, len(metrics[k]) + 1))
                and 0 < int(starts[k]["differences"]) == sum(m["ok"] == "False" for m in metrics[k]), k)
    return lost, metrics, counts


def evidence(source, row, metrics):
    """Read only the original submission, grade and first independent observation."""
    key = row["key"]
    path = source / "runs" / ORIGINAL / "primary" / key / "design"
    raw = checked(path / "document.json").read_bytes()
    doc = json.loads(raw)
    grade = json.loads(checked(path / "result.json").read_bytes())
    start = grade["steps"]["start"]
    require(grade["case"] == row["case"] and grade["stage"] == start["status"] == "initial"
            and grade["initial"] is False and start["preserved"] is True and start["ok"] is False
            and grade["canonical"] == start["input_hash"] == digest(raw)
            and doc["inputs"] == start["p"], key)
    token = start["observer"]
    require(re.fullmatch("[0-9a-f]{32}", token), key)
    obs = json.loads(checked(path / "work" / token / "observation.json").read_bytes())
    signature = digest(compact({k: v for k, v in obs.items() if k != "pid"}).encode())
    require(grade["evidence"]["states"]["start"]["observation"] == signature
            and obs["pass"] is False and len(obs["metrics"]) == len(metrics)
            and all(start["files"][name + ".brep"] == entity["sha256"]
                    for name, entity in obs["objects"].items()), key)
    for original, exported in zip(obs["metrics"], metrics):
        require(exported["invalid"] == "False"
                and all(exported[f] == str(original[f])
                        for f in ("label", "actual", "target", "unit", "tolerance", "ok")), key)
    return doc, obs, dict(document_sha256=digest(raw), observation_sha256=signature)


def discrepancy(row):
    """Preserve the original precision. Missing measurements have no numerical delta."""
    out = {f: row[f] for f in ("key", "position", "label", "actual", "target", "unit", "tolerance")}
    if row["actual"] == "측정 불가":
        return dict(out, delta="", abs_error="")
    delta = Decimal(row["actual"]) - Decimal(row["target"])
    require(delta.is_finite() and abs(delta) > Decimal(row["tolerance"]), row["key"])
    return dict(out, delta=delta, abs_error=abs(delta))


class Terms:
    """Follow references from named outputs. Only scalar arithmetic is reduced."""

    def __init__(self, doc):
        self.inputs = doc["inputs"]
        self.nodes = dict(doc["commands"])
        require(len(self.nodes) == len(doc["commands"]), "중복 명령 이름")

    def operands(self, ref, op):
        name, *args = self.nodes[ref.removeprefix("@")]
        require(name == op, f"예상하지 않은 연산 {name}")
        return args

    def scalar(self, ref, depth=0):
        if isinstance(ref, (float, int)) and not isinstance(ref, bool):
            return ref, str(ref)
        require(depth < 32 and isinstance(ref, str) and ref.startswith("@"), "스칼라 참조")
        name = ref[1:]
        if name in self.inputs:
            return self.inputs[name], name
        op, left, right = self.nodes[name]
        require(op in OPS, "산술 이외의 참조")
        a, x = self.scalar(left, depth + 1)
        b, y = self.scalar(right, depth + 1)
        return OPS[op](a, b), f"({x}{op}{y})"

    def vector(self, coords):
        return [self.scalar(v)[0] for v in coords]

    def profile(self, ref, op):
        profile, vector = self.operands(ref, "extrude")
        return self.operands(profile, op), self.vector(vector)


def interval(lo, hi):
    return f"{lo:g}~{hi:g}"


def measured(obs, label):
    return next(m for m in obs["metrics"] if m["label"] == label)


def slot(c, obs):
    _, tool = c.operands("o", "cut")
    (origin, width, _), _ = c.profile(tool, "rect")
    x, expression = c.scalar(origin[0])
    w, _ = c.scalar(width)
    lo, a, b, hi = obs["targets"][0]
    mid = (a + b) / 2
    end = x + w
    require(w == b - a and x != a, "구멍 폭 또는 위치")
    section = obs["material"]["sections"]
    line = next(i for i in section if i["y"] == sum(obs["targets"][1][1:3]) / 2)
    require(line["material"] == ([[lo, x]] if x > lo else []) +
            ([[end, hi]] if end < hi else []), "구멍 측선과 명령 불일치")
    cmd = f"절삭 X 시작 {expression}={x:g}, 범위 {interval(x, end)}, 중심 {x+w/2:g}"
    fact = (f"목표 구멍 X {interval(a, b)}, Y={line['y']:g} Z={line['z']:g} 실측 재료 X "
            f"{compact(line['material'])}")
    if x < lo or end > hi:
        return (cmd, fact, [REF, CENTER, CUT],
                "판 경계를 벗어나 한쪽 끝까지 잘렸다. 여백과 경계 좌표의 기준을 함께 살펴야 한다.",
                "좌우 중 어느 면을 기준으로 생각했는지와 계산 실수 여부는 미확정이다.")
    wall = measured(obs, "오른쪽 살 두께")
    require(wall["actual"] == hi-end and wall["target"] == hi-b, "오른쪽 여백")
    fact += f", 오른쪽 여백 {wall['actual']:g} (목표 {wall['target']:g})"
    return (cmd, fact, [CENTER],
            f"폭은 맞고 중심이 목표 {mid:g}에서 {x+w/2-mid:+g} 벗어났다."
            + (" 반폭과 같은 차이다." if abs(x+w/2-mid) == w/2 else ""),
            "중심식과 경계식의 해석 과정은 최초 형상만으로 구분할 수 없다.")


def corner(c, obs):
    _, tool = c.operands("o", "cut")
    (origin, width, depth), _ = c.profile(tool, "rect")
    x, y, _ = c.vector(origin)
    xf, yf = (c.scalar(v)[1] for v in origin[:2])
    w, wf = c.scalar(width)
    h, hf = c.scalar(depth)
    lo, a, xmax = obs["targets"][0]
    front, b, ymax = obs["targets"][1]
    lines = obs["lines"]
    rear = next(s for s in lines if s["label"] == "뒤쪽 남은 폭")
    right = next(s for s in lines if s["label"] == "오른쪽 남은 깊이")
    missing = measured(obs, "missing")["actual"]
    blocked = measured(obs, "blocked")["actual"]
    cmd = (f"절삭 시작 ({xf}, {yf})=({x:g}, {y:g}), 폭 {wf}={w:g}, 깊이 {hf}={h:g}, "
           f"끝 ({x+w:g}, {y+h:g})")
    fact = (f"목표 절삭 X {interval(a,xmax)} Y {interval(b,ymax)}, "
            f"Z={rear['start'][2]:g} 뒤쪽 재료 X {compact(rear['intervals'])}, "
            f"오른쪽 재료 Y {compact(right['intervals'])}, 누락·잔류 {missing:,.0f}·{blocked:,.0f} mm³")
    if x >= xmax or y >= ymax:
        require(not missing and blocked, "모서리 잔류")
        return (cmd, fact, [REF, CUT], "절삭체가 판 내부와 겹치지 않아 목표 부위가 남았다.",
                "시작점을 왜 판 밖으로 옮겼는지는 알 수 없다.")
    if (x+w, y+h) != (xmax, ymax):
        require((w, h) == (xmax-a, ymax-b) and missing and blocked, "모서리 위치")
        return (cmd, fact, [REF], "절삭 크기가 맞아도 놓인 모서리가 달라졌다.",
                "위치 불일치와 별개의 절삭 연산 실패는 확인되지 않았다.")
    require((w, h) != (xmax-a, ymax-b) and missing and not blocked, "모서리 치수")
    full = x == lo or y == front
    return (cmd, fact, [SIZE, CUT] if full else [SIZE],
            "판의 한 방향 전체를 잘라 끝단이 사라졌다." if full else "모서리에서 필요한 크기보다 넓게 제거했다.",
            "남길 길이와 제거할 길이를 뒤바꿨는지, 비율을 잘못 계산했는지는 미확정이다.")

def sleeve(c, obs):
    outer, inner = c.operands("o", "cut")
    (center, normal, radius), vector = c.profile(outer, "circle")
    (other, axis, bore), second = c.profile(inner, "circle")
    y = c.vector(center)[1]
    length = vector[1]
    wall = measured(obs, "관 벽 두께")
    tilt = measured(obs, "중심축 기울기")
    gap = measured(obs, "원통 외곽")["actual"]
    mass = measured(obs, "질량 중심")["actual"]
    bounds = obs["objects"]["o"]["bounds"]
    lines = [line for line in obs["lines"] if line["label"] == "벽 연속성"]
    require(lines and all(line["axis"] == 1 and line["intervals"] == [[y, y+length]]
                          for line in lines), "관 벽 측선")
    require(c.vector(center) == c.vector(other) and c.vector(normal) == c.vector(axis) == [0, 1, 0]
            and vector == second == [0, length, 0] and bounds[1::3] == [y, y+length]
            and gap > 0 and math.isclose(mass, gap) and wall["ok"]
            and tilt["actual"] == "측정 불가", "원통 근거 불일치")
    return (f"동심 절삭, 두 원 중심 {compact(c.vector(center))}, 돌출 {compact(vector)}, "
            f"바깥 반경 {c.scalar(radius)[0]:g}, 안쪽 반경 {c.scalar(bore)[1]}={c.scalar(bore)[0]:g}",
            f"외곽과 벽 측선 {len(lines)}개의 Y {interval(*bounds[1::3])}, 외곽·질량중심 오차 {gap:g}·{mass:g}, "
            f"벽 두께 {wall['actual']:g} (목표 {wall['target']:g})", [REF],
            "벽 두께가 맞으며 외곽·질량중심 오차는 Y 방향 배치 차이와 부합한다.",
            "오차의 절댓값만으로 이동 부호를 정하지 않았다. 기울기 측정 불가를 축 오류로 세지 않았다.")


def tiers(c, obs):
    ref = "j"
    if c.nodes[ref][0] == "translate":
        ref, shift = c.operands(ref, "translate")
        z = shift[2]
        (origin, _, _), _ = c.profile(ref, "rect")
        require(c.vector(origin)[2] == 0, "판 원점")
    else:
        (origin, _, _), _ = c.profile(ref, "rect")
        z = origin[2]
    height, expr = c.scalar(z)
    gap, top = (measured(obs, label) for label in ("판 사이 빈 높이", "천장 여유"))
    require(obs["objects"]["j"]["bounds"][2] == height
            and gap["target"] == top["target"] and gap["actual"] != top["actual"], "빈 높이")
    return (f"위 판 밑면 Z {expr}={height:g}",
            f"실측 위 판 밑면 Z {height:g}, 두 빈 높이 {gap['actual']:g}·{top['actual']:g} "
            f"(목표 각 {top['target']:g})", [SIZE],
            "두 여유 높이를 배분하는 비율이 어긋났다.",
            "어떤 구간을 분할 대상으로 해석했는지 미확정이다. 무효 입력 판정은 별도다.")


def pad(c, obs):
    _, upper = c.operands("o", "union")
    (origin, width, depth), _ = c.profile(upper, "rect")
    x, xf = c.scalar(origin[0])
    y, yf = c.scalar(origin[1])
    cx, cy = x + c.scalar(width)[0]/2, y + c.scalar(depth)[0]/2
    mx, my = (measured(obs, "윗부재 중심 " + a) for a in "XY")
    require("W" in xf and "D" in yf and "D" not in xf and "W" not in yf
            and math.isclose(cx * c.inputs["D"] / c.inputs["W"], mx["target"])
            and math.isclose(cy * c.inputs["W"] / c.inputs["D"], my["target"])
            and mx["actual"] == my["actual"] == "측정 불가", "윗부재 근거 불일치")
    return (f"합칠 윗부재 시작 X {xf}, Y {yf}, 명령상 중심 ({cx:g}, {cy:g})",
            f"목표 중심 ({mx['target']:g}, {my['target']:g})에서 중심 측정 불가, "
            f"누락·잉여 {measured(obs,'missing')['actual']:,.0f}·{measured(obs,'extra')['actual']:,.0f} mm³",
            [AXIS], "X와 Y가 참조한 폭과 깊이를 바꾸면 목표 중심과 산술적으로 일치한다.",
            "축 선택은 사후 가설이다. 중심 실측값과 별도의 접합 연산 실패를 추정하지 않았다.")


REVIEW = {"slot": slot, "corner": corner, "sleeve": sleeve, "tiers": tiers, "pad": pad}


def review(source, row, metrics):
    failed = [discrepancy(m) for m in metrics if m["ok"] == "False"]
    info = {f: row[f] for f in ID_FIELDS}
    info.update(checks=len(metrics), failed=len(failed), unavailable=sum(e["delta"] == "" for e in failed))
    try:
        doc, obs, hashes = evidence(source, row, metrics)
    except FileNotFoundError:
        info.update(inputs="", command="", measured="원기록 일부 누락. 표에 남은 오차만 보존",
                    tags=UNKNOWN, interpretation="", unresolved="기록 미비로 분류 보류",
                    document_sha256="", observation_sha256="")
    else:
        describe = REVIEW.get(row["group"])
        description = (describe(Terms(doc), obs) if describe else
                       ("", "", [UNKNOWN], "", "해당 형식의 분류 근거 부족"))
        command, fact, tags, interpretation, unresolved = description
        info.update(inputs=compact(doc["inputs"]), command=command, measured=fact,
                    tags="|".join(tags), interpretation=interpretation, unresolved=unresolved, **hashes)
    return info, failed


def summarize(cases, counts):
    tags = Counter(t for c in cases for t in c["tags"].split("|"))
    return {
        "run": ORIGINAL, "cohort": "new", "step": "start", "phase": "primary",
        "arms": counts, "cases": len(cases), "groups": dict(Counter(c["group"] for c in cases)),
        "cross_checked": sum(bool(c["document_sha256"]) for c in cases),
        "checks": sum(c["checks"] for c in cases), "failed_checks": sum(c["failed"] for c in cases),
        "unavailable": sum(c["unavailable"] for c in cases),
        "tags": {t: tags[t] for t in TAGS},
        "overlap": sum("|" in c["tags"] for c in cases),
        "combinations": dict(Counter(c["tags"] for c in cases)),
    }


METHOD = """# 신규 최초 저장 후 실측 탈락의 사후 검토

기존 최초 회차의 신규 설계에서 최초 저장에 성공하고 최초 실측에서 탈락한 건만 대조했다.
같은 과제·시드의 두 의도와 각 군을 구분한 설계가 단위다. 판정을 다시 매기거나 다른 입력으로 실험하지 않았다.

- cases.csv의 command는 실제 출력으로 이어진 명령에서 최초 입력으로 산술만 풀어 쓴 결과다.
  measured는 저장한 관측과 목표다. 길이는 mm, 체적은 mm³이다. 대괄호는 재료가 있는 측선 구간들이다.
  tags와 interpretation은 사후 검토이고 unresolved는 각 판단의 한계다.
- errors.csv는 실패한 측정 항목을 위치 순번까지 보존한다. delta는 실제값에서 목표를 뺀 값이다.
  측정 불가이면 오차를 비웠다. 같은 이름의 반복 측선은 서로 다른 검사이며 설계 수에 더하지 않는다.
- summary.json의 tags는 중복을 허용한다. combinations는 설계별 조합을 한 번씩만 센다.
  원자료는 원 실행의 review 아래 verdicts·edits·measurements·funnel 표와 해당 설계의
  primary/<key>/design 아래 document.json, result.json, 최초 observation.json이다.
  문서 지문은 원본 바이트로, 관측 지문은 원 채점 방식에 맞춰 PID를 뺀 정렬 JSON으로 검산했다.
  기하 파일은 열지 않고 저장 시점과 재개방 시점 기록에 남은 지문끼리만 대조했다.

## 겹칠 수 있는 근거

- 기준면·방향·원점은 관의 배치 차이, 자를 모서리가 다른 경우, 구멍이 판 끝을 넘은 경우에 표시했다.
- 중심·경계·반폭은 구멍의 중심이나 양쪽 경계 배치가 어긋난 경우다. 반폭만큼 어긋난 사례는 따로 적었다.
- 축은 평면 두 좌표에 참조한 변수를 맞바꿔 계산하면 목표에 맞는 경우다. 최초 한 상태로 의도까지 확정할 수 없다.
- 크기·비율은 제거 길이 또는 두 빈 높이의 배분이 다른 경우다.
- 절삭·연결은 자르는 위치가 다르다는 사실만으로 붙이지 않았다. 판 밖으로 일부가 넘어가거나,
  판과 겹치지 않거나, 한 방향 전체를 잘라 끝단이 사라진 경우에 겹쳐 표시했다.
  별도의 접합 연산 오류가 입증된 사례는 없었다.
- 기타·불확실은 다른 항목의 근거가 부족해 분류를 유보한 경우다. 분류된 설계도 모델의 해석,
  단일한 실패 원인과 수정 효과는 미확정이다. 원래 채점과 후속 호출 판정에 이 분류를 사용하지 않는다.
"""


def write_csv(path, rows):
    with path.open("x", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


def run(source, output):
    """Inspect one saved run and emit standalone tables into a fresh review directory."""
    source, output = checked(source), checked(output)
    require(not output.is_relative_to(source) and not source.is_relative_to(output),
            "원자료와 결과 경로 중첩")
    require(not output.exists() or (output.is_dir() and not any(output.iterdir())), "결과 경로 사용 중")
    lost, metrics, counts = select(source)
    require(lost, "검토할 최초 탈락 없음")
    cases, errors = [], []
    for key in sorted(lost):
        case, failed = review(source, lost[key], metrics[key])
        cases.append(case)
        errors.extend(failed)
    summary = summarize(cases, counts)
    output.mkdir(parents=True, exist_ok=True)
    write_csv(output / "cases.csv", cases)
    write_csv(output / "errors.csv", errors)
    for name, text in (("summary.json", json.dumps(summary, ensure_ascii=False, indent=2) + "\n"),
                       ("README.md", METHOD)):
        with (output / name).open("x", encoding="utf-8") as f:
            f.write(text)
    return summary
