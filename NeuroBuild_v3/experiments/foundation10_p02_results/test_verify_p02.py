"""Only in-memory fixtures. No runtime data, service, device or CAD access."""

import csv
import io
import json
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent/"foundation10")]
import design10
import verify_p02 as v


def encoded(obj):
    return json.dumps(obj).encode()


SPEC = dict(axis="X", align="min", base=0, offset=0, size=10)


def content(key):
    if key.startswith("diagnostic-") and key.endswith("-operator"):
        return json.dumps({"start": SPEC})
    return "fixture"


def make_docs():
    slots = design10.schedule()
    assert {s["key"] for s in slots} == set(dict(v.slots()))
    calls = {k: dict(latency_ms=1., reason=reason) for k, reason in zip(v.SETUP, ["load", "stop"])}
    docs = {}
    for n, slot in enumerate(slots):
        key = slot["key"]
        tokens = dict(tokens_in=n, latency_ms=2*n+.5)
        if n:
            tokens.update(tokens_out=26)
        calls[key] = dict(reason="stop", text_sha=v.sha(content(key).encode()), **tokens)
        row = dict(key=key, stage="pass", **tokens)
        docs[key] = doc = dict(row=row, response_stage="ok", text_sha=v.sha(content(key).encode()))
        if slot["study"] == "diagnostic":
            doc.update(coordinates=True)
            doc["states"] = {name: dict(ok=True, start=0, truth={"start": 0}, coordinate=True, copied=None)
                             for name in v.PROBES}
            if slot["arm"] == "operator":
                calls[key]["relation"] = SPEC
                for state in doc["states"].values():
                    state.update(copied=True, truth=dict(SPEC, start=0), operands=[SPEC])
            continue
        doc["states"] = {
            name: dict(passed=True, status="ok", boundary="accepted") for name in v.STEPS
        }
        for step in ["bad", "far"]:
            doc["states"][step].update(status="guard", boundary="rejected")
        row.update(adjacent=["accepted"], invalid=["rejected", "rejected"])
        if slot["arm"] == "operator":
            row.update(selected=True, connected=False)
    return docs, calls


def fixture_scores(docs):
    scores = [d["row"] for d in docs.values()]
    m = design10.summarize(scores)
    for arm in v.ARMS:
        flags = [d.get("coordinates") for k, d in docs.items() if k.startswith("diagnostic") and k.endswith(arm)]
        m["diagnostic"]["arms"][arm]["coordinate_only"] = dict(
            n=12, correct=flags.count(True), unknown=flags.count(None))
    return m


def ledger(entries, lane):
    def line(obj):
        return encoded(obj)+b"\n"
    pairs = [[k, h] for k, _, h in entries]
    lines = [line(["study10-v1", "live", lane, v.SEAL, pairs])]
    responses = {}
    for i, (k, h) in enumerate(pairs):
        response = dict(model="qwen3.5:27b", done=True, done_reason="load" if k == v.SETUP[0] else "stop",
                        message={"content": content(k)})
        if lane == "main":
            response["prompt_eval_count"] = i
            if i:
                response["eval_count"] = 26
        raw = responses[i] = encoded(response)
        elapsed_ns = i * 2_000_000 + 500_000
        receipt = line(["receipt", i, "received", 200, v.sha(raw), elapsed_ns])
        lines.extend([line(["reserve", i, k, h]), receipt, line(["confirm", i, v.sha(receipt), None])])
    links = b""
    for l in lines:
        links += v.sha(links[-65:]+l).encode()+b"\n"
    logs = b"".join(lines)
    return dict(events=v.sha(logs), anchor=v.sha(links)), logs, links, responses


def in_memory_run(docs):
    metrics = fixture_scores(docs)
    plan = [[k, 100, v.sha(k.encode())] for k in v.SETUP + list(docs)]
    files = {}
    pins = []
    for lane, entries in [("main", plan[2:]), ("pilot", plan[:2])]:
        pair, logs, anchors, responses = ledger(entries, lane)
        pins.insert(0, pair)
        files[f"journal/live/{lane}/events.jsonl"] = logs
        files[f"anchor/live/{lane}/heads.sha256"] = anchors
        for i, raw in responses.items():
            files[f"journal/live/{lane}/{i:03}.response"] = raw
    proofs = {}
    for k, doc in docs.items():
        files[f"primary/evidence/{k}.json"] = files[f"replay/evidence/{k}.json"] = encoded(doc)
        proofs[k] = v.sha(encoded(doc))
    coords = {k: d["coordinates"] for k, d in docs.items() if "coordinates" in d}
    primary = dict(metrics=metrics, proofs=proofs, scores=[d["row"] for d in docs.values()],
                   operations={}, coordinate_only=coords)
    files["primary.json"] = files["replay.json"] = encoded(primary)
    reproduced = dict(different=[], equal=96, same_scores=True, same_summary=True)
    files["reproduction.json"] = encoded(reproduced)
    judgments = {study: [dict(key=k, proof=proofs[k], stage=d["row"]["stage"]) for k, d in docs.items()
                         if k.startswith(study)] for study in v.STUDIES}
    files["analysis.json"] = encoded(dict(metrics=metrics, judgments=judgments, mode="live",
                                          operations={}, replay=reproduced))
    files["report.md"] = b"synthetic"
    files["window/end.json"] = encoded(dict(returned=True, monitor_ok=True))
    result = dict(mode="live", replay=reproduced, paired=metrics["natural"]["pairs"],
                  diagnostic=metrics["diagnostic"]["individual"],
                  analysis_sha256=v.sha(files["analysis.json"]), report_sha256=v.sha(files["report.md"]))
    frozen = encoded(dict(ordered=plan, budget=v.BUDGET))
    status = dict(states=dict.fromkeys([e[0] for e in plan], "confirmed"), hold=[], charged=v.BUDGET,
                  remaining=dict.fromkeys(v.BUDGET, 0), journals=pins)
    files["completed.json"] = encoded(dict(result=result, seal=v.SEAL, p02=status,
                                           release_sha256=v.sha(files["window/end.json"])))

    def fake_read(path, digest=None):
        if path.name == "freeze.json":
            return frozen
        data = files[str(path.relative_to(v.RUN / "phase2"))]
        if digest is not None:
            v.check(v.sha(data) == digest, "fixture digest mismatch")
        return data
    return fake_read, files


