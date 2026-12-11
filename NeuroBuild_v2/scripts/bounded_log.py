"""Drain child/native output without allowing a service log to grow indefinitely."""

import atexit
import os
import threading

LOG_LIMIT = 16 * 1024 * 1024
MARKER = b"\n[NeuroBuild log limit reached; further output discarded]\n"


class BoundedLogPipe:
    def __init__(self, destination, limit=LOG_LIMIT):
        if limit < len(MARKER):
            raise ValueError("Log limit must leave space for the truncation marker")
        self.destination = os.dup(destination.fileno())
        self.reader, self.writer = os.pipe()
        self.limit = limit
        self.thread = threading.Thread(target=self._drain, name="bounded-log", daemon=True)
        self.thread.start()

    def fileno(self):
        return self.writer

    def close_writer(self):
        if self.writer is not None:
            os.close(self.writer)
            self.writer = None

    def finish(self):
        self.close_writer()
        self.thread.join(timeout=2)

    def _drain(self):
        with os.fdopen(self.reader, "rb", buffering=0) as source, os.fdopen(self.destination, "ab", buffering=0) as output:
            remaining = max(0, self.limit - os.fstat(output.fileno()).st_size - len(MARKER))
            marked = os.fstat(output.fileno()).st_size > self.limit - len(MARKER)
            writable = True
            while chunk := source.read(65536):
                if not writable:
                    continue
                try:
                    keep = min(len(chunk), remaining)
                    if keep:
                        output.write(chunk[:keep])
                        remaining -= keep
                    if keep < len(chunk) and not marked:
                        output.write(MARKER)
                        marked = True
                except OSError:
                    # Disk failure must not block native work on a full pipe.
                    writable = False


def redirect_service_log(path):
    """Called inside the managed process, so its PID remains the service PID."""
    descriptor = os.open(path, os.O_WRONLY | os.O_APPEND | os.O_NOFOLLOW)
    with os.fdopen(descriptor, "ab", buffering=0) as output:
        pipe = BoundedLogPipe(output)
    previous = (os.dup(1), os.dup(2))
    os.dup2(pipe.fileno(), 1)
    os.dup2(pipe.fileno(), 2)
    pipe.close_writer()

    def finish():
        for descriptor, saved in zip((1, 2), previous):
            os.dup2(saved, descriptor)
            os.close(saved)
        pipe.finish()

    atexit.register(finish)
