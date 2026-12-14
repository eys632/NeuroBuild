"""Trusted Linux bootstrap. Launch only from linux09, never with generated code.

The Python audit hook covers the trusted Python scripts. Native BREP I/O is
constrained separately by Landlock. This is not a VM or a general-purpose
untrusted-code sandbox. All threads inherit the same exact output permissions.
The initializer and its native helper can read runtime resources. The thread
processing model data and its descendants additionally lose these reads.
"""
import os
import resource
import sys

if __name__ != "__main__":
    raise ImportError("worker09 is a subprocess entry point")

CAP = 2560 << 20
MAX_FILE = 32 << 20
for kind, size in [(resource.RLIMIT_AS, CAP), (resource.RLIMIT_CPU, 25),
                   (resource.RLIMIT_FSIZE, MAX_FILE), (resource.RLIMIT_CORE, 0)]:
    resource.setrlimit(kind, (size, size))
os.umask(0o077)

import builtins
import ctypes as ct
import errno
import hashlib
import io
import itertools
import json
import math
import mmap
import operator
from pathlib import Path
import re
import signal
import time
import types

ROOT = Path.cwd()
LIBC = ct.CDLL(None, use_errno=True)
SPEC = json.loads(sys.argv[1])
READ, WRITE, LIST, TRUNCATE = 1 << 2, 1 << 1, 1 << 3, 1 << 14
ALL_FS = (1 << 15) - 1  # Linux Landlock ABI 3, including REFER and TRUNCATE


def checked(value):
    if value < 0:
        err = ct.get_errno()
        raise OSError(err, os.strerror(err))
    return value


class Beneath(ct.Structure):
    _pack_ = 1
    _fields_ = [("access", ct.c_uint64), ("parent_fd", ct.c_int32)]


def landlock(rules):
    """Syscalls 444/445/446 on x86_64. No permissive fallback on older hosts."""
    if os.uname().machine != "x86_64":
        raise RuntimeError("unsupported architecture")
    abi = checked(LIBC.syscall(444, 0, 0, 1))
    if abi < 3:
        raise RuntimeError("Landlock ABI 3 required")
    mask = ct.c_uint64(ALL_FS)
    ruleset = checked(LIBC.syscall(444, ct.byref(mask), ct.sizeof(mask), 0))
    try:
        for path, permissions in rules:
            handle = os.open(path, os.O_PATH | os.O_CLOEXEC)
            try:
                entry = Beneath(permissions, handle)
                checked(LIBC.syscall(445, ruleset, 1, ct.byref(entry), 0))
            finally:
                os.close(handle)
        checked(LIBC.syscall(446, ruleset, 0))
    finally:
        os.close(ruleset)
    return abi


class Arg(ct.Structure):
    _fields_ = [("number", ct.c_uint), ("op", ct.c_uint), ("value", ct.c_uint64), ("bits", ct.c_uint64)]


def seccomp():
    """Allow native threads, no new process. Force clone3 to checked clone."""
    lib = ct.CDLL("libseccomp.so.2")
    lib.seccomp_init.argtypes = [ct.c_uint32]
    lib.seccomp_init.restype = ct.c_void_p
    lib.seccomp_rule_add_array.argtypes = [ct.c_void_p, ct.c_uint32, ct.c_int, ct.c_uint, ct.POINTER(Arg)]
    lib.seccomp_syscall_resolve_name.argtypes = [ct.c_char_p]
    lib.seccomp_load.argtypes = [ct.c_void_p]
    lib.seccomp_release.argtypes = [ct.c_void_p]
    ctx = lib.seccomp_init(0x7FFF0000)
    if not ctx:
        raise RuntimeError("seccomp initialization failed")
    try:
        def deny(name, reason=errno.EPERM, predicate=None):
            number = lib.seccomp_syscall_resolve_name(name.encode())
            test = ct.byref(predicate) if predicate is not None else None
            if number < 0 or lib.seccomp_rule_add_array(ctx, 0x50000 | reason, number, int(test is not None), test):
                raise RuntimeError("seccomp rule failed for " + name)
        for name in """
            fork vfork execve execveat setsid setpgid unshare setns
            socket socketpair connect bind listen accept accept4
            ptrace process_vm_readv process_vm_writev pidfd_getfd kill
            bpf mount umount2 pivot_root chroot open_by_handle_at
            io_uring_setup io_uring_enter io_uring_register
            chmod fchmod fchmodat chown fchown lchown fchownat
            setxattr lsetxattr fsetxattr removexattr lremovexattr fremovexattr
            utime utimes utimensat futimesat
        """.split():
            deny(name)
        deny("clone3", errno.ENOSYS)
        deny("clone", predicate=Arg(0, 7, 0x10000, 0))  # (flags & CLONE_THREAD) == 0
        if lib.seccomp_load(ctx) != 0:
            raise RuntimeError("seccomp load failed")
    finally:
        lib.seccomp_release(ctx)


