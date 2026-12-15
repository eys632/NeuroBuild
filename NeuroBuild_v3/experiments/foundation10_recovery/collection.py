"""Study 10 collection v1. Only the pinned first discovery stop has no request key."""
import uuid

import bootstrap  # select this checkout
import dispatch10
import session10 as session
from stage10 import encode, plans, preserve, progress, require
from monitor import RecoveryLive


def history(root, seal, origin):
    """Caller has authenticated the complete original incident under the run lock."""
    pilot, plan = plans()
    previous = session.lane(root, pilot, seal, True)
    existing = session.lane(root, plan, seal, False)
    session.hold_check(previous, existing)
    started = previous and previous["pilot"]["state"] != "unreached"
    service = root / "service"
    require(origin.parent == service and origin.is_dir(), "missing original service")
    candidates = []
    for folder in sorted(service.iterdir()):
        require(folder.resolve(strict=True) == folder and folder.is_dir(), "unexpected service evidence")
        release = session.read(folder / "released.json")
        require(release["returned"] is True, "unconfirmed service cleanup")
        if folder == origin:
            require(release["monitor_ok"] is False and release["pending"] is None
                    and release["pilot_sha256"] is None, "original interruption changed")
            continue
        if release["monitor_ok"] is not True or release["pending"] is not None:
            key = release["pending"]
            require(key in existing and existing[key]["state"] == "reconciled"
                    and existing[key].get("evidence_sha"), "investigate device interruption")
        if (folder / "pilot.json").exists():
            candidates.append(folder)
    first = None
    gate = root / "gate.json"
    if started:
        require(len(candidates) == 1, "cannot establish pilot identity")
        first, = candidates
        digest = session.verified_pilot(previous["pilot"], first)
        require(session.read(first / "released.json")["pilot_sha256"] == digest, "pilot release binding")
        session.check_observations(root, previous)
        if existing or gate.exists() or gate.is_symlink():
            require(session.read(gate) == dict(seal=seal, pilot=digest,
                                              receipt=previous["pilot"]["receipt_sha"]),
                    "missing study admission evidence")
        session.check_observations(root, existing)
    else:
        require(not existing and not candidates and not gate.exists() and not gate.is_symlink(),
                "no implicit reinitialization")
    return first, existing


def complete(rows):
    return len(rows) == 96 and all(not r["hold"] and r["state"] in ("confirmed", "reconciled")
                                   for r in rows.values())


def collect(root, seal, allowed, *, origin):
    """Keep the frozen pilot gate, single-use dispatcher and separate receipt chain."""
    first, rows = history(root, seal, origin)
    if complete(rows):
        return rows
    require(not (root / "collection.sha256").exists(), "completed collection cannot be reset")
    pilot, plan = plans()
    folder = root / "service" / uuid.uuid4().hex
    with RecoveryLive(folder, allowed=allowed, progress=progress, prior=first) as live:
        def send(items, test):
            return dispatch10.run(root / "journal", root / "anchor", items, seal, live.transport,
                                  progress, mock=False, pilot=test, guard=live.guard)

        if first is None:
            data = send(pilot, True)
            first = folder
            session.verified_pilot(data["pilot"], first)
        record = session.lane(root, pilot, seal, True)["pilot"]
        digest = session.verified_pilot(record, first)
        require(digest == live.pilot_sha256, "service and journal mismatch")
        preserve(root / "gate.json", encode(dict(seal=seal, pilot=digest, receipt=record["receipt_sha"])))
        send(plan, False)
    release = session.read(folder / "released.json")
    require(release["returned"] is True and release["monitor_ok"] is True
            and release["pending"] is None, "unclean service exit")
    return history(root, seal, origin)[1]
