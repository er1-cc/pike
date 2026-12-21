from __future__ import annotations

import asyncio
import json
from datetime import datetime
from pathlib import Path

from textual.widgets import Input, Select, Static, Switch

from pike.app import PikeApp
from pike.config import Config
from pike.formatting import format_gb_pair
from pike.metrics import Snapshot
from pike.themes import THEME_KEYS

GIB = 1024**3
FROZEN = datetime(2026, 12, 20, 21, 7, 5)


def snapshot() -> Snapshot:
    return Snapshot(
        timestamp=1000.0,
        cpu_percent=25.0,
        cpu_per_core=(10.0, 20.0, 30.0, 40.0),
        cpu_freq_mhz=3900.0,
        cpu_temp_c=52.0,
        load_avg=(0.42, 0.38, 0.31),
        mem_percent=34.0,
        mem_used=10 * GIB,
        mem_total=31 * GIB,
        swap_percent=0.0,
        swap_used=0,
        swap_total=0,
        disk_percent=48.0,
        disk_used=98 * GIB,
        disk_total=465 * GIB,
        disk_mount="/",
        net_up_bps=84 * 1024,
        net_down_bps=1500.0,
        uptime_seconds=3 * 86400 + 4 * 3600 + 12 * 60,
        process_count=412,
        hostname="cachybox",
        user="ada",
        os_name="CachyOS Linux",
        kernel="7.3.9-1-cachyos",
        cpu_model="AMD Ryzen 7 7800X3D 8-Core Processor",
        desktop="KDE",
        session_type="wayland",
    )


class FakeCollector:
    def __init__(self) -> None:
        self.calls = 0
        self.history: dict[str, list[float]] = {
            "cpu": [0.0] * 20 + [10, 20, 30, 40, 50],
            "mem": [0.0] * 20 + [30, 31, 32, 33, 34],
            "net_down": [0.0] * 20 + [1000, 4000, 9000, 3000, 6000],
            "net_up": [0.0] * 20 + [500, 800, 300, 900, 400],
        }
        self.info = {"user": "ada"}

    def sample(self) -> Snapshot:
        self.calls += 1
        return snapshot()


def make_app(
    tmp_path: Path,
    cfg: Config | None = None,
    *,
    save: bool = True,
    collector: FakeCollector | None = None,
    update_checker=None,
) -> tuple[PikeApp, FakeCollector, Path]:
    collector = collector or FakeCollector()
    path = tmp_path / "pike" / "config.json"
    app = PikeApp(
        cfg or Config(refresh_seconds=5.0),
        path,
        save=save,
        collector=collector,  # type: ignore[arg-type]
        now=lambda: FROZEN,
        update_checker=update_checker or (lambda: None),
    )
    return app, collector, path


