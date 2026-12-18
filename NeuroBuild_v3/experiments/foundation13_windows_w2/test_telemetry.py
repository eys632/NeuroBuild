"""Offline sensor replay controls. No private inputs, network, hardware or service."""
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
from core import NS, MODEL, PIN, dw, encode, decode
from telemetry import _verify, admission, generation, numbers, return_check


def fixture():
    # Consecutive very short main requests can share the same boundary sample.
    rows, receipts = [], []
    user, server, worker, shell = 11, 12, 13, 14
    births = {server: (102, user, 0, "ollama.exe"), worker: (103, server, 0, "llama-server.exe")}
    desktop = (101, 1, 0, "explorer.exe")
    cfg = dict(gpu_uuid="synthetic", driver="mock")
    ps = dict(name=MODEL, digest=PIN, size_vram=17*2**30, context_length=16384,
              details={"quantization_level": "Q4_K_M"})

    def add(stage, n=None):
        index = len(rows)
        t = (index+1)*NS//5
        online = stage not in ("idle", "return")
        active = stage in ("loaded", "pilot", "main")
        owners = {p: dict(pid=p, creation=b[0], exe=b[-1]) for p,b in births.items()
                  if online and (p == server or active)}
        used = 19000 if active else 800
        card = dict(uuid="synthetic", driver="mock", total_mib=24564, wddm=True,
                    name="NVIDIA GeForce RTX 4090", headroom=24564-used, util=1,
                    free_mib=24142-used, temp=38, used_mib=used, watts=55,
                    compute={shell: None}, graphics=[shell])
        ids, engine = {shell: desktop}, {}
        if active:
            ids[worker] = births[worker]
            card["compute"][worker] = None  # not charged as zero
            if stage == "pilot":
                engine[worker] = {"Cuda": 19}
        rows.append(dict(seq=index, stage=stage, pending_post=n, observer=user, luid=[1, 2],
                         owners=owners, identities=ids, engine=engine, engine_pids=list(ids),
                         listener=server if online else None, runner=worker if active else None,
                         ps=[ps] if active else [], period=.2, start=t, end=t+3, nvml_start=t+1,
                         nvml_end=t+2, departed=[], pending=[], card=card, cpu=4,
                         rss_mib=51, ram_mib=10240, ram_free_mib=19000, commit_free_mib=20000))

    for _ in range(64):
        add("idle")
    add("discovery")
    delta = 18021.3046875
    limits = admission(rows[:64], delta, rows[-1])
    start = dict(prior_delta=delta, observers={user: (99, 0, 0, "python.exe")},
                 background={shell: desktop}, limits=limits)
    pilot = None
    for n in range(290):
        before = len(rows)-1
        t = rows[-1]["end"]+1000
        headers = t+(NS if n == 1 else 1000)
        clock = dict(start=t, sent=t+50, headers=headers, end=headers+5)
        if n == 0:
            add("load", n)
            for _ in range(20):
                add("loaded", n)
        elif n == 1:
            for _ in range(32):
                add("pilot", n)
            _, pilot = generation([r for r in rows if r["runner"]], clock, worker)
        else:
            add("main", n)
        receipts.append(dict(n=n, clock=clock, before=before, after=len(rows)-1,
                             pilot=pilot, runner=worker))
    for _ in range(17):
        add("return")
    end = dict(births=births, samples=len(rows), service=server, runner=worker, pilot=pilot,
               skew=[], races=[], release=return_check(rows[-17:], limits, set(births)))
    return rows, receipts, start, end, cfg


class TelemetryTests(unittest.TestCase):
    def test_short_rows_and_background_release(self):
        rows, *args = fixture()
        report = _verify((numbers(decode(encode(row))) for row in rows), *args)
        self.assertEqual(report["main_no_inner_samples"], 288)
        self.assertEqual(report["main_cuda_requests"], 0)
        self.assertEqual(report["pilot"], 4)
        self.assertFalse(report["released"]["strict"])
        self.assertEqual(report["runner_vram_unknown_samples"], report["runner_ps"])

    def test_reject_changed_pilot_and_receipt_boundary(self):
        for field, value in (("pilot", 0), ("before", 5), ("runner", 99)):
            rows, receipts, *args = fixture()
            receipts[-1][field] = value
            with self.assertRaises(dw.Stop):
                _verify(rows, receipts, *args)

    def test_reject_wrong_device_ownership_allocation_time_and_return(self):
        for mutate in (lambda row: row["card"].update(uuid="not ours"),
                       lambda row: row["owners"][13].update(creation=9999),
                       lambda row: row["card"]["compute"].update({13: 0}),
                       lambda row: row.update(end=row["start"]+2*NS),
                       lambda row: row.update(pending_post=5)):
            rows, *args = fixture()
            mutate(rows[-18])
            with self.assertRaises(dw.Stop):
                _verify(rows, *args)
        rows, *args = fixture()
        rows[-1]["card"]["used_mib"] += 1000
        with self.assertRaises(dw.Stop):
            _verify(rows, *args)

    def test_reject_pilot_without_owned_cuda(self):
        rows, *args = fixture()
        for row in rows:
            row["engine"].clear()
        with self.assertRaisesRegex(dw.Stop, "no active CUDA"):
            _verify(rows, *args)


if __name__ == "__main__":
    unittest.main()
