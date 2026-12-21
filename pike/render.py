"""Pure Rich renderers for the pike widgets.

Two widget styles share one data model:
* "normal" - Unicode bars, block sparklines, bold colored labels
* "ascii"  - pure ASCII output: [####----] bars, ASCII sparklines, ASCII clock art
"""

from __future__ import annotations

from datetime import datetime
from typing import Mapping, Sequence

from rich.text import Text

from .ascii_art import big_time
from .config import DEFAULT_ALERT_CRITICAL, DEFAULT_ALERT_WARNING, Config
from .formatting import (
    ascii_only,
    auto_greeting,
    clock_parts,
    format_freq,
    format_freq_ascii,
    format_gb,
    format_gb_pair,
    format_rate,
    format_uptime,
)
from .metrics import Snapshot
from .themes import Palette

BLOCKS = "▁▂▃▄▅▆▇█"
ASCII_SPARKS = " .:-=+*#%@"


# ---------------------------------------------------------------------------
# small helpers
# ---------------------------------------------------------------------------


def _bold(color: str) -> str:
    return f"bold {color}"


def _clamp_pct(value: float) -> float:
    return max(0.0, min(100.0, float(value)))


def _level(pal: Palette, pct: float, config: Config | None = None) -> str:
    if config is not None:
        warning, critical = config.alert_levels
    else:
        warning, critical = DEFAULT_ALERT_WARNING, DEFAULT_ALERT_CRITICAL
    if pct >= critical:
        return pal.error
    if pct >= warning:
        return pal.warning
    return pal.success


def _temp_color(pal: Palette, temp_c: float) -> str:
    if temp_c >= 90:
        return pal.error
    if temp_c >= 80:
        return pal.warning
    return pal.success


def _truncate(text: str, limit: int, ellipsis: str = "…") -> str:
    if limit <= 0:
        return ""
    if len(text) <= limit:
        return text
    if limit <= len(ellipsis):
        return ellipsis[:limit]
    return text[: limit - len(ellipsis)].rstrip() + ellipsis


def _join(lines: Sequence[Text]) -> Text:
    out = Text()
    for index, line in enumerate(lines):
        if index:
            out.append("\n")
        out.append_text(line)
    return out


def _header(
    label: str,
    right: Text,
    width: int,
    label_style: str,
    *,
    ascii_mode: bool = False,
) -> Text:
    ellipsis = "..." if ascii_mode else "…"
    right_len = len(right.plain)
    max_label = max(0, width - right_len - 1)
    left = _truncate(label, max_label, ellipsis)
    gap = max(1, width - len(left) - right_len)
    line = Text()
    line.append(left, style=label_style)
    line.append(" " * gap)
    line.append_text(right)
    return line


def _bar(
    ratio: float,
    width: int,
    fill_color: str,
    track_color: str,
    *,
    ascii_mode: bool = False,
    bracket_style: str = "",
) -> Text:
    ratio = max(0.0, min(1.0, float(ratio)))
    width = max(1, int(width))
    filled = int(round(ratio * width))
    if ratio > 0 and filled == 0:
        filled = 1
    filled = min(width, filled)
    if ascii_mode:
        return Text.assemble(
            ("[", bracket_style),
            ("#" * filled, fill_color),
            ("-" * (width - filled), track_color),
            ("]", bracket_style),
        )
    return Text.assemble(
        ("█" * filled, fill_color),
        ("░" * (width - filled), track_color),
    )


def _spark(
    values: Sequence[float],
    length: int,
    color: str,
    *,
    ascii_mode: bool = False,
) -> Text:
    length = max(1, int(length))
    vals = [max(0.0, float(v)) for v in list(values)[-length:]]
    glyphs = ASCII_SPARKS if ascii_mode else BLOCKS
    top = max(vals) if vals else 0.0
    if top <= 0:
        top = 1.0
    chars = [" "] * (length - len(vals))
    for value in vals:
        level = max(0.0, min(1.0, value / top))
        chars.append(glyphs[int(round(level * (len(glyphs) - 1)))])
    return Text("".join(chars), style=color)


def _fit(width: int, base: int, min_bar: int, suffix: str) -> tuple[int, str]:
    """Pick a bar width and drop the suffix when the line would not fit."""
    usable = width - 1 - base
    if suffix and min_bar + len(suffix) > usable:
        suffix = ""
    return max(min_bar, min(26, usable - len(suffix))), suffix


