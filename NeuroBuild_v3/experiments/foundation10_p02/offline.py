"""Deterministic p02 integration fixture. No service import or live ledger access."""
from pathlib import Path
import tempfile

import p02_paths as paths
from packets import LOAD, PILOT, LIMITS
import collection_p02 as ledger
import guard10
import scoring
from stage10 import encode, require, sha, preserve, source


def observed(pilot=True):
    """Use the actual evidence predicate with simulated monotonic timestamps."""
    ns = 10**9
    runner = dict(pid=22, parent=21, exe="simulated", ticks=8)
    clock = dict(start=4*ns, sent=4*ns+100, headers=5*ns, end=5*ns+100)
    if not pilot:
        return clock, None
    rows = [dict(start_ns=t, device_start_ns=t+1, device_ns=t+2, at_ns=t+3,
                 loaded=True, runner=runner, util=int(t == 4_400_000_000))
            for t in range(0, 11*ns, guard10.INTERVAL)]
    proof = guard10.evidence(rows, **clock, runner=runner)
    return clock, proof


class Synthetic:
    def __init__(self, root, plan):
        require(root.parent == paths.P02 / "phase1/tmp", "mock scope")
        self.root, self.plan = root, plan
        self.out = root / "service"
        self.out.mkdir(mode=0o700)
        self.sent = []
        self.pending = self.raw = None

    def guard(self, key, when):
        if when == "before":
            require(self.pending is None and key == list(self.plan)[len(self.sent)], "out of order")
            self.pending = key
        else:
            require(key == self.pending and when == "after", "wrong proof")
            clock, proof = observed(key == PILOT)
            preserve(self.out / (key + "-after.json"),
                     encode(dict(mock=True, clock=clock, proof=proof,
                                 request_sha256=sha(self.plan[key]), response_sha256=sha(self.raw))))
            self.pending = None
        return True

    def respond(self, key):
        if key == LOAD:
            return encode(dict(model=guard10.MODEL, done=True, done_reason="load", message={"content": ""}))
        if key == PILOT:
            return encode(dict(model=guard10.MODEL, done=True, done_reason="stop", eval_count=4,
                               message=dict(role="assistant", content="고정 모의 응답")))
        return scoring.fake_response(key)

    def transport(self, key, raw):
        require(key == self.pending and raw == self.plan[key] and key not in self.sent, "mock duplicate")
        self.sent.append(key)
        self.raw = self.respond(key)
        return self.raw

    def proof(self, key):
        return sha(source(self.out / (key + "-after.json")))

    def close(self):
        preserve(self.out / "released.json", encode(dict(mock=True, samples=55, posts=len(self.sent),
                 pending=self.pending, monitor_ok=True, returned=True, pilot_sha256=self.proof(PILOT))))


def exercise(plan):
    seal = sha(encode(["p02-mock", [[k, sha(v)] for k, v in plan.items()]]))
    scratch = paths.P02 / "phase1/tmp"
    require(scratch.resolve(strict=True) == scratch, "mock directory")
    with tempfile.TemporaryDirectory(dir=scratch) as temp:
        root = Path(temp)
        ledger.status(root, seal, plan, mock=True, create=True)
        gpu = Synthetic(root, plan)
        ledger.send(root, seal, plan, gpu, mock=True, progress=lambda *args: None)
        gpu.close()
        initial = ledger.status(root, seal, plan, mock=True)
        require(gpu.sent == list(plan) and initial["charged"] == LIMITS, "mock dispatch")
        try:
            ledger.send(root, seal, plan, gpu, mock=True)
        except ValueError as exc:
            require(str(exc) == "spent or unresolved attempt", "unexpected reentry error")
        else:
            raise AssertionError("reentered completed dispatch")

        def reread():
            return ledger.read_complete(root, seal, plan, mock=True)

        summary = scoring.finish(root, reread(), lambda: True, mock=True, reread=reread)
        require(ledger.status(root, seal, plan, mock=True) == initial and gpu.sent == list(plan),
                "journal changed during replay")
        require(summary["replay"]["equal"] == 96 and summary["mode"] == "mock", "synthetic replay")
        return dict(mock_only=True, mock_slots=initial["charged"], synthetic_replay=summary["replay"],
                    journal_digest=sha(encode(initial)), unchanged_after_replay=True,
                    request_bytes=sum(len(v) for v in list(plan.values())[2:]), real_calls=0, real_cad=0)
