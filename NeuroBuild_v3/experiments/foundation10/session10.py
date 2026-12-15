"""Operator entry point. Offline commands have no fallback to a live service."""
import argparse
import datetime as dt
import json
import os
from pathlib import Path
import sys
import uuid

import assess10
import cad10
import dispatch10
import guard10
import numeric10
import stage10 as st
from stage10 import (LAB, PARENT, require, source, sha, encode, preserve, private_folder,
                     checkpoint, plans, progress)

ZONE = dt.timezone(dt.timedelta(hours=9))


def read(path):
    return json.loads(source(path))


def lane(root, group, seal, pilot):
    """Never treat partial evidence or an absent sidecar as a fresh lane."""
    sub = "pilot" if pilot else "main"
    folder, anchor = root/"journal", root/"anchor"
    paths = [p/"live"/sub for p in (folder, anchor)]
    if not any(p.exists() or p.is_symlink() for p in paths):
        return {}
    return dispatch10.read(folder, anchor, group, seal, mock=False, pilot=pilot)


def verified_pilot(row, folder):
    require(row["state"] in ("confirmed", "reconciled") and not row["hold"]
            and row["stage"] == "ok" and row["text"].strip(), "incomplete pilot")
    raw = source(folder/"pilot.json")
    data = json.loads(raw)
    require(sha(raw) == read(folder/"pilot.sha256") and data["proof"]["positive"] > 0 and
            data["request_sha256"] == row["request_sha"] == sha(guard10.pilot_bytes()) and
            data["response_sha256"] == row["response_sha"], "pilot and receipt disagree")
    return sha(raw)


def hold_check(*lanes):
    for records in lanes:
        for key, row in records.items():
            if row["hold"]:
                raise dispatch10.Hold(key)


def check_observations(root, rows):
    """Bind every automatic confirmation to the original guard evidence."""
    for key, row in rows.items():
        if row["state"] == "reconciled":
            proof = source(root/"review"/(row["evidence_sha"]+".json"))
            require(sha(proof) == row["evidence_sha"], "missing review evidence")
        elif row["state"] == "confirmed":
            paths = list((root/"service").glob("*/"+key+"-after.json"))
            require(len(paths) == 1, "ambiguous monitoring evidence")
            after = read(paths[0])
            before = read(paths[0].with_name(key+"-before.json"))
            require(after["response_sha256"] == row["response_sha"] and
                    after["request_sha256"] == row["request_sha"] and
                    after["posts"] == before["posts"]+1 and after["sample"]["loaded"]
                    and after["sample"]["runner"], "guard receipt mismatch")


def collect(root, seal, allowed):
    pilot, plan = plans()
    previous = lane(root, pilot, seal, True)
    existing = lane(root, plan, seal, False)
    hold_check(previous, existing)
    started = previous and previous["pilot"]["state"] != "unreached"
    service = private_folder(root/"service")
    candidates = []
    for folder in sorted(service.iterdir()):
        require(folder.resolve() == folder and folder.is_dir(), "unexpected service evidence")
        if (folder/"before.json").exists():
            release = read(folder/"released.json")
            require(release["returned"], "unconfirmed service cleanup")
            if not release["monitor_ok"] or release["pending"]:
                key = release["pending"]
                require(key in existing and existing[key]["state"] == "reconciled"
                        and existing[key].get("evidence_sha"), "investigate device interruption")
        if (folder/"pilot.json").exists():
            candidates.append(folder)
    first = None
    if started:
        require(len(candidates) == 1, "cannot establish pilot identity")
        first, = candidates
        digest = verified_pilot(previous["pilot"], first)
        require(read(first/"released.json")["pilot_sha256"] == digest, "pilot release binding")
    else:
        require(not existing and not candidates, "no implicit reinitialization")
    if existing:
        require(read(root/"gate.json") == dict(seal=seal, pilot=digest, receipt=previous["pilot"]["receipt_sha"]),
                "missing study admission evidence")
        check_observations(root, existing)
    if existing and all(v["state"] in ("confirmed", "reconciled") for v in existing.values()):
        return existing
    require(not (root/"collection.sha256").exists(), "completed collection cannot be reset")
    folder = service/uuid.uuid4().hex
    with guard10.Live(folder, allowed=allowed, progress=progress, prior=first) as live:
        def send(items, test):
            return dispatch10.run(root/"journal", root/"anchor", items, seal, live.transport, progress,
                                  mock=False, pilot=test, guard=live.guard)
        if not started:
            data = send(pilot, True)
            first = folder
            verified_pilot(data["pilot"], first)
        # No study request can cross this gate without independent pilot evidence.
        record = lane(root, pilot, seal, True)["pilot"]
        digest = verified_pilot(record, first)
        require(digest == live.pilot_sha256, "service and journal mismatch")
        preserve(root/"gate.json", encode(dict(seal=seal, pilot=digest, receipt=record["receipt_sha"])))
        send(plan, False)
    release = read(folder/"released.json")
    require(release["returned"] and release["monitor_ok"] and not release["pending"], "unclean service exit")
    final_rows = lane(root, plan, seal, False)
    check_observations(root, final_rows)
    return final_rows