# ---------------------------------------------------------------------------
# clock widget
# ---------------------------------------------------------------------------


def greeting_parts(config: Config, user: str, now: datetime) -> tuple[str, str]:
    greeting = config.greeting.strip() or auto_greeting(now.hour)
    name = config.display_name.strip() or user.strip()
    return greeting, name


def render_greeting(config: Config, pal: Palette, now: datetime, user: str) -> Text:
    greeting, name = greeting_parts(config, user, now)
    if config.widget_style == "ascii":
        value = f"{greeting}, {name}" if name else greeting
        return Text.assemble(
            ("greeting.. ", pal.muted),
            (ascii_only(value), _bold(pal.accent)),
        )
    out = Text()
    out.append(greeting, style=_bold(pal.accent))
    if name:
        out.append(", ", style=pal.muted)
        out.append(name, style=_bold(pal.accent))
    return out


def render_date(config: Config, pal: Palette, now: datetime) -> Text:
    if not config.show_date:
        return Text("")
    if config.widget_style == "ascii":
        return Text.assemble(
            ("date...... ", pal.muted),
            (now.strftime("%a %d %b %Y"), pal.foreground),
        )
    return Text.assemble(
        (now.strftime("%A"), _bold(pal.accent)),
        (", ", pal.muted),
        (now.strftime("%d %B %Y"), pal.foreground),
    )


def render_clock_ascii(
    config: Config, pal: Palette, now: datetime, width: int | None = None
) -> Text:
    """Big banner clock built from '#' glyphs, plus seconds and AM/PM.

    On cards too narrow for the banner, fall back to a plain ASCII time line so
    the art never wraps into broken rows.
    """
    digits, meridiem = clock_parts(now, config)
    rows = big_time(digits[:5])
    suffix = ""
    if meridiem:
        suffix += f"  {ascii_only(meridiem)}"
    if config.show_seconds:
        suffix += f"  :{now.strftime('%S')}"
    art_width = len(rows[-1].rstrip())
    if width is not None:
        if art_width > width:
            out = Text(digits, style=_bold(pal.primary))
            if meridiem:
                out.append(f" {ascii_only(meridiem)}", style=_bold(pal.accent))
            return out
        if art_width + len(suffix) > width:
            suffix = ""
    out = Text()
    for row in rows[:-1]:
        out.append(row + "\n", style=_bold(pal.primary))
    out.append(rows[-1].rstrip(), style=_bold(pal.primary))
    if suffix:
        out.append(suffix, style=_bold(pal.accent))
    return out


# ---------------------------------------------------------------------------
# resources widget
# ---------------------------------------------------------------------------


def _meta_items(snap: Snapshot) -> list[str]:
    items: list[str] = []
    freq = format_freq(snap.cpu_freq_mhz)
    if freq:
        items.append(freq)
    if snap.cpu_temp_c is not None:
        items.append(f"{snap.cpu_temp_c:.0f}°C")
    items.append(f"{snap.core_count} cores")
    return items


def _meta_parts(snap: Snapshot, pal: Palette) -> Text:
    return Text(" · ".join(_meta_items(snap)), style=pal.muted)


def _stat_line(
    label: str, pct: float, right: Text, pal: Palette, bar_cells: int, width: int, config: Config
) -> Text:
    pct = _clamp_pct(pct)
    color = _level(pal, pct, config)
    line = Text()
    line.append(f"{label:<9}", style=_bold(pal.foreground))
    line.append(f"{pct:>3.0f}%", style=_bold(color))
    line.append("  ")
    line.append_text(_bar(pct / 100.0, bar_cells, color, pal.track))
    if right.plain and 15 + bar_cells + 2 + len(right.plain) <= width:
        line.append("  ")
        line.append_text(right)
    return line


def _compact_normal_line(
    label: str, pct: float, detail: str, pal: Palette, width: int, config: Config
) -> Text:
    pct = _clamp_pct(pct)
    color = _level(pal, pct, config)
    bar_cells, suffix = _fit(width, 15, 6, f"  {detail}" if detail else "")
    line = Text()
    line.append(f"{label:<9}", style=_bold(pal.foreground))
    line.append(f"{pct:>3.0f}%", style=_bold(color))
    line.append("  ")
    line.append_text(_bar(pct / 100.0, bar_cells, color, pal.track))
    if suffix:
        line.append(suffix, style=pal.muted)
    return line


