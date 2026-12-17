"""Read-only WDDM telemetry and lifecycle of one private Windows Job.

No device, process or network access on import. Only the service's own descendants
are opened. A retained process handle is the identity; a PID alone is never used
as termination authority. No third-party Python modules are required.
"""
import ctypes as c
import multiprocessing
import os
from pathlib import Path
import socket
import struct
import subprocess
import time


class Stop(RuntimeError):
    pass


def require(ok, reason):
    if not ok:
        raise Stop(reason)


def _function(dll, name, result, *args):
    function = getattr(c.WinDLL(dll, use_last_error=True), name)
    function.restype, function.argtypes = result, args
    return function


def _ok(value):
    if not value:
        raise c.WinError(c.get_last_error())
    return value


H, U, Q, S = c.c_void_p, c.c_uint32, c.c_uint64, c.c_size_t


def listener(port):
    """Require the only listener on that local port to be IPv4 loopback."""
    require(type(port) is int and 1024 <= port <= 65535, "invalid port")
    query = _function("iphlpapi", "GetExtendedTcpTable", U, H, H, U, U, U, U)
    found = []
    # TCP_TABLE_OWNER_PID_LISTENER; local port is stored in network byte order.
    for family, width, offset in ((socket.AF_INET, 24, 8), (socket.AF_INET6, 56, 20)):
        n = U(1 << 20)
        buf = c.create_string_buffer(n.value)
        require(query(buf, c.byref(n), 0, family, 3, 0) == 0, "listener inspection failed")
        count = struct.unpack_from("<I", buf)[0]
        require(count * width + 4 <= n.value, "listener table truncated")
        for i in range(count):
            base = 4 + i * width
            if struct.unpack_from(">H", buf, base + offset)[0] == port:
                require(family == socket.AF_INET and buf[base+4:base+8] == b"\x7f\0\0\1",
                        "non-loopback listener")
                found.append(struct.unpack_from("<I", buf, base + width - 4)[0])
    require(len(found) <= 1, "conflicting listeners")
    return found[0] if found else None


class _Limits(c.Structure):
    # JOBOBJECT_EXTENDED_LIMIT_INFORMATION (64-bit).
    _fields_ = [("process_time", Q), ("job_time", Q), ("flags", U),
                ("minimum", S), ("maximum", S), ("active", U), ("affinity", S),
                ("priority", U), ("scheduling", U), ("io", Q * 6), ("memory", S * 4)]


class _PidList(c.Structure):
    _fields_ = [("assigned", U), ("count", U), ("pids", S * 128)]


def _kernel(name, *args, result=U):
    return _function("kernel32", name, result, *args)


def _close(handle):
    _ok(_kernel("CloseHandle", H)(handle))


class Job:
    """Assign while suspended. The non-inherited handle closes the entire job on exit."""

    def __init__(self):
        require(os.name == "nt" and c.sizeof(_Limits) == 144, "Windows x64 required")
        system = c.create_unicode_buffer(32768)
        require(0 < _kernel("GetSystemDirectoryW", H, U)(system, len(system)) < len(system),
                "Windows system directory unavailable")
        # CREATE_NO_WINDOW can add a console host to the same job. It may never
        # serve /api or count as a GPU worker.
        self.console = Path(system.value) / "conhost.exe"
        self.handles, self.known = {}, {}
        self.pid = None
        self.job = _ok(_kernel("CreateJobObjectW", H, H, result=H)(None, None))
        limits = _Limits(flags=0x2000)  # JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
        try:
            _ok(_kernel("SetInformationJobObject", H, U, H, U)(
                self.job, 9, c.byref(limits), c.sizeof(limits)))
        except BaseException:
            self.close()
            raise

    def spawn(self, argv, runner, env, cwd, output):
        import _winapi
        import msvcrt
        require(self.pid is None, "duplicate service launch")
        self.exe, self.runner = Path(argv[0]).resolve(strict=True), runner.resolve(strict=True)
        with open(os.devnull, "rb") as inp, output.open("xb") as log:
            hin, hout = [msvcrt.get_osfhandle(f.fileno()) for f in (inp, log)]
            info = subprocess.STARTUPINFO(dwFlags=subprocess.STARTF_USESTDHANDLES,
                                          hStdInput=hin, hStdOutput=hout, hStdError=hout,
                                          lpAttributeList={"handle_list": [hin, hout]})
            try:
                for handle in (hin, hout):
                    os.set_handle_inheritable(handle, True)
                proc, thread, self.pid, _ = _winapi.CreateProcess(
                    str(self.exe), subprocess.list2cmdline(argv), None, None, True,
                    subprocess.CREATE_NO_WINDOW | 0x4, env, str(cwd), info)
            finally:
                for handle in (hin, hout):
                    os.set_handle_inheritable(handle, False)
        self.handles[self.pid] = proc
        try:
            _ok(_kernel("AssignProcessToJobObject", H, H)(self.job, proc))
            self.family()
            require(_kernel("ResumeThread", H)(thread) == 1, "service resume failed")
        except BaseException:
            _winapi.TerminateProcess(proc, 1)
            raise
        finally:
            _close(thread)

    def pids(self):
        data = _PidList()
        _ok(_kernel("QueryInformationJobObject", H, U, H, U, H)(
            self.job, 3, c.byref(data), c.sizeof(data), None))
        require(data.assigned == data.count <= 128, "incomplete job inventory")
        return list(data.pids[:data.count])

    def family(self):
        live = {}
        for pid in self.pids():
            if pid not in self.handles:
                self.handles[pid] = _ok(_kernel("OpenProcess", U, U, U, result=H)(
                    0x101000, False, pid))  # SYNCHRONIZE | PROCESS_QUERY_LIMITED_INFORMATION
            h = self.handles[pid]
            member, times = U(), [Q() for _ in range(4)]
            _ok(_kernel("IsProcessInJob", H, H, H)(h, self.job, c.byref(member)))
            _ok(_kernel("GetProcessTimes", H, H, H, H, H)(h, *(c.byref(t) for t in times)))
            name = c.create_unicode_buffer(32768)
            length = U(len(name))
            _ok(_kernel("QueryFullProcessImageNameW", H, U, H, H)(h, 0, name, c.byref(length)))
            exe = Path(name.value)
            require(member.value and _kernel("WaitForSingleObject", H, U)(h, 0) == 258,
                    "detached or stale process")
            require(exe == self.exe if pid == self.pid else exe in {self.exe, self.runner, self.console},
                    "unexpected child executable")
            row = dict(pid=pid, creation=times[0].value, exe=exe.name)
            require(self.known.setdefault(pid, row) == row, "process identity changed")
            live[pid] = row
        require(self.pid in live, "service exited")
        return live

    def stop(self):
        if self.pids():
            _ok(_kernel("TerminateJobObject", H, U)(self.job, 1))
        deadline = time.monotonic() + 5
        while self.pids() and time.monotonic() < deadline:
            time.sleep(.05)
        require(not self.pids() and all(_kernel("WaitForSingleObject", H, U)(h, 500) == 0
                                        for h in self.handles.values()), "job exit unverified")

    def close(self):
        if self.job:
            _close(self.job)
            self.job = None
        for proc in self.handles.values():
            _close(proc)
        self.handles.clear()