def test_initial_render_and_key_bindings(tmp_path: Path) -> None:
    async def scenario() -> None:
        app, collector, _ = make_app(tmp_path)

        async with app.run_test(headless=True, size=(120, 36), notifications=False) as pilot:
            await pilot.pause()
            await pilot.pause()

            screen = app.screen
            assert "narrow" not in screen.classes
            assert "style-ascii" not in screen.classes
            assert app.query_one("#resources-card", Static).region.height == 9
            assert app.query_one("#disk-card", Static).region.height == 5
            assert app.query_one("#network-card", Static).region.height == 5
            assert app.query_one("#system-card", Static).region.height == 6
            # disk and network sit side by side on a wide terminal
            disk = app.query_one("#disk-card", Static)
            network = app.query_one("#network-card", Static)
            assert disk.region.y == network.region.y
            assert disk.region.x < network.region.x
            assert disk.region.height == network.region.height == 5
            # the fake snapshot reached the widgets
            res_plain = app.query_one("#resources-card", Static).content.plain
            assert "25%" in res_plain and "10.0 / 31.0 GB" in res_plain
            disk_plain = disk.content.plain
            assert "Disk /" in disk_plain and "48%" in disk_plain
            assert "98 / 465 GB" in disk_plain and "Free 367 GB" in disk_plain
            net_plain = network.content.plain
            assert "Network" in net_plain
            assert "↓ 1.5 KB/s" in net_plain and "↑ 84.0 KB/s" in net_plain
            sys_plain = app.query_one("#system-card", Static).content.plain
            assert "eric@cachybox" in sys_plain or "ada@cachybox" in sys_plain
            assert app.query_one("#disk-card").border_title == "Disk"
            assert app.query_one("#network-card").border_title == "Network"

            # s toggles the ASCII widget style
            await pilot.press("s")
            await pilot.pause()
            assert app.config.widget_style == "ascii"
            assert "style-ascii" in screen.classes
            clock_plain = app.query_one("#clock-ascii", Static).content.plain
            assert clock_plain.isascii() and "#" in clock_plain
            assert ":05" in clock_plain.splitlines()[-1]
            # new widgets follow the ASCII style and keep their height
            disk = app.query_one("#disk-card", Static)
            network = app.query_one("#network-card", Static)
            assert disk.content.plain.isascii() and "[###" in disk.content.plain
            assert network.content.plain.isascii() and "down 1.5 KB/s" in network.content.plain
            assert disk.region.height == network.region.height == 5
            assert app.query_one("#disk-card").border_title == "disk"
            assert app.query_one("#network-card").border_title == "network"

            # t cycles the theme
            first = app.config.theme
            await pilot.press("t")
            await pilot.pause()
            assert app.config.theme == THEME_KEYS[1]
            assert app.theme == f"pike-{THEME_KEYS[1]}"
            assert first != app.config.theme

            # r takes a fresh measurement
            before = collector.calls
            await pilot.press("r")
            await pilot.pause()
            assert collector.calls >= before + 1

            # q quits
            await pilot.press("q")
            await pilot.pause()
            assert app._exit is True

    asyncio.run(scenario())