def _ascii_stat_line(
    label: str,
    pct: float,
    detail: str,
    pal: Palette,
    bar_cells: int,
    width: int | None = None,
    config: Config | None = None,
) -> Text:
    pct = _clamp_pct(pct)
    color = _level(pal, pct, config)
    line = Text()
    line.append(f"{label:<9}", style=_bold(pal.foreground))
    line.append_text(
        _bar(pct / 100.0, bar_cells, color, pal.track, ascii_mode=True, bracket_style=pal.muted)
    )
    line.append(f"  {pct:>3.0f}%", style=_bold(color))
    if detail:
        suffix = f"  {ascii_only(detail)}"
        # Drop the detail instead of letting the line wrap on narrow cards.
        if width is None or 9 + bar_cells + 2 + 6 + len(suffix) <= width:
            line.append(suffix, style=pal.muted)
    return line


def _compact_ascii_line(
    label: str, pct: float, detail: str, pal: Palette, width: int, config: Config
) -> Text:
    pct = _clamp_pct(pct)
    color = _level(pal, pct, config)
    bar_cells, suffix = _fit(width, 17, 6, f"  {ascii_only(detail)}" if detail else "")
    line = Text()
    line.append(f"{label:<9}", style=_bold(pal.foreground))
    line.append_text(
        _bar(pct / 100.0, bar_cells, color, pal.track, ascii_mode=True, bracket_style=pal.muted)
    )
    line.append(f"  {pct:>3.0f}%", style=_bold(color))
    if suffix:
        line.append(suffix, style=pal.muted)
    return line


def _net_right(snap: Snapshot, pal: Palette, *, ascii_mode: bool, short: bool = False) -> Text:
    if ascii_mode:
        down_label = "d " if short else "down "
        up_label = "u " if short else "up "
        return Text.assemble(
            (down_label, pal.muted),
            (format_rate(snap.net_down_bps), _bold(pal.accent)),
            ("  ", pal.muted),
            (up_label, pal.muted),
            (format_rate(snap.net_up_bps), _bold(pal.secondary)),
        )
    return Text.assemble(
        ("↓ ", _bold(pal.accent)),
        (format_rate(snap.net_down_bps), _bold(pal.accent)),
        ("   ", pal.muted),
        ("↑ ", _bold(pal.secondary)),
        (format_rate(snap.net_up_bps), _bold(pal.secondary)),
    )


def _net_header(snap: Snapshot, pal: Palette, width: int, *, ascii_mode: bool) -> Text:
    """Network heading with rates; shorten both sides on very narrow cards."""
    label = "network" if ascii_mode else "Network"
    right = _net_right(snap, pal, ascii_mode=ascii_mode)
    if width - len(right.plain) - 1 < len(label):
        if ascii_mode:
            label = "net"
            right = _net_right(snap, pal, ascii_mode=True, short=True)
        else:
            label = "Net"
    return _header(label, right, width, _bold(pal.foreground), ascii_mode=ascii_mode)


