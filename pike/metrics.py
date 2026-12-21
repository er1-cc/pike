"""System metrics for pike, collected with psutil."""

from __future__ import annotations

import getpass
import os
import platform
import socket
import time
from collections import deque
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Mapping, Sequence

import psutil

HISTORY_KEYS = ("cpu", "mem", "net_down", "net_up")
HISTORY_SIZE = 40


@dataclass(frozen=True)
class Snapshot:
    """One point-in-time view of the machine."""

    timestamp: float
    cpu_percent: float
    cpu_per_core: tuple[float, ...]
    cpu_freq_mhz: float | None
    cpu_temp_c: float | None
    load_avg: tuple[float, float, float]
    mem_percent: float
    mem_used: int
    mem_total: int
    swap_percent: float
    swap_used: int
    swap_total: int
    disk_percent: float
    disk_used: int
    disk_total: int
    disk_mount: str
    net_up_bps: float
    net_down_bps: float
    uptime_seconds: float
    process_count: int
    hostname: str
    user: str
    os_name: str
    kernel: str
    cpu_model: str
    desktop: str
    session_type: str

    @property
    def core_count(self) -> int:
        return len(self.cpu_per_core) or (os.cpu_count() or 1)


def _username() -> str:
    try:
        return getpass.getuser() or "user"
    except Exception:
        return os.environ.get("USER") or "user"


def _os_name() -> str:
    try:
        for line in Path("/etc/os-release").read_text(encoding="utf-8").splitlines():
            if line.startswith("PRETTY_NAME="):
                value = line.split("=", 1)[1].strip()
                if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
                    value = value[1:-1]
                if value:
                    return value
    except OSError:
        pass
    return f"{platform.system()} {platform.release()}".strip() or "Linux"


def _cpu_model() -> str:
    model = ""
    try:
        for line in Path("/proc/cpuinfo").read_text(encoding="utf-8", errors="replace").splitlines():
            if line.lower().startswith("model name"):
                model = line.split(":", 1)[1].strip()
                break
    except OSError:
        pass
    if not model:
        model = platform.processor() or "Unknown CPU"
    for marker in ("(R)", "(TM)", "(tm)", "(r)"):
        model = model.replace(marker, "")
    return " ".join(model.split())


def _desktop_name() -> str:
    raw = os.environ.get("XDG_CURRENT_DESKTOP", "").strip()
    if not raw:
        return ""
    name = raw.split(":")[0].strip()
    if name and name.islower():
        name = name.capitalize()
    return name


def _static_info() -> dict[str, str]:
    return {
        "hostname": socket.gethostname() or "localhost",
        "user": _username(),
        "os_name": _os_name(),
        "kernel": platform.release() or "unknown",
        "cpu_model": _cpu_model(),
        "desktop": _desktop_name(),
        "session_type": os.environ.get("XDG_SESSION_TYPE", "").strip().lower(),
    }


def _safe_float(func: Any, default: float = 0.0) -> float:
    try:
        value = func()
        return float(value) if value is not None else default
    except Exception:
        return default


def _read_cpu_temp() -> float | None:
    try:
        sensors = psutil.sensors_temperatures(fahrenheit=False)
    except Exception:
        return None
    if not sensors:
        return None

    preferred = ("coretemp", "k10temp", "zenpower", "cpu_thermal", "cpu-thermal", "acpitz")
    keys = [key for key in preferred if key in sensors]
    keys.extend(key for key in sensors if key not in keys)

    for key in keys:
        entries = sensors.get(key) or []
        for entry in entries:
            current = getattr(entry, "current", None)
            if current is not None and 0 < float(current) < 150:
                return round(float(current), 1)
    return None


def _read_cpu_freq() -> float | None:
    try:
        freq = psutil.cpu_freq()
    except Exception:
        return None
    if freq is None:
        return None
    current = getattr(freq, "current", None)
    if current and current > 0:
        return float(current)
    return None


