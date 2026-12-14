"""Offline study 8 contract reconstruction and published aggregate checks."""
from collections import Counter
import argparse
import os
from pathlib import Path
from uuid import uuid4

if __package__:
    from . import compat09 as old
else:
    import compat09 as old

d = old.disclosure8
REPORT = old.ROOT / "docs/foundations/08_compilation.md"
GROUPS = ("level", "crossbar", "pairgap", "recess", "capring", "shear")
BASE = "43a81c40ca497053efd29204907b237ef4865c0f"
DISCLOSURE = "2faaff5a56b91e6dc893e0561fbbff658f44ba3d87ae942c399343c915c65284"


def _require(ok, detail):
    if not ok:
        raise ValueError(f"Study 8 contract mismatch: {detail}")


def _reconstruct():
    """Use the actual 08 sampler, independently rebuilding each permitted user turn."""
    _require(d.sha(Path(d.__file__).read_bytes()) == DISCLOSURE, "disclosure8.py")
    p = old.pairs8
    plan = list(old.sampling.blocks(p))
    _require(d.sha(d.encode(plan)) == d.PLAN, "PLAN")
    _require(len(plan) == len({b["key"] for b in plan}) == 54, "block count")
    _require({(b["group"], b["seed"]) for b in plan}
             == {(g, s) for g in p.PAIR for s in old.SEEDS}, "group and seed coverage")
    packets = {b["key"]: {r: old.sampling.payload(p, b, r) for r in b["order"]} for b in plan}
    _require(d.sha(d.encode(packets)) == d.PACKETS, "PACKETS")
    systems, roles, longest, hashes, expected = {}, Counter(), Counter(), set(), {}
    for b in plan:
        group, key, seed = b["group"], b["key"], b["seed"]
        _require(key == f"{group}-{seed}" and (b["scope"] == "8") == (group in GROUPS), key)
        _require(sorted(b["order"]) == ["G0", "G1", "G2", "R0a", "R0b", "R1a", "R1b"], key)
        for role, body in packets[key].items():
            kind = role[:2]
            system = body["messages"][0]["content"]
            systems[kind] = d.sha(system.encode())
            _require(systems[kind] == d.SYSTEM[kind], f"SYSTEM {key}/{role}")
            user = d.user_text(group, role)
            raw = d.encode(d.request([dict(role="system", content=system),
                                      dict(role="user", content=user)], seed))
            _require(raw == d.encode(body) == old.encode(body), f"wire {key}/{role}")
            roles[kind] += 1
            longest[kind] = max(longest[kind], len((system + user).encode()))
            hashes.add(d.sha(raw))
            if role == "G2" and b["scope"] == "8":
                expected[group, seed] = raw
    _require(roles == dict(R0=108, R1=108, G0=54, G1=54, G2=54), "roles")
    _require(len(hashes) == 378 and max(longest.values()) + 256 + 2048 < 16384, "requests")
    _require(len(expected) == 18, "G2 count")
    for scope in "678":
        orders = [b["order"] for b in plan if b["scope"] == scope]
        for kind, sizes in (("G", [3] * 6), ("R", [4, 4, 5, 5])):
            frequencies = Counter(tuple(r for r in seq if r.startswith(kind)) for seq in orders)
            _require(sorted(frequencies.values()) == sizes, f"order {kind}{scope}")
    return dict(plan=d.PLAN, packets=d.PACKETS, systems=systems, blocks=len(plan),
                requests=sum(roles.values()), unique=len(hashes), roles=dict(roles),
                max_message_bytes=dict(longest)), expected


def _compare(expected, bodies):
    _require(set(bodies) == set(expected), "09 D keys")
    matched = {}
    for key, raw in expected.items():
        body = bodies[key]
        _require(type(body) in (bytes, dict), f"09 D body {key}")
        _require((body if type(body) is bytes else old.encode(body)) == raw, f"09 D {key}")
        matched[f"{key[0]}-{key[1]}"] = d.sha(raw)
    return matched


