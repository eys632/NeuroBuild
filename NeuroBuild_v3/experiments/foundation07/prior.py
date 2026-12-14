"""Read-only audit of Study 6. No inference, CAD launches or new samples."""
import csv
import json
import sys
from collections import Counter, defaultdict
from pathlib import Path

if not __debug__:
    raise RuntimeError("Run without -O so all evidence checks are enabled")
sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "foundation06"))
from interface import LAB, read, sha, encode, digest
from cases import PAIR
from schedule import collect, SEEDS, MODELS
from grade import audit
from judge import plan, ARMS

RUN = LAB / "primary"
TABLES = LAB / "tables/primary"
OUT = LAB.parent / "07/prior"
BATCH_SHA = "35debf3c4fe06c72f66489dabfb11862e9255934e81f67bd2a3ab2d580831d9f"
DECISION_SHA = "2ac7a038c0edef4e21ef983ed755d6de0c9b545a4f772ab93ea5e1840ecab717"
AUDIT_SHA = "752fd54e48be4e2307e26c41d3a626c37a2d932b67d83c00b4ed49bd35818742"


def table(name):
    with (TABLES / (name + ".csv")).open(encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def sources():
    assert sha(LAB / "batch/frozen.json") == BATCH_SHA
    assert sha(LAB / "final-audit.json") == AUDIT_SHA
    assert all(sha(LAB / k / "summary.json") == DECISION_SHA for k in ("primary", "replay", "recheck"))
    published = read(LAB / "final-audit.json")
    for key, value in published["tables"].items():
        assert sha(TABLES / key) == value
    # collect(offline=True) rebuilds each payload and checks response bytes, content and metadata.
    calls = collect(LAB / "batch", offline=True)
    data = audit(RUN)  # checks actual stored BREP hashes, observations and job fingerprints
    assert data["batch"] == BATCH_SHA and data["records"] == sha(LAB / "batch/records.json")
    assert len(calls) == 180 and len(data["rows"]) == 360
    fingerprints = {}
    for entry in table("calls"):
        key = entry["key"]
        reply = calls[key]
        meta = reply["attempts"][0]
        assert reply["calls"] == 1 and not reply["transport"]
        assert entry["answer"] == meta["content_sha"] == digest(reply["text"].encode())
        assert entry["request"] == meta["request"] and entry["stage"] == reply["stage"]
        if key.startswith("27-") and key.endswith(("-G", "-R")):
            fingerprints[key] = dict(source="06/batch", request=meta["request"], response=meta["response"],
                                     content=meta["content_sha"], record=digest(encode(reply)))
    assert len(fingerprints) == 54
    return calls, data, fingerprints


def wall_checks(path, case, key, result):
    # A missing gap has no centre. Compare the occupied sections and the guard separately.
    first = {}
    for step, state in result["steps"].items():
        ob = read(path / "work" / state["observer"] / "observation.json")
        assert ob["cuts"] == [[[0, state["p"]["L"]]]] * 3
        assert ob["centers"] == [None, None] and ob["gaps"] == []
        if step == "start":
            metrics = {m["label"]: m["actual"] for m in ob["metrics"]}
            first = dict(cuts=ob["cuts"], centres=ob["centers"], blocked_mm3=metrics["통로 내 잔류"],
                         missing_mm3=metrics["누락된 벽체"])
            assert first["blocked_mm3"] == 840000000
    comparisons = []
    for test in result["invalid"]:
        length, width = test["p"]["L"], test["p"]["w"]
        if case == "edge":
            x, y = 1000 + width / 2, length - 1500
        else:
            x, y = (length - 3000) / 2, (length + 3000) / 2
        # From the design rule, regardless of what the model actually removed.
        clear = [x - width / 2, y - x - (width + 1000) / 2, length - y - 500]
        flags = [test["flags"][f"valid_gap_{part}"] for part in ("left", "mid", "right")]
        operands = [f["left"] for f in flags]
        assert operands == [x, y - x, length - y]
        assert all(f["op"] == ">" and f["right"] == 0 and f["ok"] for f in flags)
        assert min(clear) <= 0 and test["verdict"] == "accepted"
        comparisons.append(dict(p=test["p"], required_clearances=clear, compared_to_zero=operands))
    assert len(comparisons) == 6
    return dict(key=key, first=first, solid_sections=len(result["steps"]), invalid=comparisons)


def analyse():
    calls, data, pins = sources()
    assignments = {r["key"]: r for r in table("assignments")}
    interventions = {(r["case"], int(r["seed"])): r for r in table("interventions") if r["model"] == "27"}
    paired = {(r["pair"], int(r["seed"])): r for r in table("paired") if r["model"] == "27" and r["arm"] == "RG"}
    probes = {r["key"]: r for r in table("probes")}
    invalid = defaultdict(Counter)
    for r in table("invalid"):
        invalid[r["key"]][r["verdict"]] += 1
    proof, results, walls, recovery, first = [], [], [], Counter(), Counter()
    equal_text = defaultdict(list)
    for family, cases in PAIR.items():
        for seed in SEEDS:
            g = f"27-{family}-{seed}-G"
            equal_text[pins[g]["content"]].append(g)
            row = dict(source="06/batch", mixed=False, g=g, termination=calls[g]["done_reason"],
                       static=probes[g]["parsed"] == "True", probe=probes[g]["ok"] == "True",
                       observed=int(probes[g]["observed"]), content=pins[g]["content"])
            for side, case in zip(("a", "b"), cases):
                key = f"27-{case}-{seed}-RG"
                rk = f"27-{case}-{seed}-R"
                variants = {}
                for arm in ARMS:
                    tag = f"27-{case}-{seed}-{arm}"
                    stored = data["rows"][tag]
                    draft, submission, refusal = plan(MODELS["27"], "27", case, seed, arm, calls)
                    for k in ("sources", "r_error", "g_error", "geometry", "relation", "request"):
                        assert stored[k] == json.loads(encode(draft[k]))
                    path = RUN / stored["path"]
                    assert read(path / "submission.json") == submission
                    result = read(path / "result.json")
                    assert not refusal or result == json.loads(encode(refusal))
                    for k in ("cad", "initial", "valid", "success", "stage"):
                        assert str(stored[k]) == assignments[tag][k] == str(result[k])
                    assert not stored["environment"]
                    variants[arm] = stored
                rg, baseline = variants["RG"], variants["G"]
                assert rg["sources"] == [rk, g] and baseline["sources"] == [g]
                assert rg["probe"] == baseline["probe"] == data["checks"][rg["probe_path"]]
                assert row["static"] == (rg["g_error"] is None) and row["probe"] == rg["g_ok"]
                assert json.loads(probes[g]["states"]) == rg["probe"]["items"]
                assert variants["ref"]["success"]
                outcome = "success" if rg["success"] else {
                    (True, False): "replace_G", (False, True): "replace_R",
                    (False, False): "both", (True, True): "either"
                }[variants["R"]["success"], baseline["success"]]
                assert outcome == interventions[case, seed]["outcome"]
                recovery[outcome] += 1
                if outcome == "replace_G":
                    first[rg["stage"]] += 1
                bad = invalid[key]
                assert sum(bad.values()) == {"wall": 6, "bore": 4}.get(family, 0)
                assert bad["accepted"] == int(assignments[key]["bad_accept"])
                assert bad["rejected"] == int(assignments[key]["correct_bad"])
                assert bad["blocked"] == int(assignments[key]["blocked_bad"])
                if family == "wall" and rg["cad"]:
                    p = RUN / rg["path"]
                    walls.append(wall_checks(p, case, key, read(p / "result.json")))
                if case == "plane":
                    assert rg["r_error"] == ["R_types", "invalid input tan"]
                    expected = "L/tan(a)" if seed == 202 else "L*tan(a)"
                    assert json.loads(calls[rk]["text"]) == {"d": "L", "e": expected}
                row.update({side + "_" + k: v for k, v in dict(
                    case=case, R=rk, R_ok=rg["r_ok"], G_only=baseline["stage"], RG=rg["stage"],
                    cad=rg["cad"], initial=rg["initial"], success=rg["success"], intervention=outcome,
                    rejected=bad["rejected"], accepted=bad["accepted"], blocked=bad["blocked"]).items()})
                proof.append(dict(key=key, r=rk, g=g, path=rg["path"], probe_path=rg["probe_path"],
                                  initial=rg["series"]["start"], r_error=rg["r_error"], g_error=rg["g_error"],
                                  invalid=rg["invalid"], outcome=outcome))
            row["pair_pass"] = row["a_success"] and row["b_success"]
            assert str(row["pair_pass"]) == paired[family, seed]["success"]
            results.append(row)
    totals = {k: sum(r[k] for r in results) for k in ("static", "probe", "observed", "pair_pass")}
    counts = read(TABLES / "counts.json")["27"]["all"]
    assert totals == dict(static=12, probe=10, observed=34, pair_pass=8)
    assert totals["static"] == counts["diagnostic"]["g_parsed"]
    assert totals["probe"] == counts["diagnostic"]["g_all"]
    assert counts["RG"]["pair_pass"] == totals["pair_pass"]
    assert counts["recovery"] == recovery == dict(success=18, replace_G=15, replace_R=2, both=1)
    assert first == dict(truncated=2, G_types=6, G_syntax=3, initial=4)
    assert len(walls) == 4 and len(results) == 18
    return results, dict(batch=BATCH_SHA, decisions=DECISION_SHA, audit=AUDIT_SHA, sources=pins,
                         totals=totals, recovery=recovery, first_replace_G=first, rows=proof, walls=walls,
                         same_content=[keys for keys in equal_text.values() if len(keys) > 1])


if __name__ == "__main__":
    import io
    results, checks = analyse()
    buf = io.StringIO(newline="")
    writer = csv.DictWriter(buf, fieldnames=list(results[0]))
    writer.writeheader()
    writer.writerows(results)
    OUT.mkdir(parents=True, exist_ok=True)
    for name, raw in (("responses.csv", buf.getvalue().encode("utf-8-sig")), ("audit.json", encode(checks))):
        p = OUT / name
        if not p.exists():
            with p.open("xb") as out:
                out.write(raw)
        assert p.read_bytes() == raw
        print(name, sha(p))
    print(checks["totals"], checks["recovery"], checks["first_replace_G"])