class MetricsCollector:
    """Collects snapshots and keeps a short history for sparklines."""

    def __init__(self, history_size: int = HISTORY_SIZE) -> None:
        self.history: dict[str, deque[float]] = {
            key: deque([0.0] * history_size, maxlen=history_size) for key in HISTORY_KEYS
        }
        self.info = _static_info()
        self._disk_cache: tuple[float, float, int, int] | None = None
        self._last_net: Any = None
        self._last_net_time: float | None = None
        try:
            psutil.cpu_percent(interval=None)
            psutil.cpu_percent(percpu=True, interval=None)
        except Exception:
            pass
        try:
            self._last_net = psutil.net_io_counters()
            self._last_net_time = time.monotonic()
        except Exception:
            self._last_net = None
            self._last_net_time = None

    def _disk(self, now: float) -> tuple[float, int, int, int]:
        """Disk usage is cached for a few seconds because it can be slow on some disks."""
        if self._disk_cache is not None and now - self._disk_cache[0] < 5.0:
            return self._disk_cache[1:]
        try:
            usage = psutil.disk_usage("/")
            result = (float(usage.percent), int(usage.used), int(usage.total), 0)
        except Exception:
            result = (0.0, 0, 0, 0)
        self._disk_cache = (now, *result)
        return result

    def sample(self) -> Snapshot:
        now = time.monotonic()

        cpu = min(100.0, max(0.0, _safe_float(lambda: psutil.cpu_percent(interval=None))))
        try:
            per_core = tuple(
                min(100.0, max(0.0, float(v)))
                for v in psutil.cpu_percent(percpu=True, interval=None)
            )
        except Exception:
            per_core = ()
        if not per_core:
            per_core = (cpu,)

        try:
            memory = psutil.virtual_memory()
            mem_percent, mem_used, mem_total = (
                float(memory.percent),
                int(memory.used),
                int(memory.total),
            )
        except Exception:
            mem_percent, mem_used, mem_total = 0.0, 0, 0

        try:
            swap = psutil.swap_memory()
            swap_percent, swap_used, swap_total = (
                float(swap.percent),
                int(swap.used),
                int(swap.total),
            )
        except Exception:
            swap_percent, swap_used, swap_total = 0.0, 0, 0

        disk_percent, disk_used, disk_total, _ = self._disk(now)

        down_bps = up_bps = 0.0
        try:
            net = psutil.net_io_counters()
        except Exception:
            net = None
        if net is not None:
            if self._last_net is not None and self._last_net_time is not None:
                elapsed = now - self._last_net_time
                if elapsed > 0:
                    down_bps = max(0.0, (net.bytes_recv - self._last_net.bytes_recv) / elapsed)
                    up_bps = max(0.0, (net.bytes_sent - self._last_net.bytes_sent) / elapsed)
            self._last_net = net
            self._last_net_time = now

        try:
            load_avg = tuple(float(v) for v in os.getloadavg())
            if len(load_avg) != 3:
                load_avg = (0.0, 0.0, 0.0)
        except OSError:
            load_avg = (0.0, 0.0, 0.0)

        try:
            boot = float(psutil.boot_time())
            uptime = max(0.0, time.time() - boot)
        except Exception:
            uptime = 0.0

        try:
            process_count = len(psutil.pids())
        except Exception:
            process_count = 0

        self.history["cpu"].append(cpu)
        self.history["mem"].append(mem_percent)
        self.history["net_down"].append(down_bps)
        self.history["net_up"].append(up_bps)

        info = self.info
        return Snapshot(
            timestamp=time.time(),
            cpu_percent=cpu,
            cpu_per_core=per_core,
            cpu_freq_mhz=_read_cpu_freq(),
            cpu_temp_c=_read_cpu_temp(),
            load_avg=load_avg,  # type: ignore[arg-type]
            mem_percent=min(100.0, max(0.0, mem_percent)),
            mem_used=mem_used,
            mem_total=mem_total,
            swap_percent=min(100.0, max(0.0, swap_percent)),
            swap_used=swap_used,
            swap_total=swap_total,
            disk_percent=min(100.0, max(0.0, disk_percent)),
            disk_used=disk_used,
            disk_total=disk_total,
            disk_mount="/",
            net_up_bps=up_bps,
            net_down_bps=down_bps,
            uptime_seconds=uptime,
            process_count=process_count,
            hostname=info["hostname"],
            user=info["user"],
            os_name=info["os_name"],
            kernel=info["kernel"],
            cpu_model=info["cpu_model"],
            desktop=info["desktop"],
            session_type=info["session_type"],
        )


def history_view(history: Mapping[str, Sequence[float]], key: str) -> list[float]:
    """Return a plain list for a history key (empty list when missing)."""
    values = history.get(key)
    return list(values) if values else []