def render_resources(
    config: Config,
    pal: Palette,
    snap: Snapshot,
    history: Mapping[str, Sequence[float]],
    width: int,
) -> Text:
    """Render CPU, memory, swap, disk and network. `width` is the inner text width."""
    width = max(24, int(width))
    ascii_mode = config.widget_style == "ascii"
    hist = history or {}
    down_hist = list(hist.get("net_down") or ())
    up_hist = list(hist.get("net_up") or ())

    if ascii_mode:
        mem_detail = format_gb_pair(snap.mem_used, snap.mem_total, ascii_mode=True)
        swap_detail = format_gb_pair(snap.swap_used, snap.swap_total, ascii_mode=True)
        disk_detail = format_gb_pair(snap.disk_used, snap.disk_total, ascii_mode=True)
        if config.compact:
            return _join(
                [
                    _compact_ascii_line("cpu", snap.cpu_percent, "", pal, width, config),
                    _compact_ascii_line("mem", snap.mem_percent, mem_detail, pal, width, config),
                    _compact_ascii_line("swap", snap.swap_percent, swap_detail, pal, width, config),
                    _compact_ascii_line("disk", snap.disk_percent, disk_detail, pal, width, config),
                    _net_header(snap, pal, width, ascii_mode=True),
                ]
            )
        cpu_detail = f"{format_freq_ascii(snap.cpu_freq_mhz)} {snap.core_count}cores".strip()
        details = (cpu_detail, mem_detail, swap_detail, disk_detail)
        bar_cells = max(8, min(30, width - 19 - max(len(d) for d in details)))
        spark_w = max(1, width - 6)
        return _join(
            [
                _ascii_stat_line("cpu", snap.cpu_percent, cpu_detail, pal, bar_cells, width, config),
                _ascii_stat_line("mem", snap.mem_percent, mem_detail, pal, bar_cells, width, config),
                _ascii_stat_line("swap", snap.swap_percent, swap_detail, pal, bar_cells, width, config),
                _ascii_stat_line("disk", snap.disk_percent, disk_detail, pal, bar_cells, width, config),
                _net_header(snap, pal, width, ascii_mode=True),
                Text.assemble(("down  ", pal.muted), _spark(down_hist, spark_w, pal.accent, ascii_mode=True)),
                Text.assemble(("up    ", pal.muted), _spark(up_hist, spark_w, pal.secondary, ascii_mode=True)),
            ]
        )

    mem_detail = format_gb_pair(snap.mem_used, snap.mem_total)
    swap_detail = format_gb_pair(snap.swap_used, snap.swap_total)
    disk_detail = format_gb_pair(snap.disk_used, snap.disk_total)
    meta = _meta_parts(snap, pal)

    if config.compact:
        return _join(
            [
                _compact_normal_line("CPU", snap.cpu_percent, meta.plain, pal, width, config),
                _compact_normal_line("Memory", snap.mem_percent, mem_detail, pal, width, config),
                _compact_normal_line("Swap", snap.swap_percent, swap_detail, pal, width, config),
                _compact_normal_line("Disk /", snap.disk_percent, disk_detail, pal, width, config),
                Text(" "),
                _net_header(snap, pal, width, ascii_mode=False),
            ]
        )

    max_meta = max(0, width - 17 - 10)
    if len(meta.plain) > max_meta:
        # Drop whole trailing items ("4.2 GHz · 55°C · 4 cores") rather than cutting a unit in half.
        items = _meta_items(snap)
        meta = Text("", style=pal.muted)
        for count in range(len(items) - 1, 0, -1):
            candidate = " · ".join(items[:count])
            if len(candidate) <= max_meta:
                meta = Text(candidate, style=pal.muted)
                break
    details = (meta.plain, mem_detail, swap_detail, disk_detail)
    bar_cells = max(8, min(24, width - 17 - max(len(d) for d in details)))
    spark_w = max(1, width - 2)
    return _join(
        [
            _stat_line("CPU", snap.cpu_percent, meta, pal, bar_cells, width, config),
            _stat_line("Memory", snap.mem_percent, Text(mem_detail, style=pal.muted), pal, bar_cells, width, config),
            _stat_line("Swap", snap.swap_percent, Text(swap_detail, style=pal.muted), pal, bar_cells, width, config),
            _stat_line("Disk /", snap.disk_percent, Text(disk_detail, style=pal.muted), pal, bar_cells, width, config),
            _net_header(snap, pal, width, ascii_mode=False),
            Text.assemble(("↓ ", _bold(pal.accent)), _spark(down_hist, spark_w, pal.accent)),
            Text.assemble(("↑ ", _bold(pal.secondary)), _spark(up_hist, spark_w, pal.secondary)),
        ]
    )


# ---------------------------------------------------------------------------
# disk widget
# ---------------------------------------------------------------------------


