"""Read-only device and OS inventory. Does not start Ollama or send requests."""
import ctypes as c
import multiprocessing
import os
import re
from pathlib import Path
import sys
import time

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent / "foundation13_windows")]
import device_win as dw
from device_win import H, U, Q, require
from engine import Counters
from storage import ROOT, LAB as W1, decode, encode, safe, read
from prepare_win import file_hash

LAB = W1.with_name("13_windows_probe")
NS = 10**9
now = time.monotonic_ns


def private(path):
    require(path.is_relative_to(LAB), "wrong probe directory")
    return safe(path, inside=False)


def save(path, value):
    with private(path).open("xb") as f:
        f.write(value if isinstance(value, bytes) else encode(value))
        f.flush()
        os.fsync(f.fileno())


def profile():
    cfg = decode(read(W1 / "host.json"))
    require(set(cfg) == {"gpu_uuid", "port", "driver"} and sys.version_info[:3] == (3, 11, 9)
            and re.fullmatch(r"GPU-[a-f0-9]{8}(?:-[a-f0-9]{4}){3}-[a-f0-9]{12}", cfg["gpu_uuid"])
            and re.fullmatch(r"\d+\.\d+", cfg["driver"])
            and type(cfg["port"]) is int and 1024 <= cfg["port"] <= 65535
            and Path(sys.prefix) == ROOT / ".venv" and sys.flags.isolated and sys.dont_write_bytecode
            and not sys.flags.optimize and sys.platform == "win32" and c.sizeof(H) == 8,
            "use the prepared Windows venv with -I -B")
    private(LAB).mkdir(exist_ok=True)
    return cfg


def _nv(pipe):
    def call(name, *args):
        status = getattr(lib, name)(*args)
        require(status == 0, f"{name} failed ({status})")

    try:
        lib = c.CDLL("nvml.dll", winmode=0x800)
        call("nvmlInit_v2")
        dev, name, mode, pending = H(), c.create_string_buffer(96), U(), U()
        call("nvmlDeviceGetHandleByIndex_v2", 0, c.byref(dev))
        call("nvmlDeviceGetName", dev, name, len(name))
        call("nvmlDeviceGetDriverModel", dev, c.byref(mode), c.byref(pending))
        require(name.value == b"NVIDIA GeForce RTX 4090" and mode.value == 0, "expected 4090 WDDM")
        while pipe.recv():
            card = dw._snapshot(call)
            mem, temp, power = dw._Memory(), U(), U()
            mem.version = (2 << 24) | c.sizeof(mem)
            call("nvmlDeviceGetMemoryInfo_v2", dev, c.byref(mem))
            call("nvmlDeviceGetTemperature", dev, 0, c.byref(temp))
            call("nvmlDeviceGetPowerUsage", dev, c.byref(power))
            n = U(1024)
            rows = (dw._Process * n.value)()
            call("nvmlDeviceGetGraphicsRunningProcesses_v3", dev, c.byref(n), rows)
            require(mem.free + mem.used <= mem.total and mem.total >> 20 == 24564
                    and temp.value < 110 and power.value < 1000000, "invalid telemetry")
            # Use the same instant for all four board memory values.
            card.update(name=name.value.decode(), wddm=True, watts=power.value/1000,
                        temp=temp.value, graphics=sorted(r.pid for r in rows[:n.value]),
                        **{k+"_mib": getattr(mem, k)/2**20 for k in ("total","used","free","reserved")})
            card["headroom"] = card["total_mib"] - card["used_mib"]
            pipe.send(card)
        call("nvmlShutdown")
        pipe.send("closed")
    except Exception as exc:
        pipe.send(str(exc))
    finally:
        pipe.close()


class Inventory(dw.Inventory):
    def __init__(self, cfg):
        self.uid, self.driver = cfg["gpu_uuid"], cfg["driver"]
        ctx = multiprocessing.get_context("spawn")
        self.pipe, child = ctx.Pipe()
        self.proc = ctx.Process(target=_nv, args=(child,), daemon=True)
        self.proc.start()
        child.close()


# SystemProcessInformation, Windows x64. No process command line or environment.
class Entry(c.Structure):
    _fields_ = [("offset", U), ("pad", c.c_byte*28), ("created", Q), ("times", Q*2),
                ("size", c.c_ushort), ("capacity", c.c_ushort), ("image", H),
                ("priority", U), ("pid", Q), ("parent", Q), ("handles", U), ("session", U)]


class Identity(c.Structure):
    _fields_ = [("pid", Q), ("size", c.c_ushort), ("capacity", c.c_ushort), ("buf", H)]


