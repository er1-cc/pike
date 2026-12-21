from __future__ import annotations

from datetime import datetime

from rich.text import Text

from pike.ascii_art import BIG_DIGITS, big_time
from pike.config import Config
from pike.formatting import (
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
from pike.metrics import Snapshot
from pike.render import (
    render_brand,
    render_clock_ascii,
    render_context,
    render_date,
    render_disk,
    render_empty,
    render_footer,
    render_gpu,
    render_greeting,
    render_network,
    render_resources,
    render_status,
    render_swatch,
    render_system,
    render_temps,
)
from pike.themes import THEME_KEYS, get_palette

GIB = 1024**3


def make_snapshot(**overrides: object) -> Snapshot:
    values: dict[str, object] = dict(
        timestamp=1000.0,
        cpu_percent=37.0,
        cpu_per_core=(10.0, 20.0, 30.0, 40.0) * 2,
        cpu_freq_mhz=3900.0,
        cpu_temp_c=52.0,
        load_avg=(0.42, 0.38, 0.31),
        mem_percent=34.0,
        mem_used=10 * GIB,
        mem_total=31 * GIB,
        swap_percent=12.0,
        swap_used=2 * GIB,
        swap_total=16 * GIB,
        disk_percent=48.0,
        disk_used=98 * GIB,
        disk_total=465 * GIB,
        disk_mount="/",
        net_up_bps=84 * 1024,
        net_down_bps=1500.0,
        uptime_seconds=3 * 86400 + 4 * 3600 + 12 * 60,
        process_count=412,
        hostname="cachybox",
        user="eric",
        os_name="CachyOS Linux",
        kernel="7.3.9-1-cachyos",
        cpu_model="AMD Ryzen 7 7800X3D 8-Core Processor",
        desktop="KDE",
        session_type="wayland",
    )
    values.update(overrides)
    return Snapshot(**values)  # type: ignore[arg-type]


def make_history() -> dict[str, list[float]]:
    return {
        "cpu": [0.0] * 20 + [10, 20, 30, 40, 50],
        "mem": [0.0] * 20 + [30, 31, 32, 33, 34],
        "net_down": [0.0] * 20 + [1000, 4000, 9000, 3000, 6000],
        "net_up": [0.0] * 20 + [500, 800, 300, 900, 400],
    }


# --------------------------------------------------------------- formatting


def test_ascii_only_and_rates() -> None:
    assert ascii_only("3.9 GHz · 52°C") == "3.9 GHz ? 52?C"
    assert ascii_only("plain") == "plain"
    assert format_rate(0) == "0 B/s"
    assert format_rate(999) == "999 B/s"
    assert format_rate(1536) == "1.5 KB/s"
    assert format_rate(84 * 1024) == "84.0 KB/s"
    assert format_rate(250 * 1024) == "250 KB/s"
    assert format_rate(5 * 1024**2) == "5.0 MB/s"
    assert format_rate(3 * 1024**3) == "3.0 GB/s"
    assert format_rate(-5) == "0 B/s"


def test_uptime_freq_and_pairs() -> None:
    assert format_uptime(0) == "<1m"
    assert format_uptime(59) == "<1m"
    assert format_uptime(12 * 60) == "12m"
    assert format_uptime(4 * 3600 + 12 * 60) == "4h 12m"
    assert format_uptime(3 * 86400 + 4 * 3600 + 12 * 60) == "3d 4h 12m"

    assert format_freq(None) == "" and format_freq(0) == ""
    assert format_freq(800) == "800 MHz"
    assert format_freq(3900) == "3.9 GHz"
    assert format_freq_ascii(3900) == "3.9GHz"

    assert format_gb_pair(10 * GIB, 31.2 * GIB) == "10.0 / 31.2 GB"
    assert format_gb_pair(98 * GIB, 465 * GIB) == "98 / 465 GB"
    assert format_gb_pair(10 * GIB, 31.2 * GIB, ascii_mode=True) == "10.0/31.2G"
    assert format_gb_pair(0, 0) == "not set"
    assert format_gb_pair(0, 0, ascii_mode=True) == "none"

    assert format_gb(367 * GIB) == "367 GB"
    assert format_gb(367 * GIB, ascii_mode=True) == "367G"
    assert format_gb(1.5 * GIB) == "1.5 GB"
    assert format_gb(0) == "0 GB"


def test_clock_parts_and_greeting() -> None:
    now = datetime(2026, 12, 20, 21, 7, 5)
    assert clock_parts(now, Config()) == ("21:07:05", "")
    assert clock_parts(now, Config(show_seconds=False)) == ("21:07", "")
    assert clock_parts(now, Config(time_format="12h")) == ("09:07:05", "PM")
    assert clock_parts(
        now, Config(time_format="12h", show_seconds=False)
    ) == ("09:07", "PM")

    assert auto_greeting(4) == "Good night"
    assert auto_greeting(5) == "Good morning"
    assert auto_greeting(11) == "Good morning"
    assert auto_greeting(12) == "Good afternoon"
    assert auto_greeting(17) == "Good afternoon"
    assert auto_greeting(18) == "Good evening"
    assert auto_greeting(21) == "Good evening"
    assert auto_greeting(22) == "Good night"


# --------------------------------------------------------------- ASCII art


def test_big_time_is_pure_ascii_banner() -> None:
    rows = big_time("21:43")
    assert len(rows) == 5
    assert rows[0] == " ###    #       #   # #### "
    assert rows[4] == "#####  ###          # #### "
    assert len({len(row) for row in rows}) == 1
    for glyph, lines in BIG_DIGITS.items():
        assert len(lines) == 5, glyph
        assert all(len(line) == len(lines[0]) for line in lines), glyph
        assert all(line.isascii() for line in lines), glyph
    for ch in "0123456789: ":
        assert all(row.isascii() for row in big_time(f"1{ch}"))


# --------------------------------------------------------------- renderers


def test_ascii_renderers_are_pure_ascii_and_fit_width() -> None:
    pal = get_palette("cachyos")
    cfg = Config(widget_style="ascii")
    snap = make_snapshot()
    history = make_history()
    now = datetime(2026, 12, 20, 21, 7, 5)

    ascii_texts: list[Text] = [
        render_brand(pal, True),
        render_context(pal, now, cfg),
        render_status(pal, now),
        render_footer(pal, True),
        render_empty(pal, True),
        render_date(cfg, pal, now),
        render_greeting(cfg, pal, now, "eric"),
        render_clock_ascii(cfg, pal, now),
    ]
    for width in (40, 60, 80, 110):
        ascii_texts.append(render_resources(cfg, pal, snap, history, width))
        ascii_texts.append(render_system(cfg, pal, snap, width))
    for width in (24, 40, 60, 80, 110):
        ascii_texts.append(render_disk(cfg, pal, snap, width))
        ascii_texts.append(render_network(cfg, pal, snap, history, width))

    for text in ascii_texts:
        assert text.plain.isascii(), repr(text.plain)

    for width in (40, 60, 80):
        res = render_resources(cfg, pal, snap, history, width).plain.splitlines()
        sys_lines = render_system(cfg, pal, snap, width).plain.splitlines()
        assert len(res) == 7 and all(len(line) <= width for line in res)
        assert len(sys_lines) == 8 and all(len(line) <= width for line in sys_lines)
    for width in (24, 40, 60, 80, 110):
        for text in (
            render_disk(cfg, pal, snap, width),
            render_network(cfg, pal, snap, history, width),
        ):
            lines = text.plain.splitlines()
            assert len(lines) == 3 and all(len(line) <= width for line in lines), (width, lines)

    clock = render_clock_ascii(cfg, pal, now).plain.splitlines()
    assert len(clock) == 5
    assert ":05" in clock[-1]

    res_plain = render_resources(cfg, pal, snap, history, 70).plain
    for needle in ("cpu", "mem", "swap", "disk", "network", "down", "up", "[###"):
        assert needle in res_plain
    sys_plain = render_system(cfg, pal, snap, 70).plain
    for needle in ("os", "kernel", "cpu", "host", "uptime", "load", "session", "processes"):
        assert needle in sys_plain

    disk_plain = render_disk(cfg, pal, snap, 70).plain.splitlines()
    assert disk_plain[0].startswith("disk /") and "48%" in disk_plain[0]
    assert disk_plain[1].startswith("[") and disk_plain[1].endswith("]")
    assert set(disk_plain[1]) <= set("[#-]")
    assert disk_plain[2] == "used 98/465G  free 367G"

    net_plain = render_network(cfg, pal, snap, history, 70).plain.splitlines()
    assert net_plain[0].startswith("network") and "down 1.5 KB/s" in net_plain[0]
    assert net_plain[0].endswith("up 84.0 KB/s")
    assert net_plain[1].startswith("down  ") and "@" in net_plain[1]
    assert net_plain[2].startswith("up    ")

    # very narrow ASCII network header falls back to short d/u labels
    narrow_net = render_network(cfg, pal, snap, history, 24).plain.splitlines()
    assert all(len(line) <= 24 for line in narrow_net), narrow_net
    assert "d 1.5 KB/s" in narrow_net[0] and "u 84.0 KB/s" in narrow_net[0]

    # compact mode: one line per widget
    compact_disk = render_disk(Config(widget_style="ascii", compact=True), pal, snap, 70).plain
    compact_net = render_network(Config(widget_style="ascii", compact=True), pal, snap, history, 70).plain
    assert len(compact_disk.splitlines()) == 1 and "[###" in compact_disk and "98/465G" in compact_disk
    assert len(compact_net.splitlines()) == 1 and compact_net.startswith("net") and "down 1.5 KB/s" in compact_net

    # missing disk data stays readable
    empty_disk = render_disk(cfg, pal, make_snapshot(disk_total=0, disk_used=0, disk_percent=0.0), 70).plain
    assert "none" in empty_disk and "0%" in empty_disk


def test_normal_renderers_show_values_and_fit_width() -> None:
    pal = get_palette(THEME_KEYS[1])
    cfg = Config()
    snap = make_snapshot()
    history = make_history()
    now = datetime(2026, 12, 20, 21, 7, 5)

    res = render_resources(cfg, pal, snap, history, 62).plain.splitlines()
    assert len(res) == 7
    assert all(len(line) <= 62 for line in res)
    joined = "\n".join(res)
    for needle in (
        "CPU",
        "37%",
        "3.9 GHz",
        "52°C",
        "8 cores",
        "Memory",
        "34%",
        "10.0 / 31.0 GB",
        "Swap",
        "Disk /",
        "48%",
        "98 / 465 GB",
        "Network",
        "↓",
        "↑",
    ):
        assert needle in joined, needle

    compact = render_resources(Config(compact=True), pal, snap, history, 62).plain
    assert "Network" in compact and len(compact.splitlines()) == 6

    compact_cfg = Config(compact=True)
    compact_disk = render_disk(compact_cfg, pal, snap, 50).plain
    compact_net = render_network(compact_cfg, pal, snap, history, 50).plain
    assert len(compact_disk.splitlines()) == 1 and "Disk /" in compact_disk
    assert "48%" in compact_disk and "98 / 465 GB" in compact_disk and "█" in compact_disk
    assert len(compact_net.splitlines()) == 1 and "Network" in compact_net
    assert "↓ 1.5 KB/s" in compact_net and "↑ 84.0 KB/s" in compact_net

    disk_lines = render_disk(cfg, pal, snap, 60).plain.splitlines()
    assert len(disk_lines) == 3 and all(len(line) <= 60 for line in disk_lines)
    assert "Disk /" in disk_lines[0] and "48%" in disk_lines[0]
    assert "█" in disk_lines[1] and "░" in disk_lines[1]
    assert disk_lines[2] == "Used 98 / 465 GB  ·  Free 367 GB"

    net_lines = render_network(cfg, pal, snap, history, 60).plain.splitlines()
    assert len(net_lines) == 3 and all(len(line) <= 60 for line in net_lines)
    assert "Network" in net_lines[0]
    assert "↓ 1.5 KB/s" in net_lines[0] and "↑ 84.0 KB/s" in net_lines[0]
    assert net_lines[1].startswith("↓ ") and "█" in net_lines[1]
    assert net_lines[2].startswith("↑ ") and "█" in net_lines[2]

    sys_lines = render_system(cfg, pal, snap, 90).plain.splitlines()
    assert all(len(line) <= 90 for line in sys_lines)
    sys_plain = "\n".join(sys_lines)
    for needle in (
        "CachyOS Linux",
        "7.3.9-1-cachyos",
        "eric@cachybox",
        "3d 4h 12m",
        "0.42",
        "KDE (wayland)",
        "412",
    ):
        assert needle in sys_plain, needle

    ascii_sys = render_system(Config(widget_style="ascii"), pal, snap, 90).plain
    assert "AMD Ryzen 7 7800X3D 8-Core Processor" in ascii_sys
    normal_sys = "\n".join(render_system(cfg, pal, snap, 70).plain.splitlines())
    assert "…" in normal_sys  # long values are shortened with an ellipsis


def test_chrome_renderers() -> None:
    pal = get_palette("cachyos")
    now = datetime(2026, 12, 20, 21, 7, 5)
    cfg = Config()
    assert "pike" in render_brand(pal).plain
    assert "PIKE" in render_brand(pal, True).plain
    assert "normal widgets" in render_context(pal, now, cfg).plain
    assert "refresh 1s" in render_context(pal, now, cfg).plain
    assert "ASCII widgets" in render_context(pal, now, Config(widget_style="ascii")).plain
    compact_ctx = render_context(pal, now, Config(compact=True)).plain
    assert compact_ctx == "normal widgets"
    assert "21:07:05" in render_status(pal, now).plain
    assert "customize" in render_footer(pal).plain
    assert "[q]" in render_footer(pal, True).plain
    assert get_palette("cachyos").name in render_swatch(pal).plain
    assert "No widgets enabled" in render_empty(pal).plain

    greeting = render_greeting(Config(display_name="Ada"), pal, now, "eric")
    assert "Good evening, Ada" in greeting.plain
    custom = render_greeting(Config(greeting="Ship it", display_name="Ada"), pal, now, "eric")
    assert "Ship it, Ada" in custom.plain
    hidden_date = render_date(Config(show_date=False), pal, now).plain
    assert hidden_date == ""


def test_all_themes_have_complete_palettes() -> None:
    for key in THEME_KEYS:
        pal = get_palette(key)
        assert pal.key == key
        theme = pal.to_textual()
        assert theme.name == f"pike-{key}"
        assert pal.primary.startswith("#") and len(pal.primary) == 7
    # unknown keys fall back to the default theme
    assert get_palette("does-not-exist").key == "cachyos"


def test_temperature_and_gpu_renderers() -> None:
    pal = get_palette(THEME_KEYS[0])
    cfg = Config()
    snap = make_snapshot(
        temps=(("CPU", 52.0), ("NVMe", 45.0), ("GPU", 83.0), ("SSD", 92.0)),
        gpu_name="NVIDIA GeForce RTX 4070",
        gpu_percent=37.0,
        gpu_temp_c=52.0,
        gpu_mem_used=2 * GIB,
        gpu_mem_total=12 * GIB,
    )

    temps = render_temps(cfg, pal, snap, 50)
    lines = temps.plain.splitlines()
    assert all(len(line) <= 50 for line in lines)
    joined = "\n".join(lines)
    assert "CPU" in joined and "52°C" in joined and "NVMe" in joined
    assert "83°C" in joined and "92°C" in joined
    assert any(pal.warning in str(span.style) for span in temps.spans)
    assert any(pal.error in str(span.style) for span in temps.spans)

    gpu = render_gpu(cfg, pal, snap, 50)
    lines = gpu.plain.splitlines()
    assert all(len(line) <= 50 for line in lines)
    joined = "\n".join(lines)
    assert "NVIDIA GeForce RTX 4070" in joined
    assert "37%" in joined and "52°C" in joined
    assert "2.0 / 12.0 GB" in joined

    ascii_cfg = Config(widget_style="ascii", compact=True)
    ascii_temps = render_temps(ascii_cfg, pal, snap, 50).plain
    ascii_gpu = render_gpu(ascii_cfg, pal, snap, 50).plain
    assert ascii_temps.isascii() and ascii_gpu.isascii()
    assert len(ascii_temps.splitlines()) == 1
    assert len(ascii_gpu.splitlines()) == 1
    assert "CPU" in ascii_temps and "NVIDIA GeForce RTX 4070" in ascii_gpu

    empty = make_snapshot(cpu_temp_c=None)
    assert "No temperature sensors found" in render_temps(cfg, pal, empty, 50).plain
    assert "No GPU found" in render_gpu(cfg, pal, empty, 50).plain


def test_alert_thresholds_drive_colors() -> None:
    pal = get_palette(THEME_KEYS[0])
    calm = make_snapshot(disk_percent=60.0, cpu_percent=60.0)
    busy = make_snapshot(disk_percent=75.0, cpu_percent=75.0)

    normal = render_disk(Config(), pal, calm, 60)
    assert any(pal.success in str(span.style) for span in normal.spans)
    assert not any(pal.warning in str(span.style) for span in normal.spans)

    warn = render_disk(Config(), pal, busy, 60)
    assert any(pal.warning in str(span.style) for span in warn.spans)
    assert not any(pal.error in str(span.style) for span in warn.spans)

    loose = render_disk(Config(alert_warning=80, alert_critical=95), pal, busy, 60)
    assert any(pal.success in str(span.style) for span in loose.spans)
    assert not any(pal.warning in str(span.style) for span in loose.spans)

    tight = render_disk(Config(alert_warning=50, alert_critical=70), pal, busy, 60)
    assert any(pal.error in str(span.style) for span in tight.spans)

    critical_cpu = render_resources(
        Config(alert_warning=50, alert_critical=70), pal, make_snapshot(cpu_percent=80.0), {}, 62
    )
    assert any(pal.error in str(span.style) for span in critical_cpu.spans)