def _disk_detail(pal: Palette, used: str, free: str, width: int, *, ascii_mode: bool) -> Text:
    """Pick the longest used/free detail line that fits in `width`."""
    value = _bold(pal.foreground)
    if ascii_mode:
        options = [
            (("used ", pal.muted), (used, value), ("  ", pal.muted), ("free ", pal.muted), (free, value)),
            ((used, value), ("  ", pal.muted), (free, value)),
            ((used, value),),
        ]
    else:
        options = [
            (("Used ", pal.muted), (used, value), ("  ·  ", pal.muted), ("Free ", pal.muted), (free, value)),
            ((used, value), ("  ·  ", pal.muted), (free, value)),
            ((used, value),),
        ]
    for parts in options:
        line = Text.assemble(*parts)
        if len(line.plain) <= width:
            return line
    return Text.assemble(*options[-1])


def render_disk(config: Config, pal: Palette, snap: Snapshot, width: int) -> Text:
    """Render disk usage for the filesystem mount. `width` is the inner text width."""
    width = max(24, int(width))
    ascii_mode = config.widget_style == "ascii"
    pct = _clamp_pct(snap.disk_percent)
    color = _level(pal, pct, config)
    mount = ascii_only(snap.disk_mount or "/") if ascii_mode else (snap.disk_mount or "/")
    label = f"disk {mount}" if ascii_mode else f"Disk {mount}"
    used = format_gb_pair(snap.disk_used, snap.disk_total, ascii_mode=ascii_mode)
    if snap.disk_total > 0:
        free = format_gb(snap.disk_total - snap.disk_used, ascii_mode=ascii_mode)
    else:
        free = "none" if ascii_mode else "not set"

    if config.compact:
        if ascii_mode:
            return _compact_ascii_line(label[:9], pct, used, pal, width, config)
        return _compact_normal_line(label[:9], pct, used, pal, width, config)

    header = _header(
        label,
        Text(f"{pct:>3.0f}%", style=_bold(color)),
        width,
        _bold(pal.foreground),
        ascii_mode=ascii_mode,
    )
    bar_cells = max(1, width - 2) if ascii_mode else width
    bar = _bar(
        pct / 100.0,
        bar_cells,
        color,
        pal.track,
        ascii_mode=ascii_mode,
        bracket_style=pal.muted,
    )
    return _join([header, bar, _disk_detail(pal, used, free, width, ascii_mode=ascii_mode)])


# ---------------------------------------------------------------------------
# network widget
# ---------------------------------------------------------------------------


def render_network(
    config: Config,
    pal: Palette,
    snap: Snapshot,
    history: Mapping[str, Sequence[float]],
    width: int,
) -> Text:
    """Render download/upload rates with sparklines. `width` is the inner text width."""
    width = max(24, int(width))
    ascii_mode = config.widget_style == "ascii"
    hist = history or {}
    down_hist = list(hist.get("net_down") or ())
    up_hist = list(hist.get("net_up") or ())

    if ascii_mode:
        right = _net_right(snap, pal, ascii_mode=True)
        if len(right.plain) + 2 > width:
            right = _net_right(snap, pal, ascii_mode=True, short=True)
        if config.compact:
            return _header("net", right, width, _bold(pal.foreground), ascii_mode=True)
        spark_w = max(1, width - 6)
        return _join(
            [
                _header("network", right, width, _bold(pal.foreground), ascii_mode=True),
                Text.assemble(("down  ", pal.muted), _spark(down_hist, spark_w, pal.accent, ascii_mode=True)),
                Text.assemble(("up    ", pal.muted), _spark(up_hist, spark_w, pal.secondary, ascii_mode=True)),
            ]
        )

    right = _net_right(snap, pal, ascii_mode=False)
    if config.compact:
        return _header("Network", right, width, _bold(pal.foreground))
    spark_w = max(1, width - 2)
    return _join(
        [
            _header("Network", right, width, _bold(pal.foreground)),
            Text.assemble(("↓ ", _bold(pal.accent)), _spark(down_hist, spark_w, pal.accent)),
            Text.assemble(("↑ ", _bold(pal.secondary)), _spark(up_hist, spark_w, pal.secondary)),
        ]
    )


# ---------------------------------------------------------------------------
# temperature widget
# ---------------------------------------------------------------------------


