"""Offline study 10 pre-dispatch review. Only 'resume' can enter a new exclusive window."""
import argparse
from contextlib import contextmanager
import datetime as dt
import json
import os
from pathlib import Path
import re
import sys

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parent))

import bootstrap
import collection
import dispatch10
import evidence
import guard10
import incident
import session10 as session
import stage10 as st
from stage10 import encode, preserve, require, sha, source

RECOVERY = "recovery-v1"
BASIS = "basis.json"
FINISHED = {"confirmed", "reconciled"}


def prepare(run):
    """One immutable offline finding. This does not grant authority or reserve a slot."""
    folder = run / RECOVERY
    require(not folder.exists() and not folder.is_symlink(), "already prepared, use inspect")
    proof = evidence.original(run, pristine=True)
    initial = dict(incident=proof, layer=evidence.layer())
    return preserve(folder / BASIS, encode(initial))


def _records(folder):
    """An unpaired start (abrupt process death) can never be reused."""
    names = evidence.names(folder) - {BASIS}
    count = len(names) // 2
    expected = {f"{i:04d}.{op}.json" for i in range(1, count + 1) for op in ("start", "end")}
    require(names == expected, "unfinished or unknown recovery record")
    return count


def _snapshot(root, proof, *, opening=None):
    """Fingerprint each later window, service and both sides of the live collection.

    Only small session artifacts and journal files are in scope. Never inspect
    service homes, caches, model files, CAD scratch directories or other runs.
    """
    files = {}
    directories = {"service", "windows"}
    allowed = incident.PHASE_FILES | {"journal", "anchor", "gate.json", "collection.sha256", "review",
                                     "primary", "primary.json", "replay", "replay.json",
                                     "reproduction.json", "completed.json"}
    require(evidence.names(root) <= allowed, "unknown session artifact")
    for kind, original in (("service", proof["service"]), ("windows", proof["window"])):
        for key in sorted(evidence.names(root / kind) - {original}):
            require(re.fullmatch("[0-9a-f]{32}", key), "unknown attempt identity")
            folder = root / kind / key
            if folder == opening:
                require(evidence.names(folder) == {"begin.json"}, "unexpected window progress")
                continue
            directories.add(kind + "/" + key)
            for name in evidence.names(folder):
                if kind == "service" and name in {"home", "tmp", "empty", "cache"}:
                    continue
                path = folder / name
                require(guard10._owned(path).is_file() and path.stat().st_nlink == 1,
                        "unsafe service or window record")
                files[path.relative_to(root).as_posix()] = guard10._hash(path)
    for path in root.iterdir():
        if path.name in ("journal", "anchor"):
            require(evidence.names(path) == {"live"}, "unexpected ledger mode")
            lanes = evidence.names(path / "live")
            require(lanes in ({"pilot"}, {"pilot", "main"}), "unexpected ledger lane")
            for group in sorted(lanes):
                folder = path / "live" / group
                directories.add(folder.relative_to(root).as_posix())
                for name in evidence.names(folder):
                    files[(folder / name).relative_to(root).as_posix()] = sha(dispatch10._read(folder / name))
        elif path.name == "review":
            for name in evidence.names(path):
                files["review/" + name] = sha(source(path / name))
        elif path.name.endswith((".json", ".sha256")):
            files[path.name] = sha(source(path))
    return sha(encode([sorted(directories), sorted(files.items())]))


def _tip(basis, previous=None):
    return sha(encode([basis, previous]))


def _check_chain(folder, count, basis):
    state, last = _tip(basis), None
    for i in range(1, count + 1):
        start = source(folder / f"{i:04d}.start.json")
        claim = json.loads(start)
        end = source(folder / f"{i:04d}.end.json")
        last = json.loads(end)
        require(claim["state"] == state and claim["basis"] == basis and claim["attempt"] == i
                and claim["exclusive"] is True and last["start_sha256"] == sha(start),
                "broken recovery chain")
        state = _tip(basis, sha(end))
    return state, last


def _subsequent(root, proof, count, last):
    """A later approval can only continue a clean, already confirmed pilot."""
    require(_snapshot(root, proof) == last["session_sha256"], "session changed after return")
    windows = evidence.names(root / "windows") - {proof["window"]}
    attempts = evidence.names(root / "service") - {proof["service"]}
    require(len(windows) == count and 1 <= len(attempts) <= count, "unaccounted or empty attempt")
    for name in windows:
        window = root / "windows" / name
        release = session.read(window / "end.json")
        require(release["returned"] is True and release["devices_returned"] is True
                and release["before"] == session.read(window / "begin.json")["baseline"],
                "unconfirmed window return")
    first, rows = collection.history(root, proof["pins"]["final.json"], root / "service" / proof["service"])
    require(first is not None, "recovery spent without confirmed pilot, investigate")
    # Detect a truncated main lane even if both journal and anchor were removed.
    keys = {"pilot"} | {k for k, r in rows.items() if r["state"] in FINISHED}
    observed = set()
    for name in attempts:
        service = root / "service" / name
        release = session.read(service / "released.json")
        require(release["monitor_ok"] is True and release["pending"] is None
                and release["samples"] > 0 and not (service / "monitor-failure.json").exists()
                and not (service / "pending.json").exists(), "additional interrupted monitor")
        files = evidence.names(service)
        before = {k.removesuffix("-before.json") for k in files if k.endswith("-before.json")}
        after = {k.removesuffix("-after.json") for k in files if k.endswith("-after.json")}
        log = guard10._read(service / "serve.log", 32 * guard10.LIMIT)
        posts = len(re.findall(rb'POST\s+"/api/chat"', log))
        require(before == after and observed.isdisjoint(after) and
                posts == len(after) + int("reload.json" in files), "unaccounted transmission")
        observed.update(after)
    require(observed == keys, "incomplete or unbound service evidence")
    if (root / "collection.sha256").exists():
        require(collection.complete(rows) and source(root / "collection.sha256") == sha(encode(rows)).encode(),
                "collection seal mismatch")
    return rows