class Independent(unittest.TestCase):
    def test_replay_and_exports(self):
        docs, _ = make_docs()
        read, _ = in_memory_run(docs)
        with patch.object(v, "read", side_effect=read):
            files, summary = v.snapshot(*v.audit())
        self.assertEqual(summary["verified_evidence"], 96)
        self.assertIsNone(summary["exploratory_natural_place"]["max_abs_mm"])
        for key, n in [("requests", 96), ("matched", 66), ("diagnostic", 120), ("boundaries", 4),
                       ("costs", 18), ("failures", 0), ("states", 1080)]:
            records = list(csv.reader(io.StringIO(files[key+".csv"].decode("utf-8-sig"))))
            self.assertEqual(len(records), n+1)
        self.assertEqual(summary["primary"]["both"], 18)
        self.assertEqual(summary["diagnostic"]["both"], 12)

    def test_independent_reconstruction_with_mixed_stages(self):
        docs, calls = make_docs()
        for key, step in [("natural-1-a-101-direct", "bad"), ("natural-1-b-202-direct", "near"),
                          ("natural-1-a-303-operator", "x"), ("natural-2-a-101-operator", "start")]:
            d = docs[key]
            d["first"] = step
            d["row"]["stage"] = {"bad": "invalid", "near": "edit", "x": "edit", "start": "initial"}[step]
            d["states"][step].update(passed=False, status="geometry")
            if step == "bad":
                d["row"]["invalid"][0] = "accepted"
                d["states"][step].update(status="accepted_invalid", boundary="accepted")
            if step == "near":
                d["row"]["adjacent"] = ["rejected"]
                d["states"][step].update(status="guard", boundary="rejected")
        d = docs["natural-2-b-202-operator"]
        d["trace"] = dict(placements=[dict(path="p", raw=dict(align="max", axis="Z"),
                                           connection="output", outputs=["j"])])
        d["row"]["connected"] = True
        d["states"]["x"].update(placements=[dict(path="p", spans=[], base=-1, offset=3, size=5, start=-3)],
                                role="edit")
        d = docs["diagnostic-3-single-303-operator"]
        d.update(first="start")
        d["row"].update(stage="initial", diagnosis="relation")
        d["states"]["start"].update(ok=False, copied=False, diagnosis="relation", operands=[dict(SPEC, size=3)])
        rows, coords, operations = v.measure_docs(docs, calls)
        metrics = v.reconstruct(rows, coords)
        self.assertEqual(metrics, fixture_scores(docs))
        self.assertEqual(operations["span_unavailable"], 1)
        self.assertEqual(metrics["natural"]["by_family"]["1"]["pairs"]["neither"], 0)
        self.assertEqual(metrics["natural"]["pairs"]["lost"], 2)
        self.assertEqual(metrics["natural"]["pairs"]["recovered"], 2)
        self.assertEqual(metrics["natural"]["families_all"]["direct"], 5)
        self.assertEqual(metrics["natural"]["families_all"]["operator"], 4)
        _, summary = v.snapshot(metrics, docs, calls)
        self.assertEqual(summary["exploratory_natural_place"]["max_abs_mm"], 0)
        self.assertEqual(summary["files"]["failures.csv"]["records"], 5)

    def test_changed_receipts_or_replay_or_rollups_refused(self):
        docs, _ = make_docs()
        read, files = in_memory_run(docs)
        with patch.object(v, "read", side_effect=read):
            for target in ["anchor/live/main/heads.sha256", "journal/live/pilot/001.response",
                           "replay/evidence/natural-1-a-101-direct.json", "analysis.json"]:
                original = files[target]
                files[target] += b" "
                with self.subTest(target=target), self.assertRaises(ValueError):
                    v.audit()
                files[target] = original
            changed = json.loads(files["primary.json"])
            changed["metrics"]["natural"]["pairs"]["direct"] = 17
            files["primary.json"] = files["replay.json"] = encoded(changed)
            with self.assertRaisesRegex(ValueError, "aggregation"):
                v.audit()

    def test_coordinate_alone_cannot_certify_copied_relation(self):
        docs, calls = make_docs()
        key = "diagnostic-1-single-101-operator"
        calls[key]["relation"] = dict(SPEC, align="max")
        with self.assertRaisesRegex(ValueError, "transcription"):
            v.measure_docs(docs, calls)

    def test_missing_keys_never_shrink_denominator(self):
        docs, calls = make_docs()
        del docs[next(iter(docs))]
        rows, coords, _ = v.measure_docs(docs, calls)
        with self.assertRaisesRegex(ValueError, "missing assignment"):
            v.reconstruct(rows, coords)

    def test_csv_formula_and_number(self):
        raw = v.csv_bytes([["  =2+5", "@link", -25, None]])
        self.assertEqual(next(csv.reader(io.StringIO(raw.decode("utf-8-sig")))),
                         ["'=2+5", "'@link", "-25", ""])


if __name__ == "__main__":
    unittest.main()