def render_temps(config: Config, pal: Palette, snap: Snapshot, width: int) -> Text:
    """Render sensor temperatures. `width` is the inner text width."""
    width = max(24, int(width))
    ascii_mode = config.widget_style == "ascii"
    items = list(snap.temps)
    if not items and snap.cpu_temp_c is not None:
        items = [("CPU", snap.cpu_temp_c)]
    if not items:
        return Text("No temperature sensors found", style=pal.muted)
    degree = "C" if ascii_mode else "°C"

    if config.compact:
        line = Text()
        for index, (label, value) in enumerate(items):
            if index:
                line.append("  ", style=pal.muted)
            shown = ascii_only(label) if ascii_mode else label
            line.append(f"{shown} {value:.0f}{degree}", style=_bold(_temp_color(pal, value)))
        line.truncate(width, overflow="ellipsis")
        return line

    lines: list[Text] = []
    for label, value in items:
        color = _temp_color(pal, value)
        shown = ascii_only(label) if ascii_mode else label
        shown = _truncate(shown, 10, ".." if ascii_mode else "…")
        ratio = max(0.0, min(1.0, float(value) / 100.0))
        line = Text()
        line.append(f"{shown:<10}", style=_bold(pal.foreground))
        if ascii_mode:
            bar_cells = max(4, min(20, width - 19))
            line.append_text(
                _bar(
                    ratio,
                    bar_cells,
                    color,
                    pal.track,
                    ascii_mode=True,
                    bracket_style=pal.muted,
                )
            )
            line.append(f"  {value:>3.0f}{degree}", style=_bold(color))
        else:
            bar_cells = max(4, min(20, width - 17))
            line.append_text(_bar(ratio, bar_cells, color, pal.track))
            line.append(f"  {value:>3.0f}{degree}", style=_bold(color))
        lines.append(line)
    return _join(lines)


# ---------------------------------------------------------------------------
# GPU widget
# ---------------------------------------------------------------------------


def _gpu_detail(snap: Snapshot, pal: Palette, *, ascii_mode: bool) -> Text:
    pieces: list[Text] = []
    if snap.gpu_mem_used is not None and snap.gpu_mem_total:
        label = "vram " if ascii_mode else "VRAM "
        pieces.append(
            Text.assemble(
                (label, pal.muted),
                (
                    format_gb_pair(snap.gpu_mem_used, snap.gpu_mem_total, ascii_mode=ascii_mode),
                    _bold(pal.foreground),
                ),
            )
        )
    if snap.gpu_temp_c is not None:
        degree = "C" if ascii_mode else "°C"
        pieces.append(
            Text(f"{snap.gpu_temp_c:.0f}{degree}", style=_bold(_temp_color(pal, snap.gpu_temp_c)))
        )
    separator = "  " if ascii_mode else "  ·  "
    out = Text()
    for index, piece in enumerate(pieces):
        if index:
            out.append(separator, style=pal.muted)
        out.append_text(piece)
    return out


def render_gpu(config: Config, pal: Palette, snap: Snapshot, width: int) -> Text:
    """Render GPU usage, memory and temperature. `width` is the inner text width."""
    width = max(24, int(width))
    ascii_mode = config.widget_style == "ascii"
    if snap.gpu_percent is None and snap.gpu_temp_c is None and not snap.gpu_name:
        return Text("No GPU found", style=pal.muted)
    pct = _clamp_pct(snap.gpu_percent) if snap.gpu_percent is not None else None
    color = _level(pal, pct, config) if pct is not None else pal.muted
    label = snap.gpu_name or "GPU"
    if ascii_mode:
        label = ascii_only(label)
    right = Text(f"{pct:>3.0f}%" if pct is not None else "n/a", style=_bold(color))
    detail = _gpu_detail(snap, pal, ascii_mode=ascii_mode)
    header = _header(label, right, width, _bold(pal.foreground), ascii_mode=ascii_mode)
    if config.compact or pct is None:
        if detail.plain and len(header.plain) + 2 + len(detail.plain) <= width:
            header.append("  ")
            header.append_text(detail)
        return header
    bar_cells = max(1, width - 2) if ascii_mode else width
    bar = _bar(
        pct / 100.0,
        bar_cells,
        color,
        pal.track,
        ascii_mode=ascii_mode,
        bracket_style=pal.muted,
    )
    if detail.plain:
        return _join([header, bar, detail])
    return _join([header, bar])


# ---------------------------------------------------------------------------
# system widget
# ---------------------------------------------------------------------------