def test_customizer_split_view_and_controls_save_config(tmp_path: Path) -> None:
    async def scenario() -> None:
        app, collector, path = make_app(tmp_path)

        async with app.run_test(headless=True, size=(140, 42), notifications=False) as pilot:
            await pilot.pause()

            await pilot.press("c")
            await pilot.pause()
            await pilot.pause()
            screen = app.screen
            assert "customizer-open" in screen.classes
            assert "customizer-full" not in screen.classes
            customizer = app.query_one("#customizer")
            assert customizer.region.width == 38
            assert customizer.region.x == 102
            assert app.query_one("#customizer-hint", Static).content.plain == "live preview"

            # style buttons
            await pilot.click("#style-ascii")
            await pilot.pause()
            assert app.config.widget_style == "ascii"
            assert "style-ascii" in screen.classes
            await pilot.click("#style-normal")
            await pilot.pause()
            assert app.config.widget_style == "normal"
            assert "style-ascii" not in screen.classes

            # selects
            app.query_one("#theme-select", Select).value = "nord"
            await pilot.pause()
            assert app.config.theme == "nord"
            assert app.theme == "pike-nord"

            app.query_one("#time-format-select", Select).value = "12h"
            await pilot.pause()
            assert app.config.time_format == "12h"
            digits = app.query_one("#clock-digits").value
            assert digits.startswith("09:07") and digits.endswith(":05")
            assert app.query_one("#clock-meridiem", Static).content == "PM"

            app.query_one("#refresh-select", Select).value = 2.0
            await pilot.pause()
            assert app.config.refresh_seconds == 2.0

            # switches
            app.query_one("#sw-seconds", Switch).value = False
            await pilot.pause()
            assert app.config.show_seconds is False
            await pilot.pause()
            assert app.query_one("#clock-digits").value.startswith("09:07")
            assert ":" not in app.query_one("#clock-digits").value[5:]

            app.query_one("#sw-clock", Switch).value = False
            await pilot.pause()
            assert app.config.show_clock is False
            assert "hide-clock" in screen.classes
            assert app.query_one("#clock-card").region.width == 0

            app.query_one("#sw-clock", Switch).value = True
            await pilot.pause()
            assert "hide-clock" not in screen.classes

            # optional disk and network switches
            app.query_one("#sw-disk", Switch).value = False
            await pilot.pause()
            assert app.config.show_disk is False
            assert "hide-disk" in screen.classes and "no-bottom" not in screen.classes
            assert app.query_one("#disk-card", Static).region.width == 0
            assert app.query_one("#network-card", Static).region.width > 0
            app.query_one("#sw-network", Switch).value = False
            await pilot.pause()
            assert app.config.show_network is False
            assert "hide-network" in screen.classes and "no-bottom" in screen.classes
            assert app.query_one("#network-card", Static).region.width == 0
            await pilot.pause()
            assert app.query_one("#system-card", Static).region.width > 0
            app.query_one("#sw-disk", Switch).value = True
            app.query_one("#sw-network", Switch).value = True
            await pilot.pause()
            assert app.config.show_disk is True and app.config.show_network is True
            assert "no-bottom" not in screen.classes
            assert app.query_one("#disk-card", Static).region.width > 0
            assert app.query_one("#network-card", Static).region.width > 0

            # text inputs
            app.query_one("#input-greeting", Input).value = "  Ahoy  "
            app.query_one("#input-name", Input).value = "Ada"
            await pilot.pause()
            assert app.config.greeting == "Ahoy"
            assert app.config.display_name == "Ada"
            greeting = app.query_one("#clock-greeting", Static).content.plain
            assert "Ahoy" in greeting
            context = app.query_one("#top-context", Static).content.plain
            assert "normal widgets" in context

            # everything is written to disk as it changes
            saved = json.loads(path.read_text(encoding="utf-8"))
            assert saved["theme"] == "nord"
            assert saved["time_format"] == "12h"
            assert saved["refresh_seconds"] == 2.0
            assert saved["show_seconds"] is False
            assert saved["show_disk"] is True and saved["show_network"] is True
            assert saved["greeting"] == "Ahoy"
            assert saved["display_name"] == "Ada"
            assert format_gb_pair(10 * GIB, 31 * GIB) in app.query_one(
                "#resources-card", Static
            ).content.plain

            # reset defaults
            await pilot.click("#reset-btn")
            await pilot.pause()
            await pilot.pause()
            assert app.config == Config()
            saved = json.loads(path.read_text(encoding="utf-8"))
            assert saved == Config().to_dict()
            assert saved["show_disk"] is True and saved["show_network"] is True
            assert app.query_one("#input-greeting", Input).value == ""
            assert app.query_one("#time-format-select", Select).value == "24h"
            assert app.query_one("#sw-disk", Switch).value is True
            assert app.query_one("#sw-network", Switch).value is True

            # Done (and escape) close the customizer
            await pilot.click("#done-btn")
            await pilot.pause()
            assert "customizer-open" not in screen.classes
            await pilot.press("c")
            await pilot.pause()
            assert "customizer-open" in screen.classes
            await pilot.press("escape")
            await pilot.pause()
            assert "customizer-open" not in screen.classes

    asyncio.run(scenario())


def test_typing_in_input_does_not_trigger_shortcuts(tmp_path: Path) -> None:
    async def scenario() -> None:
        app, _, _ = make_app(tmp_path)
        async with app.run_test(headless=True, size=(140, 42), notifications=False) as pilot:
            await pilot.pause()
            await pilot.press("c")
            await pilot.pause()
            inp = app.query_one("#input-greeting", Input)
            inp.focus()
            await pilot.pause()
            await pilot.press("q", "u", "i", "t", "c", "s", "t")
            await pilot.pause()
            assert app.config.greeting == "quitcst"
            assert app.config.widget_style == "normal"
            assert app.config.theme == "cachyos"
            assert "customizer-open" in app.screen.classes
            assert app._exit is not True

    asyncio.run(scenario())