def processes():
    query = dw._function("ntdll", "NtQuerySystemInformation", U, U, H, U, H)
    buf, size = c.create_string_buffer(4 << 20), U()
    require(query(5, buf, len(buf), c.byref(size)) == 0, "process snapshot failed")
    table, start, pos = {}, c.addressof(buf), 0
    while True:
        require(pos+c.sizeof(Entry) <= size.value, "truncated process entry")
        entry = Entry.from_buffer(buf, pos)
        name = ""
        if entry.size:
            require(start <= entry.image <= start+size.value-entry.size, "invalid process name")
            name = c.wstring_at(entry.image, entry.size//2)
        table[entry.pid] = (entry.created, entry.parent, entry.session, name)
        if not entry.offset:
            return table
        pos += entry.offset


def image(pid, entry):
    if pid == 4 and entry[2:] == (0, "System"):
        return "kernel"
    buf = c.create_unicode_buffer(8192)
    rec = Identity(pid, 0, c.sizeof(buf), c.addressof(buf))
    query = dw._function("ntdll", "NtQuerySystemInformation", U, U, H, U, H)
    require(query(88, c.byref(rec), c.sizeof(rec), None) == 0 and rec.size, "image unavailable")
    nt = c.wstring_at(buf, rec.size//2)
    for drive in {Path(os.environ["SystemRoot"]).drive, ROOT.drive, Path.home().drive}:
        root = c.create_unicode_buffer(2048)
        if dw._kernel("QueryDosDeviceW", c.c_wchar_p, H, U)(drive, root, len(root)):
            if nt.lower().startswith(root.value.lower()+"\\"):
                path = Path(drive+nt[len(root.value):])
                require(path.name.lower() == entry[3].lower() and path.is_file(), "image mismatch")
                return str(path)
    raise dw.Stop("unknown GPU process volume")


class System:
    def __init__(self):
        self.previous = self.times()

    @staticmethod
    def times():
        fields = [Q() for _ in range(3)]
        dw._ok(dw._kernel("GetSystemTimes", H, H, H)(*(c.byref(k) for k in fields)))
        return [k.value for k in fields]

    def sample(self):
        values = self.times()
        idle, kernel, user = [n-p for n, p in zip(values, self.previous)]
        self.previous = values
        mem = (Q*8)(64)
        dw._ok(dw._kernel("GlobalMemoryStatusEx", H)(mem))
        require(kernel+user > 0, "CPU counter stalled")
        return dict(cpu=100*(1-idle/(kernel+user)), ram_mib=(mem[1]-mem[2])/2**20,
                    ram_free_mib=mem[2]/2**20, commit_free_mib=mem[4]/2**20)


class Sensors:
    def __init__(self, cfg):
        self.inv = Inventory(cfg)
        try:
            self.inv.read(5)
            self.eng = Counters()
            self.system = System()
        except BaseException:
            self.inv.close()
            raise

    def sample(self):
        start = now()
        a = now()
        card = self.inv.read(.85)
        b = now()
        active = self.eng.sample()
        table = processes()
        ids = self.eng.pids | set(card["compute"]) | set(card["graphics"])
        data = dict(start=start, nvml_start=a, nvml_end=b, card=card, engine=active,
                    identities={p:table.get(p) for p in sorted(ids)}, wall_ns=time.time_ns(),
                    engine_pids=sorted(self.eng.pids), pending=sorted(self.eng.pending),
                    departed=sorted(self.eng.departed), period=self.eng.interval_s,
                    observer=os.getpid(), luid=self.eng.luid, **self.system.sample())
        return data, table

    def close(self):
        try:
            self.eng.close()
        finally:
            self.inv.close()


def survey():
    cfg = profile()
    require(dw.listener(cfg["port"]) is None, "occupied port")
    directory = LAB / f"survey-{time.time_ns()}"
    private(directory).mkdir()
    sensor = Sensors(cfg)
    rows, catalog = [], {}
    try:
        for i in range(62):
            time.sleep(.16)
            row, table = sensor.sample()
            row["end"] = now()
            rows.append(row)
            for p, entry in row["identities"].items():
                if entry and p != os.getpid() and p not in catalog:
                    path = image(p, entry)
                    catalog[p] = dict(path=path, entry=entry)
        for p, item in catalog.items():
            require(processes().get(p) == item["entry"], "survey process changed")
            item["sha"] = file_hash(Path(item["path"])) if item["path"] != "kernel" else None
            activity = sorted({k for r in rows for k in r["engine"].get(p, {})})
            print(item["entry"][-1], activity, sum(p in r["card"]["compute"] for r in rows))
        print(directory.name, "min free", min(r["card"]["free_mib"] for r in rows))
        save(directory/"background.json", catalog)
    finally:
        sensor.close()
        save(directory/"idle.json", rows)


if __name__ == "__main__":
    survey()