def _session_label(snap: Snapshot) -> str:
    desktop = snap.desktop.strip()
    session = snap.session_type.strip()
    if desktop and session and session.lower() not in desktop.lower():
        return f"{desktop} ({session})"
    return desktop or session


def _load_text(snap: Snapshot) -> str:
    return "  ".join(f"{value:.2f}" for value in snap.load_avg)


def _system_fields(snap: Snapshot) -> dict[str, str]:
    return {
        "OS": snap.os_name,
        "Kernel": snap.kernel,
        "CPU": snap.cpu_model,
        "Host": f"{snap.user}@{snap.hostname}",
        "Uptime": format_uptime(snap.uptime_seconds),
        "Load": _load_text(snap),
        "Session": _session_label(snap) or "n/a",
        "Processes": str(snap.process_count),
    }


def render_system(config: Config, pal: Palette, snap: Snapshot, width: int) -> Text:
    """Render operating system details. `width` is the inner text width."""
    width = max(24, int(width))
    fields = _system_fields(snap)

    if config.widget_style == "ascii":
        order = ("OS", "Kernel", "CPU", "Host", "Uptime", "Load", "Session", "Processes")
        value_w = max(4, width - 10)
        lines: list[Text] = []
        for key in order:
            value = _truncate(ascii_only(fields[key]), value_w, "...")
            line = Text()
            line.append(f"{key.lower():<9}", style=pal.muted)
            line.append(" " + value, style=_bold(pal.primary) if key == "OS" else pal.foreground)
            lines.append(line)
        return _join(lines)

    label_w = 10
    col_w = (width - 3) // 2
    if col_w >= 30:
        left = (("OS", "OS"), ("Kernel", "Kernel"), ("CPU", "CPU"), ("Session", "Session"))
        right = (("Host", "Host"), ("Uptime", "Uptime"), ("Load", "Load"), ("Processes", "Processes"))
        value_w = max(4, col_w - label_w - 2)
        lines = []
        for (l_key, _), (r_key, _) in zip(left, right):
            l_value = _truncate(fields[l_key], value_w)
            r_value = _truncate(fields[r_key], value_w)
            line = Text()
            line.append(f"{l_key:<{label_w}}", style=pal.muted)
            line.append("  ")
            line.append(l_value, style=_bold(pal.primary) if l_key == "OS" else pal.foreground)
            line.append(" " * (value_w - len(l_value)))
            line.append("   ")
            line.append(f"{r_key:<{label_w}}", style=pal.muted)
            line.append("  ")
            line.append(r_value, style=pal.foreground)
            lines.append(line)
        return _join(lines)

    order = ("OS", "Kernel", "CPU", "Host", "Uptime", "Load", "Session", "Processes")
    value_w = max(4, width - label_w - 2)
    lines = []
    for key in order:
        value = _truncate(fields[key], value_w)
        line = Text()
        line.append(f"{key:<{label_w}}", style=pal.muted)
        line.append("  ")
        line.append(value, style=_bold(pal.primary) if key == "OS" else pal.foreground)
        lines.append(line)
    return _join(lines)


# ---------------------------------------------------------------------------
# chrome: top bar, footer, customizer bits, empty state
# ---------------------------------------------------------------------------


def render_brand(pal: Palette, ascii_mode: bool = False) -> Text:
    """Compact terminal-prompt logo for the top bar."""
    if ascii_mode:
        return Text.assemble(
            (">", _bold(pal.accent)),
            ("_", _bold(pal.primary)),
            (" PIKE", _bold(pal.primary)),
        )
    return Text.assemble(
        ("▌", pal.accent),
        ("❯", _bold(pal.accent)),
        ("_", _bold(pal.primary)),
        (" pike", _bold(pal.primary)),
    )


def render_context(pal: Palette, now: datetime, config: Config) -> Text:
    ascii_mode = config.widget_style == "ascii"
    style_label = "ASCII widgets" if ascii_mode else "normal widgets"
    if config.compact:
        parts = [style_label]
    else:
        refresh = f"{config.refresh_seconds:g}s"
        parts = [now.strftime("%a %d %b"), style_label, f"refresh {refresh}"]
    separator = " | " if ascii_mode else "  ·  "
    out = Text(ascii_only(separator.join(parts)) if ascii_mode else separator.join(parts), style=pal.muted)
    out.justify = "center"
    return out