class _Memory(c.Structure):
    _fields_ = [("version", U)] + [(k, Q) for k in ("total", "reserved", "free", "used")]


class _Process(c.Structure):
    _fields_ = [("pid", U), ("used", Q), ("gi", U), ("ci", U)]


def _snapshot(call):
    count, handle, uid, driver = U(), H(), c.create_string_buffer(96), c.create_string_buffer(96)
    call("nvmlDeviceGetCount_v2", c.byref(count))
    require(count.value == 1, "expected one GPU")
    call("nvmlDeviceGetHandleByIndex_v2", 0, c.byref(handle))
    call("nvmlDeviceGetUUID", handle, uid, len(uid))
    call("nvmlSystemGetDriverVersion", driver, len(driver))
    mem, util = _Memory(), (U * 2)()
    mem.version = (2 << 24) | c.sizeof(mem)
    call("nvmlDeviceGetMemoryInfo_v2", handle, c.byref(mem))
    call("nvmlDeviceGetUtilizationRates", handle, util)
    count.value = 1024
    rows = (_Process * count.value)()
    call("nvmlDeviceGetComputeRunningProcesses_v3", handle, c.byref(count), rows)
    # WDDM reports NVML_VALUE_NOT_AVAILABLE. Never count it as positive bytes.
    compute = {r.pid: None if r.used == 2**64-1 else r.used for r in rows[:count.value]}
    require(len(compute) == count.value and util[0] <= 100 and 0 < mem.total
            and mem.free + mem.used <= mem.total, "inconsistent device counters")
    return dict(uuid=uid.value.decode("ascii"), driver=driver.value.decode("ascii"),
                total_mib=mem.total >> 20, used_mib=(mem.used + 2**20-1) >> 20,
                free_mib=mem.free >> 20, util=util[0], compute=compute)


def _monitor(pipe):
    """Bound a stuck driver query by keeping NVML in its own helper process."""
    def call(name, *args):
        code = getattr(lib, name)(*args)
        require(code == 0, f"{name} failed ({code})")

    try:
        lib = c.CDLL("nvml.dll", winmode=0x800)  # LOAD_LIBRARY_SEARCH_SYSTEM32
        call("nvmlInit_v2")
        while pipe.recv():
            pipe.send(_snapshot(call))
        call("nvmlShutdown")
        pipe.send("closed")
    except Exception as exc:
        pipe.send(f"{type(exc).__name__}: {exc}")
    finally:
        pipe.close()


class Inventory:
    def __init__(self, config):
        self.uid, self.driver = config["gpu_uuid"], config["driver"]
        ctx = multiprocessing.get_context("spawn")
        self.pipe, child = ctx.Pipe()
        self.proc = ctx.Process(target=_monitor, args=(child,), daemon=True)
        self.proc.start()
        child.close()

    def read(self, timeout=1):
        self.pipe.send(True)
        require(self.pipe.poll(timeout), "NVML timeout")
        card = self.pipe.recv()
        require(isinstance(card, dict), str(card))
        require(card["uuid"] == self.uid and card["driver"] == self.driver, "GPU identity drift")
        return card

    def close(self):
        try:
            self.pipe.send(False)
            require(self.pipe.poll(2) and self.pipe.recv() == "closed", "NVML shutdown unknown")
        finally:
            self.pipe.close()
            self.proc.join(2)
            if self.proc.is_alive():
                self.proc.kill()
                self.proc.join(2)
            require(self.proc.exitcode == 0, "NVML helper exit failure")
