"""Preparation seals, repeatable checks and a transport-free end-to-end exercise."""
from collections import Counter
from contextlib import contextmanager
import fcntl
import json
import os
from pathlib import Path
import re
import tempfile

import assess10
import controls10
import design10
import dispatch10
import guard10
import intake10
import numeric10
from intake10 import LAB, ROOT, HERE, PARENT, require, sha, encode, source

REQUIREMENTS = "ed749e7484cc96a0b9220f0a7de4402db6eea0d4b0696a8c5d31f0aaa1d33005"
PLAN = "6b3cd1947e381e1250e865b30fc127d36c9dc7efd8a3e7d47dac0c5403a20aa3"
LEGACY = ("03/engine.py", "04/worker.py", "09/linux09.py", "09/worker09.py",
          "09/live09.py", "09/collector09.py")


def validate_run(folder):
    require(folder.parent == LAB and dispatch10.RUN.fullmatch(folder.name) and
            folder.resolve(strict=True) == folder and folder.stat().st_uid == os.getuid(),
            "dedicated existing study 10 run required")
    require(sha(source(folder/"prepared.json")) == PARENT, "private parent pin")
    require(source(folder/"mocks.json") == intake10.prepare10.mock_bytes(), "placeholder drift")


def private_folder(path):
    require(path.resolve() == path and path.is_relative_to(LAB), "outside private study")
    path.mkdir(mode=0o700, parents=True, exist_ok=True)
    require(path.resolve(strict=True) == path and path.stat().st_uid == os.getuid(), "folder owner")
    return path


@contextmanager
def exclusive(folder):
    fd = os.open(folder, os.O_DIRECTORY | os.O_RDONLY | os.O_NOFOLLOW)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        yield
    finally:
        os.close(fd)


def preserve(path, raw):
    """Idempotent no-replace publication. A changed checkpoint stops the run."""
    private_folder(path.parent)
    if path.exists() or path.is_symlink():
        require(source(path) == raw, "changed checkpoint "+path.name)
    else:
        with tempfile.NamedTemporaryFile(dir=path.parent, prefix=".pending-", delete=False) as tmp:
            tmp.write(raw)
            tmp.flush()
            os.fsync(tmp.fileno())
        os.link(tmp.name, path, follow_symlinks=False)
        os.unlink(tmp.name)
        dispatch10._sync(path.parent)
    return sha(raw)


def checkpoint(root, key, doc):
    require(re.fullmatch(r"[a-zA-Z0-9_-]+", key), "unsafe checkpoint key")
    return preserve(root/"evidence"/(key+".json"), encode(doc))


def plans():
    plan = intake10.packets()
    pilot = [("pilot", guard10.pilot_bytes())]
    for group, test in ((plan, False), (pilot, True)):
        require(all(guard10.request_ok(*pair) for pair in group), "service envelope")
        dispatch10._plan(group, REQUIREMENTS, mock=False, pilot=test)
    return pilot, plan


def provisional(run):
    validate_run(run)
    root = run/"phase1"
    require(intake10.verify(root/"requirements") == REQUIREMENTS, "preconstruction seal")
    plan_source = ROOT/"docs/foundations/10_measurement_plan.md"
    require(sha(source(plan_source)) == PLAN, "measurement plan drift")
    control = [{"family": f, "intent": i, "version": v, "first": step,
                "text": controls10.answer(f, i, v)} for f, i, v, step in controls10.calibration()]
    pilot, plan = plans()
    paths = sorted([*HERE.glob("*.py"), HERE/"protocol.md", plan_source,
                    *(ROOT/"experiments"/("foundation"+item) for item in LEGACY)])
    return dict(status="offline-provisional", parent=PARENT, criteria=REQUIREMENTS,
                permitted_calls=0, requires=["exclusive authorization", "CAD calibration",
                                            "final seal", "monitored pilot"],
                files={str(p.relative_to(ROOT)): sha(source(p)) for p in paths},
                controls_sha=sha(encode(control)), controls=len(control),
                pilot_sha=sha(pilot[0][1]), ordered_inputs=[[k, sha(raw)] for k, raw in plan],
                diagnostic_sha=sha(encode(numeric10.controls())))