def check_d(bodies):
    """Compare exactly 18 planned or recorded 09 D G2 bodies keyed by (group, seed)."""
    return _compare(_reconstruct()[1], bodies)


def _table(text, section):
    values = {}
    for line in text.split(section + "\n", 1)[1].split("\n#", 1)[0].splitlines():
        if line.startswith("| R"):
            row = [cell.strip() for cell in line.strip("|").split("|")]
            _require(row[0] not in values, "duplicate report row")
            values[row[0]] = row
    return values


def report_totals():
    """Read the published rows, never infer per-request results from those aggregates."""
    _require(REPORT.resolve(strict=True) == REPORT, "report path")
    source = REPORT.read_bytes()
    text = source.decode("utf8")
    swaps = _table(text, "## 한 모듈씩 기준으로 교체한 결과")
    groups, totals, replaced = {}, {}, {}
    for scope in "678":
        table = _table(text, f"### 집단 {scope}")
        groups[scope] = {}
        for name in ("R0G0", "R0G2", "R1G2"):
            row = table[name]
            freq = [int(k) for k in row[12].split("·")]
            _require(len(freq) == 6 and all(0 <= k <= 3 for k in freq), "seed counts")
            stats = dict(individual=int(row[8]), paired=sum(freq),
                         types=sum(k > 0 for k in freq), all_seeds=freq.count(3))
            _require([stats["paired"], stats["types"], stats["all_seeds"]] ==
                     [int(n) for n in row[9:12]], f"published distribution {scope}/{name}")
            groups[scope][name] = stats
    for name in ("R0G0", "R0G2"):
        totals[name] = {k: sum(row[name][k] for row in groups.values()) for k in ("paired", "types")}
    _require(totals == dict(R0G0=dict(paired=9, types=3), R0G2=dict(paired=21, types=8)), "totals")
    for name, target in (("R0G2", [5, 9, 0, 1]), ("R1G2", [5, 6, 0, 4])):
        counts = [int(k) for k in swaps[name][3].split("·")]
        _require(counts == target and sum(counts) == 36 - groups["8"][name]["individual"], name)
        replaced[name] = dict(zip(("R_only", "G_only", "either", "both"), counts, strict=True))
    return dict(basis="published_report_only", sha256=d.sha(source),
                cohorts=groups, totals=totals, new8_substitutions=replaced)


def verify(d_bodies=None):
    """09 D bodies are optional. Only count matches if supplied independently."""
    report, expected = _reconstruct()
    return dict(baseline=BASE, **report,
                d_reference={f"{g}-{s}": d.sha(raw) for (g, s), raw in expected.items()},
                d_matches=None if d_bodies is None else _compare(expected, d_bodies),
                published=report_totals(), sent=0, responses_replayed=0)


def planned_d():
    """Exercise the actual frozen 09 builder on both intentions before any send."""
    from contract09 import packet
    p, bodies = old.pairs8, {}
    for group in GROUPS:
        for seed in old.SEEDS:
            a, b = (packet("D", p.TASKS[k], seed, dims=p.DIMS[group], common=p.COMMON[group])
                    for k in p.PAIR[group])
            _require(old.encode(a) == old.encode(b), "09 D intent independence")
            bodies[group, seed] = a
    return bodies


def _save_once(result):
    folder = old.LAB / "audit08"
    target = folder / "verified.json"
    _require(target.resolve() == target, "output path")
    folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    raw = d.encode(result)
    temp = folder / (uuid4().hex + ".tmp")
    with temp.open("xb") as out:
        out.write(raw)
        out.flush()
        os.fsync(out.fileno())
    try:
        os.link(temp, target)
    except FileExistsError:
        _require(target.read_bytes() == raw, "existing evidence")
    finally:
        temp.unlink()
    return target


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--save", action="store_true", help="retain a non-overwriting 09 evidence file")
    args = parser.parse_args()
    result = verify(planned_d())
    if args.save:
        print(_save_once(result))
    print(d.encode(result).decode())
