"""Preserve the first failed NVML call without repeating or changing a query."""
import json
import os
import threading
import time

from paths_r import LAB
import device
import local

FAILURE = 'nvml-failure.json'


def _persist(folder, record):
    local.safe(folder, True, True)
    data = json.dumps(record, allow_nan=False, separators=(',', ':')).encode() + b'\n'
    directory = os.open(folder, os.O_DIRECTORY | os.O_RDONLY | os.O_NOFOLLOW)
    try:
        fd = os.open(FAILURE, os.O_CREAT | os.O_EXCL | os.O_WRONLY | os.O_NOFOLLOW,
                     0o600, dir_fd=directory)
        with os.fdopen(fd, 'wb') as stream:
            stream.write(data)
            stream.flush()
            os.fsync(fd)
        os.fsync(directory)
    finally:
        os.close(directory)


class Inventory(device.Inventory):
    """Keep device.Inventory's enumeration, metrics, PID checks and stop policy."""

    def __init__(self, out, phase):
        device.require(out.is_relative_to(LAB) and '..' not in out.parts, 'outside recovery')
        self.out = local.safe(out, True, True)
        self.phase = phase
        self.failure = None
        self._first = threading.Lock()
        # The supervisor and monitor can both sample during cleanup. Metadata
        # belongs only to one read on one thread and is never taken from a cache.
        self._cursor = threading.local()
        super().__init__()

    def read(self, own):
        self._cursor.index = self._cursor.uuid = None
        try:
            return super().read(own)
        finally:
            self._cursor.index = self._cursor.uuid = None

    def _record(self, name, code, exception=None):
        with self._first:
            if self.failure is not None:
                return
            wall, mono = time.time_ns(), time.monotonic_ns()
            phase = self.phase() if callable(self.phase) else self.phase
            self.failure = dict(function=name, code=code, exception=exception,
                                index=getattr(self._cursor, 'index', None),
                                uuid=getattr(self._cursor, 'uuid', None),
                                phase=phase, wall_ns=wall, mono_ns=mono)
            _persist(self.out, self.failure)

    def call(self, name, *args):
        if name == 'nvmlDeviceGetHandleByIndex_v2':
            self._cursor.index = int(args[0].value)
            self._cursor.uuid = None
        try:
            code = getattr(self.lib, name)(*args)
        except Exception as exc:
            self._record(name, None, type(exc).__name__)
            raise
        if code != 0:
            self._record(name, code)
            raise device.Stop('device_query_error')
        if name == 'nvmlDeviceGetUUID':
            self._cursor.uuid = args[1].value.decode('ascii') or None