def review(root, seal, key=None, evidence=None):
    """No transport. Resolution documents are retained separately from the receipt chain."""
    pilot, plan = plans()
    groups = [lane(root, g, seal, test) for g, test in ((pilot, True), (plan, False))]
    for group in groups:
        for k, r in group.items():
            if r["hold"]:
                print(json.dumps({n: v for n, v in r.items() if n != "text"}, ensure_ascii=False))
        print("confirmed", sum(r["state"] in ("confirmed", "reconciled") for r in group.values()),
              "known", len(group))
    if key is None:
        return
    is_pilot = key == "pilot"
    data = groups[0 if is_pilot else 1][key]
    require(data["hold"] and evidence is not None and evidence.parent == root/"review", "review required")
    payload = source(evidence)
    review = json.loads(payload)
    require(review["key"] == key and review["seal"] == seal and
            review["request_sha"] == data["request_sha"] and review["response_sha"] == data.get("response_sha")
            and review["receipt_sha"] == data.get("receipt_sha") and review["resume_approved"] is True
            and type(review["reason"]) is str and review["reason"].strip(), "independent review mismatch")
    preserve(root/"review"/(sha(payload)+".json"), payload)
    dispatch10.reconcile(root/"journal", root/"anchor", pilot if is_pilot else plan, seal, key,
                         sha(payload), mock=False, pilot=is_pilot, response_sha=review["response_sha"])


def environment():
    """Validate prior engine binary fingerprints only inside an authorized exclusive window."""
    env_path = guard10.BASE/"freeze/prepared.json"
    require(sha(source(env_path)) == guard10.FROZEN, "old environment pin")
    old = read(env_path)["environment"]
    from hashlib import sha256
    for name, expected in old["tools"].items():
        if name.startswith("tools/freecad/"):
            p = (guard10.BASE/name).resolve(strict=True)
            require(p.is_relative_to(guard10.BASE/"tools/freecad"), "unexpected CAD installation")
            digest = sha256()
            with p.open("rb") as handle:
                for data in iter(lambda: handle.read(1024*1024), b""):
                    digest.update(data)
            require(digest.hexdigest() == expected, "changed CAD executable or library")
    return dict(previous=guard10.FROZEN, python=sys.version, architecture=os.uname().machine,
                kernel=os.uname().release, limits=[25, 2560, 2], version=cad10.VERSION)


def saved_report(root, name):
    doc = read(root/(name+".json"))
    for key, proof in doc["proofs"].items():
        require(sha(source(root/name/"evidence"/(key+".json"))) == proof, "assessment evidence drift")
    return doc


