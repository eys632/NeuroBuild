"""One p02 entry point. Only 'start' with a matching seal and fresh approval can run jobs."""
import argparse
from datetime import datetime
import json
import os
from pathlib import Path
import sys
import time

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parent))

import p02_paths as paths
import collection_p02 as ledger
import freeze_p02 as freeze
import local
import offline
import packets
import scoring
from session10 import ZONE
import stage10 as st
from stage10 import encode, preserve, require, sha


def execute(root, seal, plan, allowed):
    from live_gpu import Live
    start_ns = time.monotonic_ns()
    with Live(root, allowed, plan) as gpu:
        ledger.send(root, seal, plan, gpu, mock=False)
    end_ns = time.monotonic_ns()
    require(allowed(), "window closed before scoring")
    preserve(root / "collection-time.json", encode(dict(start_ns=start_ns, end_ns=end_ns)))

    def reread():
        return ledger.read_complete(root, seal, plan, mock=False)

    rows = reread()
    return scoring.finish(root, rows, allowed, mock=False, reread=reread)


def start(args):
    import window
    window.authorization(args, datetime.now(ZONE))
    state, plan = freeze.inspect()
    require(state["pristine"] and state["seal"] == args.seal, "spent or wrong execution seal")
    root = freeze.LIVE
    folder = root / "window"
    with local.gpu_lock(), window.cancellation(args.until_kst) as allowed:
        window.authorization(args, datetime.now(ZONE))
        cfg, host = local.config(), window.inventory_module()
        require(allowed(), "window closed")
        folder.mkdir(mode=0o700)
        try:
            initial = window.before(folder, cfg, host)
        except BaseException as exc:
            preserve(folder / "interrupted.json", encode(dict(stage="preflight", kind=type(exc).__name__,
                     reason=str(exc)[:600], service_started=False)))
            raise
        try:
            preserve(folder / "begin.json", encode(dict(seal=args.seal, baseline=initial,
                     authorized_now=True, until=args.until_kst.isoformat() if args.until_kst else None)))
            require(allowed(), "authorization ended")
            result = execute(root, args.seal, plan, allowed)
        except BaseException as exc:
            preserve(folder / "interrupted.json", encode(dict(reason=str(exc)[:600], kind=type(exc).__name__)))
            raise
        finally:
            release = window.finish(folder, cfg, host, initial)
            preserve(folder / "end.json", encode(release))
            print(release["handoff"], flush=True)
        require(release["returned"] and release["monitor_ok"], "unconfirmed host or monitor return")
        final = dict(seal=args.seal, release_sha256=sha(encode(release)), result=result,
                     p02=ledger.status(root, args.seal, plan),
                     previous=state["history"]["p01"], technical=state["history"]["technical"])
        preserve(root / "completed.json", encode(final))
        return final


def main(argv=None):
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="action", required=True)
    for name in ("prepare", "inspect", "mock"):
        commands.add_parser(name)
    live = commands.add_parser("start")
    live.add_argument("--seal", required=True)
    live.add_argument("--execute", action="store_true", required=True)
    live.add_argument("--exclusive-now", action="store_true", required=True)
    length = live.add_mutually_exclusive_group(required=True)
    length.add_argument("--until-kst", type=datetime.fromisoformat)
    length.add_argument("--exclusive-through-release", action="store_true")
    args = parser.parse_args(argv)
    local.safe(paths.LAB, True, True)
    if args.action == "prepare":
        st.private_folder(paths.P02 / "phase1/tmp")
    local.safe(paths.P02, True, True)
    with st.exclusive(paths.P02):
        if args.action == "prepare":
            output = freeze.prepare()
        elif args.action == "inspect":
            output = freeze.inspect()[0]
        elif args.action == "mock":
            output = offline.exercise(packets.packets())
        else:
            output = start(args)
    print(json.dumps(output, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
