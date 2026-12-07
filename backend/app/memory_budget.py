"""Physical RAM and container headroom for image-worker scheduling."""

from __future__ import annotations

import ctypes
import os
import threading
import time
from dataclasses import dataclass
from pathlib import Path

GIB = 1024 ** 3


@dataclass(frozen=True)
class MemoryBudget:
    total: int | None = None
    available: int | None = None

    @property
    def compact(self) -> bool:
        return self.total is None or self.total <= 32 * GIB

    @property
    def pressured(self) -> bool:
        return self.available is not None and self.available < min(6 * GIB, (self.total or 32 * GIB) // 5)

    @property
    def critical(self) -> bool:
        return self.available is not None and self.available < min(2 * GIB, (self.total or 32 * GIB) // 10)


def _linux_host_memory() -> MemoryBudget:
    meminfo = {}
    for line in Path("/proc/meminfo").read_text().splitlines():
        key, _, value = line.partition(":")
        if key in {"MemTotal", "MemAvailable"}:
            meminfo[key] = int(value.split()[0]) * 1024
    return MemoryBudget(meminfo.get("MemTotal"), meminfo.get("MemAvailable"))


def _cgroup_memory(root: Path, self_cgroup: str) -> list[MemoryBudget]:
    budgets = []
    for line in self_cgroup.splitlines():
        _, controllers, relative = line.split(":", 2)
        if controllers and "memory" not in controllers.split(","):
            continue
        base = root / "memory" if controllers else root
        # Container mounts can expose either the whole hierarchy or just the
        # current group. Include parent limits in both layouts.
        group = base / relative.lstrip("/")
        if not group.is_relative_to(base) or ".." in group.parts:
            group = base
        current_file, limit_file = (
            ("memory.usage_in_bytes", "memory.limit_in_bytes") if controllers
            else ("memory.current", "memory.max")
        )
        for candidate in (group, *group.parents):
            if not candidate.is_relative_to(base):
                break
            try:
                limit = int((candidate / limit_file).read_text().strip())
                if not 0 < limit < 1 << 60:
                    continue
                current = int((candidate / current_file).read_text().strip())
            except (OSError, ValueError):
                continue
            try:
                stats = dict(line.split() for line in (candidate / "memory.stat").read_text().splitlines())
                inactive = int(stats.get("total_inactive_file", stats.get("inactive_file", 0)))
            except (OSError, ValueError):
                inactive = 0
            budgets.append(MemoryBudget(limit, max(0, min(limit, limit - current + inactive))))
    return budgets


def _windows_memory() -> MemoryBudget:
    class MemoryStatus(ctypes.Structure):
        _fields_ = [("length", ctypes.c_uint32), ("load", ctypes.c_uint32),
                    ("total", ctypes.c_ulonglong), ("available", ctypes.c_ulonglong),
                    ("total_page", ctypes.c_ulonglong), ("available_page", ctypes.c_ulonglong),
                    ("total_virtual", ctypes.c_ulonglong), ("available_virtual", ctypes.c_ulonglong),
                    ("available_extended", ctypes.c_ulonglong)]

    status = MemoryStatus()
    status.length = ctypes.sizeof(status)
    if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(status)):
        return MemoryBudget(status.total, status.available)
    return MemoryBudget()


def _read_memory() -> MemoryBudget:
    if os.name == "nt":
        return _windows_memory()
    try:
        host = _linux_host_memory()
    except (OSError, ValueError):
        host = MemoryBudget()
    try:
        limits = _cgroup_memory(Path("/sys/fs/cgroup"), Path("/proc/self/cgroup").read_text())
    except (OSError, ValueError):
        limits = []
    measures = [host, *limits]
    total = min((item.total for item in measures if item.total is not None), default=None)
    available = min((item.available for item in measures if item.available is not None), default=None)
    return MemoryBudget(total, available)


_lock = threading.Lock()
_sample = MemoryBudget()
_expires = 0.0


def get_memory_budget() -> MemoryBudget:
    """Share a short-lived sample among viewers and background workers."""
    global _sample, _expires
    with _lock:
        now = time.monotonic()
        if now >= _expires:
            _sample = _read_memory()
            _expires = now + 1
        return _sample
