"""Review frozen B vocabulary offline. No packets, model responses or CAD inputs.

The fragments are unpaired lexical probes, never a choice of formula, symbol,
or reference answer. This reporting module has no runtime importer in the study.
"""
import ast
from hashlib import sha256
import json
from pathlib import Path
import re

HERE = Path(__file__).resolve().parent
CONTRACT = "a3d7aa36c6678b04e2e38fab9de685a30a97465bfa8b0b31b8042c76bf99ab61"
WORDS = "4e6ed2ae0ef1dfab2d5156aa8d55354fc16493108a40db1c971e6f7a55f805c0"
AXES = "83516dfde1e90a603dbe63ebe0fe2b33ebeaeb5dc36f11636f8f7bd0e29ba66d"
# Independent noun fragments for both intentions and alternative landmarks.
# Each group is checked as one lexical inventory. There are no from/to pairs.
PROBES = {
    "level": ("월드 원점|원기둥 밑면|원기둥 윗면|원기둥 중심|높이", "+Z"),
    "crossbar": ("아래 기준면|위 기준면|최하점|최상점|중심축|순거리", "+Z -Z"),
    "pairgap": ("구간 시작점|구간 끝점|왼쪽 부재|오른쪽 부재|폭 중심|여백|간격", "+X -X"),
    "recess": ("부재 왼쪽 끝|홈 왼쪽면|홈 폭 중심|여백", "+X"),
    "capring": ("상부 정사각형|한변|상부 옆면|원기둥 바깥 표면|반폭|여백", "+X 무방향"),
    "shear": ("밑면 중심|윗면 중심|밑면 왼쪽 앞 모서리|윗면 왼쪽 앞 모서리|변위", "+X +Y -Y"),
    "slot": ("판 왼쪽면|판 오른쪽면|구멍 왼쪽면|구멍 오른쪽면|구멍 폭 중심|여백", "+X -X"),
    "tiers": ("아래 판 윗면|위 판 밑면|위 판 윗면|천장 기준면|순거리|위 판 중심", "+Z -Z"),
    "pad": ("받침 왼쪽면|받침 앞면|상부 부재 평면 중심|상부 부재 왼쪽면|상부 부재 앞면", "+X +Y"),
    "corner": ("오른쪽 뒤 모서리|안쪽 모서리|뒷면 폭|오른쪽면 깊이|안쪽 경계", "+X +Y -X -Y"),
    "sleeve": ("원통 중심축|안쪽 표면|바깥 표면|벽 두께|지름|반경", "+Y 무방향"),
    "wings": ("기둥 바닥|왼쪽 돌출부 윗면|오른쪽 돌출부 윗면|왼쪽 돌출부 밑면|오른쪽 돌출부 밑면", "+Z"),
}


def read(name):
    path = HERE / name
    if path.resolve(strict=True) != path:
        raise ValueError("linked source")
    return path.read_bytes()


def groups(raw):
    return [ast.literal_eval(node.value.args[0]) for node in ast.parse(raw).body
            if isinstance(node, ast.Expr) and isinstance(node.value, ast.Call)
            and isinstance(node.value.func, ast.Name) and node.value.func.id == "add"]


def check():
    raw = read("contract09.py")
    source = sha256(raw).hexdigest()
    if source != CONTRACT:
        raise ValueError("review the changed contract")
    fields = {node.targets[0].id: node.value for node in ast.parse(raw).body if isinstance(node, ast.Assign)}
    words = ast.literal_eval(fields["WORDS"].func.value).split()
    axes = ast.literal_eval(fields["AXES"])
    old = list(ast.literal_eval(fields["OLD"]))
    new = read("tasks09.py")
    if old + groups(new) != list(PROBES) or len(PROBES) != 12:
        raise ValueError("unexpected task families")
    for seq, n, expected in ((words, 115, WORDS), (axes, 7, AXES)):
        if len(seq) != len(set(seq)) or len(seq) != n or sha256(" ".join(seq).encode()).hexdigest() != expected:
            raise ValueError("inventory drift")
    if not all(re.fullmatch(r"[가-힣]+|[XYZ]축?", w) for w in words):
        raise ValueError("non-noun syntax in vocabulary")
    if set(words) & set(PROBES):
        raise ValueError("family ID in list")
    counts = {}
    for group, (text, directions) in PROBES.items():
        fragments = text.split("|")
        lengths = []
        for phrase in fragments:
            tokens = phrase.split(" ")
            if not (0 < len(phrase) <= 48 and 1 <= len(tokens) <= 6 and set(tokens) <= set(words)):
                raise ValueError((group, phrase))
            lengths.append(len(tokens))
        if not set(directions.split()) <= set(axes):
            raise ValueError("direction not available")
        counts[group] = dict(fragments=len(fragments), longest=max(lengths))
    return dict(scope="lexical checks only", contract=source, words_sha256=WORDS, axes_sha256=AXES,
                words=words, axes=axes, tasks_sha256=sha256(new).hexdigest(), families=counts,
                fragments=sum(c["fragments"] for c in counts.values()))


if __name__ == "__main__":
    print(json.dumps(check(), ensure_ascii=False, separators=(",", ":")))