def inspect(run):
    folder, root = run / RECOVERY, run / "phase2"
    count = _records(folder)
    proof = evidence.original(run, pristine=count == 0)
    data = source(folder / BASIS)
    require(data == encode(dict(incident=proof, layer=evidence.layer())), "changed recovery basis")
    basis = sha(data)
    state, last = _check_chain(folder, count, basis)
    rows = _subsequent(root, proof, count, last) if count else {}
    done = [k for k, row in rows.items() if row["state"] in FINISHED]
    diagnoses = sum(k.startswith("diagnostic-") for k in done)
    return dict(basis=basis, state=state, attempts=count, completed=(root / "completed.json").exists(),
                remaining=dict(pilot=int(not count), natural=72 - len(done) + diagnoses, diagnostic=24 - diagnoses),
                original=proof, layer=evidence.layer()["sha256"], authorized=False)


@contextmanager
def _adapter(run, proof, layer_sha):
    """Keep session10.run_live, its frozen environment and both scoring passes intact."""
    import release10
    import session_host

    pins = proof["pins"]
    require(Path(session_host.__file__).resolve() == bootstrap.HOST / "session_host.py"
            and sha(source(bootstrap.HOST / "session_host.py")) == pins["session_host.py"], "host adapter")
    previous = session.collect, session.environment, release10._processes
    path = sys.path[:]
    try:
        app = session_host.activate(pins["session_host.py"], run.name, pins["provisional.json"])
        require(app is session, "unexpected frozen session")

        phase = run / "phase2"
        windows = evidence.names(phase / "windows")
        observed = _snapshot(phase, proof)

        def collect(root, seal, allowed):
            require(root == run / "phase2" and seal == pins["final.json"] and allowed()
                    and evidence.layer()["sha256"] == layer_sha, "unexpected collection context")
            require(evidence.original(run, pristine=False) == proof, "incident drift at handoff")
            new = evidence.names(root / "windows") - windows
            require(len(new) == 1 and _snapshot(root, proof, opening=root / "windows" / next(iter(new)))
                    == observed, "evidence changed during window startup")
            return collection.collect(root, seal, allowed, origin=root / "service" / proof["service"])

        app.collect = collect
        yield app
    finally:
        session.collect, session.environment, release10._processes = previous
        sys.path[:] = path


def authorize(status, authorization, now):
    deadline = authorization.authorized_exclusive_until
    require(authorization.exclusive_authorized is True and deadline is not None
            and deadline.utcoffset() == dt.timedelta(hours=9) and now < deadline,
            "new explicit exclusive approval and current KST deadline required")
    require(not status["completed"] and authorization.state_sha256 == status["state"]
            and authorization.basis_sha256 == status["basis"], "spent, completed or mismatched approval")


def resume(run, authorization):
    status = inspect(run)
    authorize(status, authorization, dt.datetime.now(session.ZONE))
    import local  # existing implementation GPU lock only, no probes on import
    proof = status["original"]
    folder = run / RECOVERY
    attempt = status["attempts"] + 1
    deadline = authorization.authorized_exclusive_until
    with local.gpu_lock(), _adapter(run, proof, status["layer"]) as app:
        require(inspect(run) == status, "state changed before admission")
        now = dt.datetime.now(session.ZONE)
        authorize(status, authorization, now)
        begin = dict(attempt=attempt, state=status["state"], basis=status["basis"], exclusive=True,
                     admitted_kst=now.isoformat(), deadline_kst=deadline.isoformat())
        digest = preserve(folder / f"{attempt:04d}.start.json", encode(begin))
        try:
            app.run_live(run, proof["pins"]["provisional.json"], deadline, True)
        finally:
            end = dict(start_sha256=digest, session_sha256=_snapshot(run / "phase2", proof),
                       recorded_kst=dt.datetime.now(session.ZONE).isoformat())
            preserve(folder / f"{attempt:04d}.end.json", encode(end))
    return inspect(run)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    sub = parser.add_subparsers(dest="action", required=True)
    for name in ("audit-first", "prepare", "inspect", "resume"):
        cmd = sub.add_parser(name, allow_abbrev=False)
        cmd.add_argument("run")
        if name == "resume":
            cmd.add_argument("--exclusive-authorized", action="store_true", required=True)
            cmd.add_argument("--authorized-exclusive-until", required=True, type=dt.datetime.fromisoformat)
            cmd.add_argument("--basis-sha256", required=True)
            cmd.add_argument("--state-sha256", required=True)
    args = parser.parse_args(argv)
    os.umask(0o077)
    require(dispatch10.RUN.fullmatch(args.run), "invalid run ID")
    run = st.LAB / args.run
    st.validate_run(run)
    with st.exclusive(run):
        if args.action == "audit-first":
            result = evidence.original(run, pristine=False)
        elif args.action == "resume":
            result = resume(run, args)
        else:
            if args.action == "prepare":
                prepare(run)
            result = inspect(run)
        print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