def run_live(run, provisional, deadline, resume):
    import release10
    root = run/"phase2"

    def allowed():
        return dt.datetime.now(ZONE) < deadline

    def gated(*args, **kwargs):
        require(allowed(), "exclusive window ended, preserve checkpoints")
        return cad10.run(*args, **kwargs)

    require(allowed(), "no current window")
    require(root.exists() == resume, "use resume for an existing session only")
    private_folder(root)
    require(not (root/"completed.json").exists(), "run already completed")
    baseline = release10.capture()
    session = root/"windows"/uuid.uuid4().hex
    preserve(session/"begin.json", encode(dict(baseline=baseline, deadline=deadline.isoformat())))
    try:
        preserve(root/"provisional.sha256", provisional.encode())
        env = environment()
        if not (root/"final.json").exists():
            require(not (root/"journal").exists(), "lost live freeze")
            controls = assess10.calibration(root/"calibration", gated, progress, checkpoint)
            numeric10.controls()
            require(st.verify(run) == provisional, "input drift during calibration")
            freeze = dict(parent=PARENT, provisional=provisional, requirements=st.REQUIREMENTS,
                          environment=env, calibration=controls, pilot_limit=1, natural=72, diagnostic=24)
            preserve(root/"final.json", encode(freeze))
        final = read(root/"final.json")
        require(final["provisional"] == provisional and final["environment"] == env
                and len(final["calibration"]) == 33, "final freeze mismatch")
        for c in final["calibration"]:
            require(sha(source(root/"calibration/evidence"/(c["key"]+".json"))) == c["proof"],
                    "changed control evidence")
        seal = sha(source(root/"final.json"))
        preserve(root/"final.sha256", seal.encode())
        print("final", seal, flush=True)
        replies = collect(root, seal, allowed)
        require(len(replies) == 96 and all(not r["hold"] and r["state"] in ("confirmed", "reconciled")
                                            for r in replies.values()), "incomplete collection")
        preserve(root/"collection.sha256", sha(encode(replies)).encode())
        for name in ("primary", "replay"):
            # The second pass loads the immutable collector output again. No service or
            # packets are available to the CAD and diagnostic scoring functions.
            if not (root/(name+".json")).exists():
                saved = lane(root, plans()[1], seal, False)
                require(replies == saved, "response set changed")
                result = assess10.score(saved, root/name, gated, progress, checkpoint)
                preserve(root/(name+".json"), encode(result))
            saved_report(root, name)
        diff = st.compare(saved_report(root, "primary"), saved_report(root, "replay"))
        preserve(root/"reproduction.json", encode(diff))
        require(diff["same_summary"], "preserved discrepancies, investigate before interpretation")
    except BaseException as error:
        preserve(session/"interrupted.json", encode(dict(kind=type(error).__name__,
               reason=str(error)[:600].encode(errors="replace").decode())))
        raise
    finally:
        release = release10.finish(baseline, root)
        preserve(session/"end.json", encode(release))
        print("release", json.dumps(release, ensure_ascii=False), flush=True)
    require(release["returned"], "check load and isolated processes before declaring release")
    preserve(root/"completed.json", encode(dict(final=seal, release=sha(encode(release)), replay=diff)))


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["prepare", "check", "mock", "start", "resume", "inspect", "reconcile"])
    parser.add_argument("run")
    parser.add_argument("--seal")
    parser.add_argument("--authorized-exclusive-until", type=dt.datetime.fromisoformat)
    parser.add_argument("--key")
    parser.add_argument("--evidence", type=Path)
    args = parser.parse_args(argv)
    require(dispatch10.RUN.fullmatch(args.run), "run ID")
    run = LAB/args.run
    st.validate_run(run)
    os.umask(0o077)
    with st.exclusive(run):
        if args.action == "prepare":
            stage = private_folder(run/"phase1")
            private_folder(stage/"tmp")
            if not (stage/"requirements").exists():
                require(sha(st.intake10.contents()["requirements.json"]) == st.REQUIREMENTS,
                        "preconstruction pin mismatch")
                st.intake10.verify(stage/"requirements", create=True)
        stamp = st.verify(run, create=args.action == "prepare")
        print("provisional", stamp, flush=True)
        if args.action == "mock":
            result = st.exercise(run)
            print("synthetic", preserve(run/"phase1/synthetic.json", encode(result)))
        if args.action in ("check", "mock", "prepare"):
            return
        require(args.seal == stamp, "explicit provisional digest required")
        if args.action in ("inspect", "reconcile"):
            root = run/"phase2"
            seal = sha(source(root/"final.json"))
            require(source(root/"final.sha256") == seal.encode(), "changed final seal")
            if args.action == "reconcile":
                require(args.key and args.evidence, "explicit key and review file required")
            return review(root, seal, args.key if args.action == "reconcile" else None, args.evidence)
        end = args.authorized_exclusive_until
        require(end is not None and end.utcoffset() == dt.timedelta(hours=9), "exclusive KST end required")
        run_live(run, stamp, end, args.action == "resume")


if __name__ == "__main__":
    main()
