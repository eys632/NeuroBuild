"""Read-only per-engine WDDM intervals, independent of NVML memory accounting.

Caller verifies the UUID of the sole NVIDIA device, process identity and sample
spacing. An engine name (including 3D) is not evidence of the API in use.
No process, driver or network operations on import.
"""
import ctypes as c
import os
import re
from uuid import UUID

_H, _U, _Q = c.c_void_p, c.c_uint32, c.c_int64
_INSTANCE = re.compile(
    r"pid_(\d+)_luid_0x([\da-f]+)_0x([\da-f]+)_phys_(\d+)_eng_(\d+)_engtype_(.+)",
    re.IGNORECASE,
)


class _Adapter(c.Structure):
    _fields_ = [("name", c.c_wchar * 128), ("vendor", _U), ("device", _U),
                ("subsys", _U), ("revision", _U), ("memory", c.c_size_t * 3),
                ("low", _U), ("high", _U), ("flags", _U)]


class _Raw(c.Structure):
    _fields_ = [("status", _U), ("stamp", _U * 2), ("busy", _Q),
                ("ticks", _Q), ("multi", _U)]


class _Item(c.Structure):
    _fields_ = [("name", c.c_wchar_p), ("raw", _Raw)]


def _check(status, operation):
    if status:
        raise RuntimeError(f"{operation} failed (0x{status:08x})")


def _method(ptr, slot, *args):
    table = c.cast(ptr, c.POINTER(c.POINTER(_H)))[0]
    return c.WINFUNCTYPE(_U, _H, *args)(table[slot])


def _adapter_luid():
    """IDXGIFactory1 -> IDXGIAdapter1. Do not merge integrated/software adapters."""
    dll = c.WinDLL("dxgi.dll", winmode=0x800)
    factory = _H()
    create = dll.CreateDXGIFactory1
    create.argtypes, create.restype = [_H, _H], _U
    iid = UUID("770aae78-f26f-4dba-a829-253c83d1b387").bytes_le
    _check(create(iid, c.byref(factory)), "CreateDXGIFactory1")
    matches = []
    try:
        enum = _method(factory, 12, _U, _H)  # EnumAdapters1
        for index in range(128):
            ptr = _H()
            status = enum(factory, index, c.byref(ptr))
            if status == 0x887A0002:  # DXGI_ERROR_NOT_FOUND
                break
            _check(status, "EnumAdapters1")
            try:
                desc = _Adapter()
                _check(_method(ptr, 10, _H)(ptr, c.byref(desc)), "GetDesc1")
                if desc.vendor == 0x10DE and not (desc.flags & 2):
                    matches.append((desc.high, desc.low))
            finally:
                _method(ptr, 2)(ptr)  # IUnknown::Release
        else:
            raise RuntimeError("DXGI enumeration incomplete")
    finally:
        _method(factory, 2)(factory)
    if len(matches) != 1:
        raise RuntimeError("expected one hardware NVIDIA DXGI adapter")
    return matches[0]


def _snapshot(rows, luid):
    data = {}
    ticks = None
    for name, status, busy, stamp in rows:
        match = _INSTANCE.fullmatch(name or "")
        if not match:
            raise RuntimeError("unexpected GPU Engine instance")
        pid, high, low, phys, engine, kind = match.groups()
        if (int(high, 16), int(low, 16)) != luid:
            continue
        key = (int(pid), int(phys), int(engine), kind)
        if status not in (0, 1) or busy < 0 or stamp <= 0 or key in data:
            raise RuntimeError("invalid GPU Engine counter")
        if ticks is not None and stamp != ticks:
            raise RuntimeError("inconsistent GPU Engine clocks")
        ticks = stamp
        data[key] = busy
    if not data:
        raise RuntimeError("no counters for the selected adapter")
    return ticks, data


def _delta(before, after):
    then, previous = before
    now, current = after
    if now <= then:
        raise RuntimeError("GPU Engine clock stalled or reversed")
    active = {}
    for key in previous.keys() & current.keys():
        elapsed = current[key] - previous[key]
        if elapsed < 0:
            raise RuntimeError("GPU Engine counter reset or PID reused")
        if elapsed:
            pid, _, _, kind = key
            totals = active.setdefault(pid, {})
            # Multiple physical engines of one kind may run in parallel.
            totals[kind] = totals.get(kind, 0.) + 100. * elapsed / (now - then)
    return active