def verify(run, *, create=False):
    doc = provisional(run)
    path = run/"phase1/provisional.json"
    if create:
        preserve(path, encode(doc))
    require(source(path) == encode(doc), "provisional source or data drift")
    return sha(encode(doc))


def progress(phase, done, total):
    print(f"[{phase}] {done}/{total}", flush=True)


def compare(primary, replay):
    require(set(primary["proofs"]) == set(replay["proofs"]) ==
            {s["key"] for s in design10.schedule()}, "incomplete replay")
    changed = [k for k in primary["proofs"] if primary["proofs"][k] != replay["proofs"][k]]
    return dict(different=changed, equal=len(primary["proofs"])-len(changed),
                same_scores=primary["scores"] == replay["scores"], same_summary=primary == replay)


def synthetic_response(slot):
    """Return only researcher fixtures to the mock transport, never the live journal."""
    f, arm = slot["family"], slot["arm"]
    if slot["study"] == "natural":
        return controls10.answer(f, slot["intent"], "alternative" if arm == "operator" else "reference")
    if arm == "operator":
        return encode(dict(start=dict(op="place", **numeric10.TABLE[f][1]))).decode()
    direct = {1: "2*m-25-n/2", 2: "3*q-76-2*r", 3: "8-k/2", 4: "93-(a+v)/4"}
    return encode(dict(start=direct[f])).decode()


def exercise(run, report=progress):
    """A disposable, physically separate journal. No measurements or live hooks."""
    validate_run(run)
    pilot, plan = plans()
    slots = {s["key"]: s for s in design10.schedule()}
    sent, expected = [], dict(pilot+plan)

    def fake(key, raw):
        require(raw == expected[key] and key not in sent, "repeated synthetic request")
        sent.append(key)
        text = "synthetic" if key == "pilot" else synthetic_response(slots[key])
        return encode(dict(model=dispatch10.MODEL, done=True, done_reason="stop",
                           message=dict(role="assistant", content=text)))

    def discard(*args):
        pass

    scratch = run/"phase1/tmp"
    require(scratch.resolve(strict=True) == scratch, "synthetic directory")
    with tempfile.TemporaryDirectory(dir=scratch) as d:
        root = Path(d)
        cal = assess10.calibration(root/"calibration", assess10.simulated, report, discard)
        for group, test in ((pilot, True), (plan, False)):
            dispatch10.run(root/"journal", root/"anchor", group, REQUIREMENTS, fake, report,
                           pilot=test, mock=True)
        require(sent == ["pilot", *slots], "order")
        # Reenter without resending, then read the ledger from scratch for each pass.
        dispatch10.run(root/"journal", root/"anchor", plan, REQUIREMENTS, fake, report, mock=True)
        report("mock-release", 1, 1)
        scores = []
        for name in ("primary", "replay"):
            rows = dispatch10.read(root/"journal", root/"anchor", plan, REQUIREMENTS, mock=True)
            doc = assess10.score(rows, root/name, assess10.simulated, report, discard)
            require(all(r["stage"] == "pass" for r in doc["scores"]), "control failed")
            scores.append(doc)
        diff = compare(*scores)
        require(diff["same_summary"] and len(sent) == 97, "replay mismatch")
        return dict(mode="synthetic-only", real_calls=0, real_cad=0, mock_pilot=1, mock_count=96,
                    control_evidence=cal, counts=dict(sum((Counter(t["counts"]) for t in cal), Counter())),
                    replay=diff, proof_sha256=sha(encode(scores[0]["proofs"])),
                    operation_checks=scores[0]["operations"])