def prepare():
    checked(LIBC.prctl(1, signal.SIGKILL, 0, 0, 0))  # parent death
    checked(LIBC.prctl(38, 1, 0, 0, 0))  # no_new_privs
    seccomp()
    exact = [(ROOT, LIST)]
    exact += [(ROOT / name, READ) for name in SPEC["files"]]
    exact += [(ROOT / name, WRITE | TRUNCATE) for name in SPEC["outputs"]]
    startup = [("/proc/self/task", LIST)]
    if SPEC["script"] != "probe":
        # FreeCAD's local runtime resources and dependency search paths.
        prefix = Path(sys.executable).resolve().parents[1]
        site = prefix / "lib" / f"python{sys.version_info.major}.{sys.version_info.minor}" / "site-packages"
        if site.is_dir():
            sys.path.append(str(site))
        startup.append((prefix, READ | LIST))
    for directory in ["/usr/lib/x86_64-linux-gnu", "/usr/share/locale", "/sys/devices/system/cpu", "/etc/fonts",
                      *SPEC["libs"], *sys.path]:
        if directory and Path(directory).is_dir():
            startup.append((directory, READ | LIST))
    for source in ["/etc/ld.so.cache", "/etc/localtime", "/dev/urandom", "/dev/null",
                   "/proc/cpuinfo", "/proc/self/status", "/proc/self/maps"]:
        if Path(source).exists():
            startup.append((source, READ))
    landlock(startup + exact)
    if SPEC["script"] != "probe":
        sys.path[:0] = SPEC["libs"]
        # FreeCAD's initialization writes and removes names in __main__.
        sys.modules["study_bootstrap"] = sys.modules["__main__"]
        sys.modules["__main__"] = types.ModuleType("__main__")
        import FreeCAD, Part, MeshPart
    init_threads = len(os.listdir("/proc/self/task"))
    abi = landlock(exact)
    if os.getppid() == 1:
        raise RuntimeError("lost supervisor")
    return dict(pid=os.getpid(), seccomp=True, landlock=abi, init_threads=init_threads,
                cap_mib=resource.getrlimit(resource.RLIMIT_AS)[1] >> 20,
                cpu_seconds=resource.getrlimit(resource.RLIMIT_CPU)[1],
                file_bytes=resource.getrlimit(resource.RLIMIT_FSIZE)[1],
                python=sys.version.split()[0])


def probe():
    """Only fixed diagnostics. No CAD imports and no input-dependent commands."""
    mode = SPEC["probe"]
    if mode == "timeout":
        time.sleep(30)
    elif mode == "overflow":
        os.write(1, b"!" * (128 << 10))
    elif mode == "memory":
        mmap.mmap(-1, CAP + 4096)
    elif mode == "partial":
        Path("probe.json").write_bytes(b'{"incomplete":')
    elif mode == "limits":
        results = {}
        def denied(key, fn, *args):
            try:
                fn(*args)
            except OSError as exc:
                results[key] = exc.errno
                return
            raise RuntimeError(key + " unexpectedly permitted")

        # Exercise the OS directly, before the supplemental Python audit hook.
        denied("input_write", os.open, "test.json", os.O_WRONLY | os.O_TRUNC)
        denied("outside_read", os.open, "/proc/self/status", os.O_RDONLY)
        denied("outside_write", os.open, "../deny", os.O_WRONLY | os.O_CREAT)
        denied("extra_output", os.open, "extra", os.O_WRONLY | os.O_CREAT)
        denied("link", os.symlink, "test.json", "redirect")
        denied("unlink", os.unlink, "test.json")
        denied("exec", os.execv, "/does-not-exist", ["probe"])
        denied("memory", mmap.mmap, -1, CAP + 4096)
        try:
            pid = os.fork()
        except OSError as exc:
            results["fork"] = exc.errno
        else:
            if pid == 0:
                os._exit(79)
            os.waitpid(pid, 0)
            raise RuntimeError("fork unexpectedly permitted")
        fd = os.open("probe.json", os.O_WRONLY)
        try:
            denied("file_size", os.pwrite, fd, b"!", MAX_FILE)
        finally:
            os.close(fd)
        results["input"] = json.loads(Path("test.json").read_bytes())
        Path("probe.json").write_text(json.dumps(results), encoding="utf-8")
    else:
        raise ValueError("unknown probe")


