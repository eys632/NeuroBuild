"""One entry point for private GPU operations. No action starts by default."""

import argparse
import json
import os
from pathlib import Path
import sys
import time

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parent))

import device
from device import require
import jobs
import local as loc
import pair


def parser():
    p = argparse.ArgumentParser(description=__doc__)
    sub = p.add_subparsers(dest="command", required=True)
    sub.add_parser("model").add_argument("--full", action="store_true")
    for name in ("status", "infer", "train-check", "synthetic"):
        sub.add_parser(name)
    sub.add_parser("start").add_argument(
        "--ttl", type=int, choices=range(10, 3301), default=300, metavar="SECONDS"
    )
    for name in ("check", "stop"):
        sub.add_parser(name).add_argument("--run", required=True)
    for name in ("train-preflight", "finetune"):
        task = sub.add_parser(name)
        task.add_argument("--model", type=Path, required=name == "finetune")
        task.add_argument("--data", type=Path, required=name == "finetune")
        task.add_argument("--method", choices=("lora", "qlora"), default="lora")
        task.add_argument("--steps", type=int, default=1)
        if name == "finetune":
            task.add_argument("--confirm-training", action="store_true", required=True)
    sub.add_parser("pair").add_argument("--start", required=True)
    task = sub.add_parser("compare")
    for name in ("ours", "theirs"):
        task.add_argument("--" + name, type=Path, required=True)
    return p


def status(cfg):
    inv = device.Inventory()
    try:
        devices = inv.read(cfg["gpu_uuid"])
    finally:
        inv.close()
    try:
        with loc.gpu_lock():
            locked = False
    except device.Stop as err:
        if str(err) != "gpu_busy":
            raise
        locked = True
    return dict(devices=devices, selected=cfg["gpu_uuid"], locked=locked, listener=loc.listener())


def control(cfg, key, stop):
    import re

    require(re.fullmatch(r"[0-9a-f]{32}", key), "invalid_run")
    out = loc.safe(loc.BASE / "runs" / key, True, True)
    if (out / "end.json").exists():
        result = loc.read(out / "end.json")["summary"]
        return dict(
            active=False,
            returned=result["returned"],
            monitor_ok=result["monitor_ok"],
            error_code=result["error_code"],
        )
    ready = loc.read(out / "ready.json")
    state = status(cfg)
    require(
        state["locked"]
        and ready["service"]["pid"] == state["listener"]
        and ready["service"]["parent"] == ready["supervisor"]["pid"]
        and ready["service"]["exe"] == str(cfg["tools"] / "bin/ollama")
        and device.same_owner(ready["supervisor"])
        and device.same_owner(ready["service"]),
        "identity_lost",
    )
    if stop:
        loc.save(out / "stop", dict(at=time.time_ns()))
        end = time.monotonic() + 30
        while time.monotonic() < end and not (out / "end.json").exists():
            time.sleep(0.2)
        require((out / "end.json").exists(), "release_unconfirmed")
        result = loc.read(out / "end.json")["summary"]
        require(result["returned"], "release_unconfirmed")
        return dict(
            active=False, returned=True, monitor_ok=result["monitor_ok"], error_code=result["error_code"]
        )
    runner = ready["runner"]
    selected = state["devices"][cfg["gpu_uuid"]]
    require(
        ready["verified"]
        and time.time_ns() < ready["expires_wall_ns"]
        and runner["parent"] == ready["service"]["pid"]
        and runner["exe"] == str(cfg["tools"] / "lib/ollama/llama-server")
        and device.same_owner(runner)
        and selected["compute"].get(runner["pid"], 0) > 0,
        "identity_lost",
    )
    device.inspect_snapshot(state["devices"], cfg["gpu_uuid"], selected["index"], {runner["pid"]})
    return dict(
        active=True,
        run=key,
        verified=ready["verified"],
        expires_wall_ns=ready["expires_wall_ns"],
        runner_alive=True,
        **state,
    )


