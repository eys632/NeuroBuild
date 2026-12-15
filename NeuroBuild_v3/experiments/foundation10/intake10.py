"""Bind requirements, hidden observations and exact requests before building controls."""
from dataclasses import asdict
from itertools import combinations
import json
from math import isclose
from pathlib import Path

import briefs10 as b
import design10
import forms10 as forms
import numeric10
import oracle10
from forms10 import encode, sha
import prepare10

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
LAB = ROOT / "runtime/foundations/10"
PARENT = "abac4a888a5326ba95bc917b7ff68bfcb96860dbdc48f3b3ea318bb7f1efb286"
ORDER = "aa776f37cf09c806fc5ff32e38ceb479b288309fe6b5e1c29bcb92f01cdb6a88"
REQUIREMENTS = ("briefs10.py", "numeric10.py", "oracle10.py", "intake10.py")


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def source(path):
    require(path.resolve(strict=True) == path and path.is_relative_to(ROOT) and path.is_file(),
            "untrusted source")
    return path.read_bytes()


def parent():
    current = prepare10.seal()
    require(sha(encode(current)) == PARENT and current["order_sha256"] == ORDER
            and current["permitted_calls"] == 0 and len(current["source_sha256"]) == 26, "parent drift")
    return current


def design():
    result = {}
    for family, brief in b.BRIEFS.items():
        edits = b.states(family)
        divergences = {}
        for name, row in edits.items():
            p = row["inputs"]
            require(all(lo <= p[k] <= hi for k, (lo, hi) in zip(brief.names, brief.limits, strict=True)),
                    "input bounds")
            require((row["role"] != "invalid") == oracle10.legal(family, p), "legality")
            if row["parent"]:
                last = edits[row["parent"]]["inputs"]
                require(sum(p[k] != last[k] for k in p) == 1, "nonlocal edit")
            obs = row["targets"] = {i: oracle10.occupancy(family, i, p) for i in "ab"}
            for i, target in obs.items():
                require(list(target) == brief.outputs.split(), "outputs")
                cells = sum(target.values(), [])
                require(all(all(box[k] < box[k+3] for k in range(3)) for box in cells)
                        and not any(oracle10.intersection(*pair) for pair in combinations(cells, 2)),
                        "overlapping or inverted targets")
                if name in ("start", "x", "xy", "y"):
                    col = ("start", "x", "xy", "y").index(name)
                    expect = oracle10.HAND[family]["ab".index(i)][col]
                    require(isclose(oracle10.witness(family, target), expect, rel_tol=0, abs_tol=1e-9),
                            "independent hand table")
            divergences[name] = abs(oracle10.witness(family, obs["a"])-oracle10.witness(family, obs["b"]))
        require(edits["start"]["targets"]["a"] == edits["start"]["targets"]["b"]
                and divergences["x"] > .05, "pair separation")
        require(all(edits[k]["inputs"] == edits["start"]["inputs"] for k in ("home1", "home2"))
                and edits["xy"]["inputs"] == edits["yx"]["inputs"], "chain")
        result[family] = dict(spec=asdict(brief), edits=edits, separation=divergences,
                              public={i: b.public(family, i) for i in "ab"})
    return result


def packets():
    slots = design10.schedule()
    design10.validate_schedule(slots)
    systems = parent()["systems"]
    checks, seen, pairs = [], set(), {}
    mock = {s["mock_sha"] for s in forms.mocks()["slots"]}
    for slot in slots:
        arm, seed, f, i = (slot[k] for k in ("arm", "seed", "family", "intent"))
        if slot["study"] == "natural":
            d = b.public(f, i)
            pkt = forms.natural(arm, seed, **d)
            expected = (d["request"]+"\n이미 정의한 입력 "+encode(d["inputs"]).decode()
                        +"\n최종 입체 이름 "+", ".join(d["outputs"]))
        else:
            d = numeric10.public(f)
            pkt = forms.diagnostic(arm, seed, **d)
            expected = ("공개 입력과 현재 값 "+encode(d["inputs"]).decode()
                        +"\n맞출 관계 "+encode(d["relation"]).decode())
        system, user = pkt["messages"]
        require(user == dict(role="user", content=expected) and system["role"] == "system"
                and not any(t in expected for t in ("[공개", "place", "align=", "채점", "시드", "짝",
                                                    "의도", "기대", "정답", "편집값", slot["key"])), "leak")
        require(sha(system["content"].encode()) == systems[slot["study"]+"/"+arm]["sha256"],
                "wrong system")
        require(pkt["options"] == dict(temperature=.2, top_p=.9, num_ctx=16384, num_predict=2048, seed=seed)
                and pkt["stream"] is pkt["think"] is False and pkt["keep_alive"] == "15m"
                and pkt["model"] == forms.contract09.MODEL, "generation options")
        raw = encode(pkt)
        fingerprint = sha(raw)
        require(fingerprint not in seen | mock, "duplicate or placeholder")
        seen.add(fingerprint)
        pairs.setdefault((slot["study"], f, i, seed), {})[arm] = pkt
        checks.append((slot["key"], raw))
    require(len(checks) == 96 and len(pairs) == 48 and len(forms.SUFFIX.encode()) == 940, "budget")
    for (study, *_), group in pairs.items():
        direct, other = group["direct"], group["operator"]
        require(encode(direct["messages"][1]) == encode(other["messages"][1]) and
                encode(direct["options"]) == encode(other["options"]), "unpaired input")
        if study == "natural":
            direct["messages"][0]["content"] += forms.SUFFIX
            require(encode(direct) == encode(other), "arm difference")
    return checks


def contents():
    root = dict(parent=PARENT, permitted_calls=0, families=design(),
                tests=b.FAULTS, diagnostic=numeric10.TABLE, inverse=numeric10.controls(),
                acceptance=dict(length_mm=.05, angle_deg=.01, relative_volume=.0001,
                                through_mm=.01, diagnostic_mm=1e-9,
                                alternatives="one closed connected valid solid per named output; same material "
                                "and section intervals regardless of construction order or file bytes"))
    files = {"criteria.json": encode(root)}
    order = []
    for j, (key, raw) in enumerate(packets()):
        name = f"{j+1:03d}.request.json"
        files[name] = raw
        order.append(dict(key=key, file=name, sha256=sha(raw), size=len(raw)))
    raw = encode(dict(parent=PARENT, status="requirements-before-controls", permitted_calls=0,
                      source={n: sha(source(HERE/n)) for n in REQUIREMENTS},
                      criteria=sha(files["criteria.json"]), schedule=sha(encode(design10.schedule())),
                      order=order))
    files["requirements.json"] = raw
    return files


def verify(folder, *, create=False):
    require(folder.resolve() == folder and folder.is_relative_to(LAB), "private path")
    files = contents()
    if create:
        folder.mkdir(mode=0o700)
        for name, raw in files.items():
            with (folder/name).open("xb") as f:
                f.write(raw)
    require({p.name for p in folder.iterdir()} == set(files), "private file set")
    for name, raw in files.items():
        require(source(folder/name) == raw, "criteria or packet drift")
    return sha(files["requirements.json"])
