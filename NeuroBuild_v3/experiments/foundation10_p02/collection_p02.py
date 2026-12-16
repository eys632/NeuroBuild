"""Use the frozen single-attempt collector with two named, separately charged setup slots.

dispatch10.run's v1 pilot entry accepts only the literal key 'pilot'. Use the same
_Journal, _one and receipt machinery directly so neither p02 key is aliased to p01.
No recovery, reconciliation or replacement of a torn ledger is provided here.
"""
from contextlib import contextmanager
import json

from p02_paths import P02
from packets import LOAD, PILOT, LIMITS, kinds, load_ok, setup
import dispatch10 as dispatch
import stage10 as st
from stage10 import encode, preserve, require, sha, source


class SetupBook(dispatch._Journal):
    def advance(self, event):
        super().advance(event)
        # Only a valid empty-message load has different envelope semantics.
        # Never normalize a generation as a load, or overwrite the raw response.
        if event[:3] == ["receipt", 0, "received"] and load_ok(self.body(0)):
            self.row(0).update(stage="load", reason="load")


def validate_plan(plan, seal):
    phases = kinds(plan)
    require({k: list(phases.values()).count(k) for k in LIMITS} == LIMITS, "changed budget")
    require(all(plan[k] == v for k, v in setup().items()), "changed setup")
    return dispatch._plan(list(plan.items())[2:], seal, False, False)


@contextmanager
def books(root, seal, plan, *, mock, create=False):
    """Lock both trees for the whole sequence, including pilot validation."""
    scratch = P02 / "phase1/tmp"
    require(type(mock) is bool and (root.parent == scratch if mock else root == P02 / "phase2"),
            "wrong collection location")
    require(root.resolve(strict=True) == root, "redirected run")
    main = validate_plan(plan, seal)
    mode = "mock" if mock else "live"
    paths = [root / k / mode for k in ("journal", "anchor")]
    for path in paths:
        if create:
            path.parent.mkdir(mode=0o700)
            path.mkdir(mode=0o700)
        dispatch._directory(path, False)
    with st.exclusive(paths[0]), st.exclusive(paths[1]):
        def book(name, group, cls):
            folders = [p / name for p in paths]
            for folder in folders:
                if create:
                    folder.mkdir(mode=0o700)
                dispatch._directory(folder, False)
            pins = [(k, sha(raw)) for k, raw in group]
            result = cls(*folders, pins, seal, mock, name == "pilot", create)
            result.requests = dict(group)
            return result

        pilot = book("pilot", list(plan.items())[:2], SetupBook)
        study = book("main", main, dispatch._Journal)
        require(all({f.name for f in p.iterdir()} == {"pilot", "main"} for p in paths),
                "unexpected allocation")
        yield pilot, study
        pilot.verify()
        study.verify()


def status(root, seal, plan, *, mock=False, create=False):
    with books(root, seal, plan, mock=mock, create=create) as (pilot, main):
        rows = {**pilot.rows, **main.rows}
        charged = {k: 0 for k in LIMITS}
        phases = kinds(plan)
        states = {}
        usage = {phase: dict(sent=0, received=0, confirmed=0, uncertain=0) for phase in LIMITS}
        for key, row in rows.items():
            if row["state"] != "unreached":
                charged[phases[key]] += 1
                states[key] = state = row["state"]
                tally = usage[phases[key]]
                tally["sent"] += int(state in {"no_response", "received", "confirmed"})
                tally["received"] += int(state in {"received", "confirmed"})
                tally["confirmed"] += int(state == "confirmed")
                tally["uncertain"] += int(state in {"reserved", "uncertain"})
        return dict(usage=usage, charged=charged, remaining={k: v-charged[k] for k, v in LIMITS.items()},
                    hold=[k for k, row in rows.items() if row["hold"]], states=states,
                    journals=[dict(events=sha(b.raw), anchor=sha(b.chain)) for b in (pilot, main)])