def test_fullscreen_customizer_and_narrow_stacking(tmp_path: Path) -> None:
    async def scenario() -> None:
        app, _, _ = make_app(tmp_path, Config(refresh_seconds=5.0, widget_style="ascii"))
        async with app.run_test(headless=True, size=(96, 34), notifications=False) as pilot:
            await pilot.pause()
            await pilot.pause()
            screen = app.screen
            assert "narrow" in screen.classes
            assert "style-ascii" in screen.classes
            # stacked cards are all full width
            clock = app.query_one("#clock-card")
            resources = app.query_one("#resources-card", Static)
            disk = app.query_one("#disk-card", Static)
            network = app.query_one("#network-card", Static)
            assert clock.region.width == resources.region.width == 93
            assert disk.region.width == network.region.width == 93
            assert disk.region.y < network.region.y
            assert app.query_one("#system-card", Static).region.y > network.region.y

            await pilot.press("c")
            await pilot.pause()
            await pilot.pause()
            assert "customizer-open" in screen.classes
            assert "customizer-full" in screen.classes
            assert app.query_one("#dashboard").region.width == 0
            assert app.query_one("#customizer-hint", Static).content.plain == ""
            title = app.query_one("#customizer-title", Static)
            assert title.content.plain == "Customize"
            assert title.region.width <= 72
            assert app.query_one("#customizer").region.width == 96

            await pilot.press("escape")
            await pilot.pause()
            assert "customizer-open" not in screen.classes
            assert app.query_one("#dashboard").region.width == 96

    asyncio.run(scenario())


def test_compact_mode_and_hidden_widgets(tmp_path: Path) -> None:
    async def scenario() -> None:
        app, _, _ = make_app(
            tmp_path,
            Config(refresh_seconds=5.0, compact=True, show_system=False),
        )
        async with app.run_test(headless=True, size=(80, 30), notifications=False) as pilot:
            await pilot.pause()
            await pilot.pause()
            screen = app.screen
            assert "narrow" in screen.classes
            assert "compact" in screen.classes
            assert "hide-system" in screen.classes
            assert "no-top" not in screen.classes
            assert app.query_one("#system-card", Static).region.width == 0

            # compact cards are shorter
            assert app.query_one("#disk-card", Static).region.height == 3
            assert app.query_one("#network-card", Static).region.height == 3

            app.query_one("#sw-resources", Switch).value = False
            app.query_one("#sw-clock", Switch).value = False
            app.query_one("#sw-disk", Switch).value = False
            app.query_one("#sw-network", Switch).value = False
            app.query_one("#sw-temps", Switch).value = False
            app.query_one("#sw-gpu", Switch).value = False
            await pilot.pause()
            await pilot.pause()
            assert "no-top" in screen.classes and "no-bottom" in screen.classes
            assert "all-hidden" in screen.classes
            empty = app.query_one("#empty-state", Static)
            assert empty.region.width > 0
            assert "No widgets enabled" in empty.content.plain

            app.query_one("#sw-clock", Switch).value = True
            await pilot.pause()
            await pilot.pause()
            assert "all-hidden" not in screen.classes
            assert app.query_one("#empty-state", Static).region.width == 0
            assert app.query_one("#clock-card").region.width == 78

    asyncio.run(scenario())


def test_no_save_flag_leaves_config_file_untouched(tmp_path: Path) -> None:
    async def scenario() -> None:
        app, _, path = make_app(tmp_path, save=False)
        async with app.run_test(headless=True, size=(120, 36), notifications=False) as pilot:
            await pilot.pause()
            await pilot.press("s")
            await pilot.pause()
            assert app.config.widget_style == "ascii"
            assert not path.exists()

    asyncio.run(scenario())


def test_theme_cycle_wraps_around(tmp_path: Path) -> None:
    async def scenario() -> None:
        app, _, _ = make_app(tmp_path, Config(refresh_seconds=5.0, theme=THEME_KEYS[-1]))
        async with app.run_test(headless=True, size=(120, 36), notifications=False) as pilot:
            await pilot.pause()
            await pilot.press("t")
            await pilot.pause()
            assert app.config.theme == THEME_KEYS[0]
            assert app.theme == f"pike-{THEME_KEYS[0]}"

    asyncio.run(scenario())
