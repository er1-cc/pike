"""Small formatting helpers shared by the widgets and the tests."""

from __future__ import annotations

from datetime import datetime

from .config import Config


def ascii_only(text: str) -> str:
    """Replace characters outside ASCII so ASCII widgets stay pure ASCII."""
    return text.encode("ascii", "replace").decode("ascii")


def format_rate(bytes_per_second: float) -> str:
    """Format a network rate such as '1.2 MB/s' or '84 KB/s'."""
    value = max(0.0, float(bytes_per_second))
    units = ("B/s", "KB/s", "MB/s", "GB/s", "TB/s")
    index = 0
    while value >= 1024 and index < len(units) - 1:
        value /= 1024
        index += 1
    if index == 0:
        return f"{value:.0f} B/s"
    if value >= 100:
        return f"{value:.0f} {units[index]}"
    return f"{value:.1f} {units[index]}"


def format_uptime(seconds: float) -> str:
    """Format uptime in a short form: '3d 4h 12m', '4h 12m', '12m' or '<1m'."""
    total = int(max(0, seconds))
    days, rest = divmod(total, 86400)
    hours, rest = divmod(rest, 3600)
    minutes = rest // 60
    if days:
        return f"{days}d {hours}h {minutes}m"
    if hours:
        return f"{hours}h {minutes}m"
    if minutes:
        return f"{minutes}m"
    return "<1m"


def format_freq(mhz: float | None) -> str:
    """Format a CPU frequency in MHz as '3.9 GHz' or '800 MHz'."""
    if not mhz or mhz <= 0:
        return ""
    if mhz >= 1000:
        return f"{mhz / 1000:.1f} GHz"
    return f"{mhz:.0f} MHz"


def format_freq_ascii(mhz: float | None) -> str:
    """ASCII-only CPU frequency, for example '3.9GHz'."""
    return format_freq(mhz).replace(" ", "")


def format_gb(size_bytes: float, *, ascii_mode: bool = False) -> str:
    """Format one size in GB, for example '367 GB' or '367G'."""
    size_gb = max(0.0, float(size_bytes)) / (1024**3)
    decimals = 0 if size_gb >= 100 or size_gb == 0 else 1
    value = f"{size_gb:.{decimals}f}"
    if ascii_mode:
        return f"{value}G"
    return f"{value} GB"


def format_gb_pair(used_bytes: float, total_bytes: float, *, ascii_mode: bool = False) -> str:
    """Format used/total bytes as GB values, for example '6.8 / 31.2 GB'."""
    if total_bytes <= 0:
        return "none" if ascii_mode else "not set"
    used_gb = used_bytes / (1024**3)
    total_gb = total_bytes / (1024**3)
    decimals = 0 if total_gb >= 100 else 1
    used = f"{used_gb:.{decimals}f}"
    total = f"{total_gb:.{decimals}f}"
    if ascii_mode:
        return f"{used}/{total}G"
    return f"{used} / {total} GB"


def clock_parts(now: datetime, config: Config) -> tuple[str, str]:
    """Return (digits, meridiem). Digits are 'HH:MM' or 'HH:MM:SS'."""
    pattern = "%H:%M:%S" if config.show_seconds else "%H:%M"
    if config.time_format == "12h":
        return now.strftime(pattern.replace("%H", "%I")), now.strftime("%p")
    return now.strftime(pattern), ""


def auto_greeting(hour: int) -> str:
    """Time-of-day greeting used when the user has not set a custom one."""
    if 5 <= hour < 12:
        return "Good morning"
    if 12 <= hour < 18:
        return "Good afternoon"
    if 18 <= hour < 22:
        return "Good evening"
    return "Good night"
