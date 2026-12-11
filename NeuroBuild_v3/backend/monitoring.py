"""Measured host and local model telemetry."""

from __future__ import annotations

from collections import deque
import csv
from math import isfinite
import os
import subprocess
from threading import Event, Lock, Thread
from time import monotonic

from fastapi import APIRouter
import psutil

from backend.model_gateway import gateway
from backend.store import now, runtime_dir


router = APIRouter(prefix="/api", tags=["monitoring"])
SAMPLE_SECONDS = 3
HISTORY_POINTS = 80
MIB = 1_048_576
lock = Lock()
stopping = Event()
sampler: Thread | None = None
started = monotonic()
history: deque[dict] = deque(maxlen=HISTORY_POINTS)
inventory = ((None, None), (None, None))
GPU_FIELDS = ("gpu_percent", "gpu_memory_used", "gpu_memory_total", "gpu_temperature", "gpu_power")
sample: dict = dict.fromkeys(("timestamp", "cpu_percent", "ram_used", "ram_total", "disk_used", "disk_total", *GPU_FIELDS))


def initialize() -> None:
    global sampler, started, inventory
    if sampler is not None and sampler.is_alive():
        return
    started = monotonic()
    stopping.clear()
    with lock:
        history.clear()
        sample.update(dict.fromkeys(sample))
        inventory = ((None, None), (None, None))
    sampler = Thread(target=sample_loop, name="neurobuild-monitoring", daemon=True)
    sampler.start()


def shutdown() -> None:
    stopping.set()
    if sampler is not None:
        sampler.join(timeout=4)


def numeric(value: str) -> float | None:
    try:
        parsed = float(value.strip())
    except ValueError:
        return None
    return parsed if isfinite(parsed) and parsed >= 0 else None


def gpu_metrics() -> dict:
    fields = "utilization.gpu,memory.used,memory.total,temperature.gpu,power.draw"
    index = os.getenv("NEUROBUILD_GPU_INDEX", "0").strip()
    if not index.isdecimal():
        return dict.fromkeys(GPU_FIELDS)
    try:
        completed = subprocess.run(
            ["nvidia-smi", f"--id={index}", f"--query-gpu={fields}", "--format=csv,noheader,nounits"],
            capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=2,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0), check=True,
        )
        values = next(csv.reader(completed.stdout.splitlines()))
        if len(values) != len(GPU_FIELDS):
            return dict.fromkeys(GPU_FIELDS)
        result = dict(zip(GPU_FIELDS, map(numeric, values)))
        for field in ("gpu_memory_used", "gpu_memory_total"):
            if result[field] is not None:
                result[field] = round(result[field] * MIB)
        return result
    except (OSError, subprocess.SubprocessError, StopIteration, csv.Error):
        return dict.fromkeys(GPU_FIELDS)


def system_metrics(cpu_percent: float | None) -> dict:
    try:
        memory = psutil.virtual_memory()
        ram_used, ram_total = memory.total - memory.available, memory.total
    except (OSError, RuntimeError):
        ram_used, ram_total = None, None
    try:
        disk = psutil.disk_usage(str(runtime_dir()))
        disk_used, disk_total = disk.used, disk.total
    except (OSError, RuntimeError):
        disk_used, disk_total = None, None
    return {
        "timestamp": now(), "cpu_percent": cpu_percent,
        "ram_used": ram_used, "ram_total": ram_total,
        "disk_used": disk_used, "disk_total": disk_total, **gpu_metrics(),
    }


def sample_loop() -> None:
    global inventory
    warm = False
    while not stopping.is_set():
        tick = monotonic()
        try:
            cpu = psutil.cpu_percent(interval=None)
        except (OSError, RuntimeError):
            cpu = None
        measured = system_metrics(cpu if warm else None)
        warm = cpu is not None
        with lock:
            sample.update(measured)
            history.append({
                "timestamp": measured["timestamp"],
                "cpu_percent": measured["cpu_percent"],
                "gpu_percent": measured["gpu_percent"],
                "ram_percent": round(measured["ram_used"] * 100 / measured["ram_total"], 1)
                if measured["ram_total"] else None,
            })
        models = gateway.inventory()
        with lock:
            inventory = models
        stopping.wait(timeout=max(0, SAMPLE_SECONDS - (monotonic() - tick)))


@router.get("/monitoring")
def monitoring() -> dict:
    with lock:
        measurements = dict(sample)
        trace = list(history)
        current_inventory = inventory
    return {
        **measurements,
        "timestamp": measurements["timestamp"] or now(),
        "uptime_seconds": int(monotonic() - started),
        "status": "running",
        "models": gateway.models(current_inventory),
        "history": trace,
    }