class Counters:
    """One primed PDH query. Call from one observer, close in a finally block.

    sample() returns positive engine percentages summed by type and PID over
    comparable intervals only. Treat pending/departed instances separately.
    """
    def __init__(self):
        if os.name != "nt" or c.sizeof(_H) != 8:
            raise RuntimeError("Windows x64 required")
        self.luid = _adapter_luid()
        self._lib = c.WinDLL("pdh.dll", winmode=0x800)
        open_query = self._bind("PdhOpenQueryW", _H, c.c_size_t, _H)
        add = self._bind("PdhAddEnglishCounterW", _H, c.c_wchar_p, c.c_size_t, _H)
        self._collect = self._bind("PdhCollectQueryData", _H)
        self._read = self._bind("PdhGetRawCounterArrayW", _H, _H, _H, _H)
        self._close = self._bind("PdhCloseQuery", _H)
        self._query, self._counter = _H(), _H()
        _check(open_query(None, 0, c.byref(self._query)), "PdhOpenQuery")
        try:
            _check(add(self._query, r"\GPU Engine(*)\Utilization Percentage",
                       0, c.byref(self._counter)), "PdhAddEnglishCounter")
            self._validate_timer()
            self._last = self._capture()
            self.pids = {k[0] for k in self._last[1]}
            self.pending = self.pids.copy()
            self.departed = set()
            self.interval_s = None
        except BaseException:
            self.close()
            raise

    def _bind(self, name, *args):
        fn = getattr(self._lib, name)
        fn.argtypes, fn.restype = args, _U
        return fn

    def _validate_timer(self):
        info = self._bind("PdhGetCounterInfoW", _H, _U, _H, _H)
        size, timebase = _U(), _Q()
        status = info(self._counter, 0, c.byref(size), None)
        if status != 0x800007D2 or not 8 <= size.value <= 1 << 20:
            raise RuntimeError("GPU Engine counter metadata unavailable")
        buf = c.create_string_buffer(size.value)
        _check(info(self._counter, 0, c.byref(size), buf), "PdhGetCounterInfo")
        base = self._bind("PdhGetCounterTimeBase", _H, _H)
        _check(base(self._counter, c.byref(timebase)), "PdhGetCounterTimeBase")
        # PDH_COUNTER_INFO_W.dwType follows the length DWORD.
        if _U.from_buffer(buf, 4).value != 0x20510500 or timebase.value != 10_000_000:
            raise RuntimeError("GPU Engine must be a PERF_100NSEC_TIMER")

    def _capture(self):
        _check(self._collect(self._query), "PdhCollectQueryData")
        size, count = _U(), _U()
        status = self._read(self._counter, c.byref(size), c.byref(count), None)
        if status != 0x800007D2 or not 0 < size.value <= 64 << 20:  # PDH_MORE_DATA
            raise RuntimeError(f"GPU Engine size unavailable (0x{status:08x})")
        buf = c.create_string_buffer(size.value)
        _check(self._read(self._counter, c.byref(size), c.byref(count), buf),
               "PdhGetRawCounterArray")
        if count.value * c.sizeof(_Item) > size.value:
            raise RuntimeError("truncated GPU Engine samples")
        items = (_Item * count.value).from_buffer(buf)
        rows = ((i.name, i.raw.status, i.raw.busy, i.raw.ticks) for i in items)
        return _snapshot(rows, self.luid)

    def sample(self):
        if not self._query:
            raise RuntimeError("GPU Engine query closed")
        cur = self._capture()
        active = _delta(self._last, cur)
        old, new = self._last[1].keys(), cur[1].keys()
        self.pending = {k[0] for k in new - old}
        self.departed = {k[0] for k in old - new}
        self.pids = {k[0] for k in new}
        self.interval_s = (cur[0] - self._last[0]) / 10_000_000
        self._last = cur
        return active

    def close(self):
        if self._query:
            _check(self._close(self._query), "PdhCloseQuery")
            self._query = None