def render_status(pal: Palette, now: datetime, paused: bool = False) -> Text:
    stamp = now.strftime("%H:%M:%S")
    if paused:
        return Text(f"paused {stamp}", style=_bold(pal.warning))
    return Text(f"updated {stamp}", style=pal.accent)


def render_footer(pal: Palette, ascii_mode: bool = False, width: int | None = None) -> Text:
    keys = (
        ("c", "customize"),
        ("s", "style"),
        ("t", "theme"),
        ("r", "refresh"),
        (":", "command"),
        ("p", "pause"),
        ("?", "help"),
        ("q", "quit"),
    )

    def build(items: Sequence[tuple[str, str]], *, pad: bool) -> Text:
        out = Text()
        for index, (key, label) in enumerate(items):
            if index:
                out.append("  " if ascii_mode and pad else " ", style=pal.muted)
                if not ascii_mode:
                    out.append("· ", style=pal.muted)
            if ascii_mode:
                out.append(f"[{key}]", style=_bold(pal.primary))
                out.append(f"{' ' if pad else ''}{label}", style=pal.muted)
            else:
                out.append(f" {key} " if pad else f" {key} ", style=_bold(pal.background) + f" on {pal.primary}")
                out.append(f"{label}" if not pad else f" {label}", style=pal.muted)
        out.justify = "center"
        return out

    # Pick the richest footer that fits the available width without clipping.
    candidates = [build(keys, pad=True), build(keys, pad=False)]
    essentials = tuple(item for item in keys if item[0] in ("c", "?", "q"))
    core = tuple(item for item in keys if item[0] in ("c", "q"))
    candidates.append(build(essentials, pad=False))
    candidates.append(build(core, pad=False))
    for candidate in candidates:
        if width is None or len(candidate.plain) <= width:
            return candidate
    return candidates[-1]


CHEAT_SHEET: tuple[tuple[str, str], ...] = (
    ("c", "Open or close the customizer"),
    ("s", "Switch normal / ASCII widget style"),
    ("t", "Cycle to the next theme"),
    ("r", "Refresh metrics now"),
    (":", "Type a shell command (for example fastfetch)"),
    ("p", "Pause or resume live metrics"),
    ("m", "Toggle compact layout"),
    ("b", "Toggle transparent background"),
    ("u", "Check for updates and install (AppImage)"),
    ("k", "Skip this update version"),
    ("?", "Show this shortcut list"),
    ("Esc", "Close the customizer or this list"),
    ("q", "Quit pike"),
)


def render_cheat_sheet(pal: Palette, ascii_mode: bool = False) -> Text:
    title = "pike shortcut list"
    out = Text()
    out.append(title, style=_bold(pal.primary))
    out.append("\n")
    out.append(("-" if ascii_mode else "─") * len(title), style=pal.muted)
    out.append("\n\n")
    key_w = max(len(key) for key, _ in CHEAT_SHEET)
    for key, label in CHEAT_SHEET:
        description = ascii_only(label) if ascii_mode else label
        out.append(f"{key:<{key_w}}", style=_bold(pal.accent))
        out.append("  ")
        out.append(description, style=pal.foreground)
        out.append("\n")
    out.append("\n")
    out.append("Press any key to close.", style=pal.muted)
    return out


def render_swatch(pal: Palette) -> Text:
    out = Text()
    for index, color in enumerate((pal.primary, pal.secondary, pal.accent, pal.success, pal.warning)):
        if index:
            out.append(" ")
        out.append("●", style=color)
    out.append("  ")
    out.append(pal.name, style=_bold(pal.foreground))
    return out


def render_empty(pal: Palette, ascii_mode: bool = False) -> Text:
    if ascii_mode:
        out = Text.assemble(
            ("No widgets enabled\n", _bold(pal.accent)),
            ("Press c to customize, or s to switch widget style.", pal.muted),
        )
    else:
        out = Text.assemble(
            ("No widgets enabled\n", _bold(pal.accent)),
            ("Press ", pal.muted),
            ("C", _bold(pal.primary)),
            (" to customize and turn widgets back on, or press ", pal.muted),
            ("S", _bold(pal.primary)),
            (" to switch widget style.", pal.muted),
        )
    out.justify = "center"
    return out