def run(events):
    """The x-mode adapter consumes our own empty, inode-pinned reservations once."""
    sources = {str(ROOT / name): h for name, h in SPEC["files"].items() if name.endswith(".py")}
    allowed = {"sys", "os", "json", "math", "re", "operator", "hashlib", "pathlib",
               "time", "itertools", "FreeCAD", "Part", "MeshPart", "engine", "language"}
    pending = {ROOT / n: (ROOT / n).lstat() for n in SPEC["outputs"]}
    compiled = set()
    original_open, original_import = Path.open, builtins.__import__

    def reject(what):
        events.append([what, "deny", False])
        raise PermissionError(what)

    def consume(path, mode="r", *args, **kwargs):
        if mode != "x":
            return original_open(path, mode, *args, **kwargs)
        target = path.absolute()
        prior = pending.pop(target, None)
        if prior is None or prior.st_size:
            reject("not an unused output reservation")
        def opener(name, flags):
            fd = os.open(name, (flags & ~(os.O_EXCL | os.O_CREAT)) | os.O_NOFOLLOW)
            current = os.fstat(fd)
            if current.st_size or not os.path.samestat(prior, current):
                os.close(fd)
                reject("output inode changed")
            return fd
        return io.open(path, mode, *args, opener=opener, **kwargs)

    def audit(event, args):
        if event == "open":
            if isinstance(args[0], int):
                reject("descriptor")
            p = Path(os.fsdecode(args[0])).absolute()
            writing = bool(args[2] & (os.O_WRONLY | os.O_RDWR | os.O_CREAT | os.O_TRUNC | os.O_APPEND))
            ok = p.parent == ROOT and p.name in (SPEC["outputs"] if writing else SPEC["files"])
            events.append([p.name, "write" if writing else "read", ok])
            if not ok:
                reject(p.name)
        elif event in ("os.scandir", "os.listdir"):
            if not args[0] or Path(args[0]).absolute() != ROOT:
                reject(event)
        elif event == "compile":
            raw, filename = args
            if filename not in sources or hashlib.sha256(raw).hexdigest() != sources[filename]:
                reject(event)
        elif event == "exec":
            if id(args[0]) not in compiled:
                reject(event)
            compiled.remove(id(args[0]))
        elif event.startswith(("socket.", "os.", "subprocess.", "ctypes.", "shutil.")) or event == "import":
            reject(event)

    def limited(name, globals=None, locals=None, fromlist=(), level=0):
        if globals and globals.get("__file__") in sources and (level or name not in allowed):
            reject("import " + name)
        return original_import(name, globals, locals, fromlist, level)

    sys.path[:] = []
    Path.open = consume
    builtins.__import__ = limited
    sys.addaudithook(audit)
    if SPEC["probe"] == "audit":
        Path("unlisted").read_bytes()
    script = "selftest.py" if SPEC["probe"] == "routine" else SPEC["script"]
    before = {"selftest.py": ["language.py"], "worker.py": ["engine.py", "language.py"]}
    for name in [*before.get(script, []), script]:
        path = ROOT / name
        target = "__main__" if name == script else path.stem
        mod = types.ModuleType(target)
        mod.__file__ = str(path)
        if target != "__main__":
            sys.modules[target] = mod
        code = compile(path.read_bytes(), str(path), "exec", dont_inherit=True)
        compiled.add(id(code))
        exec(code, mod.__dict__)


with open("access.json", "x", encoding="utf-8") as access, open("limits.json", "x", encoding="utf-8") as limits:
    events = []
    try:
        json.dump(prepare(), limits)
        limits.flush()
        if SPEC["script"] == "probe" and SPEC["probe"] not in ("audit", "routine"):
            events.append(["probe", "fixed", True])
            probe()
        else:
            run(events)
    except BaseException as exc:
        print(type(exc).__name__, str(exc)[:512], file=sys.stderr)
        raise SystemExit(74)
    finally:
        json.dump(events, access)