def main():
    os.umask(0o077)
    args = parser().parse_args()
    cmd = args.command
    cfg = loc.config()
    if cmd == "model":
        doc = loc.model_check(cfg, True) if args.full else loc.verified_store(cfg)
        seal = loc.BASE / "config/store.json"
        if args.full:
            if seal.exists():
                pinned = loc.read(seal)
                require(all(pinned.get(k) == v for k, v in doc.items()), "store_changed")
            else:
                loc.save(seal, doc)
        output = {k: v for k, v in doc.items() if k != "files"}
    elif cmd == "status":
        output = status(cfg)
    elif cmd in ("stop", "check"):
        output = control(cfg, args.run, cmd == "stop")
    elif cmd == "compare":
        output = pair.compare(
            pair.read_summary(args.ours),
            pair.read_summary(args.theirs),
            peer_uuid=cfg["peer_uuid"],
            own_uuid=cfg["gpu_uuid"],
        )
    elif cmd == "pair":

        def slot(kind, stop, cleanup):
            action = "infer" if kind == "inference" else "synthetic"
            try:
                # Skip missing prerequisites before a child can hold the GPU.
                if kind == "training":
                    loc.safe(loc.BASE / "venv/bin/python")
                    version = f"python{sys.version_info.major}.{sys.version_info.minor}"
                    loc.safe(loc.BASE / "venv/lib" / version / "site-packages/torch/__init__.py")
                else:
                    loc.safe(cfg["tools"] / "bin/ollama")
                    loc.safe(loc.BASE / "config/store.json")
                    loc.verified_store(cfg)
            except FileNotFoundError:
                return pair.unavailable(kind)
            try:
                result, out = jobs.execute(cfg, kind, action, stop, cleanup)
            except device.Stop as error:
                if str(error) != "gpu_busy":
                    raise
                return dict(
                    kind=kind,
                    intervals=[],
                    gpu_uuid=cfg["gpu_uuid"],
                    index=None,
                    pid=None,
                    peak_mib=0,
                    completed=0,
                    ownership_ok=False,
                    monitor_ok=False,
                    returned=True,
                    error_code=str(error),
                )
            print(json.dumps(dict(phase=kind, run=out.name, error=result["error_code"])), flush=True)
            return result

        when = pair.start_ns(args.start)
        require(when > time.time_ns(), "future_time_required")
        dest = loc.directory(loc.BASE / "pairs")
        loc.save(dest.parent / f"reserved-{when}.json", dict(folder=dest.name, start_wall_ns=when))
        print(json.dumps(dict(directory=str(dest), scheduled=args.start)), flush=True)
        doc = pair.run_schedule(args.start, dest, slot)
        output = dict(
            summary=str(dest / "summary.json"),
            slots=[dict(row, intervals=len(row["intervals"])) for row in doc["slots"]],
        )
    else:
        if cmd in ("infer", "start"):
            kind = "inference"
            kwargs = dict(ttl=getattr(args, "ttl", 300))
            action = cmd
        else:
            kind = "training"
            action = {"train-check": "check", "train-preflight": "preflight"}.get(cmd, cmd)
            kwargs = dict(
                model=getattr(args, "model", None),
                data=getattr(args, "data", None),
                method=getattr(args, "method", "lora"),
                steps=getattr(args, "steps", 1),
                confirm=getattr(args, "confirm_training", False),
            )
        summary, out = jobs.execute(cfg, kind, action, **kwargs)
        output = dict(run=out.name, **summary)
        output["intervals"] = len(summary["intervals"])
        print(json.dumps(output, ensure_ascii=False), flush=True)
        return 0 if not summary["error_code"] and summary["returned"] else 2
    print(json.dumps(output, ensure_ascii=False), flush=True)
    if cmd in ("check", "stop") and (output.get("error_code") or not output.get("returned", True)):
        return 2
    if cmd == "pair" and not all(r["local_ok"] for r in output["slots"]):
        return 2
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (OSError, ValueError, KeyError, RuntimeError) as error:
        print(json.dumps(dict(error_code=jobs.code(error), detail=str(error)[:180])), file=sys.stderr)
        sys.exit(2)