def verified_record(root, row, fingerprint, mock):
    key = row["key"]
    data = source(root / "service" / (key + "-after.json"))
    doc = json.loads(data)
    require(sha(data) == fingerprint and row["state"] in ("received", "confirmed")
            and doc["request_sha256"] == row["request_sha"]
            and doc["response_sha256"] == row["response_sha"], "receipt and GPU evidence differ")
    if doc.get("mock"):
        require(mock is True, "mock service in live lane")
    else:
        before = json.loads(source(root / "service" / (key + "-before.json")))
        sample, clock = doc["sample"], doc["clock"]
        require(doc["posts"] == before["posts"] + 1 and sample["loaded"] and sample["runner"]
                and clock["start"] <= clock["sent"] < clock["headers"] <= clock["end"],
                "guard pre/post or clock mismatch")
        if key == LOAD:
            require(not before["sample"]["loaded"], "model already resident")
        else:
            require(before["sample"]["runner"] == sample["runner"], "runner changed")
    if key == LOAD:
        require(row["stage"] == "load", "unexpected load response")
    elif key == PILOT:
        require(row["stage"] == "ok" and row["text"].strip() and doc["proof"]["positive"] > 0,
                "pilot evidence missing")


def send(root, seal, plan, gpu, *, mock, progress=st.progress):
    """Caller holds the run lock. The GPU context must be released before replay."""
    with books(root, seal, plan, mock=mock) as (pilot, main):
        require(all(row["state"] == "unreached" for b in (pilot, main) for row in b.rows.values()),
                "spent or unresolved attempt")
        phases = kinds(plan)
        counts = dict.fromkeys(LIMITS, 0)
        proofs = {}

        def one(book, i):
            key = book.plan[i][0]

            def guard(actual, when):
                require(actual == key, "wrong reservation")
                if when == "before":
                    return gpu.guard(key, when)
                row = book.row(i)
                # The dispatcher saved the raw bytes and durable receipt first.
                require(row["state"] == "received" and row["receipt_sha"], "unresolved request")
                if key == LOAD:
                    require(row["stage"] == "load", "load produced tokens or failed")
                require(gpu.guard(key, when) is True, "device verification failed")
                digest = gpu.proof(key)
                verified_record(root, row, digest, mock)
                proofs[key] = dict(evidence=digest, receipt=row["receipt_sha"])
                return True

            dispatch._one(book, i, gpu.transport, guard, mock)
            row = book.row(i)
            require(row["state"] == "confirmed" and not row["hold"], "unconfirmed receipt")
            phase = phases[key]
            counts[phase] += 1
            progress(phase, counts[phase], LIMITS[phase])

        one(pilot, 0)
        one(pilot, 1)
        pilot.verify()
        preserve(root / "gate.json", encode(dict(seal=seal, setup=proofs)))
        for i in range(len(main.plan)):
            one(main, i)
        require(counts == LIMITS, "incomplete study")
        preserve(root / "proofs.json", encode(dict(seal=seal, proofs=proofs)))


def read_complete(root, seal, plan, *, mock):
    """No service, transport or repair is reachable from the scoring read path."""
    with books(root, seal, plan, mock=mock) as (pilot, main):
        records = {**pilot.rows, **main.rows}
        require(all(r["state"] == "confirmed" and not r["hold"] for r in records.values()),
                "incomplete collection")
        doc = json.loads(source(root / "proofs.json"))
        proofs = doc["proofs"]
        require(doc["seal"] == seal and set(proofs) == set(plan), "changed proof index")
        for key, row in records.items():
            require(proofs[key]["receipt"] == row["receipt_sha"], "wrong receipt binding")
            verified_record(root, row, proofs[key]["evidence"], mock)
        gate = dict(seal=seal, setup={k: proofs[k] for k in (LOAD, PILOT)})
        require(source(root / "gate.json") == encode(gate), "pilot gate changed")
        release = json.loads(source(root / "service/released.json"))
        require(release["returned"] is True and release["monitor_ok"] is True
                and release["pending"] is None and release["posts"] == len(plan)
                and release["samples"] > 0 and (mock or not release.get("mock"))
                and release["pilot_sha256"] == proofs[PILOT]["evidence"], "release or monitoring incomplete")
    rows = dispatch.read(root / "journal", root / "anchor", list(plan.items())[2:], seal, mock=mock)
    require(rows == main.rows, "main lane changed")
    return rows
