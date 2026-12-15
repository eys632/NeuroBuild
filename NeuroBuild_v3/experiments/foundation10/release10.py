"""Host snapshots for an explicitly authorized live window only. No startup hooks."""


def _kst():
    from datetime import datetime, timedelta, timezone
    return datetime.now(timezone(timedelta(hours=9))).isoformat(timespec="milliseconds")


def _host():
    from pathlib import Path
    import time

    def ticks():
        with Path("/proc/stat").open() as stream:
            fields = stream.readline().split()
        total = sum(map(int, fields[1:9]))
        return total, int(fields[4])+int(fields[5])

    a, b = ticks()
    time.sleep(.25)
    c, d = ticks()
    if not 0 <= d-b <= c-a or c <= a:
        raise RuntimeError("incomplete host CPU sample")
    mem = {key: int(value) for key, value, *_ in
           (line.split() for line in Path("/proc/meminfo").read_text().splitlines())}
    return dict(cpu_busy_pct=round(100*(1-(d-b)/(c-a)), 2), cpu_ticks=c-a,
                total_kib=mem["MemTotal:"], available_kib=mem["MemAvailable:"])


def _slots(guard):
    from contextlib import ExitStack
    import fcntl
    import os

    free = []
    with ExitStack() as locks:
        for i in range(2):
            path = guard._owned(guard.BASE / f".cad-slot-{i}")
            fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
            locks.callback(os.close, fd)
            guard.require(path.is_file() and os.path.samestat(path.stat(), os.fstat(fd)), "CAD slot")
            try:
                fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
                free.append(True)
            except BlockingIOError:
                free.append(False)
    return free


def _processes(guard):
    """Match dedicated binaries and work folders. Never inspect command text or signal a PID."""
    import os
    from pathlib import Path

    tools = guard.BASE / "tools"
    service, cad = [], []
    for pid in Path("/proc").iterdir():
        if not pid.name.isdecimal():
            continue
        try:
            if pid.stat().st_uid != os.getuid():
                continue
            exe = Path(os.readlink(pid / "exe"))
            if exe.is_relative_to(tools / "ollama"):
                service.append(int(pid.name))
            elif exe.is_relative_to(tools / "freecad"):
                cwd = Path(os.readlink(pid / "cwd"))
                if cwd.is_relative_to(guard.LAB) and "work" in cwd.relative_to(guard.LAB).parts:
                    cad.append(int(pid.name))
        except (FileNotFoundError, ProcessLookupError):
            continue
    return dict(service=sorted(service), cad=sorted(cad))


def _sample(guard):
    import json
    from types import SimpleNamespace

    raw = guard._read(guard.BASE/"freeze/prepared.json")
    guard.require(guard.sha(raw) == guard.FROZEN, "changed installation pin")
    env = json.loads(raw)["environment"]
    host, port = env["service"]["OLLAMA_HOST"].split(":")
    uid = env["hardware"]["uuid"]
    guard.require(env["service"]["CUDA_VISIBLE_DEVICES"] == uid, "device mismatch")
    return dict(host=_host(), cad_free=_slots(guard), processes=_processes(guard),
                listener=guard._listener(SimpleNamespace(HOST=host, PORT=int(port))),
                devices=guard._devices(), uid=uid)


def _quiet(sample):
    return (sample["cad_free"] == [True, True] and not sample["processes"]["cad"]
            and not sample["processes"]["service"] and sample["listener"] is None)


def capture():
    """Call only after the live window and exclusive authorization are verified."""
    import guard10 as guard
    start = _kst()
    snapshot = _sample(guard)
    guard.check_devices(snapshot["devices"], snapshot["uid"])
    guard.require(_quiet(snapshot), "occupied implementation resources")
    return dict(kst=start, **snapshot)


def _services(guard, phase2):
    import json
    from pathlib import Path

    folder = guard._owned(phase2) / "service"
    guard.require(phase2.name == "phase2" and phase2.parent.parent == guard.LAB, "phase root")
    if not folder.exists() and not folder.is_symlink():
        return []
    records = []
    for attempt in sorted(guard._owned(folder).iterdir()):
        path = guard._owned(guard._service_path(attempt)) / "released.json"
        release = json.loads(guard._read(path)) if path.is_file() else {}
        pids = release.get("pids", [])
        guard.require(all(type(pid) is int and pid > 1 for pid in pids), "invalid PID evidence")
        records.append(dict(returned=release.get("returned"), monitor_ok=release.get("monitor_ok"),
                            samples=release.get("samples"), pending=release.get("pending"),
                            remaining=[pid for pid in pids if Path("/proc", str(pid)).exists()]))
    return records


def _summary(before, after, services):
    initial, final = before["devices"], after["devices"]
    same = (len(initial) == 2 and initial.keys() == final.keys()
            and before["uid"] == after["uid"] and before["uid"] in final)
    devices = same and all(not gpu["compute"] and not initial[name]["compute"]
                           and gpu["graphics"] == initial[name]["graphics"]
                           and 0 <= gpu["mib"] <= initial[name]["mib"] for name, gpu in final.items())
    monitored = all(s["monitor_ok"] is True and (s["samples"] or 0) > 0 for s in services)
    monitor_status = ("unused" if not services else "ok" if monitored else
                      "failed" if any(s["monitor_ok"] is False for s in services) else "indeterminate")
    known = same and all(type(s["returned"]) is bool for s in services)
    quiet = _quiet(before) and _quiet(after) and devices
    returned = known and quiet and all(s["returned"] and not s["remaining"] for s in services)
    status = "returned" if returned else "not_returned" if known else "indeterminate"
    result = ("구현 서비스·CAD 작업 종료 및 두 장치의 기준 상태 복귀를 확인했습니다."
              if returned else "구현 자원 반환을 확인하지 못했습니다. 후속 사용을 보류해 주세요.")
    if monitor_status in ("failed", "indeterminate"):
        result += " 별도 서비스 감시 증거는 불완전합니다."
    return dict(returned=returned, status=status, before=before, after=after, services=services,
                monitor_status=monitor_status,
                monitor_ok=monitored if services else None, devices_returned=devices,
                start_kst=before["kst"], end_kst=after["kst"],
                handoff=f"연구 10 단독 구간 {before['kst']} ~ {after['kst']} KST. {result}")


def finish(baseline, phase2):
    """Observe after cleanup. No host CPU/RAM thresholds or inferred attribution."""
    import guard10 as guard
    final, sessions = {}, []
    try:
        final = _sample(guard)
        sessions = _services(guard, phase2)
        final["kst"] = _kst()
        return _summary(baseline, final, sessions)
    except Exception as exc:
        return dict(returned=False, status="indeterminate", error=type(exc).__name__,
                    before=baseline, after=final, services=sessions, monitor_ok=None,
                    monitor_status="indeterminate", devices_returned=None,
                    start_kst=baseline.get("kst"), end_kst=_kst(),
                    handoff="연구 10 종료 증거가 부족합니다. 후속 사용을 보류해 주세요.")
